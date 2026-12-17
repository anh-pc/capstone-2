import React, { useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import type { Paginated } from '../types/api';

export const AuditPage: React.FC = () => {
  const [items, setItems] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [error, setError] = useState('');

  const load = async () => {
    setError('');
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: '25' });
      if (search.trim()) qs.set('search', search.trim());
      const res = await apiRequest<Paginated<any>>(`/api/v1/audit?${qs.toString()}`);
      setItems(res.items);
      setTotal(res.total);
    } catch (err: any) {
      setError(err?.message || 'Không tải được nhật ký kiểm toán');
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page]);

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <h2 style={{ margin: 0 }}>Nhật ký Kiểm toán Bất biến (Audit Log • L8)</h2>
        <div className="row">
          <input
            className="input"
            placeholder="Tìm theo lý do..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <button type="button" className="btn btn-sm btn-primary" onClick={() => { setPage(1); void load(); }}>
            Tìm kiếm
          </button>
        </div>
      </div>

      {error && <div className="alert-error">{error}</div>}

      <div className="card">
        <div style={{ fontSize: 12, color: '#94a3b8', marginBottom: 8 }}>Tổng số bản ghi: {total}</div>
        {!items.length ? (
          <div style={{ color: '#94a3b8' }}>Không có bản ghi nhật ký phù hợp.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Thời gian (UTC)</th>
                  <th>Actor</th>
                  <th>Hành động</th>
                  <th>Tài nguyên</th>
                  <th>Nguồn</th>
                  <th>Lý do</th>
                  <th>Trace ID</th>
                </tr>
              </thead>
              <tbody>
                {items.map((a) => (
                  <tr key={a.id}>
                    <td style={{ fontSize: 11 }}>{a.created_at.slice(0, 19)}</td>
                    <td><strong>{a.actor}</strong></td>
                    <td><code>{a.action_type}</code></td>
                    <td style={{ fontSize: 12 }}>{a.resource_type}:{a.resource_id.slice(0, 12)}</td>
                    <td><span className="badge badge-muted">{a.decision_source}</span></td>
                    <td style={{ fontSize: 12 }}>{a.reason}</td>
                    <td><code style={{ fontSize: 11 }}>{a.trace_id.slice(0, 10)}</code></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="row" style={{ justifyContent: 'flex-end', marginTop: 10 }}>
          <button type="button" className="btn btn-sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
            ← Trước
          </button>
          <span style={{ fontSize: 12 }}>Trang {page}</span>
          <button type="button" className="btn btn-sm" disabled={page * 25 >= total} onClick={() => setPage((p) => p + 1)}>
            Sau →
          </button>
        </div>
      </div>
    </div>
  );
};
