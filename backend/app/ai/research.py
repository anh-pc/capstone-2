"""Read-only summaries built from measured data. No training or configuration writes."""
from __future__ import annotations

import math
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.api.errors import AppError
from app.memory.bank import CONFLICT_COSINE_THRESHOLD, validate_and_normalize_vector
from app.persistence.models import ExperimentRun, MemoryRecord, TrainingJob

PROMPTS = {
    "review_training": (
        "Phân tích validation PPO so với luật. Nêu chỉ số thiếu, phân biệt bỏ sót với gián đoạn. "
        "Đưa một giả thuyết thử nghiệm reward và một giả thuyết siêu tham số ở hai lượt tách biệt."
    ),
    "review_experiment": (
        "Phân tích các chênh lệch C trừ B theo cặp. Không suy hiệu quả từ tỷ lệ khớp. "
        "Nếu thiếu cặp, không kết luận tổng quát. Chỉ gợi ý kiểm tra trên validation, không tối ưu theo test."
    ),
    "review_memory": (
        "Phân tích số bản ghi đã xác minh, mâu thuẫn, hết hạn và thiếu bằng chứng. "
        "Gợi ý kiểm tra chiến lược phòng thủ trên validation. Không ra lệnh thay đổi bản ghi."
    ),
}


def numbers(source: dict[str, Any], *keys: str) -> dict[str, Any]:
    # Do not pass through arbitrary strings, IDs, paths or stored text.
    return {
        key: value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None
        for key in keys for value in [source.get(key)]
    }


def training(job: TrainingJob) -> dict[str, Any]:
    metrics = job.validation_metrics or {}
    if job.status != "completed" or not metrics.get("ppo"):
        raise AppError("NO_VALIDATION", "Chưa có kết quả validation PPO hoàn tất.", status_code=409)
    fields = (
        "f1", "recall", "fpr", "miss_rate", "mean_availability",
        "episodes_completed", "memory_hit_rate", "repeat_rate",
    )
    return {
        "ppo": numbers(metrics["ppo"], *fields),
        "defense": numbers(metrics["ppo"].get("diagnostics") or {},
                           "defensive_proposals", "changed_defensive_actions"),
        "rules": numbers(metrics.get("baseline_rules") or {}, *fields),
        "config": {
            **numbers(job.model_config_snapshot, "learning_rate", "ent_coef", "gamma", "batch_size", "n_steps"),
            "imitate_rank": bool(job.model_config_snapshot.get("imitate_rank", False)),
            "imitate_recover": bool(job.model_config_snapshot.get("imitate_recover", False)),
            "timesteps": job.current_timesteps,
            "use_memory": job.use_memory,
        },
    }


def experiment(run: ExperimentRun) -> dict[str, Any]:
    data = run.summary
    if run.status != "completed" or run.suite != "abc" or not data.get("paired_differences"):
        raise AppError("NO_COMPARISON", "Chọn thí nghiệm ABC đã hoàn tất.", status_code=409)
    pairs = data["paired_differences"]
    facts = {
        key: numbers(pairs.get(key) or {}, "mean", "std", "valid_pairs", "total_pairs")
        for key in ("C_minus_B_f1", "C_minus_B_novel_f1", "C_minus_B_availability")
    }
    facts["C_known"] = numbers(
        (data.get("conditions") or {}).get("C_ppo_with_memory", {}),
        "miss_rate_mean", "memory_hit_rate_mean", "mean_availability_mean",
    )
    rows = [r for r in data.get("same_state_memory", [])
            if r.get("split") == "test_known_variant" and r.get("group") == "repeated_anomaly"]
    if rows:
        facts["repeated_anomaly"] = {
            k: sum(row[k] for row in rows) for k in ("ticks", "hits", "changed", "changed_on_hit")
        }
    return facts


def memory(db: Session) -> dict[str, Any]:
    now = datetime.now(UTC)
    counts: Counter[str] = Counter()
    sample: list[tuple[str, str, np.ndarray]] = []
    query = select(MemoryRecord).order_by(MemoryRecord.created_at.desc(), MemoryRecord.id).options(load_only(
        MemoryRecord.vector, MemoryRecord.approved_action, MemoryRecord.encoder_version,
        MemoryRecord.status, MemoryRecord.expires_at, MemoryRecord.support_count,
        MemoryRecord.evidence_ids, MemoryRecord.outcome,
    ))
    for record in db.scalars(query.execution_options(yield_per=200)):
        status, expiry = record.status, record.expires_at
        counts["total"] += 1
        if status == "verified":
            if expiry and (expiry if expiry.tzinfo else expiry.replace(tzinfo=UTC)) <= now:
                status = "expired"
            elif not record.evidence_ids or (record.outcome or {}).get("verified_success") is not True:
                status = "unverified"
            if status == "verified" and len(sample) < 200:
                try:
                    vector = validate_and_normalize_vector(record.vector)
                except (TypeError, ValueError):
                    counts["invalid_vectors"] += 1
                else:
                    sample.append((record.encoder_version, record.approved_action, vector))
            if status == "verified" and record.support_count <= 1:
                counts["single_support"] += 1
        counts[status] += 1
    # Cross-check recent records locally, even when the DB has not flagged a conflict.
    pairs = sum(
        1 for idx, (version, action, vector) in enumerate(sample)
        for other_version, other_action, other_vector in sample[:idx]
        if version == other_version and action != other_action and vector.shape == other_vector.shape
        and float(np.dot(vector, other_vector)) >= CONFLICT_COSINE_THRESHOLD
    )
    return {
        "cross_check": {"sampled": len(sample), "suspect_pairs": pairs,
                        "threshold": CONFLICT_COSINE_THRESHOLD, "invalid_vectors": counts["invalid_vectors"]},
        "records": {k: counts[k] for k in ("total", "verified", "single_support")},
        "review": {k: counts[k] for k in ("conflicted", "expired", "revoked", "candidate", "unverified")},
    }


def _value(value: Any) -> str:
    return "N/A" if value is None else str(value)


def research_advice(task: str, facts: dict[str, Any]) -> tuple[str, list[str]]:
    """Use the same measured evidence for offline text and for live review checklists."""
    if task == "review_memory":
        records, review = facts["records"], facts["review"]
        text = (f'Kho có {records["total"]} bản ghi, {records["verified"]} đã xác minh, '
                f'{review["conflicted"]} bị đánh dấu mâu thuẫn, {review["expired"]} hết hạn theo UTC.')
        actions = []
        if not records["total"]:
            return text, ["Chưa đủ dữ liệu. Thu thập bằng chứng phản ứng đã duyệt và xác minh kết quả trước khi lưu."]
        check = facts["cross_check"]
        text += f' Rà soát {check["sampled"]} bản ghi gần nhất phát hiện {check["suspect_pairs"]} cặp cần đối chiếu.'
        if check["suspect_pairs"]:
            actions.append("Hai hành động khác nhau có thể phù hợp với hai bối cảnh khác nhau. Đối chiếu tác động dịch vụ và điều kiện phê duyệt trước khi đánh dấu xung đột.")
        if check["invalid_vectors"]:
            actions.append("Kiểm tra vector lỗi và phiên bản bộ mã hóa trước khi truy xuất.")
        if review["conflicted"] or review["unverified"]:
            actions.append("Đối chiếu bằng chứng, hành động và kết quả của các bản ghi mâu thuẫn hoặc thiếu xác minh trước khi cân nhắc sử dụng.")
        if review["expired"]:
            actions.append("Rà soát hạn dùng và xác minh lại kết quả trước khi cân nhắc gia hạn.")
        if records["single_support"]:
            actions.append("Kiểm tra lại bản ghi chỉ có một lần xác minh trên biến thể độc lập.")
        actions.append("So sánh bật và che bộ nhớ trên cùng validation. Đo số lần đổi đề xuất, bỏ sót và gián đoạn dịch vụ.")
        return text, actions

    if task == "review_experiment":
        pair = facts["C_minus_B_f1"]
        count, total = pair["valid_pairs"], pair["total_pairs"]
        text = (f'F1 của C trừ B trên tập quen là {_value(pair["mean"])} '
                f'với {_value(count)}/{_value(total)} cặp hợp lệ.')
        repeat = facts.get("repeated_anomaly")
        if repeat and repeat["ticks"]:
            text += f' Che bộ nhớ làm đổi {repeat["changed"]}/{repeat["ticks"]} đề xuất ở nhóm lặp lại.'
        actions = ["Đối chiếu C với C-off và kiểm tra tỷ lệ bỏ sót cùng độ khả dụng trên validation. Đổi đề xuất chưa chứng minh cải thiện."]
        if not count or not total or count < total:
            actions.insert(0, "Thiếu cặp F1. Kiểm tra mẫu số precision và recall của từng seed trước khi kết luận.")
        return text, actions

    ppo, rules = facts["ppo"], facts["rules"]
    text = (f'Validation có {_value(ppo["episodes_completed"])} episode. F1 PPO {_value(ppo["f1"])}, '
            f'F1 luật {_value(rules["f1"])}, tỷ lệ bỏ sót PPO {_value(ppo["miss_rate"])}.')
    actions = []
    defense = facts.get("defense") or {}
    if defense.get("changed_defensive_actions") and defense.get("defensive_proposals"):
        text += (f' Có {defense["changed_defensive_actions"]}/{defense["defensive_proposals"]} '
                 'đề xuất phòng vệ không thực thi ngay.')
        actions.append("Đối chiếu cooldown và thời gian chờ duyệt trong báo cáo trước khi sửa reward.")
    if ppo["f1"] is None or rules["f1"] is None:
        actions.append("F1 còn thiếu. Kiểm tra TP, FP, FN và số hành động phòng thủ thực thi trước khi so sánh.")
    if ppo["miss_rate"] is not None and rules["miss_rate"] is not None and ppo["miss_rate"] > rules["miss_rate"]:
        actions.append("Thử riêng mức phạt bỏ sót w_miss cao hơn trên train. Đo lại FPR và độ khả dụng trên validation.")
    elif ppo["mean_availability"] is not None and rules["mean_availability"] is not None and ppo["mean_availability"] < rules["mean_availability"]:
        actions.append("Thử riêng mức phạt gián đoạn w_disrupt cao hơn. Kiểm tra tỷ lệ bỏ sót trên validation.")
    else:
        actions.append("Giữ nguyên reward làm mốc. So sánh riêng mức phạt cảnh báo sai w_fp và theo dõi recall trên validation.")
    lr = facts["config"]["learning_rate"]
    if lr and lr > 0:
        actions.append(f"Trong lượt khác, so sánh learning_rate {lr:g} với {lr / 2:g} trên cùng seed và số bước. Giữ nguyên reward.")
    return text, actions
