import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Background,
  Controls,
  MarkerType,
  ReactFlow,
  type Edge,
  type Node,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { apiRequest } from '../api/client';

type ViewLayer = 'L2' | 'L3' | 'L7';

interface TopologyData {
  mode_label: string;
  simulation_disclaimer: string;
  config_version: number;
  config_sha256: string;
  domain_name: string;
  zones: Array<{ id: string; name: string; vlan_id: number; cidr: string; description: string }>;
  assets: Array<{
    id: string;
    name: string;
    zone_id: string;
    ip: string;
    asset_type: string;
    criticality: string;
    version: number;
    health: number;
    status: string;
    anomaly_score: number;
    dependencies: { depended_by: string[]; depends_on: string[] };
  }>;
  l3_links: Array<{ source: string; target: string; protocol: string; allowed: boolean; direction: string }>;
  l7_services: Array<{
    id: string;
    name: string;
    entry_asset_id: string;
    weight: number;
    dependencies: Array<{ source: string; target: string }>;
  }>;
  availability: {
    availability: number;
    services: Record<string, { service_id: string; name: string; status: string; capacity: number; reasons: string[] }>;
  };
}

const ZONE_X: Record<string, number> = {
  user: 40,
  app: 290,
  data: 560,
  monitoring: 810,
};

const STATUS_COLOR: Record<string, string> = {
  healthy: '#22c55e',
  flagged: '#f59e0b',
  restricted: '#eab308',
  degraded: '#f97316',
  isolated: '#ef4444',
};

export const TopologyPage: React.FC = () => {
  const [positions, setPositions] = useState<Record<string, { x: number; y: number }>>({});
  const [view, setView] = useState<ViewLayer>('L7');
  const [data, setData] = useState<TopologyData | null>(null);
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null);
  const [simulatedOutage, setSimulatedOutage] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadTopology = useCallback(async (isolatedIds: string[]) => {
    setLoading(true);
    setError('');
    try {
      const qs = isolatedIds.map((id) => `simulate_isolated=${encodeURIComponent(id)}`).join('&');
      const res = await apiRequest<TopologyData>(`/api/v1/topology${qs ? `?${qs}` : ''}`);
      setData(res);
    } catch (err: any) {
      setError(err?.message || 'Không thể tải bản đồ mạng');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadTopology(simulatedOutage);
  }, [loadTopology, simulatedOutage]);

  const { nodes, edges } = useMemo(() => {
    if (!data) return { nodes: [] as Node[], edges: [] as Edge[] };

    const zoneIndexCount: Record<string, number> = {};
    const zoneById = Object.fromEntries(data.zones.map((z) => [z.id, z]));

    const builtNodes: Node[] = data.assets.map((a) => {
      const idx = zoneIndexCount[a.zone_id] ?? 0;
      zoneIndexCount[a.zone_id] = idx + 1;
      const z = zoneById[a.zone_id];
      const borderColor = STATUS_COLOR[a.status] || '#38bdf8';
      const isSelected = selectedAssetId === a.id;

      const subLine =
        view === 'L2'
          ? `VLAN ${z?.vlan_id ?? '?'} • ${z?.name ?? a.zone_id}`
          : view === 'L3'
            ? `${a.ip} (${z?.cidr ?? ''})`
            : `Health ${(a.health * 100).toFixed(0)}% • ${a.status}`;

      return {
        id: a.id,
        position: positions[a.id] ?? { x: (ZONE_X[a.zone_id] ?? 100) + (idx % 2) * 15, y: 40 + idx * 125 },
        data: {
          label: (
            <div style={{ textAlign: 'left', fontSize: 12 }}>
              <div style={{ fontWeight: 700, color: '#f8fafc' }}>
                {a.id} {a.criticality === 'critical' ? '★' : ''}
              </div>
              <div style={{ color: '#94a3b8', fontSize: 11 }}>{subLine}</div>
            </div>
          ),
        },
        style: {
          background: isSelected ? '#1e3a5f' : '#0f172a',
          border: `2px solid ${borderColor}`,
          borderRadius: 8,
          padding: 8,
          width: 195,
          color: '#f8fafc',
        },
      };
    });

    const builtEdges: Edge[] = [];
    if (view === 'L3') {
      data.l3_links.forEach((lnk, i) => {
        builtEdges.push({
          id: `l3-${i}`,
          source: lnk.source,
          target: lnk.target,
          label: lnk.protocol,
          animated: lnk.allowed,
          style: { stroke: lnk.allowed ? '#38bdf8' : '#ef4444', strokeWidth: 1.8 },
          labelStyle: { fill: '#cbd5e1', fontSize: 10 },
          markerEnd: { type: MarkerType.ArrowClosed, color: '#38bdf8' },
        });
      });
    } else if (view === 'L7') {
      data.l7_services.forEach((svc) => {
        svc.dependencies.forEach((dep, i) => {
          builtEdges.push({
            id: `l7-${svc.id}-${i}`,
            source: dep.source,
            target: dep.target,
            label: svc.id,
            animated: true,
            style: { stroke: '#a855f7', strokeWidth: 2 },
            labelStyle: { fill: '#e9d5ff', fontSize: 10 },
            markerEnd: { type: MarkerType.ArrowClosed, color: '#a855f7' },
          });
        });
      });
    } else {
      // L2 logical VLAN grouping edges between nodes in same zone
      data.zones.forEach((z) => {
        const members = data.assets.filter((a) => a.zone_id === z.id);
        for (let i = 0; i < members.length - 1; i++) {
          builtEdges.push({
            id: `l2-${z.id}-${i}`,
            source: members[i].id,
            target: members[i + 1].id,
            label: `VLAN ${z.vlan_id}`,
            style: { stroke: '#22c55e', strokeDasharray: '4 4' },
            labelStyle: { fill: '#86efac', fontSize: 10 },
          });
        }
      });
    }

    return { nodes: builtNodes, edges: builtEdges };
  }, [data, view, selectedAssetId, positions]);

  const selectedAsset = data?.assets.find((a) => a.id === selectedAssetId) || null;

  const toggleOutage = (id: string) => {
    setSimulatedOutage((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
        <div>
          <h2 style={{ margin: 0 }}>Bản đồ mạng tương tác (React Flow • Network Layers)</h2>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>
            {data?.simulation_disclaimer || 'Chỉ mô phỏng topology logic, không xử lý frame hay gói tin thật.'}
          </div>
        </div>
        <div className="row">
          {(['L2', 'L3', 'L7'] as ViewLayer[]).map((v) => (
            <button
              key={v}
              type="button"
              className={`btn btn-sm ${view === v ? 'btn-primary' : ''}`}
              onClick={() => setView(v)}
            >
              Góc nhìn {v}
            </button>
          ))}
          <button type="button" className="btn btn-sm" disabled={!Object.keys(positions).length}
            onClick={() => setPositions({})}>Đặt lại bố cục</button>
          {simulatedOutage.length > 0 && (
            <button type="button" className="btn btn-sm btn-success" onClick={() => setSimulatedOutage([])}>
              Khôi phục giả lập ({simulatedOutage.length})
            </button>
          )}
        </div>
      </div>

      {error && <div className="alert-error">{error}</div>}

      <div className="grid-3" style={{ marginBottom: 12 }}>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Phiên bản Topology</div>
          <div className="kpi-value" style={{ fontSize: 18 }}>
            v{data?.config_version ?? '-'} • {data?.domain_name ?? ''}
          </div>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Độ khả dụng dịch vụ L7 (NetworkX)</div>
          <div
            className="kpi-value"
            style={{ color: (data?.availability.availability ?? 1) >= 0.8 ? '#4ade80' : '#f87171' }}
          >
            {data ? `${(data.availability.availability * 100).toFixed(1)}%` : '...'}
          </div>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="kpi-label">Chú giải (Legend)</div>
          <div className="row" style={{ fontSize: 11, marginTop: 4 }}>
            <span className="badge badge-ok">Khỏe mạnh</span>
            <span className="badge badge-warn">Hạn chế / Cờ</span>
            <span className="badge badge-danger">Cô lập</span>
            <span className="badge badge-sim">★ Trọng yếu</span>
          </div>
        </div>
      </div>

      <div className="grid-2-1">
        <div className="card" style={{ height: 430, padding: 0, overflow: 'hidden' }}>
          {loading && !data ? (
            <div style={{ padding: 16 }}>Đang tải đồ thị topology...</div>
          ) : (
            <ReactFlow
              nodes={nodes}
              onNodesChange={changes => {
                const moves = changes.filter(c => c.type === 'position' && c.position);
                if (moves.length) setPositions(old => {
                  const next = { ...old };
                  for (const c of moves) if (c.type === 'position' && c.position) next[c.id] = c.position;
                  return next;
                });
              }}
              edges={edges}
              fitView
              onNodeClick={(_ev, node) => setSelectedAssetId(node.id)}
            >
              <Background color="#1e293b" gap={18} />
              <Controls />
            </ReactFlow>
          )}
        </div>

        <div className="card">
          <h3>Chi tiết tài sản & Dịch vụ L7</h3>
          {selectedAsset ? (
            <div style={{ fontSize: 13 }}>
              <p style={{ margin: '4px 0' }}>
                <strong>{selectedAsset.name}</strong> (<code>{selectedAsset.id}</code>)
              </p>
              <p style={{ margin: '4px 0', color: '#94a3b8' }}>
                IP: {selectedAsset.ip} • Zone: {selectedAsset.zone_id} • Trọng yếu:{' '}
                <strong>{selectedAsset.criticality}</strong>
              </p>
              <p style={{ margin: '4px 0' }}>
                Trạng thái: <span className="badge badge-sim">{selectedAsset.status}</span> • Health:{' '}
                {(selectedAsset.health * 100).toFixed(0)}%
              </p>
              <p style={{ margin: '6px 0', fontSize: 12 }}>
                Phụ thuộc vào: <code>{selectedAsset.dependencies.depends_on.join(', ') || 'không'}</code>
                <br />
                Được phụ thuộc bởi: <code>{selectedAsset.dependencies.depended_by.join(', ') || 'không'}</code>
              </p>
              <button
                type="button"
                className="btn btn-sm btn-danger"
                onClick={() => toggleOutage(selectedAsset.id)}
              >
                {simulatedOutage.includes(selectedAsset.id)
                  ? 'Khôi phục nút này'
                  : 'Thử mất kết nối giả lập'}
              </button>
            </div>
          ) : (
            <div style={{ color: '#94a3b8', fontSize: 12 }}>
              Nhấn vào một nút trên đồ thị để xem quan hệ phụ thuộc và kiểm thử mất kết nối giả lập.
            </div>
          )}

          <hr style={{ borderColor: '#1e293b', margin: '12px 0' }} />
          <h3 style={{ fontSize: 14 }}>Sức khỏe dịch vụ L7</h3>
          {data &&
            Object.values(data.availability.services).map((svc) => (
              <div
                key={svc.service_id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  padding: '5px 0',
                  borderBottom: '1px solid #1e293b',
                  fontSize: 12,
                }}
              >
                <div>
                  <strong>{svc.name}</strong>
                  {svc.reasons.length > 0 && (
                    <div style={{ color: '#f87171', fontSize: 11 }}>{svc.reasons.join(', ')}</div>
                  )}
                </div>
                <span
                  className={`badge ${
                    svc.status === 'up' ? 'badge-ok' : svc.status === 'degraded' ? 'badge-warn' : 'badge-danger'
                  }`}
                >
                  {svc.status} ({(svc.capacity * 100).toFixed(0)}%)
                </span>
              </div>
            ))}
        </div>
      </div>

      {data && (() => {
        const dbDeps = data.l7_services.filter(
          (s) => s.entry_asset_id === 'db-01' || s.dependencies.some((d) => d.source === 'db-01' || d.target === 'db-01'),
        );
        const dbWeightPct = Math.round(dbDeps.reduce((acc, s) => acc + s.weight, 0) * 100);
        const dbServiceLabels = dbDeps.map((s) => `${s.name} (${Math.round(s.weight * 100)}%)`).join(' + ') || 'không có';
        return (
        <div className="card" style={{ marginTop: 12 }}>
          <h3 style={{ marginTop: 0 }}>Phân rã trần khả dụng dịch vụ L7 (Simulation / Mô phỏng · {data.domain_name})</h3>
          <p style={{ fontSize: 12, color: '#94a3b8', marginTop: 0 }}>
            Chỉ số khả dụng L7 là tổng trọng số sức chứa các dịch vụ phụ thuộc trong đồ thị NetworkX logic (không phải đo
            lưu lượng gói tin thật). Trong topology hiện hành (<code>{data.domain_name}</code>), tài sản trọng yếu{' '}
            <code>db-01</code> ảnh hưởng trực tiếp tới <strong>{dbServiceLabels}</strong> — chiếm{' '}
            <strong>{dbWeightPct}%</strong> tổng trọng số L7 (so với 80% ở bản ghép chặt <code>cyberimmune-sim-v1</code> khi{' '}
            <code>core_api</code> chưa tách khỏi <code>db-01</code> theo P1).
          </p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Dịch vụ L7</th>
                  <th>Trọng số</th>
                  <th>Điểm vào</th>
                  <th>Chuỗi phụ thuộc logic</th>
                  <th>Trạng thái hiện tại</th>
                  <th>Nguyên nhân suy giảm</th>
                </tr>
              </thead>
              <tbody>
                {data.l7_services.map((svcDef) => {
                  const runtimeSvc = data.availability.services[svcDef.id];
                  const deps = svcDef.dependencies.map((d) => `${d.source}→${d.target}`).join(', ') || 'không';
                  return (
                    <tr key={svcDef.id}>
                      <td>
                        <strong>{svcDef.name}</strong> (<code>{svcDef.id}</code>)
                      </td>
                      <td>{(svcDef.weight * 100).toFixed(0)}%</td>
                      <td><code>{svcDef.entry_asset_id}</code></td>
                      <td style={{ fontSize: 12 }}><code>{deps}</code></td>
                      <td>
                        {runtimeSvc ? (
                          <span
                            className={`badge ${
                              runtimeSvc.status === 'up'
                                ? 'badge-ok'
                                : runtimeSvc.status === 'degraded'
                                  ? 'badge-warn'
                                  : 'badge-danger'
                            }`}
                          >
                            {runtimeSvc.status} ({(runtimeSvc.capacity * 100).toFixed(0)}%)
                          </span>
                        ) : (
                          'N/A'
                        )}
                      </td>
                      <td style={{ fontSize: 12, color: '#f87171' }}>
                        {runtimeSvc?.reasons?.length ? runtimeSvc.reasons.join(', ') : '—'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
        );
      })()}
    </div>
  );
};
