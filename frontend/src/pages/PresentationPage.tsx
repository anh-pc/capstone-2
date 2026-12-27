import React, { useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import type { Paginated, RunItem, StepRecord } from '../types/api';

const LAYER_NOTES = [
  'L1 Mô phỏng: Sinh sự kiện tổng hợp theo seed cố định, không đọc đồng hồ thật.',
  'L2 Thu thập: Chuẩn hóa và loại trùng sự kiện trong cửa sổ dedup_window_ticks.',
  'L3 Phát hiện: Tính điểm bất thường bằng EWMA + độ lệch cửa sổ trượt.',
  'L4 Bộ nhớ: Truy xuất cosine top-k chỉ trên kinh nghiệm đã xác minh thành công.',
  'L5 Quyết định: Đề xuất hành động enum mô phỏng (rules baseline hoặc PPO).',
  'L6 Kiểm soát: Luôn chặn hành động rủi ro cao hoặc tác động tài sản trọng yếu chờ người duyệt.',
  'L7 Phản ứng: Cập nhật trạng thái mô phỏng có thời lượng cô lập và cooldown.',
  'L8 Đánh giá: Tính độ khả dụng NetworkX, reward tách thành phần và ghi Audit.',
];

export const PresentationPage: React.FC = () => {
  const [runs, setRuns] = useState<RunItem[]>([]);
  const [selectedRunId, setSelectedRunId] = useState('');
  const [steps, setSteps] = useState<StepRecord[]>([]);
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    apiRequest<Paginated<RunItem>>('/api/v1/runs?page=1&page_size=20')
      .then((res) => {
        if (!active) return;
        setRuns(res.items);
        if (res.items.length > 0) setSelectedRunId(res.items[0].id);
      })
      .catch((err: any) => {
        if (active) setError(err?.message || 'Không tải được danh sách phiên mô phỏng');
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!playing || !steps.length) return;
    const t = window.setInterval(() => {
      setCursor((c) => {
        if (c + 1 >= steps.length) {
          setPlaying(false);
          return c;
        }
        return c + 1;
      });
    }, 800);
    return () => window.clearInterval(t);
  }, [playing, steps.length]);

  const loadReplay = async () => {
    if (!selectedRunId) return;
    setError('');
    try {
      const data = await apiRequest<{ steps: StepRecord[] }>(`/api/v1/runs/${selectedRunId}/replay`);
      setSteps(data.steps);
      setCursor(0);
      setPlaying(true);
    } catch (err: any) {
      setError(err?.message || 'Không tải được dữ liệu phát lại');
    }
  };

  const currentStep = steps[cursor] || null;

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <div className="row">
          <h2 style={{ margin: 0 }}>Chế độ Trình chiếu Hội đồng (AC43)</h2>
          <span className="badge badge-warn">Phát lại</span>
        </div>
        <div className="row">
          <select
            aria-label="Chọn phiên phát lại"
            className="input"
            value={selectedRunId}
            onChange={(e) => setSelectedRunId(e.target.value)}
          >
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} (seed={r.seed}, {r.current_tick} ticks)
              </option>
            ))}
          </select>
          <button type="button" className="btn btn-primary" disabled={!selectedRunId} onClick={() => void loadReplay()}>
            Phát lại phiên đã ghi
          </button>
          <button type="button" className="btn" disabled={!steps.length} onClick={() => setPlaying((p) => !p)}>
            {playing ? 'Tạm dừng' : 'Tiếp tục'}
          </button>
        </div>
      </div>
      {error && <div className="alert-error">{error}</div>}

      <div className="grid-2">
        <div className="card">
          <h3>Chú thích 8 lớp xử lý</h3>
          <ol style={{ paddingLeft: 18, margin: 0, fontSize: 13 }}>
            {LAYER_NOTES.map((note, idx) => (
              <li key={idx} style={{ marginBottom: 6 }}>
                {note}
              </li>
            ))}
          </ol>
        </div>
        <div className="card">
          <h3>Timeline Phát lại ({steps.length ? `${cursor + 1}/${steps.length}` : '0/0'})</h3>
          {currentStep ? (
            <div>
              <input
                type="range"
                aria-label="Vị trí dòng thời gian phát lại"
                min={0}
                max={Math.max(0, steps.length - 1)}
                value={cursor}
                onChange={(e) => setCursor(Number(e.target.value))}
                style={{ width: '100%', marginBottom: 10 }}
              />
              <div style={{ fontSize: 13 }}>
                <p>
                  <strong>Tick {currentStep.tick}</strong> • Tài sản: <code>{currentStep.asset_id}</code> • Mức độ:{' '}
                  <span className="badge badge-warn">{currentStep.severity}</span>
                </p>
                <p>
                  Đề xuất Blue: <strong>{currentStep.payload?.blue_proposal?.action}</strong> (
                  {currentStep.payload?.blue_proposal?.source}) — {currentStep.payload?.blue_proposal?.reason}
                </p>
                <p>
                  Kiểm soát L6: <strong>{currentStep.payload?.control_outcome?.decision}</strong> • Độ khả dụng L7:{' '}
                  <strong>{((currentStep.payload?.service_impact?.availability ?? 1) * 100).toFixed(1)}%</strong>
                </p>
              </div>
            </div>
          ) : (
            <div style={{ color: '#94a3b8' }}>Chọn một phiên đã chạy và bấm "Phát lại phiên đã ghi".</div>
          )}
        </div>
      </div>
    </div>
  );
};
