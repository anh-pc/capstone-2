import React, { useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { useAuth } from '../hooks/useAuth';
import type { ApprovalItem, Paginated } from '../types/api';

export const ApprovalsPage: React.FC = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [items, setItems] = useState<ApprovalItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [reason, setReason] = useState('Đã rà soát tác động dịch vụ L7');
  const [pendingAction, setPendingAction] = useState<{ item: ApprovalItem; approve: boolean } | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = async () => {
    try {
      const qs = statusFilter ? `?status=${statusFilter}` : '';
      const res = await apiRequest<Paginated<ApprovalItem>>(`/api/v1/approvals${qs}`);
      setItems(res.items);
    } catch (err: any) {
      setError(err?.message || 'Không tải được hàng đợi phê duyệt');
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter]);

  const executeDecision = async () => {
    if (!pendingAction) return;
    setError('');
    setNotice('');
    const { item, approve } = pendingAction;
    try {
      const res = await apiRequest<ApprovalItem>(
        `/api/v1/approvals/${item.id}/${approve ? 'approve' : 'reject'}`,
        {
          method: 'POST',
          body: JSON.stringify({ reason }),
        },
      );
      setNotice(`Yêu cầu ${res.id.slice(0, 8)} đã chuyển sang trạng thái '${res.status}'.`);
      setPendingAction(null);
      await load();
    } catch (err: any) {
      setError(err?.message || 'Xử lý phê duyệt thất bại');
      setPendingAction(null);
    }
  };

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <h2 style={{ margin: 0 }}>Hàng đợi Phê duyệt Con người (L6 Human-in-the-Loop)</h2>
        <div className="row">
          <select className="input" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">Tất cả trạng thái</option>
            <option value="pending">Chờ duyệt (pending)</option>
            <option value="approved">Đã duyệt (approved)</option>
            <option value="rejected">Từ chối (rejected)</option>
            <option value="stale">Lỗi thời (stale)</option>
          </select>
          <button type="button" className="btn btn-sm" onClick={() => void load()}>Làm mới</button>
        </div>
      </div>

      {error && <div className="alert-error" role="alert">{error}</div>}
      {notice && <div className="alert-info">{notice}</div>}

      {isAdmin && (
        <div className="card">
          <div className="row">
            <label htmlFor="approval-reason" style={{ fontSize: 12, color: '#94a3b8' }}>Lý do duyệt / từ chối:</label>
            <input
              id="approval-reason"
              className="input"
              style={{ flex: 1 }}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </div>
        </div>
      )}

      <div className="card">
        {!items.length ? (
          <div style={{ color: '#94a3b8' }}>Không có yêu cầu phê duyệt nào.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Tài sản</th>
                  <th>Hành động</th>
                  <th>Rủi ro</th>
                  <th>Tác động dự kiến</th>
                  <th>Lý do & Bằng chứng</th>
                  <th>Trạng thái</th>
                  <th>Thao tác (Admin)</th>
                </tr>
              </thead>
              <tbody>
                {items.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <strong>{a.asset_id}</strong> (v{a.asset_version_at_request})
                    </td>
                    <td><span className="badge badge-warn">{a.action}</span></td>
                    <td>{a.risk_score.toFixed(2)}</td>
                    <td style={{ fontSize: 12 }}>
                      Giảm khả dụng: {((a.expected_impact?.availability_drop ?? 0) * 100).toFixed(0)}%
                      <br />
                      Ảnh hưởng: {(a.expected_impact?.affected_services || []).join(', ') || 'không'}
                    </td>
                    <td style={{ fontSize: 12 }}>
                      {a.reason}
                      <div style={{ color: '#94a3b8' }}>Đề xuất bởi: {a.proposer_user} ({a.proposer_source})</div>
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          a.status === 'approved'
                            ? 'badge-ok'
                            : a.status === 'pending'
                              ? 'badge-warn'
                              : 'badge-danger'
                        }`}
                      >
                        {a.status}
                      </span>
                    </td>
                    <td>
                      {isAdmin && a.status === 'pending' ? (
                        <div className="row">
                          <button
                            type="button"
                            className="btn btn-sm btn-success"
                            onClick={() => setPendingAction({ item: a, approve: true })}
                          >
                            Duyệt
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            onClick={() => setPendingAction({ item: a, approve: false })}
                          >
                            Từ chối
                          </button>
                        </div>
                      ) : (
                        <span style={{ fontSize: 11, color: '#94a3b8' }}>
                          {a.decided_by ? `${a.decided_by} (${a.decision_source || 'human'})` : '-'}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={pendingAction !== null}
        title={pendingAction?.approve ? 'Xác nhận phê duyệt hành động' : 'Xác nhận từ chối hành động'}
        message={
          pendingAction
            ? `${pendingAction.approve ? 'Phê duyệt' : 'Từ chối'} hành động ${pendingAction.item.action} trên tài sản ${pendingAction.item.asset_id}?`
            : ''
        }
        confirmLabel={pendingAction?.approve ? 'Phê duyệt' : 'Từ chối'}
        danger={!pendingAction?.approve}
        onCancel={() => setPendingAction(null)}
        onConfirm={() => void executeDecision()}
      />
    </div>
  );
};
