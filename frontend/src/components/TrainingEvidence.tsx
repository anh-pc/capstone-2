import { useState } from 'react';
import './learning.css';

type Point = { steps: number; reward: number; loss: number | null; value_loss: number | null;
  entropy_loss: number | null; approx_kl: number | null };
type Metrics = {
  f1?: number | null;
  mean_availability?: number | null;
  miss_rate?: number | null;
  repeat_rate?: number | null;
};
type Evidence = {
  checks?: Record<string, boolean | null>; criteria?: Record<string, number>;
  ppo?: Metrics; baseline_rules?: Metrics; learning_curve?: Point[];
  f1_delta_vs_baseline?: number | null;
  availability_delta_vs_baseline?: number | null;
};
const labels = { reward: 'Reward trung bình', loss: 'Loss', value_loss: 'Value loss',
  entropy_loss: 'Entropy loss', approx_kl: 'KL xấp xỉ' };
const criteria: Record<string, string> = { min_f1: 'F1 tối thiểu', min_availability: 'Khả dụng tối thiểu',
  max_f1_drop_vs_baseline: 'Mức giảm F1 tối đa so với luật' };

export function TrainingEvidence({ data }: { data: Evidence }) {
  const [metric, setMetric] = useState<keyof typeof labels>('reward');
  const points = data.learning_curve ?? [];
  const samples = points.flatMap(p => {
    const value = p[metric];
    return value == null ? [] : [{ x: p.steps, y: value }];
  });
  const ys = samples.map(p => p.y);
  const low = ys.length ? Math.min(...ys) : 0, high = ys.length ? Math.max(...ys) : 0;
  const end = Math.max(1, points[points.length - 1]?.steps ?? 1);
  const line = samples.map(p => (10 + p.x / end * 340) + ',' +
    (high === low ? 55 : 100 - (p.y - low) / (high - low) * 90)).join(' ');
  const csv = ['steps,reward,loss,value_loss,entropy_loss,approx_kl',
    ...points.map(p => [p.steps, p.reward, p.loss, p.value_loss, p.entropy_loss, p.approx_kl].join(','))].join('\r\n');
  return <section className="learning-panel" aria-label="Bằng chứng huấn luyện">
    <h3>Validation · Mô phỏng</h3>
    <p>F1 PPO {data.ppo?.f1 ?? 'N/A'} · F1 luật {data.baseline_rules?.f1 ?? 'N/A'} · Δ F1 {data.f1_delta_vs_baseline ?? 'N/A'}</p>
    <p>Bỏ sót PPO {data.ppo?.miss_rate ?? 'N/A'} · Bỏ sót luật {data.baseline_rules?.miss_rate ?? 'N/A'}</p>
    <p>Khả dụng PPO {data.ppo?.mean_availability ?? 'N/A'} · Khả dụng luật {data.baseline_rules?.mean_availability ?? 'N/A'} · Δ Khả dụng {data.availability_delta_vs_baseline ?? 'N/A'}{data.ppo?.repeat_rate != null ? ` · Lặp đề xuất ${data.ppo.repeat_rate}` : ''}</p>
    {data.checks ? <ul>{Object.entries(data.checks).map(([key, ok]) => {
      let observed: number | null | undefined;
      if (key === 'min_f1') observed = data.ppo?.f1;
      else if (key === 'min_availability') observed = data.ppo?.mean_availability;
      else if (key === 'max_f1_drop_vs_baseline') {
        if (typeof data.ppo?.f1 === 'number' && typeof data.baseline_rules?.f1 === 'number') {
          observed = Number((data.baseline_rules.f1 - data.ppo.f1).toFixed(4));
        } else if (typeof data.f1_delta_vs_baseline === 'number') {
          observed = Number((-data.f1_delta_vs_baseline).toFixed(4));
        }
      }
      return (
        <li key={key}>
          {criteria[key] ?? key}: quan sát {observed ?? 'N/A'} / ngưỡng {data.criteria?.[key] ?? 'N/A'} ·{' '}
          <strong>{ok == null ? 'Thiếu dữ liệu' : ok ? 'Đạt' : 'Chưa đạt'}</strong>
        </li>
      );
    })}</ul> :
      <p>Checkpoint cũ chưa ghi kết quả từng tiêu chí.</p>}
    {points.length > 0 && <>
      <div className="learning-title">
        <select className="input" aria-label="Chỉ số huấn luyện" value={metric}
          onChange={e => setMetric(e.target.value as keyof typeof labels)}>
          {Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <a href={'data:text/csv;charset=utf-8,' + encodeURIComponent(csv)} download="ppo-training.csv">Tải CSV huấn luyện</a>
      </div>
      {samples.length > 1 && <svg viewBox="0 0 360 110" width="100%" height="155" role="img" aria-label={labels[metric]}>
        <path d="M10 10V100H350" stroke="currentColor" opacity=".35" fill="none" />
        <polyline points={line} fill="none" stroke="var(--primary)" strokeWidth="2.5" />
      </svg>}
      <p>{points.length} lần cập nhật · {end} bước · Giá trị cuối {points[points.length - 1]?.[metric] ?? 'N/A'}</p>
      {samples.length > 0 && <small>Thấp nhất {low} · Cao nhất {high}</small>}
    </>}
  </section>;
}
