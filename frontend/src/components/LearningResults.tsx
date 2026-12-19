import { useState } from 'react';
import './learning.css';

type Comparison = {
  seed: number; split: string; group: string; ticks: number; hits: number;
  changed: number; changed_on_hit: number;
};
type Validation = {
  diagnostics: {
    defensive_proposals: number; changed_defensive_actions: number;
    defensive_outcomes: Record<string, number>; proposals: Record<string, number>;
    no_predicted_positives: boolean; no_actual_positives: boolean;
  };
  confusion_matrix: { tp: number; fp: number; tn: number; fn: number };
  memory_hit_rate: number | null; miss_rate: number | null; total_ticks: number;
  reward_per_tick: Record<string, number>;
  episode_endings: { seed: number; ticks: number; reason: string }[];
};
type Round = {
  validation?: Validation; memory_status?: Record<string, number>;
  round: number; parent: number | null; timesteps: number; memory_items: number;
  f1: number | null; mean_availability: number | null; decision: string;
};
type Pair = { bootstrap_ci95?: [number, number] | null; mean: number | null; valid_pairs: number; total_pairs: number };
type Results = {
  training_cooldown_penalty?: number;
  same_state_memory?: Comparison[]; rounds?: Round[]; retained_round?: number;
  paired_differences?: { C_minus_B_f1?: Pair; C_minus_B_novel_f1?: Pair };
};
const decisions: Record<string, string> = {
  baseline: 'Ban đầu', retain_candidate: 'Giữ ứng viên', rollback: 'Quay về mốc trước',
  insufficient_data: 'Thiếu dữ liệu · giữ mốc trước',
};

function Ratio({ title, count, total }: { title: string; count: number; total: number }) {
  return <div className="learning-ratio">
    <span>{title}</span>
    {total ? <><meter min={0} max={total} value={count} aria-label={title} />
      <strong>{count}/{total} · {(100 * count / total).toFixed(1)}%</strong></> : <strong>N/A</strong>}
  </div>;
}

const percent = (v: number | null) => v == null ? 'N/A' : (100 * v).toFixed(1) + '%';
const labels: Record<string, string> = {
  executed: 'Thực thi ngay', deferred: 'Duyệt trễ', approval_denied: 'Từ chối',
  response_skipped: 'Bỏ qua do cooldown', protect: 'Bảo vệ', miss: 'Bỏ sót',
  false_positive: 'Báo sai', disruption: 'Gián đoạn', action_cost: 'Chi phí',
  raw_total: 'Tổng', clipped_total: 'Sau giới hạn',
};
function entries(values: Record<string, number>) {
  return Object.entries(values).map(([k, v]) => (labels[k] ?? k) + ' ' + v).join(' · ') || '—';
}

function ValidationPanel({ rounds, penalty }: { rounds: Round[]; penalty?: number }) {
  const [index, setIndex] = useState(0);
  const current = rounds[index] ?? rounds[0];
  const v = current.validation;
  if (!v) return null;
  const d = v.diagnostics;
  const m = v.confusion_matrix;
  const csv = [
    'round,train_penalty,f1,availability,miss_rate,memory_hit_rate,tp,fp,tn,fn,proposals,not_immediate',
    ...rounds.map(r => {
      const x = r.validation;
      const c = x?.confusion_matrix;
      return [r.round, penalty, r.f1, r.mean_availability, x?.miss_rate, x?.memory_hit_rate,
        c?.tp, c?.fp, c?.tn, c?.fn, x?.diagnostics.defensive_proposals,
        x?.diagnostics.changed_defensive_actions].join(',');
    }),
  ].join('\r\n');
  return <section aria-label="Chẩn đoán validation">
    <div className="learning-title">
      <h3>Chẩn đoán validation</h3>
      <select className="input" aria-label="Chọn checkpoint" value={index}
        onChange={e => setIndex(Number(e.target.value))}>
        {rounds.map((r, i) => <option key={r.round} value={i}>Mốc {r.round}</option>)}
      </select>
      <a download="simulation-validation.csv" href={'data:text/csv;charset=utf-8,' + encodeURIComponent(csv)}>Tải CSV</a>
    </div>
    <p>{v.total_ticks} tick · Phạt cooldown khi học {penalty ?? 'N/A'} · Bỏ sót {percent(v.miss_rate)}
      {' · '}Khớp bộ nhớ {percent(v.memory_hit_rate)}</p>
    <ul className="decision-flow">
      <li>Đúng dương (TP)<b>{m.tp}</b></li><li>Báo sai (FP)<b>{m.fp}</b></li>
      <li>Đúng âm (TN)<b>{m.tn}</b></li><li>Âm giả (FN)<b>{m.fn}</b></li>
    </ul>
    {d.no_actual_positives && <p>Không có mẫu dương để tính recall.</p>}
    {d.no_predicted_positives && <p>Không có dự đoán dương để tính precision.</p>}
    <Ratio title="Chưa làm ngay" count={d.changed_defensive_actions} total={d.defensive_proposals} />
    <p>{entries(d.defensive_outcomes)}</p>
    <p>Đề xuất · {entries(d.proposals)}</p>
    <p>Bộ nhớ · {entries(current.memory_status ?? {})}</p>
    <p>Reward trung bình mỗi tick · {entries(v.reward_per_tick)}</p>
    <details><summary>Kết thúc {v.episode_endings.length} episode</summary>
      <ul>{v.episode_endings.map(e => <li key={e.seed}>Seed {e.seed} · {e.ticks} tick · {
        e.reason === 'max_ticks' ? 'Hết thời gian' : e.reason === 'critical_compromise' ? 'Tài sản trọng yếu bị ảnh hưởng' : e.reason
      }</li>)}</ul>
    </details>
  </section>;
}

export function LearningResults({ data }: { data: Results }) {
  const [choice, setChoice] = useState(0);
  const rows = data.same_state_memory;
  const row = rows?.[choice] ?? rows?.[0];
  if (data.rounds?.length) return (
    <section className="learning-panel" aria-label="Kết quả học tiếp">
      <div className="learning-title"><strong>Học tiếp · Mô phỏng</strong>
        <span className="badge badge-ok">Giữ mốc {data.retained_round}</span></div>
      <p>Đánh giá trên cùng tập validation. Giữ ứng viên khi cả F1 và độ khả dụng đều có dữ liệu và không giảm. Model đang chạy vẫn giữ nguyên.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Mốc</th><th>Học từ</th><th>Bước PPO</th><th>Bản ghi</th><th>F1</th><th>Khả dụng</th><th>Kết quả</th></tr></thead>
        <tbody>{data.rounds.map(r => <tr key={r.round}>
          <td>{r.round}</td><td>{r.parent ?? '—'}</td><td>{r.timesteps}</td><td>{r.memory_items}</td>
          <td>{r.f1 ?? 'N/A'}</td><td>{r.mean_availability ?? 'N/A'}</td><td>{decisions[r.decision] ?? r.decision}</td>
        </tr>)}</tbody>
      </table></div>
      <p>F1 mốc giữ lại {data.rounds.find(r => r.round === data.retained_round)?.f1 ?? 'N/A'}
        {' · '}F1 ứng viên cuối {data.rounds[data.rounds.length - 1].f1 ?? 'N/A'}</p>
      <ValidationPanel rounds={data.rounds} penalty={data.training_cooldown_penalty} />
    </section>
  );
  if (!rows || !row) return null;
  const pair = row.split === 'test_novel' ? data.paired_differences?.C_minus_B_novel_f1 : data.paired_differences?.C_minus_B_f1;
  return (
    <section className="learning-panel" aria-label="Đối chứng bộ nhớ">
      <div className="learning-title"><strong>Bộ nhớ có làm đổi đề xuất?</strong>
        <select className="input" aria-label="Chọn nhóm đối chứng" value={choice}
          onChange={e => setChoice(Number(e.target.value))}>
          {rows.map((r, i) => <option key={i} value={i}>
            Seed {r.seed} · {r.split === 'test_novel' ? 'Họ mới' : 'Biến thể quen'} · {r.group === 'all' ? 'Tất cả' : 'Bất thường lặp lại'}
          </option>)}
        </select>
      </div>
      {row.ticks ? <>
        <Ratio title="Khớp bộ nhớ" count={row.hits} total={row.ticks} />
        <Ratio title="Đổi đề xuất" count={row.changed} total={row.ticks} />
        <Ratio title="Đổi khi khớp" count={row.changed_on_hit} total={row.hits} />
      </> : <p>N/A · Không có sự kiện thuộc nhóm này.</p>}
      <small>Cùng trạng thái của C, che toàn bộ khối bộ nhớ rồi so sánh tài sản và hành động trước duyệt. Tỷ lệ đổi chưa cho biết hiệu quả phòng thủ.</small>
      {pair?.total_pairs != null && <p>F1 của C trừ B trên toàn tập đã chọn, gộp các seed
        <b> {pair.mean ?? 'N/A'}</b> · {pair.valid_pairs}/{pair.total_pairs} cặp hợp lệ</p>}
      {pair && 'bootstrap_ci95' in pair && <small>Khoảng bootstrap 95% theo seed · {
        pair.bootstrap_ci95?.join(' đến ') ?? 'N/A · cần ít nhất 5 cặp hợp lệ'
      } · Chỉ dùng để thăm dò khi số seed ít.</small>}
    </section>
  );
}
