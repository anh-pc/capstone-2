import { strategies, strategyLabel } from '../blueStrategies';
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiRequest, downloadTextFile } from '../api/client';
import { DecisionFlow } from '../components/DecisionFlow';
import { SvgLineChart } from '../components/SvgLineChart';
import { useAuth } from '../hooks/useAuth';
import { useRunStream } from '../hooks/useRunStream';
import type { Paginated, RunItem, StepRecord } from '../types/api';

export const SimulationPage: React.FC = () => {
  const { user } = useAuth();
  const canControl = user?.role === 'analyst' || user?.role === 'admin';

  const [runs, setRuns] = useState<RunItem[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [replayMode, setReplayMode] = useState(false);
  const [replaySteps, setReplaySteps] = useState<StepRecord[]>([]);
  const [newName, setNewName] = useState('Phiên SOC Seed 42');
  const [strategy, setStrategy] = useState('active');
  const [newSeed, setNewSeed] = useState(42);
  const [newMaxTicks, setNewMaxTicks] = useState(30);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const { steps: liveSteps, mode: streamMode, runStatus } = useRunStream(selectedRunId, !replayMode);

  const loadRuns = async () => {
    try {
      const res = await apiRequest<Paginated<RunItem>>('/api/v1/runs?page=1&page_size=25');
      setRuns(res.items);
      if (!selectedRunId && res.items.length > 0) {
        setSelectedRunId(res.items[0].id);
      }
    } catch (err: any) {
      setError(err?.message || 'Không thể tải danh sách phiên mô phỏng');
    }
  };

  useEffect(() => {
    void loadRuns();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectedRun = runs.find((r) => r.id === selectedRunId) || null;
  const displayedSteps = replayMode ? replaySteps : liveSteps;

  const handleCreateRun = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      const created = await apiRequest<RunItem>('/api/v1/runs', {
        method: 'POST',
        body: JSON.stringify({
          name: newName,
          strategy,
          seed: Number(newSeed),
          max_ticks: Number(newMaxTicks),
          shared: true,
          tick_interval_ms: 300,
        }),
      });
      setReplayMode(false);
      await loadRuns();
      setSelectedRunId(created.id);
    } catch (err: any) {
      setError(err?.message || 'Tạo phiên thất bại');
    } finally {
      setBusy(false);
    }
  };

  const controlAction = async (action: 'start' | 'pause' | 'resume' | 'stop' | 'reset' | 'step') => {
    if (!selectedRunId) return;
    setError('');
    setBusy(true);
    setReplayMode(false);
    try {
      await apiRequest(`/api/v1/runs/${selectedRunId}/${action}`, { method: 'POST' });
      await loadRuns();
    } catch (err: any) {
      setError(err?.message || `Thao tác ${action} thất bại`);
    } finally {
      setBusy(false);
    }
  };

  const handleReplay = async () => {
    if (!selectedRunId) return;
    setError('');
    setBusy(true);
    try {
      const data = await apiRequest<{ steps: StepRecord[]; label: string }>(
        `/api/v1/runs/${selectedRunId}/replay`,
      );
      setReplaySteps(data.steps);
      setReplayMode(true);
    } catch (err: any) {
      setError(err?.message || 'Không thể phát lại phiên mô phỏng');
    } finally {
      setBusy(false);
    }
  };

  const availPoints = displayedSteps.slice(-40).map((s) => ({
    xLabel: `Tick ${s.tick}`,
    value: Number(s.payload?.service_impact?.availability ?? 1),
  }));

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <div className="row">
          <h2 style={{ margin: 0 }}>Điều khiển Mô phỏng (Simulation)</h2>
          {replayMode ? (
            <span className="badge badge-warn" data-testid="replay-badge">
              Phát lại (chỉ đọc)
            </span>
          ) : (
            <span className="badge badge-sim">
              Luồng: {streamMode === 'websocket' ? 'WebSocket' : streamMode === 'polling' ? 'Polling dự phòng' : streamMode}
            </span>
          )}
        </div>
        {selectedRunId && (
          <div className="row">
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => void downloadTextFile(`/api/v1/exports/csv?run_id=${selectedRunId}`, 'events.csv')}
            >
              Xuất CSV
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => void downloadTextFile(`/api/v1/exports/json?run_id=${selectedRunId}`, 'run.json')}
            >
              Xuất JSON
            </button>
          </div>
        )}
      </div>

      {error && <div className="alert-error">{error}</div>}

      <div className="grid-2" style={{ gridTemplateColumns: '1fr 2fr' }}>
        <div className="card">
          <h3>Tạo phiên mới</h3>
          {canControl ? (
            <form onSubmit={handleCreateRun}>
              <div className="field">
                <label htmlFor="blue-strategy">Chiến lược Blue</label>
                <select id="blue-strategy" className="input" value={strategy} onChange={e => setStrategy(e.target.value)}>
                  {Object.entries(strategies).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                </select>
                {strategy !== 'active' && <small>{strategy === 'selective'
                  ? 'Cần L4 bật và ít nhất hai kinh nghiệm khớp, cùng đề xuất hạn chế. Nếu thiếu, dùng Rank.'
                  : 'Dùng luật mô phỏng, không dùng Memory để quyết định. Chỉ áp dụng cho phiên này.'}</small>}
              </div>
              <div className="field">
                <label htmlFor="run-name">Tên phiên</label>
                <input
                  id="run-name"
                  className="input"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  required
                />
              </div>
              <div className="grid-2">
                <div className="field">
                  <label htmlFor="run-seed">Seed cố định</label>
                  <input
                    id="run-seed"
                    type="number"
                    className="input"
                    value={newSeed}
                    onChange={(e) => setNewSeed(Number(e.target.value))}
                  />
                </div>
                <div className="field">
                  <label htmlFor="run-ticks">Số tick</label>
                  <input
                    id="run-ticks"
                    type="number"
                    min={5}
                    max={500}
                    className="input"
                    value={newMaxTicks}
                    onChange={(e) => setNewMaxTicks(Number(e.target.value))}
                  />
                </div>
              </div>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                Khởi tạo phiên mô phỏng
              </button>
            </form>
          ) : (
            <div style={{ color: '#94a3b8', fontSize: 12 }}>
              Vai trò Viewer chỉ có quyền quan sát và phát lại phiên được chia sẻ.
            </div>
          )}

          <hr style={{ borderColor: '#1e293b', margin: '14px 0' }} />
          <h3>Danh sách phiên</h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 240, overflowY: 'auto' }}>
            {runs.map((r) => (
              <button
                key={r.id}
                type="button"
                className={`btn ${r.id === selectedRunId ? 'btn-primary' : ''}`}
                style={{ textAlign: 'left' }}
                onClick={() => {
                  setReplayMode(false);
                  setSelectedRunId(r.id);
                }}
              >
                <div style={{ fontWeight: 600 }}>{r.name}</div>
                <div style={{ fontSize: 11, opacity: 0.85 }}>
                  seed={r.seed} • {r.status} • {r.current_tick}/{r.max_ticks} tick
                </div>
              </button>
            ))}
          </div>
        </div>

        <div className="card">
          <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0 }}>{selectedRun ? selectedRun.name : 'Chưa chọn phiên'}</h3>
              {selectedRun && (
                <div style={{ fontSize: 12, color: '#94a3b8' }}>
                  Run ID: <code>{selectedRun.id.slice(0, 8)}</code> • Trạng thái:{' '}
                  <strong>{runStatus || selectedRun.status}</strong> • Config v
                  {selectedRun.config_snapshot?.system_layers?.version ?? 1}
                  <div data-testid="run-strategy">{strategyLabel(selectedRun.config_snapshot)}</div>
                </div>
              )}
            </div>
            <div className="row">
              {canControl && selectedRun && (
                <>
                  <button type="button" className="btn btn-sm btn-success" disabled={busy} onClick={() => void controlAction('start')}>
                    Start
                  </button>
                  <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void controlAction('pause')}>
                    Pause
                  </button>
                  <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void controlAction('resume')}>
                    Resume
                  </button>
                  <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={() => void controlAction('stop')}>
                    Stop
                  </button>
                  <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void controlAction('step')}>
                    +1 Tick
                  </button>
                  <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void controlAction('reset')}>
                    Reset
                  </button>
                </>
              )}
              {selectedRun && (
                <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void handleReplay()}>
                  Phát lại (Replay)
                </button>
              )}
            </div>
          </div>

          <DecisionFlow key={`${selectedRunId}-${replayMode}`} steps={displayedSteps} replay={replayMode} />
          <SvgLineChart title="Độ khả dụng dịch vụ L7 theo tick" points={availPoints} color="#4ade80" maxY={1} />

          <h3 style={{ marginTop: 14 }}>Nhật ký sự kiện & Quyết định Blue ({displayedSteps.length})</h3>
          {!displayedSteps.length ? (
            <div style={{ color: '#94a3b8', fontSize: 13 }}>
              Chưa có dữ liệu bước nào. Bấm Start hoặc +1 Tick để chạy mô phỏng.
            </div>
          ) : (
            <div className="table-wrap" style={{ maxHeight: 280, overflowY: 'auto' }}>
              <table>
                <thead>
                  <tr>
                    <th>Seq / Tick</th>
                    <th>Tài sản</th>
                    <th>Mức độ</th>
                    <th>Đề xuất Blue</th>
                    <th>L6 Kiểm soát</th>
                    <th>Khả dụng</th>
                    <th>Truy vết</th>
                  </tr>
                </thead>
                <tbody>
                  {[...displayedSteps].reverse().map((s) => (
                    <tr key={s.id}>
                      <td>
                        #{s.seq} (t={s.tick})
                      </td>
                      <td>{s.asset_id}</td>
                      <td>
                        <span
                          className={`badge ${
                            s.severity === 'critical' || s.severity === 'high'
                              ? 'badge-danger'
                              : s.severity === 'medium'
                                ? 'badge-warn'
                                : 'badge-muted'
                          }`}
                        >
                          {s.severity}
                        </span>
                      </td>
                      <td>
                        {s.payload?.blue_proposal?.action} ({s.payload?.blue_proposal?.source})
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            s.payload?.control_outcome?.decision === 'pending_approval'
                              ? 'badge-warn'
                              : 'badge-ok'
                          }`}
                        >
                          {s.payload?.control_outcome?.decision}
                        </span>
                      </td>
                      <td>{((s.payload?.service_impact?.availability ?? 1) * 100).toFixed(0)}%</td>
                      <td>
                        <Link to={`/trace/${s.id}`}>Xem Trace →</Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
