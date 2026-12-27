from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.domain.enums import ACTION_ORDER, ActionType, MemoryStatus
from app.memory.encoder import ENCODER_VERSION, MEMORY_FEATURE_NAMES

DEFAULT_CAPACITY = 256
TOP_K_MAX = 3
MEMORY_BLOCK_DIM = TOP_K_MAX * (1 + len(ACTION_ORDER)) + TOP_K_MAX + 1  # 22
DEDUP_COSINE_THRESHOLD = 0.999
CONFLICT_COSINE_THRESHOLD = 0.95
_ACTION_INDEX: dict[ActionType, int] = {act: idx for idx, act in enumerate(ACTION_ORDER)}


@dataclass
class MemoryItem:
    id: str
    vector: np.ndarray
    encoder_version: str
    evidence_ids: list[str]
    approved_action: ActionType
    outcome: dict[str, Any]
    status: MemoryStatus = MemoryStatus.VERIFIED
    support_count: int = 1
    provenance: dict[str, Any] = field(default_factory=dict)
    expires_at_tick: int | None = None


@dataclass
class MemoryMatch:
    memory_id: str
    similarity: float
    approved_action: ActionType
    top_reasons: list[str]
    support_count: int

    @property
    def evidence_score(self) -> float:
        # Bounded support heuristic, not a calibrated probability.
        return round(self.similarity * self.support_count / (self.support_count + 1), 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_score": self.evidence_score,
            "memory_id": self.memory_id,
            "similarity": round(self.similarity, 4),
            "approved_action": self.approved_action.value,
            "top_reasons": self.top_reasons,
            "support_count": self.support_count,
        }


@dataclass
class MemoryQueryResult:
    enabled: bool
    matches: list[MemoryMatch]
    message: str
    best_similarity: float
    feature_block: np.ndarray
    eligible_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "matches": [m.to_dict() for m in self.matches],
            "message": self.message,
            "best_similarity": round(self.best_similarity, 4),
            "hit": len(self.matches) > 0,
        }


def validate_and_normalize_vector(vec: np.ndarray | list[float]) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32)
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError("Vector đặc trưng bộ nhớ không được rỗng")
    if not np.all(np.isfinite(arr)):
        raise ValueError("Vector đặc trưng bộ nhớ chứa NaN hoặc Inf")
    with np.errstate(over="ignore"):
        norm = float(np.linalg.norm(arr))
    if not np.isfinite(norm):
        # A finite float32 vector can overflow during the sum of squares.
        wide = arr.astype(np.float64)
        return (wide / np.linalg.norm(wide)).astype(np.float32)
    if norm <= 1e-8:
        raise ValueError("Vector đặc trưng bộ nhớ không được bằng 0")
    return (arr / norm).astype(np.float32)


class MemoryBank:
    """
    In-memory NumPy cosine immune memory bank (AC17, AC18).
    Supports verified-only retrieval, dedup (>=0.999), conflict detection (>=0.95),
    TTL expiration, revocation, encoder_version isolation, and freezing during test splits.
    """

    def __init__(
        self,
        frozen: bool = False,
        *,
        capacity: int | None = DEFAULT_CAPACITY,
        selective: bool = False,
    ) -> None:
        if capacity is not None and (type(capacity) is not int or capacity < 1):
            raise ValueError("Memory capacity must be positive")
        self.capacity = capacity
        self.evictions = 0
        self.frozen = frozen
        self.selective = bool(selective)
        self.elapsed_ticks = 0
        self.retrieval_limit: int | None = None
        self._items: dict[str, MemoryItem] = {}
        self._query_cache: tuple[tuple[Any, ...], list[MemoryItem], np.ndarray, np.ndarray] | None = None

    @property
    def items(self) -> list[MemoryItem]:
        return list(self._items.values())

    def load_items(self, items: list[MemoryItem]) -> None:
        if self.frozen:
            raise RuntimeError("Frozen memory")
        if len({it.id for it in items}) != len(items):
            raise ValueError("Duplicate memory ID")
        self._items = {it.id: it for it in items}
        self._trim()

    def _trim(self) -> None:
        if self.capacity is None or len(self._items) <= self.capacity:
            return
        # Stable order breaks ties by oldest insertion. No DB row is deleted.
        def priority(it: MemoryItem) -> tuple[bool, int]:
            live = it.status in (MemoryStatus.VERIFIED, MemoryStatus.CONFLICTED)
            return live, it.support_count if live else 0

        excess = len(self._items) - self.capacity
        for it in sorted(self._items.values(), key=priority)[:excess]:
            del self._items[it.id]
        self.evictions += excess

    def revoke(self, memory_id: str) -> bool:
        if self.frozen:
            raise RuntimeError("Frozen memory")
        item = self._items.get(memory_id)
        if item is None:
            return False
        item.status = MemoryStatus.REVOKED
        return True

    def expire_at(self, current_tick: int) -> int:
        if self.frozen:
            raise RuntimeError("Frozen memory")
        expired = 0
        for item in self._items.values():
            if (
                item.status in (MemoryStatus.VERIFIED, MemoryStatus.CONFLICTED)
                and item.expires_at_tick is not None
                and current_tick > item.expires_at_tick
            ):
                item.status = MemoryStatus.EXPIRED
                expired += 1
        return expired

    def add_verified_experience(
        self,
        *,
        vector: np.ndarray | list[float],
        approved_action: ActionType,
        evidence_ids: list[str],
        outcome: dict[str, Any],
        provenance: dict[str, Any],
        encoder_version: str = ENCODER_VERSION,
        expires_at_tick: int | None = None,
        memory_id: str | None = None,
        current_tick: int | None = None,
    ) -> tuple[MemoryItem, str]:
        """
        Store a verified experience. Rejects empty/zero/NaN vectors or unverified outcomes.
        Returns (item, resolution) where resolution in {'added', 'deduplicated', 'conflicted', 'not_retained'}.
        """
        if self.frozen:
            raise RuntimeError("Bộ nhớ đang bị đóng băng (frozen) trong giai đoạn test, không cho phép ghi")

        if outcome.get("verified_success") is not True or not evidence_ids:
            raise ValueError("Chỉ kinh nghiệm đã xác minh thành công mới được lưu vào bộ nhớ truy xuất")

        norm_vec = validate_and_normalize_vector(vector)

        if memory_id is not None and memory_id in self._items:
            raise ValueError("Duplicate memory ID")
        now = max(self.elapsed_ticks, current_tick if current_tick is not None else 0)
        if expires_at_tick is not None and now > expires_at_tick:
            raise ValueError("Expired evidence")
        self.expire_at(now)
        duplicate = None
        conflicts = []
        # Scan all candidates before accepting a duplicate. Quarantine opposing evidence.
        for existing in self._items.values():
            if existing.status not in (MemoryStatus.VERIFIED, MemoryStatus.CONFLICTED):
                continue
            if existing.encoder_version != encoder_version:
                continue
            if existing.vector.shape != norm_vec.shape:
                continue
            sim = float(np.dot(existing.vector, norm_vec))
            if existing.status == MemoryStatus.CONFLICTED:
                if sim >= CONFLICT_COSINE_THRESHOLD and existing.approved_action != approved_action:
                    conflicts.append(existing)
                continue
            if sim >= DEDUP_COSINE_THRESHOLD and existing.approved_action == approved_action:
                duplicate = existing
            if sim >= CONFLICT_COSINE_THRESHOLD and existing.approved_action != approved_action:
                conflicts.append(existing)

        if conflicts:
            for other in conflicts:
                other.status = MemoryStatus.CONFLICTED
        elif duplicate is not None:
            if set(evidence_ids).difference(duplicate.evidence_ids):
                duplicate.support_count += 1
                duplicate.evidence_ids = list(dict.fromkeys([*duplicate.evidence_ids, *evidence_ids]))
                if expires_at_tick is not None:
                    duplicate.expires_at_tick = max(duplicate.expires_at_tick or 0, expires_at_tick)
            return duplicate, "deduplicated"

        new_item = MemoryItem(
            id=memory_id or str(uuid.uuid4()),
            vector=norm_vec,
            encoder_version=encoder_version,
            evidence_ids=list(evidence_ids),
            approved_action=approved_action,
            outcome=dict(outcome),
            status=MemoryStatus.CONFLICTED if conflicts else MemoryStatus.VERIFIED,
            support_count=1,
            provenance=dict(provenance),
            expires_at_tick=expires_at_tick,
        )
        self._items[new_item.id] = new_item
        self._trim()
        if new_item.id not in self._items:
            return new_item, "not_retained"
        return new_item, "conflicted" if conflicts else "added"

    @staticmethod
    def useful(item: MemoryItem) -> bool:
        """Require verified containment with recorded service availability."""
        availability = item.outcome.get("availability")
        return (
            item.status == MemoryStatus.VERIFIED and bool(item.evidence_ids)
            and item.outcome.get("verified_success") is True
            and item.outcome.get("contained") is True
            and isinstance(availability, (int, float)) and not isinstance(availability, bool)
            and 0.75 <= availability <= 1.0
        )

    def query(
        self,
        vector: np.ndarray | list[float],
        *,
        enabled: bool = True,
        top_k: int = 3,
        min_similarity: float = 0.72,
        current_tick: int | None = None,
        encoder_version: str = ENCODER_VERSION,
    ) -> MemoryQueryResult:
        """
        Cosine top_k retrieval returning fixed-size 22-dim feature block.
        When enabled=False, returns all zeros (including hit_mask and memory_enabled flag).
        """
        zero_block = np.zeros(MEMORY_BLOCK_DIM, dtype=np.float32)
        if not enabled:
            return MemoryQueryResult(
                enabled=False,
                matches=[],
                message="Bộ nhớ đã tắt",
                best_similarity=0.0,
                feature_block=zero_block,
            )

        try:
            q_vec = validate_and_normalize_vector(vector)
        except ValueError:
            block = zero_block.copy()
            block[-1] = 1.0  # memory_enabled flag
            return MemoryQueryResult(
                enabled=True,
                matches=[],
                message="Không đủ tương đồng",
                best_similarity=0.0,
                feature_block=block,
            )

        now = max(self.elapsed_ticks, current_tick if current_tick is not None else 0)
        cache_key = (
            self.selective,
            encoder_version,
            q_vec.shape,
            tuple(
                (
                    it.id,
                    it.status,
                    it.support_count,
                    it.expires_at_tick,
                    it.outcome.get("verified_success") is True,
                    bool(it.evidence_ids),
                    self.useful(it) if self.selective else True,
                )
                for it in self._items.values()
            ),
        )
        if self._query_cache is not None and self._query_cache[0] == cache_key:
            _, base_items, base_matrix, base_expires = self._query_cache
        else:
            base_items = [
                it
                for it in self._items.values()
                if it.status == MemoryStatus.VERIFIED
                and it.outcome.get("verified_success") is True
                and bool(it.evidence_ids)
                and (not self.selective or self.useful(it))
                and it.encoder_version == encoder_version
                and it.vector.shape == q_vec.shape
            ]
            base_matrix = (
                np.stack([it.vector for it in base_items], axis=0)
                if base_items
                else np.empty((0, q_vec.shape[0]), dtype=np.float32)
            )
            base_expires = np.array(
                [-1 if it.expires_at_tick is None else int(it.expires_at_tick) for it in base_items],
                dtype=np.int64,
            )
            self._query_cache = (cache_key, base_items, base_matrix, base_expires)

        block = zero_block.copy()
        block[-1] = 1.0  # memory_enabled = 1.0

        if not base_items:
            return MemoryQueryResult(
                enabled=True,
                matches=[],
                message="Không đủ tương đồng",
                best_similarity=0.0,
                feature_block=block,
            )

        valid_mask = (base_expires < 0) | (now <= base_expires)
        if bool(valid_mask.all()):
            eligible = base_items
            matrix = base_matrix
        else:
            keep_indices = np.flatnonzero(valid_mask)
            if keep_indices.size == 0:
                return MemoryQueryResult(
                    enabled=True,
                    matches=[],
                    message="Không đủ tương đồng",
                    best_similarity=0.0,
                    feature_block=block,
                )
            eligible = [base_items[int(i)] for i in keep_indices]
            matrix = base_matrix[keep_indices]

        eligible_count = len(eligible)
        # Budget after eligibility filters. Ties favour newer insertions, never random IDs.
        if self.retrieval_limit is not None:
            if self.retrieval_limit < 1:
                raise ValueError("Retrieval limit must be positive")
            if len(eligible) > self.retrieval_limit:
                ranked = sorted(range(len(eligible)), key=lambda i: (eligible[i].support_count, i), reverse=True)
                selected = set(ranked[:self.retrieval_limit])
                keep_order = [i for i in range(len(eligible)) if i in selected]
                eligible = [eligible[i] for i in keep_order]
                matrix = matrix[keep_order]

        sims = np.clip(matrix @ q_vec, -1.0, 1.0)  # Cosine similarity because both are L2-normalized
        # Preserve cosine ordering and break ties by verified support.
        order = np.lexsort(([-it.support_count for it in eligible], -sims))
        best_sim = float(sims[order[0]])

        matches: list[MemoryMatch] = []
        k_limit = max(1, min(TOP_K_MAX, top_k))
        for idx in order[:k_limit]:
            sim_val = float(sims[idx])
            if sim_val < min_similarity:
                continue
            it = eligible[int(idx)]
            contrib = q_vec * it.vector
            top_feat_idx = np.argsort(-contrib)[:3]
            reasons = [
                f"{MEMORY_FEATURE_NAMES[int(fi)]} ({float(contrib[int(fi)]):.2f})"
                for fi in top_feat_idx
                if int(fi) < len(MEMORY_FEATURE_NAMES)
            ]
            matches.append(
                MemoryMatch(
                    memory_id=it.id,
                    similarity=sim_val,
                    approved_action=it.approved_action,
                    top_reasons=reasons,
                    support_count=it.support_count,
                )
            )

        if not matches:
            return MemoryQueryResult(
                enabled=True,
                matches=[],
                message="Không đủ tương đồng",
                best_similarity=max(0.0, best_sim),
                eligible_count=eligible_count,
                feature_block=block,
            )

        # Populate fixed 22-dim feature block:
        # [3 * (similarity + 5 action one-hot)] + [3 hit_mask] + [1 memory_enabled]
        for slot_i, m in enumerate(matches[:TOP_K_MAX]):
            offset = slot_i * 6
            block[offset] = np.clip(m.similarity, 0.0, 1.0)
            action_idx = _ACTION_INDEX[m.approved_action]
            block[offset + 1 + action_idx] = 1.0
            block[TOP_K_MAX * 6 + slot_i] = 1.0

        return MemoryQueryResult(
            enabled=True,
            matches=matches,
            message=f"Khớp {len(matches)} kinh nghiệm (tối đa {matches[0].similarity:.2f})",
            best_similarity=matches[0].similarity,
            eligible_count=eligible_count,
            feature_block=block,
        )
