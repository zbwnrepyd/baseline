"""Rank related records without changing evidence or discovery membership."""

from collections.abc import Callable, Mapping, Sequence
from math import isfinite, sqrt
from threading import Lock

from baseline.domain.models import CaseSummaryDTO, ClaimSummaryDTO
from baseline.domain.ports import Embedder

Summary = ClaimSummaryDTO | CaseSummaryDTO


def record_text(item: Summary) -> str:
    if isinstance(item, ClaimSummaryDTO):
        subject = item.subject.resolved_name or item.subject.text
        target = item.object.resolved_name or item.object.text
        status = {"actual": "已发生", "planned": "计划中", "negated": "未发生", "uncertain": "状态不明"}.get(item.event_status, "")
        return f"{subject}{item.predicate}{target}。{item.event_time or ''} {status}\n{item.evidence_quote}"
    return f"{item.subject_name}{item.action}。{item.target or ''}\n观察结果：{item.outcome_summary or ''}"


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or len(left) != len(right) or not all(isfinite(x) for x in (*left, *right)):
        raise ValueError("invalid embedding vector")
    norm = sqrt(sum(x * x for x in left) * sum(x * x for x in right))
    return sum(x * y for x, y in zip(left, right, strict=True)) / norm if norm else 0.0


class RelatedSearch:
    def __init__(self, embedder: Callable[[], Embedder], *, min_similarity: float = 0.5):
        self._embedder_factory = embedder
        self._embedder: Embedder | None = None
        self._vectors: dict[tuple[str, str], tuple[str, list[float]]] = {}
        self._lock = Lock()
        self.min_similarity = min_similarity

    def rank(
        self, kind: str, query: str, items: Sequence[Summary], exact_ids: set[str], *,
        search_texts: Mapping[str, str] | None = None,
    ) -> list[Summary]:
        exact = [item.model_copy(update={"match_kind": "keyword"}) for item in items if item.id in exact_ids]
        candidates = [item for item in items if item.id not in exact_ids]
        if not candidates:
            return exact
        with self._lock:
            texts = {item.id: search_texts[item.id] if search_texts else record_text(item) for item in candidates}
            changed = [item for item in candidates if self._vectors.get((kind, item.id), (None,))[0] != texts[item.id]]
            if self._embedder is None:
                self._embedder = self._embedder_factory()
            vectors = self._embedder.encode([query, *(texts[item.id] for item in changed)])
            if len(vectors) != len(changed) + 1:
                raise ValueError("embedder returned the wrong number of vectors")
            query_vector = vectors[0]
            for item, vector in zip(changed, vectors[1:], strict=True):
                cosine(query_vector, vector)
                self._vectors[kind, item.id] = (texts[item.id], vector)
            related = []
            for item in candidates:
                similarity = cosine(query_vector, self._vectors[kind, item.id][1])
                if similarity >= self.min_similarity:
                    related.append((similarity, item.id, item.model_copy(update={"match_kind": "similar"})))
            # Cache is bounded independently of the database size; changed content replaces the old entry.
            while len(self._vectors) > 10000:
                del self._vectors[next(iter(self._vectors))]
        related.sort(key=lambda match: (-match[0], match[1]))
        return exact + [item for _, _, item in related]
