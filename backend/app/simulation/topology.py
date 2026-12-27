from __future__ import annotations

import ipaddress
from typing import Any

import networkx as nx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.enums import Criticality


class ZoneConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, description="Mã định danh vùng mạng logic")
    name: str = Field(min_length=1, max_length=128, description="Tên hiển thị vùng mạng")
    vlan_id: int = Field(ge=1, le=4094, description="VLAN ID logic (1–4094)")
    cidr: str = Field(min_length=7, max_length=64, description="Dải mạng subnet CIDR hợp lệ")
    description: str = Field(default="", max_length=500, description="Mô tả vùng mạng mô phỏng")


class AssetConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, description="Mã định danh tài sản giả lập")
    name: str = Field(min_length=1, max_length=128, description="Tên hiển thị tài sản")
    zone_id: str = Field(min_length=1, max_length=64, description="Vùng mạng chứa tài sản")
    ip: str = Field(min_length=7, max_length=64, description="Địa chỉ IPv4 thuộc subnet của vùng")
    asset_type: str = Field(min_length=1, max_length=64, description="Loại tài sản giả lập")
    criticality: Criticality = Field(description="Mức độ trọng yếu (low/medium/high/critical)")
    version: int = Field(default=1, ge=1, description="Phiên bản trạng thái tài sản")


class L3LinkConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=64, description="Tài sản nguồn")
    target: str = Field(min_length=1, max_length=64, description="Tài sản đích")
    protocol: str = Field(default="https", min_length=1, max_length=32, description="Giao thức logic")
    allowed: bool = Field(default=True, description="Cho phép kết nối ở tầng L3 logic")
    direction: str = Field(default="egress", min_length=1, max_length=32, description="Hướng luồng logic")


class L7DependencyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=64, description="Nút dịch vụ phụ thuộc")
    target: str = Field(min_length=1, max_length=64, description="Nút dịch vụ được phụ thuộc")


class L7ServiceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, description="Mã dịch vụ L7 mô phỏng")
    name: str = Field(min_length=1, max_length=128, description="Tên dịch vụ L7")
    entry_asset_id: str = Field(min_length=1, max_length=64, description="Tài sản điểm vào của dịch vụ")
    weight: float = Field(gt=0.0, le=1.0, description="Trọng số tính độ khả dụng dịch vụ")
    dependencies: list[L7DependencyConfig] = Field(default_factory=list, description="Danh sách phụ thuộc L7")


class NetworkTopologyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain_name: str = Field(
        default="cyberimmune-sim-v1",
        min_length=1,
        max_length=128,
        description="Tên miền topology logic (chỉ mô phỏng)",
    )
    zones: list[ZoneConfig] = Field(min_length=1, description="Danh sách vùng mạng / VLAN logic")
    assets: list[AssetConfig] = Field(min_length=1, max_length=8, description="Danh sách tài sản giả lập (tối đa 8)")
    l3_links: list[L3LinkConfig] = Field(default_factory=list, description="Quan hệ kết nối L3 cho phép")
    l7_services: list[L7ServiceConfig] = Field(min_length=1, description="Định nghĩa dịch vụ và phụ thuộc L7")

    @model_validator(mode="after")
    def validate_network_invariants(self) -> NetworkTopologyConfig:
        errors: list[str] = []

        zone_map: dict[str, ZoneConfig] = {}
        zone_networks: dict[str, ipaddress.IPv4Network] = {}
        seen_vlans: set[int] = set()

        for z in self.zones:
            if z.id in zone_map:
                errors.append(f"Trùng zone_id: {z.id}")
            zone_map[z.id] = z
            if z.vlan_id in seen_vlans:
                errors.append(f"Trùng VLAN ID {z.vlan_id} trong cùng miền")
            seen_vlans.add(z.vlan_id)
            try:
                net = ipaddress.IPv4Network(z.cidr, strict=True)
                zone_networks[z.id] = net
            except ValueError as exc:
                errors.append(f"CIDR không hợp lệ cho vùng {z.id} ({z.cidr}): {exc}")

        zone_ids = list(zone_networks.keys())
        for i in range(len(zone_ids)):
            for j in range(i + 1, len(zone_ids)):
                z1, z2 = zone_ids[i], zone_ids[j]
                if zone_networks[z1].overlaps(zone_networks[z2]):
                    errors.append(
                        f"Subnet chồng lấn trong cùng miền giữa {z1} ({zone_networks[z1]}) và {z2} ({zone_networks[z2]})"
                    )

        asset_map: dict[str, AssetConfig] = {}
        seen_ips: set[str] = set()
        for a in self.assets:
            if a.id in asset_map:
                errors.append(f"Trùng asset_id: {a.id}")
            asset_map[a.id] = a
            if a.zone_id not in zone_map:
                errors.append(f"Tài sản {a.id} trỏ tới zone không tồn tại: {a.zone_id}")
                continue
            try:
                ip_obj = ipaddress.IPv4Address(a.ip)
                if a.zone_id in zone_networks and ip_obj not in zone_networks[a.zone_id]:
                    errors.append(
                        f"IP {a.ip} của {a.id} không nằm trong subnet {zone_networks[a.zone_id]} của vùng {a.zone_id}"
                    )
                if a.ip in seen_ips:
                    errors.append(f"Trùng địa chỉ IP {a.ip}")
                seen_ips.add(a.ip)
            except ValueError as exc:
                errors.append(f"IP không hợp lệ cho tài sản {a.id} ({a.ip}): {exc}")

        for link in self.l3_links:
            if link.source not in asset_map:
                errors.append(f"Liên kết L3 trỏ tới node nguồn không tồn tại: {link.source}")
            if link.target not in asset_map:
                errors.append(f"Liên kết L3 trỏ tới node đích không tồn tại: {link.target}")
            if link.source == link.target:
                errors.append(f"Liên kết L3 tự trỏ vào chính nó: {link.source}")

        total_weight = 0.0
        for svc in self.l7_services:
            total_weight += svc.weight
            if svc.entry_asset_id not in asset_map:
                errors.append(f"Dịch vụ {svc.id} trỏ tới entry_asset_id không tồn tại: {svc.entry_asset_id}")
            for dep in svc.dependencies:
                if dep.source not in asset_map:
                    errors.append(f"Phụ thuộc L7 trong {svc.id} có node nguồn không tồn tại: {dep.source}")
                if dep.target not in asset_map:
                    errors.append(f"Phụ thuộc L7 trong {svc.id} có node đích không tồn tại: {dep.target}")
        if abs(total_weight - 1.0) > 0.05:
            errors.append(f"Tổng trọng số dịch vụ L7 phải gần bằng 1.0 (hiện tại {total_weight:.3f})")

        if errors:
            raise ValueError("; ".join(errors))
        return self


class TopologyGraph:
    """NetworkX-backed logical topology for L2/L3/L7 analysis and availability calculation."""

    def __init__(self, config: NetworkTopologyConfig) -> None:
        self.config = config
        self.zones = {z.id: z for z in config.zones}
        self.assets = {a.id: a for a in config.assets}
        self.asset_ids = [a.id for a in config.assets]

        self.l3_graph: nx.DiGraph = nx.DiGraph()
        for a in config.assets:
            self.l3_graph.add_node(a.id, zone_id=a.zone_id, criticality=a.criticality.value)
        for link in config.l3_links:
            if link.allowed:
                self.l3_graph.add_edge(
                    link.source,
                    link.target,
                    protocol=link.protocol,
                    direction=link.direction,
                )

        self.l7_graph: nx.DiGraph = nx.DiGraph()
        for a in config.assets:
            self.l7_graph.add_node(a.id)
        for svc in config.l7_services:
            for dep in svc.dependencies:
                self.l7_graph.add_edge(dep.source, dep.target, service_id=svc.id)

        # Precompute immutable L7 service graphs & baseline L3 reachability once
        self._total_service_weight: float = sum(s.weight for s in config.l7_services) or 1.0
        compiled: list[tuple[L7ServiceConfig, tuple[str, ...], tuple[tuple[str, str], ...], tuple[str, ...]]] = []
        for svc in config.l7_services:
            svc_g = self._service_dependency_graph(svc)
            participating_set = nx.descendants(svc_g, svc.entry_asset_id) | {svc.entry_asset_id}
            participating_sorted = tuple(sorted(participating_set))
            edges = tuple(
                (src, dst)
                for src, dst in svc_g.edges()
                if src in participating_set and dst in participating_set
            )
            base_missing = tuple(
                f"no_l3_path:{src}->{dst}"
                for src, dst in edges
                if src not in self.l3_graph
                or dst not in self.l3_graph
                or not nx.has_path(self.l3_graph, src, dst)
            )
            compiled.append((svc, participating_sorted, edges, base_missing))
        self._compiled_services = tuple(compiled)

    def _active_l3_subgraph(self, isolated_assets: set[str]) -> nx.DiGraph:
        allowed_nodes = [n for n in self.l3_graph.nodes if n not in isolated_assets]
        return self.l3_graph.subgraph(allowed_nodes)

    def _service_dependency_graph(self, svc: L7ServiceConfig) -> nx.DiGraph:
        g: nx.DiGraph = nx.DiGraph()
        g.add_node(svc.entry_asset_id)
        for dep in svc.dependencies:
            g.add_edge(dep.source, dep.target)
        return g

    def evaluate_service_availability(
        self,
        health_map: dict[str, float],
        isolated_assets: set[str],
        restricted_assets: set[str],
    ) -> dict[str, Any]:
        """
        Compute availability per L7 service and overall weighted availability.
        Rules (documented in docs/LAYERS.md):
        - A node is healthy if health >= 0.5 and not isolated.
        - A service is available iff its entry node is healthy, and every dependency target
          reachable in the service's L7 dependency graph is healthy and reachable from its
          dependent via an allowed L3 path whose nodes are not isolated.
        - If any participating node in an available service is restricted, capacity is 0.5
          (50%), otherwise 1.0 (100%).
        - Overall availability = sum(svc.weight * svc_capacity) / sum(svc.weight).
        """
        active_l3: nx.DiGraph | None = None
        per_service: dict[str, dict[str, Any]] = {}
        weighted_sum = 0.0
        total_weight = self._total_service_weight
        has_isolated = bool(isolated_assets)

        for svc, participating_sorted, edges, base_missing in self._compiled_services:
            failed_reasons: list[str] = []

            for node_id in participating_sorted:
                if has_isolated and node_id in isolated_assets:
                    failed_reasons.append(f"{node_id}:isolated")
                elif health_map.get(node_id, 1.0) < 0.5:
                    failed_reasons.append(f"{node_id}:unhealthy")

            if not failed_reasons:
                if not has_isolated:
                    if base_missing:
                        failed_reasons.extend(base_missing)
                else:
                    if active_l3 is None:
                        active_l3 = self._active_l3_subgraph(isolated_assets)
                    for src, dst in edges:
                        if src not in active_l3 or dst not in active_l3 or not nx.has_path(active_l3, src, dst):
                            failed_reasons.append(f"no_l3_path:{src}->{dst}")

            if failed_reasons:
                capacity = 0.0
                status = "down"
            elif restricted_assets and any(n in restricted_assets for n in participating_sorted):
                capacity = 0.5
                status = "degraded"
            else:
                capacity = 1.0
                status = "up"

            weighted_sum += svc.weight * capacity
            per_service[svc.id] = {
                "service_id": svc.id,
                "name": svc.name,
                "entry_asset_id": svc.entry_asset_id,
                "weight": svc.weight,
                "capacity": capacity,
                "status": status,
                "participating_assets": list(participating_sorted),
                "reasons": failed_reasons,
            }

        overall = max(0.0, min(1.0, weighted_sum / total_weight))
        return {
            "availability": round(overall, 4),
            "services": per_service,
        }

    def impact_of_isolating(
        self,
        asset_id: str,
        health_map: dict[str, float],
        isolated_assets: set[str],
        restricted_assets: set[str],
    ) -> dict[str, Any]:
        before = self.evaluate_service_availability(health_map, isolated_assets, restricted_assets)
        after = self.evaluate_service_availability(
            health_map, isolated_assets | {asset_id}, restricted_assets
        )
        affected_services = [
            sid
            for sid, info in after["services"].items()
            if info["capacity"] < before["services"][sid]["capacity"]
        ]
        return {
            "availability_before": before["availability"],
            "availability_after": after["availability"],
            "availability_drop": round(before["availability"] - after["availability"], 4),
            "affected_services": affected_services,
        }

    def dependencies_of(self, asset_id: str) -> dict[str, list[str]]:
        upstream = list(self.l7_graph.predecessors(asset_id)) if asset_id in self.l7_graph else []
        downstream = list(self.l7_graph.successors(asset_id)) if asset_id in self.l7_graph else []
        return {"depended_by": sorted(upstream), "depends_on": sorted(downstream)}
