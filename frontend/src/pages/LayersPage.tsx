import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { apiRequest, downloadTextFile } from '../api/client';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { useAuth } from '../hooks/useAuth';
import type { ConfigVersion } from '../types/api';

type LayerTab = 'system' | 'model' | 'network';

const KIND_FOR_TAB: Record<LayerTab, ConfigVersion['kind']> = {
  system: 'system_layers',
  model: 'model',
  network: 'network',
};

const PRESETS: Record<string, { actor_hidden: number[]; critic_hidden: number[] }> = {
  Small: { actor_hidden: [32, 32], critic_hidden: [32, 32] },
  Base: { actor_hidden: [64, 64], critic_hidden: [64, 64] },
  Deep: { actor_hidden: [128, 64, 32], critic_hidden: [128, 64, 32] },
};

export const LayersPage: React.FC = () => {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = (searchParams.get('tab') as LayerTab) || 'system';
  const highlightedVersionParam = searchParams.get('version') ? Number(searchParams.get('version')) : null;
  const [tab, setTab] = useState<LayerTab>(['system', 'model', 'network'].includes(initialTab) ? initialTab : 'system');
  const [inspectedVersion, setInspectedVersion] = useState<ConfigVersion | null>(null);

  const [versions, setVersions] = useState<ConfigVersion[]>([]);
  const [runtimeLayers, setRuntimeLayers] = useState<any[]>([]);
  const [selectedIo, setSelectedIo] = useState<any>(null);
  const [draftPayload, setDraftPayload] = useState<Record<string, any> | null>(null);
  const [networkJsonText, setNetworkJsonText] = useState('');
  const [reason, setReason] = useState('Cập nhật tham số cấu hình layer');
  const [diffResult, setDiffResult] = useState<any>(null);
  const [previewResult, setPreviewResult] = useState<any>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [rollbackTarget, setRollbackTarget] = useState<number | null>(null);

  const canEdit = user?.role === 'analyst' || user?.role === 'admin';
  const isAdmin = user?.role === 'admin';
  const currentKind = KIND_FOR_TAB[tab];

  const loadData = useCallback(async () => {
    setError('');
    try {
      const [vers, rt] = await Promise.all([
        apiRequest<ConfigVersion[]>(`/api/v1/configurations?kind=${currentKind}`),
        apiRequest<{ layers: any[] }>('/api/v1/layers'),
      ]);
      setVersions(vers);
      setRuntimeLayers(rt.layers);
      if (highlightedVersionParam !== null && Number.isFinite(highlightedVersionParam)) {
        const matched = vers.find((v) => v.version === highlightedVersionParam) || null;
        setInspectedVersion(matched);
      }
      const active = vers.find((v) => v.status === 'active') || vers[0];
      if (active) {
        const cloned = JSON.parse(JSON.stringify(active.payload));
        setDraftPayload(cloned);
        if (currentKind === 'network') {
          setNetworkJsonText(JSON.stringify(cloned, null, 2));
        }
      }
    } catch (err: any) {
      setError(err?.message || 'Không tải được cấu hình layer');
    }
  }, [currentKind, highlightedVersionParam]);

  useEffect(() => {
    setDiffResult(null);
    setPreviewResult(null);
    setNotice('');
    void loadData();
  }, [loadData]);

  const activeVersion = versions.find((v) => v.status === 'active') || versions[0] || null;
  const latestVersionNum = versions.reduce((acc, v) => Math.max(acc, v.version), 0);

  const validateModelClient = (m: any): string | null => {
    if (!m) return 'Thiếu đối tượng model';
    for (const key of ['actor_hidden', 'critic_hidden']) {
      const arr = m[key];
      if (!Array.isArray(arr) || arr.length < 1 || arr.length > 4) {
        return `${key} phải có từ 1 đến 4 lớp ẩn`;
      }
      for (const n of arr) {
        if (!Number.isInteger(n) || n < 8 || n > 256) {
          return `${key} có số nơ-ron ngoài giới hạn 8–256 (${n})`;
        }
      }
    }
    if (!(Number(m.learning_rate) > 0)) return 'learning_rate phải > 0';
    if (m.ent_coef !== undefined && !(Number(m.ent_coef) >= 0 && Number(m.ent_coef) <= 1)) {
      return 'ent_coef phải nằm trong [0, 1]';
    }
    if (!(Number(m.gamma) > 0 && Number(m.gamma) <= 1)) return 'gamma phải nằm trong (0, 1]';
    if (!(Number(m.batch_size) > 1)) return 'batch_size phải > 1';
    if ((Number(m.n_steps) * Number(m.n_envs || 1)) % Number(m.batch_size) !== 0) {
      return `batch_size (${m.batch_size}) phải là ước của n_steps * n_envs (${m.n_steps})`;
    }
    return null;
  };

  const handleCreateDraft = async () => {
    if (!draftPayload) return;
    setError('');
    setNotice('');
    let payloadToSend = draftPayload;

    if (tab === 'model') {
      const clientErr = validateModelClient(draftPayload.model);
      if (clientErr) {
        setError(clientErr);
        return;
      }
    }
    if (tab === 'network') {
      try {
        payloadToSend = JSON.parse(networkJsonText);
      } catch {
        setError('JSON cấu hình Network Layers không hợp lệ');
        return;
      }
    }

    setBusy(true);
    try {
      const created = await apiRequest<ConfigVersion>('/api/v1/configurations/drafts', {
        method: 'POST',
        body: JSON.stringify({
          kind: currentKind,
          payload: payloadToSend,
          reason,
          base_version: latestVersionNum,
        }),
      });
      setNotice(`Đã tạo bản nháp v${created.version} (SHA-256: ${created.sha256.slice(0, 12)}...)`);
      await loadData();
    } catch (err: any) {
      setError(err?.message || 'Tạo bản nháp thất bại');
    } finally {
      setBusy(false);
    }
  };

  const runVersionAction = async (id: string, action: 'validate' | 'approve' | 'activate' | 'reject') => {
    setError('');
    setNotice('');
    setBusy(true);
    try {
      const res = await apiRequest<ConfigVersion>(`/api/v1/configurations/${id}/${action}`, {
        method: 'POST',
        body: JSON.stringify({ reason: `${action} cấu hình` }),
      });
      setNotice(`Phiên bản v${res.version} đã chuyển sang trạng thái '${res.status}'.`);
      await loadData();
    } catch (err: any) {
      setError(err?.message || `Thao tác ${action} thất bại`);
    } finally {
      setBusy(false);
    }
  };

  const handleDiff = async (id: string) => {
    setError('');
    try {
      const d = await apiRequest(`/api/v1/configurations/${id}/diff`);
      setDiffResult(d);
    } catch (err: any) {
      setError(err?.message || 'Không tính được diff');
    }
  };

  const handleRollback = async (targetVer: number) => {
    setError('');
    setBusy(true);
    try {
      const res = await apiRequest<ConfigVersion>(
        `/api/v1/configurations/${currentKind}/rollback/${targetVer}`,
        { method: 'POST', body: JSON.stringify({ reason: `Khôi phục về v${targetVer}` }) },
      );
      setNotice(`Đã khôi phục về v${targetVer} bằng phiên bản mới v${res.version}.`);
      setRollbackTarget(null);
      await loadData();
    } catch (err: any) {
      setError(err?.message || 'Rollback thất bại');
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewModel = async () => {
    if (!draftPayload?.model) return;
    setError('');
    const clientErr = validateModelClient(draftPayload.model);
    if (clientErr) {
      setError(clientErr);
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest('/api/v1/models/preview', {
        method: 'POST',
        body: JSON.stringify({ model: draftPayload.model }),
      });
      setPreviewResult(res);
    } catch (err: any) {
      setError(err?.message || 'Preview model thất bại');
    } finally {
      setBusy(false);
    }
  };

  const updateBranchLayer = (branch: 'actor_hidden' | 'critic_hidden', index: number, val: number) => {
    if (!draftPayload?.model) return;
    const arr = [...draftPayload.model[branch]];
    arr[index] = val;
    setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, [branch]: arr } });
  };

  const addBranchLayer = (branch: 'actor_hidden' | 'critic_hidden') => {
    if (!draftPayload?.model) return;
    const arr = [...draftPayload.model[branch]];
    if (arr.length >= 4) return;
    arr.push(32);
    setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, [branch]: arr } });
  };

  const removeBranchLayer = (branch: 'actor_hidden' | 'critic_hidden', index: number) => {
    if (!draftPayload?.model) return;
    const arr = [...draftPayload.model[branch]];
    if (arr.length <= 1) return;
    arr.splice(index, 1);
    setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, [branch]: arr } });
  };

  const moveBranchLayer = (branch: 'actor_hidden' | 'critic_hidden', index: number, dir: -1 | 1) => {
    if (!draftPayload?.model) return;
    const arr = [...draftPayload.model[branch]];
    const target = index + dir;
    if (target < 0 || target >= arr.length) return;
    [arr[index], arr[target]] = [arr[target], arr[index]];
    setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, [branch]: arr } });
  };

  const switchTab = (next: LayerTab) => {
    setTab(next);
    setSearchParams({ tab: next });
  };

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
        <h2 style={{ margin: 0 }}>Cấu hình Layer (Phiên bản hóa & Kiểm chứng thực)</h2>
        {activeVersion && (
          <button
            type="button"
            className="btn btn-sm"
            onClick={() =>
              void downloadTextFile(`/api/v1/configurations/${activeVersion.id}/export`, `${currentKind}_v${activeVersion.version}.json`)
            }
          >
            Xuất cấu hình đã loại bí mật
          </button>
        )}
      </div>

      <div className="tabs" role="tablist">
        <button type="button" role="tab" aria-selected={tab === 'system'} className={`tab-btn ${tab === 'system' ? 'active' : ''}`} onClick={() => switchTab('system')}>
          1. System Layers (L1–L8)
        </button>
        <button type="button" role="tab" aria-selected={tab === 'model'} className={`tab-btn ${tab === 'model' ? 'active' : ''}`} onClick={() => switchTab('model')}>
          2. Model Layers (PPO Actor/Critic)
        </button>
        <button type="button" role="tab" aria-selected={tab === 'network'} className={`tab-btn ${tab === 'network' ? 'active' : ''}`} onClick={() => switchTab('network')}>
          3. Network Layers (L2/L3/L7)
        </button>
      </div>

      {error && <div className="alert-error" role="alert">{error}</div>}
      {notice && <div className="alert-info">{notice}</div>}

      {/* TAB 1: SYSTEM LAYERS */}
      {tab === 'system' && draftPayload && (
        <div>
          <div className="card">
            <h3>Sơ đồ luồng xử lý 8 lớp (L1 → L8) & Trạng thái vận hành thực</h3>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Lớp</th>
                    <th>Đầu vào → Đầu ra</th>
                    <th>Trạng thái</th>
                    <th>Đã xử lý</th>
                    <th>Thời gian gần nhất</th>
                    <th>Bắt buộc</th>
                    <th>I/O mẫu (đã che)</th>
                  </tr>
                </thead>
                <tbody>
                  {runtimeLayers.map((l) => (
                    <tr key={l.key}>
                      <td>
                        <strong>
                          {l.code} {l.name}
                        </strong>
                      </td>
                      <td style={{ fontSize: 12, color: '#cbd5e1' }}>
                        {l.input_type} → {l.output_type}
                      </td>
                      <td>
                        <span className={`badge ${l.status === 'active' ? 'badge-ok' : 'badge-muted'}`}>{l.status}</span>
                      </td>
                      <td>{l.processed_count}</td>
                      <td>{l.last_duration_ms} ms</td>
                      <td>{l.mandatory ? 'Không thể tắt' : 'Tùy chọn'}</td>
                      <td>
                        <button type="button" className="btn btn-sm" onClick={() => setSelectedIo(l)}>
                          Xem I/O
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {selectedIo && (
              <div style={{ marginTop: 10 }}>
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <strong>I/O đã che của {selectedIo.code} {selectedIo.name} (trace_id: {selectedIo.last_trace_id || 'chưa chạy'})</strong>
                  <button type="button" className="btn btn-sm" onClick={() => setSelectedIo(null)}>Đóng</button>
                </div>
                <pre className="code-block">{JSON.stringify(selectedIo.last_io_sample || { message: 'Chưa có mẫu chạy' }, null, 2)}</pre>
              </div>
            )}
          </div>

          <div className="card">
            <h3>Chỉnh tham số 8 lớp (tạo Draft mới)</h3>
            <div className="grid-4">
              <div className="field">
                <label>L1 Seed</label>
                <input type="number" className="input" value={draftPayload.l1_simulation?.seed ?? 42}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l1_simulation: { ...draftPayload.l1_simulation, seed: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L1 Max ticks (5–1000)</label>
                <input type="number" className="input" value={draftPayload.l1_simulation?.max_ticks ?? 60}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l1_simulation: { ...draftPayload.l1_simulation, max_ticks: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L2 Batch size (1–32)</label>
                <input type="number" className="input" value={draftPayload.l2_telemetry?.batch_size ?? 4}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l2_telemetry: { ...draftPayload.l2_telemetry, batch_size: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L2 Dedup window (tick)</label>
                <input type="number" className="input" value={draftPayload.l2_telemetry?.dedup_window_ticks ?? 2}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l2_telemetry: { ...draftPayload.l2_telemetry, dedup_window_ticks: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L3 Cửa sổ phát hiện (2–50)</label>
                <input type="number" className="input" value={draftPayload.l3_detection?.window_size ?? 5}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l3_detection: { ...draftPayload.l3_detection, window_size: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L3 Ngưỡng bất thường (0.05–0.99)</label>
                <input type="number" step="0.01" className="input" value={draftPayload.l3_detection?.threshold ?? 0.6}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l3_detection: { ...draftPayload.l3_detection, threshold: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L4 Bộ nhớ: Top-K (1–3)</label>
                <input type="number" min={1} max={3} className="input" value={draftPayload.l4_memory?.top_k ?? 3}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l4_memory: { ...draftPayload.l4_memory, top_k: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L4 Ngưỡng cosine (0.1–0.99)</label>
                <input type="number" step="0.01" className="input" value={draftPayload.l4_memory?.min_similarity ?? 0.92}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l4_memory: { ...draftPayload.l4_memory, min_similarity: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L4 Ngưỡng bất thường truy xuất (0–0.99)</label>
                <input type="number" step="0.05" min={0} max={0.99} className="input" value={draftPayload.l4_memory?.min_anomaly_for_query ?? 0.35}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l4_memory: { ...draftPayload.l4_memory, min_anomaly_for_query: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L5 Chế độ Blue (rules / ppo)</label>
                <select className="input" value={draftPayload.l5_decision?.mode ?? 'rules'}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l5_decision: { ...draftPayload.l5_decision, mode: e.target.value } })}>
                  <option value="rules">rules (Baseline luật tĩnh)</option>
                  <option value="ppo">ppo (Học tăng cường)</option>
                </select>
              </div>
              <div className="field">
                <label>
                  <input
                    type="checkbox"
                    checked={draftPayload.l5_decision?.proactive_restore ?? true}
                    onChange={(e) =>
                      setDraftPayload({
                        ...draftPayload,
                        l5_decision: { ...draftPayload.l5_decision, proactive_restore: e.target.checked },
                      })
                    }
                  />{' '}
                  L5 Chủ động phục hồi RESTORE (P2)
                </label>
              </div>
              <div className="field">
                <label>L6 Ngưỡng yêu cầu duyệt (0.1–0.99)</label>
                <input type="number" step="0.05" className="input" value={draftPayload.l6_control?.approval_risk_threshold ?? 0.7}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l6_control: { ...draftPayload.l6_control, approval_risk_threshold: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L7 Thời lượng cô lập (tick)</label>
                <input type="number" className="input" value={draftPayload.l7_response?.isolation_duration_ticks ?? 6}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l7_response: { ...draftPayload.l7_response, isolation_duration_ticks: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>L8 Chu kỳ tổng hợp (tick)</label>
                <input type="number" className="input" value={draftPayload.l8_evaluation?.aggregate_every_ticks ?? 5}
                  onChange={(e) => setDraftPayload({ ...draftPayload, l8_evaluation: { ...draftPayload.l8_evaluation, aggregate_every_ticks: Number(e.target.value) } })} />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: MODEL LAYERS */}
      {tab === 'model' && draftPayload?.model && (
        <div>
          <div className="card">
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
              <h3 style={{ margin: 0 }}>Kiến trúc mạng PPO trên CPU (nhánh Actor pi & Critic vf riêng biệt)</h3>
              <div className="row">
                {Object.entries(PRESETS).map(([name, preset]) => (
                  <button
                    key={name}
                    type="button"
                    className="btn btn-sm"
                    onClick={() =>
                      setDraftPayload({
                        ...draftPayload,
                        model: { ...draftPayload.model, ...preset },
                      })
                    }
                  >
                    Preset {name} [{preset.actor_hidden.join(',')}]
                  </button>
                ))}
                <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void handlePreviewModel()}>
                  Preview Model thật (PyTorch)
                </button>
              </div>
            </div>

            <div className="grid-2">
              {(['actor_hidden', 'critic_hidden'] as const).map((branch) => (
                <div key={branch} style={{ border: '1px solid #1e293b', borderRadius: 6, padding: 10 }}>
                  <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                    <strong>{branch === 'actor_hidden' ? 'Nhánh Actor (pi)' : 'Nhánh Critic (vf)'}</strong>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={(draftPayload.model[branch] || []).length >= 4}
                      onClick={() => addBranchLayer(branch)}
                    >
                      + Thêm lớp ẩn
                    </button>
                  </div>
                  {(draftPayload.model[branch] as number[]).map((neurons, idx) => (
                    <div key={idx} className="row" style={{ marginBottom: 6 }}>
                      <span style={{ width: 70, fontSize: 12, color: '#94a3b8' }}>Lớp ẩn {idx + 1}</span>
                      <input
                        type="number"
                        min={8}
                        max={256}
                        className="input"
                        style={{ width: 90 }}
                        value={neurons}
                        aria-label={`${branch}-layer-${idx}`}
                        onChange={(e) => updateBranchLayer(branch, idx, Number(e.target.value))}
                      />
                      <button type="button" className="btn btn-sm" disabled={idx === 0} onClick={() => moveBranchLayer(branch, idx, -1)}>↑</button>
                      <button type="button" className="btn btn-sm" disabled={idx === draftPayload.model[branch].length - 1} onClick={() => moveBranchLayer(branch, idx, 1)}>↓</button>
                      <button type="button" className="btn btn-sm btn-danger" disabled={draftPayload.model[branch].length <= 1} onClick={() => removeBranchLayer(branch, idx)}>Xóa</button>
                    </div>
                  ))}
                </div>
              ))}
            </div>

            <div className="grid-4" style={{ marginTop: 12 }}>
              <div className="field">
                <label>Activation (allowlist)</label>
                <select className="input" value={draftPayload.model.activation}
                  onChange={(e) => setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, activation: e.target.value } })}>
                  <option value="Tanh">Tanh</option>
                  <option value="ReLU">ReLU</option>
                </select>
              </div>
              <div className="field">
                <label>learning_rate (&gt; 0)</label>
                <input type="number" step="0.0001" className="input" value={draftPayload.model.learning_rate}
                  onChange={(e) => setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, learning_rate: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label><input type="checkbox" checked={draftPayload.model.imitate_rank ?? false}
                  onChange={e => setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, imitate_rank: e.target.checked, ...(e.target.checked ? {} : { imitate_recover: false }) } })} />
                  {' '}Học trước từ Rank</label>
                <label style={{ display: 'block', marginTop: 4 }}><input type="checkbox" checked={draftPayload.model.imitate_recover ?? false}
                  onChange={e => setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, imitate_recover: e.target.checked, ...(e.target.checked ? { imitate_rank: true } : {}) } })} />
                  {' '}Kèm phục hồi RESTORE (imitate_recover · P2)</label>
                <small>Thêm 40 lượt mô phỏng trên tập train kèm hiệu chuẩn Critic trước khi học PPO.</small>
              </div>
              <div className="field">
                <label>ent_coef (0 ≤ ent ≤ 1)</label>
                <input type="number" step="0.01" min={0} max={1} className="input" value={draftPayload.model.ent_coef ?? 0}
                  onChange={(e) => setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, ent_coef: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>gamma (0 &lt; γ ≤ 1)</label>
                <input type="number" step="0.01" className="input" value={draftPayload.model.gamma}
                  onChange={(e) => setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, gamma: Number(e.target.value) } })} />
              </div>
              <div className="field">
                <label>n_steps / batch_size</label>
                <div className="row">
                  <input type="number" className="input" style={{ width: 80 }} value={draftPayload.model.n_steps}
                    onChange={(e) => setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, n_steps: Number(e.target.value) } })} />
                  <input type="number" className="input" style={{ width: 70 }} value={draftPayload.model.batch_size}
                    onChange={(e) => setDraftPayload({ ...draftPayload, model: { ...draftPayload.model, batch_size: Number(e.target.value) } })} />
                </div>
              </div>
            </div>
          </div>

          {previewResult?.preview && (
            <div className="card" style={{ borderColor: '#38bdf8' }} data-testid="model-preview-card">
              <h3>Kết quả Preview thực tế từ PyTorch + Stable-Baselines3</h3>
              <div className="grid-4" style={{ marginBottom: 10 }}>
                <div>
                  <div className="kpi-label">Thiết bị / Input → Output</div>
                  <div>
                    <strong>{previewResult.preview.device}</strong> • {previewResult.preview.input_dim} → {previewResult.preview.output_dim}
                  </div>
                </div>
                <div>
                  <div className="kpi-label">Tham số Actor (pi)</div>
                  <strong data-testid="actor-params">{previewResult.preview.parameter_counts.actor_total.toLocaleString()}</strong>
                </div>
                <div>
                  <div className="kpi-label">Tham số Critic (vf)</div>
                  <strong data-testid="critic-params">{previewResult.preview.parameter_counts.critic_total.toLocaleString()}</strong>
                </div>
                <div>
                  <div className="kpi-label">Tổng model.parameters()</div>
                  <strong data-testid="total-params" style={{ color: '#4ade80' }}>
                    {previewResult.preview.parameter_counts.model_parameters_trainable.toLocaleString()} (khớp công thức: {previewResult.preview.parameter_counts.matches_formula ? 'Đúng' : 'Sai'})
                  </strong>
                </div>
              </div>
              <div style={{ fontSize: 12, color: '#fbbf24', marginBottom: 8 }}>
                {previewResult.requires_new_checkpoint_note}
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Nhánh</th>
                      <th>Vai trò</th>
                      <th>Loại lớp</th>
                      <th>Shape</th>
                      <th>Công thức (in + 1) × out</th>
                      <th>Tham số trainable</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...previewResult.preview.actor_layers, ...previewResult.preview.critic_layers].map((r: any, i: number) => (
                      <tr key={i}>
                        <td>{r.branch}</td>
                        <td><span className={`badge ${r.role === 'output' ? 'badge-warn' : 'badge-sim'}`}>{r.role}</span></td>
                        <td>{r.type}</td>
                        <td><code>{r.shape}</code></td>
                        <td><code>{r.formula_expr}</code></td>
                        <td>{r.trainable_params.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 3: NETWORK LAYERS */}
      {tab === 'network' && (
        <div className="card">
          <h3>Chỉnh sửa Topology logic L2/L3/L7 (JSON chuẩn hóa)</h3>
          <p style={{ fontSize: 12, color: '#94a3b8', marginTop: 0 }}>
            Kiểm tra nghiêm ngặt VLAN 1–4094, CIDR không chồng lấn, IP thuộc subnet vùng và nút liên kết tồn tại.
          </p>
          <textarea
            className="input"
            rows={14}
            style={{ width: '100%', fontFamily: 'Consolas, monospace', fontSize: 12 }}
            value={networkJsonText}
            onChange={(e) => setNetworkJsonText(e.target.value)}
          />
        </div>
      )}

      {/* SAVE DRAFT BAR */}
      {canEdit && (
        <div className="card">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <div className="row" style={{ flex: 1 }}>
              <label htmlFor="cfg-reason" style={{ fontSize: 12, color: '#94a3b8' }}>Lý do thay đổi:</label>
              <input
                id="cfg-reason"
                className="input"
                style={{ flex: 1, minWidth: 260 }}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </div>
            <div className="row">
              <button type="button" className="btn" onClick={() => void loadData()}>Hủy thay đổi</button>
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void handleCreateDraft()}>
                Lưu bản nháp (Draft)
              </button>
            </div>
          </div>
        </div>
      )}

      {/* VERSION HISTORY & WORKFLOW */}
      <div className="card">
        <h3>Lịch sử phiên bản (Draft → Validate → Diff → Approve → Activate → Rollback)</h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Phiên bản</th>
                <th>Trạng thái</th>
                <th>SHA-256</th>
                <th>Người tạo / Người duyệt</th>
                <th>Lý do</th>
                <th>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {versions.map((v) => (
                <tr
                  key={v.id}
                  style={
                    highlightedVersionParam === v.version
                      ? { background: 'rgba(56, 189, 248, 0.14)', outline: '1px solid #38bdf8' }
                      : undefined
                  }
                >
                  <td>
                    <strong>v{v.version}</strong>
                    {highlightedVersionParam === v.version && (
                      <span className="badge badge-sim" style={{ marginLeft: 6 }}>
                        Đang xem từ Trace
                      </span>
                    )}
                  </td>
                  <td>
                    <span className={`badge ${v.status === 'active' ? 'badge-ok' : v.status === 'rejected' ? 'badge-danger' : 'badge-sim'}`}>
                      {v.status}
                    </span>
                  </td>
                  <td><code>{v.sha256.slice(0, 12)}</code></td>
                  <td style={{ fontSize: 12 }}>
                    {v.author} / {v.approver || '-'}
                  </td>
                  <td style={{ fontSize: 12 }}>{v.reason}</td>
                  <td>
                    <div className="row">
                      <button type="button" className="btn btn-sm" onClick={() => setInspectedVersion(v)}>Xem v{v.version}</button>
                      <button type="button" className="btn btn-sm" onClick={() => void handleDiff(v.id)}>Diff</button>
                      {canEdit && v.status === 'draft' && (
                        <button type="button" className="btn btn-sm" onClick={() => void runVersionAction(v.id, 'validate')}>Validate</button>
                      )}
                      {isAdmin && v.status === 'validated' && (
                        <button type="button" className="btn btn-sm btn-success" onClick={() => void runVersionAction(v.id, 'approve')}>Approve</button>
                      )}
                      {isAdmin && v.status === 'approved' && (
                        <button type="button" className="btn btn-sm btn-primary" onClick={() => void runVersionAction(v.id, 'activate')}>Activate</button>
                      )}
                      {isAdmin && v.status !== 'active' && (
                        <button type="button" className="btn btn-sm btn-danger" onClick={() => setRollbackTarget(v.version)}>Rollback về v{v.version}</button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {inspectedVersion && (
          <div style={{ marginTop: 12, padding: 10, border: '1px solid #38bdf8', borderRadius: 6 }} data-testid="inspected-version-panel">
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
              <h4 style={{ margin: 0 }}>
                Xem cấu hình v{inspectedVersion.version} (chỉ đọc • SHA-256: {inspectedVersion.sha256.slice(0, 12)})
              </h4>
              <button type="button" className="btn btn-sm" onClick={() => setInspectedVersion(null)}>Đóng</button>
            </div>
            <pre className="code-block">{JSON.stringify(inspectedVersion.payload, null, 2)}</pre>
          </div>
        )}

        {diffResult && (
          <div style={{ marginTop: 12 }}>
            <h4>Khác biệt giữa v{diffResult.target_version} và Active v{diffResult.active_version}</h4>
            <pre className="code-block">{JSON.stringify(diffResult.changes, null, 2)}</pre>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={rollbackTarget !== null}
        title="Xác nhận khôi phục cấu hình (Rollback)"
        message={`Thao tác này sẽ tạo một phiên bản MỚI kế thừa nội dung từ v${rollbackTarget} và kích hoạt cho các phiên mô phỏng tiếp theo.`}
        confirmLabel="Khôi phục ngay"
        danger
        onCancel={() => setRollbackTarget(null)}
        onConfirm={() => rollbackTarget !== null && void handleRollback(rollbackTarget)}
      />
    </div>
  );
};
