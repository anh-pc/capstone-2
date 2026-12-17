from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import AppError
from app.api.security import get_current_user
from app.domain.enums import ConfigKind
from app.domain.schemas import AssetOut
from app.layers.runtime import layer_runtime_monitor
from app.layers.schemas import SystemLayersConfig
from app.persistence.config_service import get_active_config
from app.persistence.db import get_db
from app.persistence.models import Asset, SampleEvent, User, Zone
from app.simulation.run_manager import run_manager
from app.simulation.topology import NetworkTopologyConfig, TopologyGraph

router = APIRouter(tags=["assets-topology-layers"])


@router.get("/assets", response_model=list[AssetOut])
def list_assets(
    zone_id: str | None = None,
    criticality: str | None = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AssetOut]:
    stmt = select(Asset).order_by(Asset.id.asc())
    if zone_id:
        stmt = stmt.where(Asset.zone_id == zone_id)
    if criticality:
        stmt = stmt.where(Asset.criticality == criticality)
    rows = db.execute(stmt).scalars().all()
    return [AssetOut.model_validate(r) for r in rows]


@router.get("/assets/sample-events")
def list_sample_events(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(select(SampleEvent).order_by(SampleEvent.id.asc())).scalars().all()
    return [
        {
            "id": r.id,
            "asset_id": r.asset_id,
            "family": r.family,
            "severity": r.severity,
            "is_anomalous": r.is_anomalous,
            "summary": r.summary,
            "features": r.features,
        }
        for r in rows
    ]


@router.get("/topology")
def get_topology(
    run_id: str | None = Query(default=None),
    simulate_isolated: list[str] = Query(default=[]),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    active_net = get_active_config(db, ConfigKind.NETWORK)
    if active_net is None:
        raise AppError("CONFIG_NOT_FOUND", "Chưa có cấu hình topology đang hoạt động", status_code=404)
    topo_cfg = NetworkTopologyConfig.model_validate(active_net.payload)
    graph = TopologyGraph(topo_cfg)

    db_assets = {a.id: a for a in db.execute(select(Asset)).scalars().all()}
    live_assets = run_manager.get_live_assets(run_id) if run_id else None

    health_map: dict[str, float] = {}
    isolated_set: set[str] = set(simulate_isolated)
    restricted_set: set[str] = set()
    enriched_assets: list[dict[str, Any]] = []

    for a in topo_cfg.assets:
        live = (live_assets or {}).get(a.id)
        db_a = db_assets.get(a.id)
        health = float(live["health"]) if live else (float(db_a.health) if db_a else 1.0)
        status = str(live["status"]) if live else (str(db_a.status) if db_a else "healthy")
        if a.id in isolated_set:
            status = "isolated"
        elif live and live.get("is_isolated"):
            isolated_set.add(a.id)
        elif live and live.get("is_restricted"):
            restricted_set.add(a.id)
        health_map[a.id] = health
        deps = graph.dependencies_of(a.id)
        enriched_assets.append(
            {
                **a.model_dump(mode="json"),
                "version": live["version"] if live else (db_a.version if db_a else a.version),
                "health": health,
                "status": status,
                "anomaly_score": live["anomaly_score"] if live else 0.0,
                "dependencies": deps,
            }
        )

    avail = graph.evaluate_service_availability(health_map, isolated_set, restricted_set)
    zones_db = db.execute(select(Zone).order_by(Zone.vlan_id.asc())).scalars().all()

    return {
        "mode_label": "Simulation",
        "simulation_disclaimer": "Chỉ mô phỏng topology logic L2/L3/L7, không xử lý frame hay gói tin thật.",
        "config_version": active_net.version,
        "config_sha256": active_net.sha256,
        "domain_name": topo_cfg.domain_name,
        "zones": [z.model_dump(mode="json") for z in topo_cfg.zones],
        "zones_count": len(zones_db),
        "assets": enriched_assets,
        "l3_links": [lnk.model_dump(mode="json") for lnk in topo_cfg.l3_links],
        "l7_services": [svc.model_dump(mode="json") for svc in topo_cfg.l7_services],
        "availability": avail,
    }


@router.get("/layers")
def get_system_layers_runtime(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    active_sys = get_active_config(db, ConfigKind.SYSTEM_LAYERS)
    cfg = (
        SystemLayersConfig.model_validate(active_sys.payload)
        if active_sys is not None
        else SystemLayersConfig()
    )
    return {
        "mode_label": "Simulation",
        "config_version": active_sys.version if active_sys else 0,
        "config_sha256": active_sys.sha256 if active_sys else "",
        "layers": layer_runtime_monitor.snapshot(cfg),
        "schema": SystemLayersConfig.model_json_schema(),
    }
