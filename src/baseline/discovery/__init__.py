"""Discover evidence-backed groups of cases; providers are explicitly injected."""

from dataclasses import dataclass, field
from math import sqrt
from typing import Protocol
from uuid import NAMESPACE_URL, uuid5

from baseline.domain.models import (
    CaseDTO,
    PatternCaseLink,
    PatternDTO,
    PatternStats,
    PromotionCheck,
)
from baseline.domain.ports import Embedder, Repository


@dataclass
class ReviewResult:
    name: str
    summary: str
    mechanism: str
    accepted: bool
    conditions: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


class Reviewer(Protocol):
    def review(self, cases: list[CaseDTO]) -> ReviewResult: ...


class SentenceTransformerEmbedder:
    """Live multilingual embeddings; install the discovery extra to use this provider."""

    def __init__(
        self, model_id: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    ):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "Install the discovery extra to use multilingual embeddings"
            ) from exc
        self.model = SentenceTransformer(model_id)

    def encode(self, texts):
        return self.model.encode(list(texts)).tolist()


def _cosine(a, b):
    if len(a) != len(b) or not a:
        raise ValueError("embedding dimensions must be nonempty and equal")
    norm = sqrt(sum(x * x for x in a) * sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm if norm else 0.0


def _constraints(cases, feedback, old_patterns):
    ids = {case.id for case in cases}
    relations = {}
    for item in feedback:
        op = item.operation
        if op in {"must_link", "cannot_link"} and item.target_type == "case":
            pair = frozenset((item.target_id, item.payload.get("case_id")))
            if len(pair) == 2 and pair <= ids:
                relations[pair] = op
        elif op == "merge_patterns":
            if "left_case_ids" in item.payload:
                for x in set(item.payload["left_case_ids"]) & ids:
                    for y in set(item.payload["right_case_ids"]) & ids:
                        if x != y:
                            relations[frozenset((x, y))] = "must_link"
                continue
            a = old_patterns.get(item.target_id)
            b = old_patterns.get(item.payload.get("pattern_id"))
            if a and b:
                for x in a.case_links:
                    for y in b.case_links:
                        if x.case_id != y.case_id and {x.case_id, y.case_id} <= ids:
                            relations[frozenset((x.case_id, y.case_id))] = "must_link"
        elif op == "split_pattern":
            if "left_case_ids" in item.payload:
                for x in set(item.payload["left_case_ids"]) & ids:
                    for y in set(item.payload["right_case_ids"]) & ids:
                        relations[frozenset((x, y))] = "cannot_link"
                continue
            p = old_patterns.get(item.target_id)
            selected = set(item.payload.get("case_ids", [])) & ids
            if p:
                others = {x.case_id for x in p.case_links if x.membership == "member"} - selected
                for x in selected:
                    for y in others & ids:
                        relations[frozenset((x, y))] = "cannot_link"
    groups = [{case.id} for case in cases]
    for pair, op in relations.items():
        if op == "must_link":
            matches = [g for g in groups if g & pair]
            merged = set().union(*matches)
            groups = [g for g in groups if g not in matches] + [merged]
    cannot = [pair for pair, op in relations.items() if op == "cannot_link"]
    if any(pair <= group for pair in cannot for group in groups):
        raise ValueError("conflicting must-link and cannot-link constraints require review")
    return sorted(groups, key=lambda group: sorted(group)), cannot


def _clusters(cases, vectors, feedback, old_patterns, threshold):
    groups, cannot = _constraints(cases, feedback, old_patterns)
    index = {case.id: i for i, case in enumerate(cases)}
    while True:
        best = None
        for i, left in enumerate(groups):
            for j in range(i + 1, len(groups)):
                right = groups[j]
                if any(pair <= left | right for pair in cannot):
                    continue
                score = sum(
                    _cosine(vectors[index[a]], vectors[index[b]]) for a in left for b in right
                ) / (len(left) * len(right))
                if score >= threshold and (best is None or score > best[0]):
                    best = (score, i, j)
        if best is None:
            break
        _, i, j = best
        groups[i] |= groups[j]
        groups.pop(j)
    return groups


def _evidence(repo, case, active_claims):
    origins = set()
    reliable = False
    observed_outcome = False
    comparative = False
    for claim_id in set(
        case.action_claim_ids
        + case.context_claim_ids
        + case.outcome_claim_ids
        + case.counter_claim_ids
    ):
        claim = active_claims.get(claim_id)
        if not claim:
            continue
        doc = repo.get_document(claim.document_id)
        if not doc:
            continue
        ev = claim.evidence
        valid = (
            claim.review_state == "auto"
            and ev.start is not None
            and ev.end is not None
            and doc.normalized_text[ev.start : ev.end] == ev.quote
        )
        if (
            claim_id in case.action_claim_ids
            and valid
            and case.review_state == "auto"
            and claim.modality in {"reported", "observed"}
        ):
            reliable = True
            if doc.origin_group_id:
                origins.add(doc.origin_group_id)
        if (
            claim_id in case.outcome_claim_ids + case.counter_claim_ids
            and valid
            and case.review_state == "auto"
            and claim.modality in {"reported", "observed"}
        ):
            observed_outcome = True
            comparative |= claim.causal_relation == "supported_by_comparison"
    return reliable, origins, observed_outcome, comparative


def discover(
    repo: Repository,
    embedder: Embedder,
    reviewer: Reviewer,
    *,
    similarity_threshold: float = 0.8,
    min_entities: int = 3,
    min_origins: int = 2,
) -> list[str]:
    cases = sorted(repo.list_cases(), key=lambda x: x.id)
    if not -1 <= similarity_threshold <= 1 or min_entities < 1 or min_origins < 1:
        raise ValueError("invalid discovery thresholds")
    feedback = sorted(repo.list_feedback(), key=lambda x: (x.created_at, x.id))
    old = {p.id: p for p in repo.list_patterns() if p.status not in {"superseded", "archived"}}
    constrained_groups, _ = _constraints(cases, feedback, old)
    missing = {case.id for case in cases if not case.pattern_text.strip()}
    deferred = set().union(*(group for group in constrained_groups if group & missing))
    cases = [case for case in cases if case.id not in deferred]
    vectors = embedder.encode([case.pattern_text for case in cases]) if cases else []
    if len(vectors) != len(cases):
        raise ValueError("embedder returned the wrong number of vectors")
    groups = _clusters(cases, vectors, feedback, old, similarity_threshold)
    by_id = {case.id: case for case in cases}
    active_claims = {claim.id: claim for claim in repo.list_claims() if claim.id is not None}
    # An old identity is inherited only where overlap is unambiguous in both directions.
    old_members = {
        pid: ({x.case_id for x in p.case_links if x.membership == "member"}
              or {x.case_id for x in p.case_links})
        for pid, p in old.items()
    }
    overlaps = {
        (pid, i): len(members & group)
        for pid, members in old_members.items()
        for i, group in enumerate(groups)
        if members & group
    }
    assigned = {}
    for i, group in enumerate(groups):
        candidates = [(n, pid) for (pid, j), n in overlaps.items() if j == i]
        if not candidates:
            continue
        top = max(n for n, _ in candidates)
        winners = [pid for n, pid in candidates if n == top]
        if len(winners) == 1:
            pid = winners[0]
            competing = [n for (p, j), n in overlaps.items() if p == pid and j != i]
            if not competing or top > max(competing):
                assigned[i] = pid
    result = []
    for i, group in enumerate(groups):
        group_cases = [by_id[x] for x in sorted(group)]
        pid = assigned.get(i) or str(
            uuid5(NAMESPACE_URL, "baseline-pattern:" + "|".join(sorted(group)))
        )
        prior = old.get(pid)
        links = {case.id: PatternCaseLink(case_id=case.id) for case in group_cases}
        for item in feedback:
            if item.target_type != "pattern" or item.target_id != pid:
                continue
            op, payload = item.operation, item.payload
            case_id = payload.get("case_id")
            if op in {"exclude_case", "mark_case_irrelevant"} and case_id in by_id:
                links.setdefault(case_id, PatternCaseLink(case_id=case_id)).membership = "excluded"
            elif op in {"include_case", "mark_case_support"} and case_id in links:
                links[case_id].membership = "member"
            elif op in {"mark_counterexample", "mark_case_counterexample"} and case_id in links:
                links[case_id].outcome = "against_effect"
        members = [by_id[x.case_id] for x in links.values() if x.membership == "member"]
        if members:
            review = reviewer.review(members)
            if not isinstance(review, ReviewResult) or not all(
                (review.name, review.summary, review.mechanism)
            ):
                raise ValueError("reviewer must return a complete ReviewResult")
        else:
            review = ReviewResult(
                name=prior.name, summary=prior.summary, mechanism=prior.mechanism,
                accepted=False, conditions=prior.conditions, tags=prior.generated_tags,
            )
        name, tags = review.name, list(review.tags)
        for item in feedback:
            if item.target_type != "pattern" or item.target_id != pid:
                continue
            if item.operation in {"rename_pattern", "rename"}:
                name = item.payload["name"]
            elif item.operation in {"retag_pattern", "retag"}:
                tags = item.payload["tags"]
        evidence = [_evidence(repo, case, active_claims) for case in members]
        valid_members = [case for case, item in zip(members, evidence, strict=True) if item[0]]
        valid_evidence = [item for item in evidence if item[0]]
        origins = set().union(*(origin for _, origin, _, _ in valid_evidence))
        observed_count = sum(observed for _, _, observed, _ in valid_evidence)
        evidence_level = (
            "comparative_evidence"
            if any(comparative for _, _, _, comparative in valid_evidence)
            else "observational_outcomes"
            if observed_count
            else "pattern_only"
        )
        stats = PatternStats(
            distinct_primary_entities=len({c.primary_entity_id for c in valid_members}),
            distinct_origin_groups=len(origins),
            cases_with_observed_outcomes=observed_count,
            cases_without_outcomes=len(valid_members) - observed_count,
        )
        checks = [
            PromotionCheck(key="mechanism", label="案例采用同一种做法", passed=review.accepted),
            PromotionCheck(key="evidence", label="每个成员都有可用的行动证据",
                           passed=bool(members) and all(ok for ok, _, _, _ in evidence)),
            PromotionCheck(key="entities", label="独立主体",
                           passed=stats.distinct_primary_entities >= min_entities,
                           current=stats.distinct_primary_entities, required=min_entities),
            PromotionCheck(key="origins", label="独立来源", passed=len(origins) >= min_origins,
                           current=len(origins), required=min_origins),
        ]
        active = all(check.passed for check in checks)
        pattern = PatternDTO(
            id=pid,
            name=name,
            summary=review.summary,
            mechanism=review.mechanism,
            conditions=review.conditions,
            generated_tags=tags,
            status="active" if active else "candidate",
            evidence_level=evidence_level,
            case_links=list(links.values()),
            stats=stats,
            promotion_checks=checks,
            version=prior.version if prior else 1,
        )
        if prior and pattern.model_dump(exclude={"version"}) != prior.model_dump(
            exclude={"version"}
        ):
            pattern.version += 1
        repo.save_pattern(pattern)
        result.append(pid)
    for pid, pattern in old.items():
        if pid in result:
            continue
        targets = [result[i] for (old_id, i), n in overlaps.items() if old_id == pid and n]
        status = "superseded" if len(targets) == 1 else "disputed"
        superseded_by = targets[0] if len(targets) == 1 else None
        if (pattern.status, pattern.superseded_by) != (status, superseded_by):
            pattern.status = status
            pattern.superseded_by = superseded_by
            pattern.version += 1
            repo.save_pattern(pattern)
    return result
