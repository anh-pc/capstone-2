import React, { useEffect, useState } from 'react';
import { apiRequest, downloadTextFile } from '../api/client';
import { useAuth } from '../hooks/useAuth';

export const ExperimentsPage: React.FC = () => {
  const { user } = useAuth();
  const canRun = user?.role === 'analyst' || user?.role === 'admin';
  const [items, setItems] = useState<any[]>([]);
  const [selected, setSelected] = useState<any>(null);
  const [suite, setSuite] = useState<'abc' | 'arch' | 'forgetting'>('abc');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = async () => {
    try {
      const rows = await apiRequest<any[]>('/api/v1/experiments');
      setItems(rows);
      if (!selected && rows.length > 0) setSelected(rows[0]);
    } catch (err: any) {
      setError(err?.message || 'Không tải được danh sách thí nghiệm');
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runSmoke = async () => {
    setError('');
    setBusy(true);
    try {
      const res = await apiRequest('/api/v1/experiments/run', {
        method: 'POST',
        body: JSON.stringify({ suite, profile: 'smoke', timesteps: 512, eval_episodes: 4 }),
      });
      await load();
      setSelected({ id: (res as any).exp_id, suite, profile: 'smoke', summary: res });
    } catch (err: any) {
      setError(err?.message || 'Chạy thí nghiệm thất bại');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <h2 style={{ margin: 0 }}>Thực nghiệm Luận án (A/B/C, Small/Base/Deep, Forgetting)</h2>
        <div className="row">
          <button type="button" className="btn btn-sm" onClick={() => void downloadTextFile('/api/v1/exports/report.md', 'cyberimmune_report.md')}>
            Xuất báo cáo Markdown
          </button>
          <button type="button" className="btn btn-sm" onClick={() => void downloadTextFile('/api/v1/exports/json', 'cyberimmune_export.json')}>
            Xuất JSON
          </button>
        </div>
      </div>

      {error && <div className="alert-error">{error}</div>}

      {canRun && (
        <div className="card">
          <div className="row">
            <select className="input" value={suite} onChange={(e) => setSuite(e.target.value as any)}>
              <option value="abc">Suite A / B / C / C-off (So sánh có & không bộ nhớ)</option>
              <option value="arch">Suite Small / Base / Deep (So sánh kiến trúc mạng)</option>
              <option value="forgetting">Suite Forgetting (Đo suy giảm khi học thêm họ mới)</option>
            </select>
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void runSmoke()}>
              {busy ? 'Đang chạy smoke experiment...' : 'Chạy Smoke Experiment (ngoại tuyến)'}
            </button>
          </div>
          <div style={{ fontSize: 12, color: '#94a3b8', marginTop: 6 }}>
            Để chạy hồ sơ nghiên cứu đầy đủ (5 seed × 200 episode = 1.000 episode/điều kiện), dùng lệnh CLI:
            <code> uv run python -m app.experiments.runner --profile research --suite abc</code>
          </div>
        </div>
      )}

      <div className="grid-2" style={{ gridTemplateColumns: '1fr 2fr' }}>
        <div className="card">
          <h3>Lịch sử thí nghiệm ({items.length})</h3>
          {!items.length ? (
            <div style={{ color: '#94a3b8' }}>Chưa có dữ liệu thí nghiệm nào.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {items.map((e) => (
                <button
                  key={e.id}
                  type="button"
                  className={`btn ${selected?.id === e.id ? 'btn-primary' : ''}`}
                  style={{ textAlign: 'left' }}
                  onClick={() => setSelected(e)}
                >
                  <div><strong>{e.suite.toUpperCase()}</strong> ({e.profile})</div>
                  <div style={{ fontSize: 11, opacity: 0.85 }}>{e.id} • {e.episodes_completed} ep</div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="card">
          <h3>Chi tiết kết quả đo thực tế</h3>
          {!selected ? (
            <div style={{ color: '#94a3b8' }}>Chọn một thí nghiệm để xem bảng chỉ số và chênh lệch theo cặp.</div>
          ) : (
            <div>
              <div style={{ fontSize: 12, color: '#94a3b8', marginBottom: 8 }}>
                ID: <code>{selected.id}</code> • Suite: <strong>{selected.suite}</strong> • Profile: <strong>{selected.profile}</strong>
              </div>
              {selected.summary?.conditions && (
                <div className="table-wrap" style={{ marginBottom: 12 }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Điều kiện</th>
                        <th>F1 (Known)</th>
                        <th>Precision</th>
                        <th>Recall</th>
                        <th>Availability</th>
                        <th>Miss Rate</th>
                        <th>Memory Hit</th>
                        <th>F1 (Novel)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(selected.summary.conditions).map(([cname, c]: [string, any]) => (
                        <tr key={cname}>
                          <td><strong>{cname}</strong></td>
                          <td>{c.f1_mean ?? 'N/A'} ± {c.f1_std ?? 'N/A'}</td>
                          <td>{c.precision_mean ?? 'N/A'}</td>
                          <td>{c.recall_mean ?? 'N/A'}</td>
                          <td>{c.mean_availability_mean ?? 'N/A'}</td>
                          <td>{c.miss_rate_mean ?? 'N/A'}</td>
                          <td>{c.memory_hit_rate_mean ?? 'N/A'}</td>
                          <td>{c.novel_f1_mean ?? 'N/A'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {selected.summary?.results && (
                <div className="table-wrap" style={{ marginBottom: 12 }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Preset</th>
                        <th>Tham số</th>
                        <th>Train (s)</th>
                        <th>RAM đỉnh (MB)</th>
                        <th>p50 / p95 (ms)</th>
                        <th>F1</th>
                        <th>Availability</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selected.summary.results.map((r: any) => (
                        <tr key={r.preset}>
                          <td><strong>{r.preset}</strong></td>
                          <td>{r.trainable_params?.toLocaleString()}</td>
                          <td>{r.train_seconds}</td>
                          <td>{r.peak_ram_mb}</td>
                          <td>{r.inference_p50_ms} / {r.inference_p95_ms}</td>
                          <td>{r.f1 ?? 'N/A'}</td>
                          <td>{r.mean_availability ?? 'N/A'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <pre className="code-block">{JSON.stringify(selected.summary, null, 2)}</pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
