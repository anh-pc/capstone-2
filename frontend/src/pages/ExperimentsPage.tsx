import React, { useEffect, useState } from 'react';
import { apiRequest, downloadTextFile } from '../api/client';
import { LearningResults } from '../components/LearningResults';
import { ParetoAuditResults } from '../components/ParetoAuditResults';
import { useAuth } from '../hooks/useAuth';

export const ExperimentsPage: React.FC = () => {
  const { user } = useAuth();
  const canRun = user?.role === 'analyst' || user?.role === 'admin';
  const [items, setItems] = useState<any[]>([]);
  const [selected, setSelected] = useState<any>(null);
  const [suite, setSuite] = useState<'abc' | 'arch' | 'forgetting' | 'pareto'>('abc');
  const [penalty, setPenalty] = useState(0);
  const [steps, setSteps] = useState(512);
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
        body: JSON.stringify({
          suite,
          profile: 'smoke',
          timesteps: steps,
          ...(suite === 'forgetting'
            ? { cooldown_penalty: penalty }
            : { eval_episodes: suite === 'pareto' ? 2 : 4 }),
        }),
      });
      await load();
      setSelected({
        id: (res as any).exp_id,
        suite: suite === 'pareto' ? 'pareto_audit' : suite,
        profile: 'smoke',
        summary: res,
      });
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
            <select aria-label="Loại thí nghiệm" className="input" value={suite} onChange={(e) => setSuite(e.target.value as any)}>
              <option value="abc">Suite A / B / C / C-off (So sánh có & không bộ nhớ)</option>
              <option value="arch">Suite Small / Base / Deep (So sánh kiến trúc mạng)</option>
              <option value="forgetting">Học tiếp và đánh giá khả năng ghi nhớ (Forgetting)</option>
              <option value="pareto">Kiểm toán Validation Pareto, trần khả dụng L7 & bộ nhớ 3 tỷ lệ</option>
            </select>
            <label>Bước học ban đầu
              <select className="input" disabled={busy} value={steps} onChange={e => setSteps(Number(e.target.value))}>
                {[512, 1024, 2048, 4096].map(n => <option key={n}>{n}</option>)}
              </select>
            </label>
            {suite === 'forgetting' && <label>Phạt cooldown
              <select className="input" disabled={busy} value={penalty} onChange={e => setPenalty(Number(e.target.value))}>
                <option value={0}>0 · Mặc định</option><option value={0.15}>0,15 · Thử nghiệm</option>
              </select>
            </label>}
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void runSmoke()}>
              {busy ? 'Đang chạy smoke experiment...' : 'Chạy Smoke Experiment (ngoại tuyến)'}
            </button>
          </div>
          <div style={{ fontSize: 12, color: '#94a3b8', marginTop: 6 }}>
            Để chạy hồ sơ nghiên cứu đầy đủ (5 seed × 200 episode = 1.000 episode/điều kiện), dùng lệnh CLI:
            <code> uv run python -m app.experiments.runner --profile research --suite abc</code> hoặc{' '}
            <code>uv run python -m app.experiments.pareto_audit --profile research</code>
          </div>
        </div>
      )}

      <div className="grid-sidebar-main">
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
                  style={{ textAlign: 'left', overflowWrap: 'anywhere', whiteSpace: 'normal' }}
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
              {selected.summary?.suite === 'pareto_audit' && (
                <ParetoAuditResults key={selected.id} expId={selected.id} data={selected.summary} />
              )}
              {selected.summary?.suite === 'p1_p3_upgrade' && selected.summary?.by_split && (
                <div style={{ marginBottom: 12 }}>
                  <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
                    <span className="badge badge-sim">{selected.summary.mode_label || 'Simulation / Mô phỏng'}</span>
                    <span style={{ fontSize: 12, color: '#94a3b8' }}>
                      AC20 vượt cổng: <strong>{selected.summary.gate_summary?.gate_passed_count ?? 0}/{selected.summary.gate_summary?.total_checkpoints ?? 0}</strong> ·
                      Nạp lại tất định: <strong>{selected.summary.gate_summary?.deterministic_reload_passed_count ?? 0}/{selected.summary.gate_summary?.total_checkpoints ?? 0}</strong>
                    </span>
                  </div>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Split</th>
                          <th>Điều kiện</th>
                          <th>F1 TB ± Std</th>
                          <th>Availability TB ± Std</th>
                          <th>Miss Rate</th>
                          <th>FPR</th>
                          <th>Memory Hit</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(selected.summary.by_split).flatMap(([sp, conds]: [string, any]) =>
                          Object.entries(conds).map(([cn, d]: [string, any]) => (
                            <tr key={`${sp}-${cn}`}>
                              <td><code>{sp}</code></td>
                              <td><strong>{cn}</strong></td>
                              <td>{d.f1_mean ?? 'N/A'} ± {d.f1_std ?? 'N/A'} ({d.f1_valid}/{d.seeds_count})</td>
                              <td>{d.availability_mean ?? 'N/A'} ± {d.availability_std ?? 'N/A'}</td>
                              <td>{d.miss_rate_mean ?? 'N/A'}</td>
                              <td>{d.fpr_mean ?? 'N/A'}</td>
                              <td>{d.memory_hit_rate_mean ?? 'N/A'}</td>
                            </tr>
                          )),
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
              {selected.summary && <LearningResults key={`lr-${selected.id}`} data={selected.summary} />}
              {selected.summary?.episode_counts && (
                <p>Seed tình huống phân biệt · Quen {selected.summary.episode_counts.test_known_variant?.unique_seeds}
                  {' · '}Mới {selected.summary.episode_counts.test_novel?.unique_seeds}.
                  {' '}Số seed học có F1 hợp lệ có thể khác nhau giữa các điều kiện.
                </p>
              )}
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
                          <td>{c.f1_mean ?? 'N/A'} ± {c.f1_std ?? 'N/A'}
                            {c.f1_valid != null && <div>{c.f1_valid}/{c.seeds_count} seed</div>}
                          </td>
                          <td>{c.precision_mean ?? 'N/A'}</td>
                          <td>{c.recall_mean ?? 'N/A'}</td>
                          <td>{c.mean_availability_mean ?? 'N/A'}</td>
                          <td>{c.miss_rate_mean ?? 'N/A'}</td>
                          <td>{c.memory_hit_rate_mean ?? 'N/A'}</td>
                          <td>{c.novel_f1_mean ?? 'N/A'}
                            {c.novel_f1_valid != null && <div>{c.novel_f1_valid}/{c.seeds_count} seed</div>}
                          </td>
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
                          <td>{r.peak_ram_mb}{!selected.summary.rss_sample_interval_ms && ' (đầu/cuối)'}</td>
                          <td>{r.inference_p50_ms} / {r.inference_p95_ms}</td>
                          <td>{r.f1 ?? 'N/A'}</td>
                          <td>{r.mean_availability ?? 'N/A'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <details><summary>Dữ liệu JSON</summary><pre className="code-block">{JSON.stringify(selected.summary, null, 2)}</pre></details>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
