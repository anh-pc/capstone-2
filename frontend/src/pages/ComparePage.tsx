import React, { useEffect, useState } from 'react';
import { apiRequest, downloadTextFile } from '../api/client';
import { strategyLabel } from '../blueStrategies';
import type { Paginated, RunItem } from '../types/api';

export const ComparePage: React.FC = () => {
  const [runs, setRuns] = useState<RunItem[]>([]);
  const [runA, setRunA] = useState('');
  const [runB, setRunB] = useState('');
  const [comparison, setComparison] = useState<any>(null);
  const [svgMarkup, setSvgMarkup] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    apiRequest<Paginated<RunItem>>('/api/v1/runs?page=1&page_size=30')
      .then((res) => {
        setRuns(res.items);
        if (res.items.length >= 2) {
          setRunA(res.items[0].id);
          setRunB(res.items[1].id);
        } else if (res.items.length === 1) {
          setRunA(res.items[0].id);
          setRunB(res.items[0].id);
        }
      })
      .catch((err: any) => setError(err?.message || 'Không tải được danh sách run'));
  }, []);

  const handleCompare = async () => {
    if (!runA || !runB) return;
    setError('');
    try {
      const [cmp, svg] = await Promise.all([
        apiRequest(`/api/v1/runs/compare?run_a=${runA}&run_b=${runB}`),
        apiRequest<string>(`/api/v1/runs/compare.svg?run_a=${runA}&run_b=${runB}`),
      ]);
      setComparison(cmp);
      setSvgMarkup(svg);
    } catch (err: any) {
      setError(err?.message || 'So sánh hai run thất bại');
    }
  };

  return (
    <div>
      <h2 style={{ marginTop: 0 }}>Đối chiếu hai phiên mô phỏng & Xuất hình SVG luận án (AC42)</h2>
      {error && <div className="alert-error">{error}</div>}

      <div className="card">
        <div className="row">
          <select className="input" value={runA} onChange={(e) => setRunA(e.target.value)}>
            <option value="">Chọn Run A...</option>
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                A: {r.name} ({strategyLabel(r.config_snapshot)}, seed={r.seed})
              </option>
            ))}
          </select>
          <select className="input" value={runB} onChange={(e) => setRunB(e.target.value)}>
            <option value="">Chọn Run B...</option>
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                B: {r.name} ({strategyLabel(r.config_snapshot)}, seed={r.seed})
              </option>
            ))}
          </select>
          <button type="button" className="btn btn-primary" disabled={!runA || !runB} onClick={() => void handleCompare()}>
            So sánh hai Run
          </button>
          {runA && runB && (
            <button
              type="button"
              className="btn"
              onClick={() => void downloadTextFile(`/api/v1/runs/compare.svg?run_a=${runA}&run_b=${runB}`, 'compare_runs.svg')}
            >
              Tải hình SVG
            </button>
          )}
        </div>
      </div>

      {comparison && (
        <div className="grid-2">
          <div className="card">
            <h3>Khác biệt cấu hình Layer & Model</h3>
            <pre className="code-block">
              {JSON.stringify(
                {
                  strategy_diff: comparison.strategy_diff,
                  layer_config_diff: comparison.layer_config_diff,
                  model_config_diff: comparison.model_config_diff,
                },
                null,
                2,
              )}
            </pre>
          </div>
          <div className="card">
            <h3>Biểu đồ so sánh cùng thang đo (SVG)</h3>
            <div dangerouslySetInnerHTML={{ __html: svgMarkup }} />
          </div>
        </div>
      )}
    </div>
  );
};
