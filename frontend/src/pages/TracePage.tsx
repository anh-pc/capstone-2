import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { apiRequest } from '../api/client';
import { useAuth } from '../hooks/useAuth';

export const TracePage: React.FC = () => {
  const { stepId } = useParams<{ stepId: string }>();
  const { user } = useAuth();
  const [trace, setTrace] = useState<any>(null);
  const [aiExplain, setAiExplain] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [aiBusy, setAiBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!stepId) return;
    setLoading(true);
    apiRequest(`/api/v1/events/${stepId}/trace`)
      .then(setTrace)
      .catch((err: any) => setError(err?.message || 'Không tải được trace sự kiện'))
      .finally(() => setLoading(false));
  }, [stepId]);

  const askAI = async (endpoint: 'explain-event' | 'explain-decision') => {
    if (!stepId) return;
    setAiBusy(true);
    try {
      const res = await apiRequest(`/api/v1/ai/${endpoint}`, {
        method: 'POST',
        body: JSON.stringify({ step_id: stepId }),
      });
      setAiExplain(res);
    } catch (err: any) {
      setError(err?.message || 'Không thể gọi trợ lý giải thích');
    } finally {
      setAiBusy(false);
    }
  };

  if (loading) return <div className="card">Đang tải chuỗi truy vết...</div>;
  if (error) return <div className="alert-error">{error}</div>;
  if (!trace) return <div className="card">Không tìm thấy sự kiện.</div>;

  const sysVer = trace.config_versions?.system_layers ?? 1;

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <div>
          <h2 style={{ margin: 0 }}>Truy vết chuỗi quyết định (Event Trace)</h2>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>
            Trace ID: <code>{trace.trace_id}</code> • Run: <strong>{trace.run_name}</strong> (seed={trace.seed})
          </div>
        </div>
        <div className="row">
          <Link className="btn btn-sm btn-primary" to={`/layers?tab=system&version=${sysVer}`}>
            Mở cấu hình Layer đúng phiên bản v{sysVer}
          </Link>
          {(user?.role === 'analyst' || user?.role === 'admin') && (
            <>
              <button type="button" className="btn btn-sm" disabled={aiBusy} onClick={() => void askAI('explain-event')}>
                AI giải thích sự kiện
              </button>
              <button type="button" className="btn btn-sm" disabled={aiBusy} onClick={() => void askAI('explain-decision')}>
                AI giải thích quyết định Blue
              </button>
            </>
          )}
        </div>
      </div>

      {aiExplain && (
        <div className="card" style={{ borderColor: '#38bdf8' }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h3 style={{ margin: 0 }}>{aiExplain.source_label}</h3>
            <span className="badge badge-sim">{aiExplain.mode_label}</span>
          </div>
          <p style={{ margin: '8px 0' }}>{aiExplain.result?.summary}</p>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>
            Bằng chứng: <code>{(aiExplain.result?.evidence_ids || []).join(', ') || 'không'}</code> • Độ không chắc chắn:{' '}
            <strong>{aiExplain.result?.uncertainty}</strong> • Khuyến nghị rà soát:{' '}
            <strong>{aiExplain.result?.recommended_review ? 'Có' : 'Không'}</strong>
          </div>
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <h3>1. Đầu vào L1/L2 & Đặc trưng L3</h3>
          <pre className="code-block">{JSON.stringify({ input: trace.chain.l1_l2_input, l3: trace.chain.l3_features_detection }, null, 2)}</pre>
        </div>
        <div className="card">
          <h3>2. Bộ nhớ miễn dịch (L4)</h3>
          <pre className="code-block">{JSON.stringify(trace.chain.l4_memory_match, null, 2)}</pre>
        </div>
        <div className="card">
          <h3>3. Đề xuất Blue (L5) & Kiểm soát (L6)</h3>
          <pre className="code-block">{JSON.stringify({ proposal: trace.chain.l5_blue_proposal, control: trace.chain.l6_control_policy, approval: trace.chain.approval }, null, 2)}</pre>
        </div>
        <div className="card">
          <h3>4. Phản ứng (L7), Tác động dịch vụ & Reward (L8)</h3>
          <pre className="code-block">{JSON.stringify({ response: trace.chain.l7_response, service_impact: trace.chain.l8_service_impact, reward: trace.chain.reward }, null, 2)}</pre>
        </div>
      </div>
    </div>
  );
};
