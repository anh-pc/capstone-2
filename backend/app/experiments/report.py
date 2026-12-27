from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.domain.enums import Role
from app.persistence.models import ExperimentRun, ModelCheckpoint, Run, User
from app.policy.promotion import DEFAULT_PROMOTION_CRITERIA
from app.settings import PROJECT_ROOT, scrub_secrets


def get_git_commit() -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(PROJECT_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return "chưa có commit"


def _fmt(val: Any) -> str:
    if val is None:
        return "N/A"
    if isinstance(val, float):
        return f"{val:.4f}"
    return str(val)


def build_markdown_report_from_db(db: Session, *, user: User | None = None) -> str:
    """
    Build a real Markdown report from persisted runs & experiments (AC31).
    Never fabricates data: displays 'Chưa có dữ liệu' when DB has no runs/experiments.
    When `user` is supplied, respects RBAC private-run visibility (AC04).
    """
    runs_stmt = select(Run)
    if user is not None:
        if user.role == Role.VIEWER.value:
            runs_stmt = runs_stmt.where(Run.shared.is_(True))
        elif user.role == Role.ANALYST.value:
            runs_stmt = runs_stmt.where(or_(Run.owner_username == user.username, Run.shared.is_(True)))
    runs = db.execute(runs_stmt.order_by(Run.created_at.desc()).limit(10)).scalars().all()
    exps = db.execute(select(ExperimentRun).order_by(ExperimentRun.created_at.desc()).limit(10)).scalars().all()
    models = db.execute(select(ModelCheckpoint).order_by(ModelCheckpoint.created_at.desc()).limit(5)).scalars().all()

    now_iso = datetime.now(UTC).isoformat()
    commit = get_git_commit()

    lines: list[str] = [
        "# Báo cáo Thực nghiệm & Vận hành CyberImmune (Simulation)",
        "",
        f"- **Thời điểm tạo báo cáo (UTC):** `{now_iso}`",
        "- **Chế độ dữ liệu:** `Simulation` (dữ liệu tổng hợp mô phỏng, không phải dữ liệu host thật)",
        f"- **Git commit:** `{commit}`",
        "",
    ]

    if not runs and not exps:
        lines.extend(
            [
                "## Trạng thái dữ liệu",
                "",
                "Chưa có dữ liệu.",
                "",
                "Hãy chạy ít nhất một phiên mô phỏng hoặc một bộ thí nghiệm trước khi xuất báo cáo.",
            ]
        )
        return scrub_secrets("\n".join(lines))

    lines.extend(
        [
            "## 1. Phương pháp đánh giá & Quy tắc cổng AC20",
            "",
            "- **Tách split & ghép cặp theo seed:** Các điều kiện dùng cùng tập seed và lịch sự kiện; mọi so sánh báo cáo số cặp hợp lệ và độ lệch chuẩn thay vì chỉ nêu trung bình.",
            "- **Cổng kiểm duyệt AC20 (bất biến, không hạ ngưỡng):** "
            f"`min_f1 >= {DEFAULT_PROMOTION_CRITERIA['min_f1']}`, "
            f"`min_availability >= {DEFAULT_PROMOTION_CRITERIA['min_availability']}`, "
            f"`max_f1_drop_vs_baseline <= {DEFAULT_PROMOTION_CRITERIA['max_f1_drop_vs_baseline']}`.",
            "- **Phân tách bộ nhớ miễn dịch:** Tách bạch tỷ lệ truy xuất (`memory_hit_rate`), tỷ lệ đổi đề xuất cùng trạng thái (`same_state_memory`), và tác động lên kết quả episode (`C_minus_B`).",
            "",
            "## 2. Tóm tắt các phiên mô phỏng (Runs)",
            "",
        ]
    )
    if not runs:
        lines.append("Chưa có dữ liệu.")
    else:
        lines.append("| Run ID | Tên | Chiến lược | Trạng thái | Seed | Ticks | Config SHA-256 (L1-L8) | Availability TB |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for r in runs:
            snap_sha = (r.config_snapshot or {}).get("system_layers", {}).get("sha256", "N/A")
            short_sha = str(snap_sha)[:12]
            strat = (r.config_snapshot or {}).get("blue_strategy", "active")
            avail = (r.summary_metrics or {}).get("mean_availability")
            safe_name = r.name.replace("|", "\\|").replace("\r", " ").replace("\n", " ")
            lines.append(
                f"| `{r.id[:8]}` | {safe_name} | {strat} | {r.status} | {r.seed} | {r.current_tick}/{r.max_ticks} | `{short_sha}` | {_fmt(avail)} |"
            )
    lines.append("")

    lines.append("## 3. Checkpoints PPO & Trạng thái cổng AC20")
    lines.append("")
    if not models:
        lines.append("Chưa huấn luyện.")
    else:
        lines.append("| Model ID | Trạng thái | Seed | Bộ nhớ | Checksum | F1 (Val) | Availability (Val) | Cổng AC20 | Người duyệt / Lý do |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for m in models:
            vmeta = m.validation_metrics or {}
            vm = vmeta.get("ppo", {})
            checks = vmeta.get("checks") or {}
            if checks:
                failed = [k for k, ok in checks.items() if ok is not True]
                gate_txt = "Đạt" if not failed else f"Chưa đạt ({', '.join(failed)})"
            else:
                gate_txt = "Chưa ghi chi tiết"
            approver_txt = m.promoted_by or "-"
            if m.promotion_reason:
                safe_reason = m.promotion_reason.replace("|", "\\|").replace("\r", " ").replace("\n", " ")
                approver_txt = f"{approver_txt} ({safe_reason[:48]})"
            lines.append(
                f"| `{m.id}` | {m.status} | {m.seed} | {'Bật' if m.use_memory else 'Tắt'} | `{m.checksum[:12]}` | {_fmt(vm.get('f1'))} | {_fmt(vm.get('mean_availability'))} | {gate_txt} | {approver_txt} |"
            )
    lines.append("")

    lines.append("## 4. Kết quả thí nghiệm đánh giá")
    lines.append("")
    if not exps:
        lines.append("Chưa có dữ liệu.")
    else:
        for e in exps:
            summary = e.summary or {}
            prov = summary.get("provenance") or {}
            schema_ver = summary.get("schema_version") or prov.get("schema_version") or "legacy"
            exp_commit = summary.get("git_commit") or prov.get("git_commit") or (e.config_hashes or {}).get("git_commit") or "N/A"
            manifest_sha = prov.get("manifest_sha256")
            lines.append(f"### Thí nghiệm `{e.id}` (suite=`{e.suite}`, profile=`{e.profile}`)")
            lines.append(f"- **Schema / Git commit:** `{schema_ver}` / `{exp_commit}`")
            if manifest_sha:
                lines.append(f"- **Manifest SHA-256:** `{str(manifest_sha)[:16]}`")
            lines.append(f"- **Seeds:** `{e.seeds}`")
            lines.append(f"- **Số episode đã hoàn thành thực tế:** `{e.episodes_completed}`")
            lines.append(f"- **Thư mục artifact:** `{e.artifact_dir}`")
            conditions = summary.get("conditions", {})
            if conditions:
                lines.append("")
                lines.append("| Điều kiện | F1 (mean ± std) | Precision | Recall | FPR | Availability | Miss Rate | Memory Hit |")
                lines.append("|---|---|---|---|---|---|---|---|")
                for cond_name, cdata in conditions.items():
                    f1_m = _fmt(cdata.get("f1_mean"))
                    f1_s = _fmt(cdata.get("f1_std"))
                    lines.append(
                        f"| {cond_name} | {f1_m} ± {f1_s} | {_fmt(cdata.get('precision_mean'))} | {_fmt(cdata.get('recall_mean'))} | {_fmt(cdata.get('fpr_mean'))} | {_fmt(cdata.get('mean_availability_mean'))} | {_fmt(cdata.get('miss_rate_mean'))} | {_fmt(cdata.get('memory_hit_rate_mean'))} |"
                    )
            paired = summary.get("paired_differences") or {}
            if paired:
                lines.append("")
                lines.append("**So sánh ghép cặp (C trừ B):**")
                for key in ("C_minus_B_f1", "C_minus_B_miss_rate", "C_minus_B_availability"):
                    row = paired.get(key)
                    if isinstance(row, dict):
                        lines.append(
                            f"- `{key}`: mean=`{_fmt(row.get('mean_diff'))}`, "
                            f"cặp hợp lệ=`{row.get('n_valid', row.get('n', 0))}/{row.get('n_total', row.get('n', 0))}`"
                        )
            same_state = summary.get("same_state_memory") or {}
            if same_state:
                lines.append("")
                lines.append(
                    f"**Tách bạch bộ nhớ cùng trạng thái (`same_state_memory`):** "
                    f"hit=`{_fmt(same_state.get('memory_hit_rate'))}`, "
                    f"đổi đề xuất=`{_fmt(same_state.get('proposal_change_rate'))}` "
                    f"({same_state.get('changed_ticks', 0)}/{same_state.get('total_ticks', 0)} tick)."
                )
            lines.append("")

    lines.extend(
        [
            "## 5. Giới hạn và phạm vi mô phỏng",
            "",
            "- Toàn bộ sự kiện Red là dữ liệu tổng hợp nội bộ theo seed; không có quét mạng, khai thác hay tác động lên hệ thống thật.",
            "- Đây là huấn luyện phòng thủ thích nghi (Blue học trước kịch bản mô phỏng), không phải co-evolution/self-play.",
            "- Chưa đồng bộ trực tiếp thiết bị thật nên gắn nhãn `Simulation`.",
        ]
    )

    return scrub_secrets("\n".join(lines))
