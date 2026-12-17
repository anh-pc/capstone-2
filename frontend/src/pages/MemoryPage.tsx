import React, { useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import { useAuth } from '../hooks/useAuth';

export const MemoryPage: React.FC = () => {
  const { user } = useAuth();
  const canAdd = user?.role === 'analyst' || user?.role === 'admin';
  const isAdmin = user?.role === 'admin';

  const [memories, setMemories] = useState<any[]>([]);
  const [queryAnomaly, setQueryAnomaly] = useState(0.85);
  const [queryPriv, setQueryPriv] = useState(0.85);
  const [queryErr, setQueryErr] = useState(0.4);
  const [queryRate, setQueryRate] = useState(0.65);
  const [minSim, setMinSim] = useState(0.72);
  const [memEnabled, setMemEnabled] = useState(true);
  const [queryResult, setQueryResult] = useState<any>(null);
  const [addAction, setAddAction] = useState('RESTRICT_TEMP');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = async () => {
    try {
      const rows = await apiRequest<any[]>('/api/v1/memories');
      setMemories(rows);
    } catch (err: any) {
      setError(err?.message || 'Không tải được bộ nhớ miễn dịch');
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleQuery = async () => {
    setError('');
    try {
      const res = await apiRequest('/api/v1/memories/query', {
        method: 'POST',
        body: JSON.stringify({
          anomaly_score: queryAnomaly,
          event_rate: queryRate,
          priv_anomaly: queryPriv,
          error_rate: queryErr,
          min_similarity: minSim,
          top_k: 3,
          enabled: memEnabled,
        }),
      });
      setQueryResult(res);
    } catch (err: any) {
      setError(err?.message || 'Truy xuất cosine thất bại');
    }
  };

  const handleAddVerified = async () => {
    setError('');
    setNotice('');
    try {
      const res = await apiRequest<any>('/api/v1/memories', {
        method: 'POST',
        body: JSON.stringify({
          anomaly_score: queryAnomaly,
          event_rate: queryRate,
          priv_anomaly: queryPriv,
          error_rate: queryErr,
          approved_action: addAction,
          evidence_ids: ['manual-demo-ev'],
          note: 'Kinh nghiệm đã xác minh dùng cho kiểm thử đối chứng',
        }),
      });
      setNotice(`Kết quả lưu bộ nhớ: ${res.resolution}`);
      await load();
    } catch (err: any) {
      setError(err?.message || 'Không lưu được kinh nghiệm');
    }
  };

  const handleRevoke = async (id: string) => {
    try {
      await apiRequest(`/api/v1/memories/${id}/revoke`, { method: 'POST' });
      await load();
    } catch (err: any) {
      setError(err?.message || 'Không thu hồi được bản ghi');
    }
  };

  return (
    <div>
      <h2 style={{ marginTop: 0 }}>Bộ nhớ miễn dịch (NumPy Cosine Retrieval • L4)</h2>
      {error && <div className="alert-error">{error}</div>}
      {notice && <div className="alert-info">{notice}</div>}

      <div className="card">
        <h3>Kiểm thử truy xuất Cosine & Chứng minh ngưỡng tương đồng (AC18)</h3>
        <div className="grid-4">
          <div className="field">
            <label>anomaly_score (0–1)</label>
            <input type="number" step="0.05" min={0} max={1} className="input" value={queryAnomaly} onChange={(e) => setQueryAnomaly(Number(e.target.value))} />
          </div>
          <div className="field">
            <label>priv_anomaly (0–1)</label>
            <input type="number" step="0.05" min={0} max={1} className="input" value={queryPriv} onChange={(e) => setQueryPriv(Number(e.target.value))} />
          </div>
          <div className="field">
            <label>error_rate (0–1)</label>
            <input type="number" step="0.05" min={0} max={1} className="input" value={queryErr} onChange={(e) => setQueryErr(Number(e.target.value))} />
          </div>
          <div className="field">
            <label>event_rate (0–1)</label>
            <input type="number" step="0.05" min={0} max={1} className="input" value={queryRate} onChange={(e) => setQueryRate(Number(e.target.value))} />
          </div>
          <div className="field">
            <label>min_similarity ({minSim.toFixed(2)})</label>
            <input type="number" step="0.02" min={0.1} max={0.99} className="input" value={minSim} onChange={(e) => setMinSim(Number(e.target.value))} />
          </div>
        </div>
        <div className="row">
          <label className="row" style={{ fontSize: 13 }}>
            <input type="checkbox" checked={memEnabled} onChange={(e) => setMemEnabled(e.target.checked)} />
            Bật bộ nhớ (khi tắt: block 22 chiều về toàn 0)
          </label>
          <button type="button" className="btn btn-primary" onClick={() => void handleQuery()}>
            Truy xuất Cosine
          </button>
          {canAdd && (
            <>
              <select className="input" value={addAction} onChange={(e) => setAddAction(e.target.value)}>
                <option value="FLAG">FLAG</option>
                <option value="RESTRICT_TEMP">RESTRICT_TEMP</option>
                <option value="ISOLATE_LOGICAL">ISOLATE_LOGICAL</option>
                <option value="RESTORE">RESTORE</option>
              </select>
              <button type="button" className="btn btn-success" onClick={() => void handleAddVerified()}>
                Lưu kinh nghiệm đã xác minh
              </button>
            </>
          )}
        </div>

        {queryResult && (
          <div style={{ marginTop: 12 }}>
            <div className="row" style={{ marginBottom: 6 }}>
              <span className={`badge ${queryResult.hit ? 'badge-ok' : 'badge-warn'}`}>{queryResult.message}</span>
              <span style={{ fontSize: 12, color: '#94a3b8' }}>
                Feature block: {queryResult.feature_block_dim} chiều ({queryResult.feature_block_nonzero} giá trị khác 0)
              </span>
            </div>
            <pre className="code-block">{JSON.stringify(queryResult, null, 2)}</pre>
          </div>
        )}
      </div>

      <div className="card">
        <h3>Danh sách bản ghi bộ nhớ ({memories.length})</h3>
        {!memories.length ? (
          <div style={{ color: '#94a3b8' }}>Chưa có bản ghi nhớ nào.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Trạng thái</th>
                  <th>Encoder</th>
                  <th>Hành động duyệt</th>
                  <th>Support</th>
                  <th>Bằng chứng</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {memories.map((m) => (
                  <tr key={m.id}>
                    <td><code>{m.id.slice(0, 8)}</code></td>
                    <td>
                      <span className={`badge ${m.status === 'verified' ? 'badge-ok' : m.status === 'conflicted' || m.status === 'revoked' ? 'badge-danger' : 'badge-muted'}`}>
                        {m.status}
                      </span>
                    </td>
                    <td>{m.encoder_version}</td>
                    <td><strong>{m.approved_action}</strong></td>
                    <td>{m.support_count}</td>
                    <td style={{ fontSize: 12 }}>{(m.evidence_ids || []).join(', ')}</td>
                    <td>
                      {isAdmin && m.status === 'verified' && (
                        <button type="button" className="btn btn-sm btn-danger" onClick={() => void handleRevoke(m.id)}>
                          Thu hồi
                        </button>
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
  );
};
