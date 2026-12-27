import { strategyLabel } from '../blueStrategies';
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiRequest, downloadTextFile } from '../api/client';
import type { ApprovalItem, Paginated, ReadyStatus, RunItem } from '../types/api';

export const OverviewPage: React.FC = () => {
  const [ready, setReady] = useState<ReadyStatus | null>(null);
  const [runs, setRuns] = useState<RunItem[]>([]);
  const [pendingApprovals, setPendingApprovals] = useState<ApprovalItem[]>([]);
  const [layersCount, setLayersCount] = useState<number>(8);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const [rReady, rRuns, rApp, rLayers] = await Promise.all([
        apiRequest<ReadyStatus>('/ready'),
        apiRequest<Paginated<RunItem>>('/api/v1/runs?page=1&page_size=5'),
        apiRequest<Paginated<ApprovalItem>>('/api/v1/approvals?status=pending&page=1&page_size=5'),
        apiRequest<{ layers: any[] }>('/api/v1/layers'),
      ]);
      setReady(rReady);
      setRuns(rRuns.items);
      setPendingApprovals(rApp.items);
      setLayersCount(rLayers.layers.length);
    } catch (err: any) {
      setError(err?.message || 'Không thể tải dữ liệu tổng quan');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading) return <div className="card">Đang tải tổng quan hệ thống...</div>;

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <h2 style={{ margin: 0 }}>Tổng quan vận hành SOC (Simulation)</h2>
        <div className="row">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void downloadTextFile('/api/v1/exports/report.md', 'cyberimmune_report.md')}
          >
            Xuất báo cáo Markdown
          </button>
          <button type="button" className="btn btn-sm" onClick={() => void load()}>
            Làm mới
          </button>
        </div>
      </div>

      {error && <div className="alert-error">{error}</div>}
      {ready?.data_warnings && ready.data_warnings.length > 0 && (
        <div className="alert-info" role="status">
          <strong>Cảnh báo vận hành (Simulation):</strong> {ready.data_warnings.join(' • ')}
        </div>
      )}

      <div className="grid-4" style={{ marginBottom: 14 }}>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Trạng thái Backend & CSDL</div>
          <div className="kpi-value" style={{ color: ready?.ready ? '#4ade80' : '#f87171' }}>
            {ready?.ready ? 'Sẵn sàng' : 'Lỗi'}
          </div>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>
            DB: {ready?.database || 'N/A'}
            {ready?.storage
              ? ` • Lưu trữ: ${ready.storage.checkpoints_dir_ok && ready.storage.experiments_dir_ok ? 'OK' : 'Cảnh báo'}`
              : ''}
          </div>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Chính sách PPO (Blue)</div>
          <div className="kpi-value" style={{ fontSize: 16 }}>
            {ready?.model_status || 'Chưa huấn luyện'}
          </div>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>
            {ready?.gate_state
              ? `AC20: ${ready.gate_state.validated_candidates} đạt / ${ready.gate_state.rejected_candidates} bị chặn`
              : 'Baseline luật tĩnh luôn khả dụng'}
          </div>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Trạng thái API AI</div>
          <div className="kpi-value" style={{ fontSize: 18 }}>
            <span
              className={`badge ${
                ready?.ai_status?.mode_label === 'Live'
                  ? 'badge-ok'
                  : ready?.ai_status?.mode_label === 'Mock'
                    ? 'badge-sim'
                    : 'badge-muted'
              }`}
            >
              {ready?.ai_status?.mode_label || 'Offline'}
            </span>
          </div>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>
            Hạn mức hôm nay: {ready?.ai_status?.requests_used_today ?? 0}/
            {ready?.ai_status?.daily_request_limit ?? 0}
          </div>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Phê duyệt đang chờ / Layer</div>
          <div className="kpi-value" style={{ color: pendingApprovals.length ? '#fbbf24' : '#4ade80' }}>
            {pendingApprovals.length} chờ duyệt
          </div>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>{layersCount} System Layers đang giám sát</div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
            <h3 style={{ margin: 0 }}>Phiên mô phỏng gần đây</h3>
            <Link to="/simulation">Mở Mô phỏng →</Link>
          </div>
          {!runs.length ? (
            <div style={{ color: '#94a3b8' }}>Chưa có dữ liệu phiên mô phỏng nào.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Tên phiên</th>
                    <th>Chiến lược Blue</th>
                    <th>Trạng thái</th>
                    <th>Seed</th>
                    <th>Tick</th>
                    <th>Availability TB</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.id}>
                      <td>{r.name}</td>
                      <td>{strategyLabel(r.config_snapshot)}</td>
                      <td>
                        <span className="badge badge-sim">{r.status}</span>
                      </td>
                      <td>{r.seed}</td>
                      <td>
                        {r.current_tick}/{r.max_ticks}
                      </td>
                      <td>{r.summary_metrics?.mean_availability ?? 'N/A'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
            <h3 style={{ margin: 0 }}>Yêu cầu phê duyệt đang chờ</h3>
            <Link to="/approvals">Quản lý Phê duyệt →</Link>
          </div>
          {!pendingApprovals.length ? (
            <div style={{ color: '#94a3b8' }}>Không có yêu cầu nào đang chờ phê duyệt.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Tài sản</th>
                    <th>Hành động</th>
                    <th>Rủi ro</th>
                    <th>Nguồn đề xuất</th>
                  </tr>
                </thead>
                <tbody>
                  {pendingApprovals.map((a) => (
                    <tr key={a.id}>
                      <td>{a.asset_id}</td>
                      <td>
                        <span className="badge badge-warn">{a.action}</span>
                      </td>
                      <td>{a.risk_score.toFixed(2)}</td>
                      <td>{a.proposer_source}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
