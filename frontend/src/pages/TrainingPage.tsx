import React, { useCallback, useEffect, useRef, useState } from 'react';
import { apiRequest } from '../api/client';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { TrainingEvidence } from '../components/TrainingEvidence';
import { useAuth } from '../hooks/useAuth';

export const TrainingPage: React.FC = () => {
  const { user } = useAuth();
  const canTrain = user?.role === 'analyst' || user?.role === 'admin';
  const isAdmin = user?.role === 'admin';

  const [focus, setFocus] = useState('');
  const [jobs, setJobs] = useState<any[]>([]);
  const [modelsData, setModelsData] = useState<any>(null);
  const [profile, setProfile] = useState<'smoke' | 'research' | 'custom'>('smoke');
  const [seed, setSeed] = useState(42);
  const [timesteps, setTimesteps] = useState(512);
  const [useMemory, setUseMemory] = useState(true);
  const [imitateRecover, setImitateRecover] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState<{ id: string; action: 'promote' | 'rollback' } | null>(null);
  const [reason, setReason] = useState('');
  const mountedRef = useRef(true);
  const inFlightRef = useRef(false);

  const current = modelsData?.items?.find((m: { id: string }) => m.id === focus) ?? modelsData?.items?.[0];

  const load = useCallback(async (force = false) => {
    if (inFlightRef.current && !force) return;
    inFlightRef.current = true;
    try {
      const [j, m] = await Promise.all([
        apiRequest<any[]>('/api/v1/training-jobs'),
        apiRequest<any>('/api/v1/models'),
      ]);
      if (!mountedRef.current) return;
      setJobs(j);
      setModelsData(m);
    } catch (err: any) {
      if (mountedRef.current) {
        setError(err?.message || 'Không tải được dữ liệu huấn luyện');
      }
    } finally {
      inFlightRef.current = false;
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    void load(true);
    const t = window.setInterval(() => {
      if (!document.hidden) void load();
    }, 3000);
    return () => {
      mountedRef.current = false;
      window.clearInterval(t);
    };
  }, [load]);

  const startJob = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setNotice('');
    try {
      const created = await apiRequest<any>('/api/v1/training-jobs', {
        method: 'POST',
        body: JSON.stringify({
          profile,
          seed: Number(seed),
          total_timesteps: Number(timesteps),
          use_memory: useMemory,
          ...(imitateRecover ? { imitate_rank: true, imitate_recover: true } : {}),
        }),
      });
      setNotice(`Đã khởi chạy tiến trình huấn luyện ${created.id.slice(0, 8)} ngoài luồng HTTP.`);
      await load(true);
    } catch (err: any) {
      setError(err?.message || 'Không thể khởi chạy job huấn luyện');
    }
  };

  const cancelJob = async (jobId: string) => {
    try {
      await apiRequest(`/api/v1/training-jobs/${jobId}/cancel`, { method: 'POST' });
      await load(true);
    } catch (err: any) {
      setError(err?.message || 'Không thể hủy job');
    }
  };

  const promoteOrRollback = async (
    modelId: string,
    action: 'promote' | 'rollback',
    auditReason: string,
  ) => {
    setError('');
    setNotice('');
    try {
      await apiRequest(`/api/v1/models/${modelId}/${action}`, {
        method: 'POST',
        body: JSON.stringify({ reason: auditReason.trim() }),
      });
      setNotice(
        action === 'promote'
          ? `Đã duyệt kích hoạt checkpoint ${modelId}.`
          : `Đã rollback về checkpoint ${modelId}.`,
      );
      await load(true);
    } catch (err: any) {
      setError(
        err?.message ||
          (action === 'promote'
            ? 'Thao tác duyệt kích hoạt bị từ chối'
            : 'Thao tác rollback bị từ chối'),
      );
    } finally {
      setPending(null);
      setReason('');
    }
  };

  return (
    <div>
      <h2 style={{ marginTop: 0 }}>Huấn luyện Chính sách Blue (PPO trên CPU)</h2>
      {error && <div className="alert-error">{error}</div>}
      {notice && <div className="alert-info">{notice}</div>}

      <div className="grid-1-2">
        <div className="card">
          <h3>Khởi chạy Training Job (1 job/lần)</h3>
          <div style={{ marginBottom: 10 }}>
            Trạng thái chính sách hiện tại:{' '}
            <span className="badge badge-sim">{modelsData?.status_label || 'Chưa huấn luyện'}</span>
          </div>
          {canTrain ? (
            <form onSubmit={startJob}>
              <div className="field">
                <label>Hồ sơ</label>
                <select className="input" value={profile} onChange={(e) => setProfile(e.target.value as 'smoke' | 'research' | 'custom')}>
                  <option value="smoke">smoke (nhanh)</option>
                  <option value="research">research (chuẩn nghiên cứu)</option>
                  <option value="custom">custom</option>
                </select>
              </div>
              <div className="grid-2">
                <div className="field">
                  <label>Seed</label>
                  <input type="number" className="input" value={seed} onChange={(e) => setSeed(Number(e.target.value))} />
                </div>
                <div className="field">
                  <label>Timesteps</label>
                  <input type="number" min={256} max={50000} className="input" value={timesteps} onChange={(e) => setTimesteps(Number(e.target.value))} />
                </div>
              </div>
              <label className="row" style={{ marginBottom: 8, fontSize: 13 }}>
                <input type="checkbox" checked={useMemory} onChange={(e) => setUseMemory(e.target.checked)} />
                Bật bộ nhớ miễn dịch khi huấn luyện (Condition C)
              </label>
              <label className="row" style={{ marginBottom: 10, fontSize: 13 }}>
                <input type="checkbox" checked={imitateRecover} onChange={(e) => setImitateRecover(e.target.checked)} />
                Khởi tạo ấm Rank + Phục hồi RESTORE (P2)
              </label>
              <button type="submit" className="btn btn-primary">Bắt đầu huấn luyện PPO</button>
            </form>
          ) : (
            <div style={{ color: '#94a3b8', fontSize: 12 }}>Vai trò Viewer chỉ xem tiến độ và checkpoint.</div>
          )}
        </div>

        <div className="card">
          <h3>Tiến trình huấn luyện gần đây</h3>
          {!jobs.length ? (
            <div style={{ color: '#94a3b8' }}>Chưa có job huấn luyện nào.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Job</th>
                    <th>Trạng thái</th>
                    <th>Timesteps</th>
                    <th>Episodes</th>
                    <th>Updates</th>
                    <th>Model ID</th>
                    <th>Thao tác</th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.map((j) => (
                    <tr key={j.id}>
                      <td><code>{j.id.slice(0, 8)}</code></td>
                      <td><span className="badge badge-sim">{j.status}</span></td>
                      <td>{j.current_timesteps}/{j.total_timesteps}</td>
                      <td>{j.episodes_completed}</td>
                      <td>{j.model_updates}</td>
                      <td><code>{j.model_id || '-'}</code></td>
                      <td>
                        {(j.status === 'running' || j.status === 'queued') && canTrain && (
                          <button type="button" className="btn btn-sm btn-danger" onClick={() => void cancelJob(j.id)}>Hủy</button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <div className="card">
        {current && <>
          <label>Xem bằng chứng
            <select className="input" value={current.id} onChange={e => setFocus(e.target.value)}>
              {modelsData.items.map((m: { id: string }) => <option key={m.id} value={m.id}>{m.id}</option>)}
            </select>
          </label>
          <TrainingEvidence data={current.validation_metrics ?? {}} />
        </>}
        <h3>Kho Checkpoint & Phê duyệt đưa vào sử dụng (AC20)</h3>
        {modelsData?.promotion_criteria && (
          <div style={{ fontSize: 12, color: '#94a3b8', marginBottom: 10 }}>
            Ngưỡng cổng AC20 công bố (bất biến, Simulation / Mô phỏng):{' '}
            <code>min_f1 &gt;= {modelsData.promotion_criteria.min_f1}</code> •{' '}
            <code>min_availability &gt;= {modelsData.promotion_criteria.min_availability}</code> •{' '}
            <code>max_f1_drop_vs_baseline &lt;= {modelsData.promotion_criteria.max_f1_drop_vs_baseline}</code>
          </div>
        )}
        {!modelsData?.items?.length ? (
          <div style={{ color: '#94a3b8' }}>Chưa huấn luyện. Hãy chạy một smoke training job hoặc lệnh CLI <code>python -m app.cli train --profile smoke</code>.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Model ID</th>
                  <th>Trạng thái</th>
                  <th>Seed / Bộ nhớ / Provenance</th>
                  <th>F1 (Val)</th>
                  <th>Availability (Val)</th>
                  <th>Người duyệt / Cổng AC20</th>
                  <th>Checksum</th>
                  <th>Thao tác (Admin)</th>
                </tr>
              </thead>
              <tbody>
                {modelsData.items.map((m: any) => {
                  const checks = m.validation_metrics?.checks as Record<string, boolean | null> | undefined;
                  const failedChecks = checks
                    ? Object.entries(checks)
                        .filter(([, ok]) => ok !== true)
                        .map(([k]) => k)
                    : [];
                  const trainSec = m.validation_metrics?.train_seconds;
                  const memItems = m.validation_metrics?.memory_items;
                  return (
                    <tr key={m.id}>
                      <td><code>{m.id}</code></td>
                      <td>
                        <span className={`badge ${m.status === 'active' ? 'badge-ok' : m.status === 'rejected_validation' ? 'badge-danger' : 'badge-sim'}`}>
                          {m.status}
                        </span>
                      </td>
                      <td style={{ fontSize: 12 }}>
                        <div>s={m.seed} • {m.use_memory ? 'Memory ON' : 'Memory OFF'}</div>
                        <div style={{ color: '#94a3b8' }}>
                          schema={m.feature_schema_hash ? String(m.feature_schema_hash).slice(0, 8) : 'N/A'}
                          {typeof trainSec === 'number' ? ` • ${trainSec.toFixed(1)}s` : ''}
                          {typeof memItems === 'number' ? ` • mem=${memItems}` : ''}
                        </div>
                      </td>
                      <td>{m.validation_metrics?.ppo?.f1 ?? 'N/A'}</td>
                      <td>{m.validation_metrics?.ppo?.mean_availability ?? 'N/A'}</td>
                      <td style={{ fontSize: 12 }}>
                        {m.promoted_by ? (
                          <div>
                            <strong>{m.promoted_by}</strong>
                            {m.promotion_reason ? ` — ${m.promotion_reason}` : ''}
                          </div>
                        ) : checks ? (
                          failedChecks.length === 0 ? (
                            <span style={{ color: '#4ade80' }}>Đạt toàn bộ cổng AC20</span>
                          ) : (
                            <span style={{ color: '#f87171' }}>Chưa đạt: {failedChecks.join(', ')}</span>
                          )
                        ) : (
                          <span style={{ color: '#94a3b8' }}>Chưa ghi chi tiết cổng</span>
                        )}
                      </td>
                      <td><code>{m.checksum.slice(0, 12)}</code></td>
                      <td>
                        {isAdmin && m.status === 'validated' && (
                          <button
                            type="button"
                            className="btn btn-sm btn-success"
                            onClick={() => {
                              setReason('');
                              setPending({ id: m.id, action: 'promote' });
                            }}
                          >
                            Duyệt kích hoạt
                          </button>
                        )}
                        {isAdmin && m.status === 'archived' && (
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => {
                              setReason('');
                              setPending({ id: m.id, action: 'rollback' });
                            }}
                          >
                            Rollback
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={pending !== null}
        title={
          pending?.action === 'promote'
            ? 'Xác nhận duyệt kích hoạt checkpoint'
            : 'Xác nhận rollback checkpoint'
        }
        message={
          pending
            ? `${
                pending.action === 'promote'
                  ? `Duyệt kích hoạt checkpoint ${pending.id} thành chính sách ACTIVE.`
                  : `Khôi phục (rollback) checkpoint ${pending.id} thành chính sách ACTIVE.`
              } Checkpoint chỉ được dùng trong mô phỏng khi System Layers L5 đặt mode = ppo và model_id tương ứng (Simulation / Mô phỏng).`
            : ''
        }
        confirmLabel={pending?.action === 'promote' ? 'Duyệt kích hoạt' : 'Rollback'}
        danger={pending?.action === 'rollback'}
        confirmDisabled={reason.trim().length < 2}
        initialFocus="none"
        onCancel={() => {
          setPending(null);
          setReason('');
        }}
        onConfirm={() => {
          if (pending) {
            void promoteOrRollback(pending.id, pending.action, reason);
          }
        }}
      >
        <div className="field" style={{ marginTop: 10 }}>
          <label>
            Lý do (bắt buộc, ghi vào audit)
            <textarea
              className="input"
              aria-label="Lý do phê duyệt"
              autoFocus
              rows={3}
              maxLength={500}
              placeholder="Nhập lý do tối thiểu 2 ký tự..."
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
        </div>
      </ConfirmDialog>
    </div>
  );
};
