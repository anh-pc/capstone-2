import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiRequest } from '../api/client';
import type { AIStatus, Paginated, RunItem } from '../types/api';
import './research.css';

type Source = 'experiment' | 'training' | 'memory' | 'run';
type Option = { source: Source; id: string; label: string };
type Facts = Record<string, Record<string, number | boolean | null>>;
type Review = {
  source_label: string; mode_label: string; cache_hit: boolean;
  fallback_used: boolean; error_code?: string;
  evidence?: Facts; checklist?: string[];
  result: { summary: string; evidence_ids: string[]; uncertainty: string; recommended_review: boolean };
};

const topics: Record<Source, string> = {
  experiment: 'So sánh ABC', training: 'Huấn luyện PPO', memory: 'Kho bộ nhớ', run: 'Tổng kết phiên',
};
const labels: Record<string, string> = {
  ppo: 'Validation PPO', rules: 'Luật cố định', config: 'Cấu hình huấn luyện',
  records: 'Bản ghi bộ nhớ', review: 'Cần kiểm tra', C_known: 'PPO có bộ nhớ · Tập quen',
  repeated_anomaly: 'Bất thường lặp lại', C_minus_B_f1: 'F1 quen · C trừ B',
  C_minus_B_novel_f1: 'F1 mới · C trừ B', C_minus_B_availability: 'Khả dụng · C trừ B',
  mean: 'Trung bình', std: 'Độ lệch chuẩn', valid_pairs: 'Cặp hợp lệ', total_pairs: 'Tổng số cặp',
  cross_check: 'Đối chiếu cục bộ', sampled: 'Số bản ghi đối chiếu', suspect_pairs: 'Cặp cần kiểm tra',
  threshold: 'Ngưỡng cosine', invalid_vectors: 'Vector lỗi',
  verified: 'Đã xác minh', total: 'Tổng số', single_support: 'Một lần xác minh',
  conflicted: 'Mâu thuẫn', expired: 'Hết hạn UTC', revoked: 'Đã thu hồi', candidate: 'Ứng viên',
  unverified: 'Thiếu bằng chứng', miss_rate: 'Tỷ lệ bỏ sót', mean_availability: 'Khả dụng trung bình',
  memory_hit_rate: 'Tỷ lệ khớp', episodes_completed: 'Episode hoàn tất', hits: 'Có khớp',
  changed: 'Đổi đề xuất', changed_on_hit: 'Đổi khi khớp', ticks: 'Tổng tick',
  low: 'Thấp', medium: 'Vừa', high: 'Cao', learning_rate: 'Tốc độ học',
  f1: 'F1', recall: 'Recall', fpr: 'Tỷ lệ báo sai (FPR)',
  repeat_rate: 'Tỷ lệ lặp đề xuất', ent_coef: 'Hệ số entropy',
  imitate_rank: 'Học trước từ Rank',
  gamma: 'Hệ số chiết khấu (γ)', batch_size: 'Kích thước batch',
  n_steps: 'Bước rollout', timesteps: 'Tổng bước học', use_memory: 'Dùng bộ nhớ',
  defense: 'Phản ứng phòng vệ', defensive_proposals: 'Đề xuất phòng vệ',
  changed_defensive_actions: 'Chưa thực thi ngay',
};
const display = (v: number | boolean | null) => v === null ? 'N/A' : typeof v === 'boolean' ? (v ? 'Có' : 'Không') : String(v);

function download(review: Review, title: string) {
  const lines = ['Simulation / Mô phỏng', title, review.source_label, '', review.result.summary,
    '', 'Bằng chứng được viện dẫn', ...review.result.evidence_ids,
    '', 'Gợi ý kiểm tra theo luật', ...(review.checklist ?? []),
    '', 'Dữ liệu đối chiếu', JSON.stringify(review.evidence ?? {}, null, 2),
    '', 'Chỉ tư vấn. Chưa áp dụng thay đổi nào.'];
  const url = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/plain;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'cyberimmune-review.txt';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

type Props = { status: AIStatus; refresh: () => Promise<void> };

export function ResearchAssistant({ status, refresh }: Props) {
  const [source, setSource] = useState<Source>('experiment');
  const [selected, setSelected] = useState('');
  const [options, setOptions] = useState<Option[]>([]);
  const [review, setReview] = useState<Review | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    Promise.all([
      apiRequest<Option[]>('/api/v1/ai/research-sources'),
      apiRequest<Paginated<RunItem>>('/api/v1/runs?page_size=30'),
    ]).then(([data, runs]) => {
      if (!active) return;
      setOptions([...data, ...runs.items.map(r => ({
        source: 'run' as const, id: r.id, label: `${r.name} · ${r.current_tick} tick · ${r.id.slice(0, 8)}`,
      }))]);
    }).catch(() => { if (active) setError('Không tải được nguồn dữ liệu. Hãy tải lại trang.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  const choices = options.filter(o => o.source === source);
  const choice = choices.find(o => o.id === selected) ?? choices[0];
  const title = choice?.label ?? topics[source];
  const canAsk = source === 'memory' || !!choice;
  const live = status.mode_label === 'Live';

  const analyze = async () => {
    if (!canAsk || busy) return;
    setBusy(true);
    setReview(null);
    setError('');
    try {
      const body = source === 'run' ? { run_id: choice.id } :
        source === 'memory' ? { source } : { source, source_id: choice.id };
      const path = source === 'run' ? 'summarize-run' : 'research';
      const answer = await apiRequest<Review>(`/api/v1/ai/${path}`, { method: 'POST', body: JSON.stringify(body) });
      setReview(answer);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể phân tích dữ liệu đã chọn.');
    } finally { setBusy(false); }
  };

  return <section className="card research" aria-label="Phân tích nghiên cứu">
    <div className="row"><h3>Phân tích nghiên cứu</h3><span className="badge badge-sim">Simulation / Mô phỏng</span></div>
    <div className="row">
      {(Object.keys(topics) as Source[]).map(key =>
        <button type="button" key={key} disabled={busy} className={source === key ? 'btn btn-primary' : 'btn'}
          aria-pressed={source === key} onClick={() => { setSource(key); setSelected(''); setReview(null); setError(''); }}>
          {topics[key]}
        </button>)}
    </div>
    {loading ? <p>Đang tải dữ liệu…</p> : !canAsk ? <p>
      Chưa có dữ liệu phù hợp. <Link to={source === 'training' ? '/training' : source === 'run' ? '/simulation' : '/experiments'}>
        {source === 'training' ? 'Xem huấn luyện' : source === 'run' ? 'Mở mô phỏng' : 'Chạy thí nghiệm ABC'}
      </Link></p> : <>
      <div className="row research-source">
        {source === 'memory' ? <span>Thống kê toàn kho. Đối chiếu tối đa 200 bản ghi đã xác minh gần nhất trên máy. Chỉ gửi số tổng hợp và ngưỡng cosine.</span> :
          <select className="input" aria-label="Nguồn phân tích" value={choice.id} disabled={busy}
            onChange={e => { setSelected(e.target.value); setReview(null); setError(''); }}>
            {choices.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>}
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void analyze()}>
          {busy ? 'Đang phân tích…' : live ? 'Gửi phân tích qua API' : 'Phân tích ngay'}
        </button>
      </div>
      {live && <p>Thao tác này có thể tính phí theo nhà cung cấp. Dữ liệu đã lọc sẽ được gửi tới model {status.model}.</p>}
    </>}
    {error && <div role="alert" className="alert-error">{error}</div>}
    {review && <article className="research-answer" aria-label="Kết quả tư vấn">
      <div className="row"><strong>{review.source_label}</strong>
        <span className="badge badge-muted">{review.mode_label}{review.cache_hit && ' · Cache'}</span>
        <span>Độ không chắc chắn · {labels[review.result.uncertainty] ?? review.result.uncertainty}</span>
        {review.error_code && <span>Đã dùng quy tắc dự phòng · {review.error_code}</span>}
      </div>
      <p>{review.result.summary}</p>
      {review.checklist && <><strong>Gợi ý kiểm tra theo luật</strong>
        <ul>{review.checklist.map(item => <li key={item}>{item}</li>)}</ul></>}
      <p>Bằng chứng được viện dẫn · {review.result.evidence_ids.map(id => labels[id] ?? id).join(', ') || 'Không có'}</p>
      <div className="research-facts">
        {Object.entries(review.evidence ?? {}).map(([key, facts]) => <div key={key}>
          <strong>{labels[key] ?? key}</strong>
          <dl>{Object.entries(facts).map(([name, value]) =>
            <div key={name}><dt>{labels[name] ?? name}</dt><dd>{display(value)}</dd></div>)}</dl>
        </div>)}
      </div>
      <div className="row"><button type="button" className="btn btn-sm" onClick={() => download(review, title)}>Tải báo cáo TXT</button>
        <small>Chỉ tư vấn. Chưa áp dụng thay đổi nào.</small></div>
    </article>}
  </section>;
}
