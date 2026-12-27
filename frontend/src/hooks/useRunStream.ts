import { useEffect, useRef, useState } from 'react';
import { apiRequest } from '../api/client';
import type { StepRecord } from '../types/api';

export type StreamTransportMode = 'idle' | 'websocket' | 'polling' | 'reconnecting';

export function useRunStream(runId: string | null, enabled: boolean) {
  const [steps, setSteps] = useState<StepRecord[]>([]);
  const [mode, setMode] = useState<StreamTransportMode>('idle');
  const [runStatus, setRunStatus] = useState<string>('');
  const lastSeqRef = useRef<number>(0);
  const seenSeqRef = useRef<Set<number>>(new Set());

  const appendStepsDedup = (incoming: StepRecord[]) => {
    if (!incoming.length) return;
    setSteps((prev) => {
      const next = [...prev];
      let changed = false;
      for (const s of incoming) {
        if (!seenSeqRef.current.has(s.seq)) {
          seenSeqRef.current.add(s.seq);
          if (s.seq > lastSeqRef.current) lastSeqRef.current = s.seq;
          next.push(s);
          changed = true;
        }
      }
      if (!changed) return prev;
      next.sort((a, b) => a.seq - b.seq);
      return next;
    });
  };

  useEffect(() => {
    setSteps([]);
    lastSeqRef.current = 0;
    seenSeqRef.current = new Set();
    if (!runId || !enabled) {
      setMode('idle');
      return;
    }

    let cancelled = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let pollTimer: number | null = null;
    let backfillInFlight = false;
    let failures = 0;

    const backfill = async () => {
      if (backfillInFlight || cancelled) return;
      backfillInFlight = true;
      try {
        const missed = await apiRequest<StepRecord[]>(
          `/api/v1/runs/${runId}/events?after_seq=${lastSeqRef.current}`,
        );
        if (!cancelled) appendStepsDedup(missed);
      } catch {
        // handled by caller
      } finally {
        backfillInFlight = false;
      }
    };

    const startPollingFallback = () => {
      if (cancelled) return;
      setMode('polling');
      const pollOnce = async () => {
        if (cancelled) return;
        await backfill();
      };
      void pollOnce();
      pollTimer = window.setInterval(() => {
        void pollOnce();
      }, 2000);
    };

    const connectWs = async () => {
      if (cancelled) return;
      await backfill();
      try {
        const ticketRes = await apiRequest<{ ticket: string }>('/api/v1/auth/ws-ticket', {
          method: 'POST',
        });
        if (cancelled) return;
        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const url = `${proto}//${window.location.host}/ws/runs/${runId}?ticket=${encodeURIComponent(ticketRes.ticket)}&after_seq=${lastSeqRef.current}`;
        ws = new WebSocket(url);

        ws.onopen = () => {
          if (cancelled) return;
          failures = 0;
          setMode('websocket');
        };

        ws.onmessage = (ev) => {
          if (cancelled) return;
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === 'step' && msg.step) {
              appendStepsDedup([msg.step as StepRecord]);
              if (msg.run_status) setRunStatus(String(msg.run_status));
            } else if (msg.type === 'status' && msg.status) {
              setRunStatus(String(msg.status));
            } else if (msg.type === 'reset') {
              lastSeqRef.current = 0;
              seenSeqRef.current = new Set();
              setSteps([]);
              setRunStatus('created');
            }
          } catch {
            // ignore malformed ws payload
          }
        };

        ws.onclose = () => {
          if (cancelled) return;
          failures += 1;
          if (failures >= 3) {
            startPollingFallback();
          } else {
            setMode('reconnecting');
            reconnectTimer = window.setTimeout(() => {
              void connectWs();
            }, 1000 * failures);
          }
        };
      } catch {
        failures += 1;
        if (failures >= 3) {
          startPollingFallback();
        } else {
          setMode('reconnecting');
          reconnectTimer = window.setTimeout(() => {
            void connectWs();
          }, 1200);
        }
      }
    };

    void connectWs();

    return () => {
      cancelled = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (pollTimer !== null) window.clearInterval(pollTimer);
      if (ws) {
        ws.onclose = null;
        ws.onmessage = null;
        ws.close();
      }
    };
  }, [runId, enabled]);

  return { steps, mode, runStatus, setSteps };
}
