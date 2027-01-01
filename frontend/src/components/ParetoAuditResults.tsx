import React, { useEffect, useState } from 'react';
import { apiRequestText } from '../api/client';

interface Props {
  expId: string;
  data: any;
}

function fmt(val: unknown): string {
  if (val == null || val === '') return 'N/A';
  if (typeof val === 'number') return Number.isFinite(val) ? String(val) : 'N/A';
  return String(val);
}

export const ParetoAuditResults: React.FC<Props> = ({ expId, data }) => {
  const [svgUrls, setSvgUrls] = useState<[string | null, string | null]>([null, null]);
  const [svgErrors, setSvgErrors] = useState<[boolean, boolean]>([false, false]);

  useEffect(() => {
    if (!data || data.suite !== 'pareto_audit' || !expId) return;
    let active = true;
    const created: string[] = [];

    const loadIndex = async (idx: 0 | 1) => {
      try {
        const svgText = await apiRequestText(
          `/api/v1/experiments/${encodeURIComponent(expId)}/figure?index=${idx}`,
        );
        if (!active) return;
        const blob = new Blob([svgText], { type: 'image/svg+xml' });
        const url = URL.createObjectURL(blob);
        created.push(url);
        setSvgUrls((prev) => (idx === 0 ? [url, prev[1]] : [prev[0], url]));
        setSvgErrors((prev) => (idx === 0 ? [false, prev[1]] : [prev[0], false]));
      } catch {
        if (!active) return;
        setSvgErrors((prev) => (idx === 0 ? [true, prev[1]] : [prev[0], true]));
      }
    };

    setSvgUrls([null, null]);
    setSvgErrors([false, false]);
    void loadIndex(0);
    void loadIndex(1);

    return () => {
      active = false;
      for (const u of created) {
        URL.revokeObjectURL(u);
      }
    };
  }, [expId, data]);

  if (!data || data.suite !== 'pareto_audit') return null;

  const criteria = data.criteria_unmodified ?? {};
  const counterfactuals: any[] = Array.isArray(data.counterfactual_ceiling)
    ? data.counterfactual_ceiling
    : [];
  const paretoRows: any[] = Array.isArray(data.pareto_summary) ? data.pareto_summary : [];
  const h1 = data.hypothesis_H1_verdict ?? null;
  const availCi: number[] | null =
    data.paired_differences?.mean_availability?.bootstrap_ci95 ?? null;
  const memRows: any[] = Array.isArray(data.memory_sensitivity) ? data.memory_sensitivity : [];
  const strata: Record<string, any> = data.memory_stratum_conclusions ?? {};

  return (
    <section aria-label="Kết quả kiểm toán Pareto và trần khả dụng L7" style={{ marginBottom: 14 }}>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
        <span className="badge badge-sim">{data.mode_label || 'Simulation / Mô phỏng'}</span>
        <span style={{ fontSize: 12, color: '#94a3b8' }}>
          Chỉ train + validation · Cổng AC20 giữ nguyên: min_f1 ≥ {fmt(criteria.min_f1)} · min_availability ≥{' '}
          {fmt(criteria.min_availability)} · max_f1_drop ≤ {fmt(criteria.max_f1_drop_vs_baseline)}
        </span>
      </div>

      {counterfactuals.length > 0 && (
        <div style={{ marginBottom: 14 }}>
          <h4>Phân rã trần khả dụng L7 (counterfactual)</h4>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Counterfactual</th>
                  <th>Mô tả</th>
                  <th>F1</th>
                  <th>Availability</th>
                  <th>Miss</th>
                  <th>Portal cap</th>
                  <th>CoreAPI cap</th>
                  <th>Đạt AC20</th>
                </tr>
              </thead>
              <tbody>
                {counterfactuals.map((cf) => {
                  const svcs = cf.l7_availability_causes?.services ?? {};
                  return (
                    <tr key={cf.id}>
                      <td><code>{cf.id}</code></td>
                      <td style={{ fontSize: 12 }}>{cf.description}</td>
                      <td>
                        {cf.f1 != null ? fmt(cf.f1) : (
                          <>N/A{cf.f1_missing_reason ? ` (${cf.f1_missing_reason})` : ''}</>
                        )}
                      </td>
                      <td>{fmt(cf.mean_availability)}</td>
                      <td>{fmt(cf.miss_rate)}</td>
                      <td>{fmt(svcs.portal?.mean_capacity)}</td>
                      <td>{fmt(svcs.core_api?.mean_capacity)}</td>
                      <td>
                        <span className={`badge ${cf.gate_passed ? 'badge-ok' : 'badge-danger'}`}>
                          {cf.gate_passed ? 'Đạt' : 'Chưa đạt'}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {paretoRows.length > 0 && (
        <div style={{ marginBottom: 14 }}>
          <h4>Validation Pareto ghép cặp</h4>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Ứng viên</th>
                  <th>F1 TB ± Std (hợp lệ)</th>
                  <th>Availability TB ± Std</th>
                  <th>Miss Rate</th>
                  <th>FPR</th>
                  <th>Đạt AC20</th>
                  <th>Seed thiếu F1</th>
                </tr>
              </thead>
              <tbody>
                {paretoRows.map((r) => (
                  <tr key={r.candidate}>
                    <td><strong>{r.candidate}</strong></td>
                    <td>
                      {r.f1_mean != null ? `${r.f1_mean} ± ${fmt(r.f1_std)}` : 'N/A'} ({fmt(r.f1_valid)}/
                      {fmt(r.seeds_count)})
                    </td>
                    <td>
                      {r.availability_mean != null
                        ? `${r.availability_mean} ± ${fmt(r.availability_std)}`
                        : 'N/A'}
                    </td>
                    <td>{fmt(r.miss_rate_mean)}</td>
                    <td>{fmt(r.fpr_mean)}</td>
                    <td>
                      {fmt(r.gate_passed_count)}/{fmt(r.seeds_count)}
                    </td>
                    <td style={{ fontSize: 12 }}>
                      {Array.isArray(r.f1_missing_seeds) && r.f1_missing_seeds.length > 0
                        ? r.f1_missing_seeds.join(', ')
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {h1 && (
        <div className="card" style={{ marginBottom: 14, borderColor: '#38bdf8' }}>
          <h4 style={{ marginTop: 0 }}>Giả thuyết H1 (ppo_warm_recover_H1 trừ ppo_warm_rank)</h4>
          <div style={{ fontSize: 13 }}>
            ΔAvailability: <strong>{fmt(h1.availability_delta_mean)}</strong>
            {Array.isArray(availCi) && availCi.length === 2
              ? ` (CI 95%: [${availCi[0]}, ${availCi[1]}])`
              : ''}{' '}
            · ΔF1: <strong>{fmt(h1.f1_delta_mean)}</strong> · Đạt AC20:{' '}
            <strong>
              {fmt(h1.gate_passed_seeds)}/{fmt(h1.total_seeds)}
            </strong>{' '}
            · Kết luận: <code>{fmt(h1.outcome)}</code>
          </div>
        </div>
      )}

      {memRows.length > 0 && (
        <div style={{ marginBottom: 14 }}>
          <h4>Bộ nhớ 3 tỷ lệ (tách bạch truy xuất / đổi đề xuất / kết quả episode)</h4>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>top_k</th>
                  <th>min_similarity</th>
                  <th>Retrieved</th>
                  <th>Action Changed</th>
                  <th>Outcome Improved</th>
                  <th>Outcome Degraded</th>
                  <th>False Alarm</th>
                  <th>Disruption+</th>
                </tr>
              </thead>
              <tbody>
                {memRows.map((m, idx) => (
                  <tr key={`${m.top_k}-${m.min_similarity}-${idx}`}>
                    <td>{fmt(m.top_k)}</td>
                    <td>{fmt(m.min_similarity)}</td>
                    <td>{fmt(m.retrieved_rate)}</td>
                    <td>{fmt(m.action_changed_rate)}</td>
                    <td>{fmt(m.outcome_improved_rate)}</td>
                    <td>{fmt(m.outcome_degraded_rate)}</td>
                    <td>{fmt(m.false_alarm_introduced)}</td>
                    <td>{fmt(m.disruption_escalated)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {Object.keys(strata).length > 0 && (
            <ul style={{ fontSize: 12, marginTop: 8 }}>
              {Object.entries(strata).map(([key, st]) => (
                <li key={key}>
                  <code>{key}</code>:{' '}
                  {st.ticks != null
                    ? `retrieved=${fmt(st.retrieved_rate)} (${st.hits ?? 0}/${st.ticks}), action_changed=${fmt(st.action_changed_rate)} (${st.changed ?? 0}/${st.ticks})`
                    : fmt(st.status)}
                  {st.conclusion ? ` — ${st.conclusion}` : ''}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="grid-2" style={{ marginBottom: 12 }}>
        <div className="card" style={{ marginBottom: 0 }}>
          <h4 style={{ marginTop: 0 }}>Biểu đồ Pareto validation</h4>
          {svgErrors[0] ? (
            <div style={{ fontSize: 12, color: '#f87171' }}>Không tải được biểu đồ</div>
          ) : svgUrls[0] ? (
            <img
              src={svgUrls[0]}
              alt="Biểu đồ Pareto validation"
              style={{ width: '100%', height: 'auto', display: 'block' }}
            />
          ) : (
            <div style={{ fontSize: 12, color: '#94a3b8' }}>Đang tải biểu đồ...</div>
          )}
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <h4 style={{ marginTop: 0 }}>Đường cong ngưỡng bộ nhớ</h4>
          {svgErrors[1] ? (
            <div style={{ fontSize: 12, color: '#f87171' }}>Không tải được biểu đồ</div>
          ) : svgUrls[1] ? (
            <img
              src={svgUrls[1]}
              alt="Đường cong ngưỡng bộ nhớ"
              style={{ width: '100%', height: 'auto', display: 'block' }}
            />
          ) : (
            <div style={{ fontSize: 12, color: '#94a3b8' }}>Đang tải biểu đồ...</div>
          )}
        </div>
      </div>
    </section>
  );
};
