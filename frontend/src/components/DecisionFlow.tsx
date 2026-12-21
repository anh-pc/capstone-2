import { useState } from 'react';
import { Link } from 'react-router-dom';
import type { StepRecord } from '../types/api';
import './learning.css';

export function DecisionFlow({ steps, replay }: { steps: StepRecord[]; replay: boolean }) {
  const [pinned, setPinned] = useState('');
  if (!steps.length) return null;
  const index = steps.findIndex(s => s.id === pinned);
  const active = index < 0 ? steps.length - 1 : index;
  const step = steps[active];
  const { memory_match: memory, blue_proposal: blue, control_outcome: control,
    response, service_impact: impact } = step.payload;
  const policy = step.payload.policy_distribution;
  const reward = step.payload.reward;
  const match = memory?.matches?.[0];
  const availability = impact?.availability;
  const decision = control?.decision === 'pending_approval' ? 'Chờ duyệt' : control?.decision;
  return (
    <section className="learning-panel" aria-label="Luồng quyết định Blue">
      <div className="learning-title">
        <strong>{replay ? 'Phát lại' : 'Mô phỏng'} · Tick {step.tick}</strong>
        <Link to={`/trace/${step.id}`}>Xem bằng chứng</Link>
      </div>
      <div className="learning-row">
        <input type="range" min={0} max={steps.length - 1} value={active}
          aria-label="Chọn bước quan sát" onChange={e => setPinned(steps[Number(e.target.value)].id)} />
        <button type="button" className="btn btn-sm" onClick={() => setPinned('')} disabled={index < 0}>
          {replay ? 'Bước cuối' : 'Theo dõi mới nhất'}
        </button>
      </div>
      <ol className="decision-flow">
        <li><small>01 · Sự kiện</small><b>{step.asset_id}</b>{step.severity} · #{step.seq}</li>
        <li><small>02 · Bộ nhớ</small><b>{match ? `${(match.similarity * 100).toFixed(1)}% tương đồng` : memory?.message ?? 'N/A'}</b>
          {match && <span>{match.support_count} lần xác minh · Điểm hỗ trợ {match.evidence_score ?? 'N/A'}</span>}</li>
        <li><small>03 · Blue đề xuất</small><b>{blue?.action ?? 'N/A'}</b>{blue?.source} · {blue?.asset_id}</li>
        <li><small>04 · Kiểm soát</small><b>{decision ?? 'N/A'}</b>
          {response?.action ?? 'Chưa ghi nhận phản ứng'}</li>
        <li><small>05 · Khả dụng</small><b>{typeof availability === 'number' ? `${(100 * availability).toFixed(1)}%` : 'N/A'}</b>
          Dịch vụ L7</li>
      </ol>
      {step.payload.policy_fallback && <p role="status">Dùng bộ luật dự phòng · {step.payload.policy_fallback}</p>}
      {policy && policy.top.length > 0 && <details>
        <summary>Ba lựa chọn PPO có xác suất cao nhất</summary>
        <p>Entropy {policy.entropy_nats.toFixed(3)} nat · Xác suất chọn cặp thiết bị và hành động trước duyệt.
          Xác suất này không dự đoán tỷ lệ thành công.</p>
        {policy.top.map((p: { index: number; asset: string | null; action: string; probability: number }) =>
          <div className="learning-ratio" key={p.index}>
            <span>{p.asset ?? 'Ô trống'} · {p.action}</span>
            <meter value={p.probability} max={1} aria-label={p.action} />
            <strong>{(p.probability * 100).toFixed(2)}%</strong>
          </div>)}
        {policy.padding && <p>Ô trống được chuyển thành MONITOR.</p>}
      </details>}
      {reward && <details><summary>Reward theo thành phần · {reward.clipped_total ?? 'N/A'}</summary>
        <p>Bảo vệ {reward.protect} · Bỏ sót {reward.miss} · Báo sai {reward.false_positive}
          {' · '}Gián đoạn {reward.disruption} · Chi phí {reward.action_cost}
          {reward.unresolved ? ` · Sự cố mở ${reward.unresolved}` : ''}
          {reward.early_loss ? ` · Xâm phạm sớm ${reward.early_loss}` : ''}
          {' · '}Tổng trước giới hạn {reward.raw_total}</p>
      </details>}
      {match && <details><summary>Vì sao bộ nhớ khớp?</summary>
        <p>{match.approved_action} · {match.top_reasons?.join(' · ')}</p>
        <small>Điểm hỗ trợ kết hợp độ tương đồng và số lần xác minh. Đây là chỉ số tham khảo.</small>
      </details>}
    </section>
  );
}
