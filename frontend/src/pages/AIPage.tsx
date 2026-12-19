import React, { useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import { ResearchAssistant } from '../components/ResearchAssistant';
import { useAuth } from '../hooks/useAuth';
import type { AIStatus } from '../types/api';

export const AIPage: React.FC = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [status, setStatus] = useState<AIStatus | null>(null);
  const [requests, setRequests] = useState<any[]>([]);
  const [testResult, setTestResult] = useState<any>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      const [s, r] = await Promise.all([
        apiRequest<AIStatus>('/api/v1/ai/status'),
        apiRequest<any[]>('/api/v1/ai/requests'),
      ]);
      setStatus(s);
      setRequests(r);
    } catch (err: any) {
      setError(err?.message || 'Không tải được trạng thái Trợ lý AI');
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleTestConnection = async () => {
    setError('');
    setBusy(true);
    try {
      const res = await apiRequest('/api/v1/ai/test-connection', { method: 'POST' });
      setTestResult(res);
      await load();
    } catch (err: any) {
      setError(err?.message || 'Kiểm tra kết nối thất bại');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <h2 style={{ margin: 0 }}>Trợ lý nghiên cứu AI</h2>
        {isAdmin && (
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void handleTestConnection()}>
            {busy ? 'Đang kiểm tra...' : 'Kiểm tra kết nối (dữ liệu tổng hợp)'}
          </button>
        )}
      </div>

      {error && <div className="alert-error">{error}</div>}

      <div className="grid-4" style={{ marginBottom: 14 }}>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Nhãn chế độ</div>
          <div className="kpi-value">
            <span className={`badge ${status?.mode_label === 'Live' ? 'badge-ok' : status?.mode_label === 'Mock' ? 'badge-sim' : 'badge-muted'}`}>
              {status?.mode_label || 'Offline'}
            </span>
          </div>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Nhà cung cấp / Model</div>
          <div style={{ fontWeight: 600, marginTop: 6 }}>{status?.provider || '-'} / {status?.model || 'chưa cấu hình'}</div>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Hạn mức hôm nay</div>
          <div className="kpi-value" style={{ fontSize: 18 }}>
            {status?.requests_used_today ?? 0} / {status?.daily_request_limit ?? 20}
          </div>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Cấu hình bí mật (.env backend)</div>
          <div style={{ fontSize: 12, marginTop: 6, color: '#94a3b8' }}>
            HTTPS URL: {status?.base_url_configured ? 'Đã đặt' : 'Chưa đặt'} • API Key: {status?.api_key_configured ? 'Đã đặt (ẩn)' : 'Chưa đặt'}
          </div>
        </div>
      </div>

      <div className="alert-info" style={{ fontSize: 12 }}>
        Mở Truy vết để giải thích sự kiện và đề xuất Blue. Tại đây, bạn có thể tổng kết phiên, kiểm tra kết quả PPO và rà soát bộ nhớ.
        AI không quyết định severity, quyền phê duyệt, nhãn thật, reward hay hành động cuối. Khóa API chỉ đọc tại backend từ file <code>.env</code>.
      </div>

      {status && (user?.role === 'admin' || user?.role === 'analyst') && (
        <ResearchAssistant status={status} refresh={load} />
      )}

      {testResult && (
        <div className="card" style={{ borderColor: '#38bdf8' }}>
          <h3>Kết quả kiểm tra kết nối gần nhất ({testResult.source_label})</h3>
          <p>{testResult.result?.summary}</p>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>
            Độ trễ: {testResult.latency_ms} ms • Fallback: {testResult.fallback_used ? 'Có' : 'Không'} • Usage:{' '}
            {testResult.usage ? JSON.stringify(testResult.usage) : 'Không có'}
          </div>
        </div>
      )}

      <div className="card">
        <h3>Lịch sử yêu cầu AI ({requests.length})</h3>
        {!requests.length ? (
          <div style={{ color: '#94a3b8' }}>Chưa có yêu cầu AI nào được ghi nhận.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Thời điểm</th>
                  <th>Tác vụ</th>
                  <th>Provider / Model</th>
                  <th>Trạng thái</th>
                  <th>Lần thử</th>
                  <th>Cache</th>
                  <th>Độ trễ (ms)</th>
                  <th>Token đầu vào / ra</th>
                  <th>Ước tính USD</th>
                  <th>Người gọi</th>
                </tr>
              </thead>
              <tbody>
                {requests.map((r) => (
                  <tr key={r.id}>
                    <td style={{ fontSize: 11 }}>{r.created_at.slice(0, 19)}</td>
                    <td>{r.task}</td>
                    <td>{r.provider} / {r.model_name}</td>
                    <td><span className="badge badge-sim">{r.status}</span></td>
                    <td>{r.attempt_count}</td>
                    <td>{r.cache_hit ? 'Hit' : 'Miss'}</td>
                    <td>{r.latency_ms}</td>
                    <td>{r.usage?.prompt_tokens ?? 'N/A'} / {r.usage?.completion_tokens ?? 'N/A'}</td>
                    <td>{r.estimated_cost_usd ?? 'N/A'}</td>
                    <td>{r.actor}</td>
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
