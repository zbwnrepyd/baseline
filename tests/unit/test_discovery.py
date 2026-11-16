import pytest

from baseline.domain.models import (
    CaseDTO,
    ClaimDTO,
    DocumentDTO,
    EntityRef,
    Evidence,
    ExtractionResult,
    FeedbackDTO,
    PatternStatement,
)
from baseline.store.sqlite import SQLiteRepository


class Embedder:
    def encode(self, texts):
        return [[1.0, 0.0] for _ in texts]


class Reviewer:
    def review(self, cases):
        from baseline.discovery import ReviewResult

        return ReviewResult(
            name="共同方法", summary="共同方法", mechanism="共同机制", accepted=True,
            statement=PatternStatement(actor="企业", action="采用共同方法", text="企业采用共同方法。"),
            supporting_claim_ids={c.id: c.action_claim_ids for c in cases},
        )


@pytest.fixture
def repo(tmp_path):
    repo = SQLiteRepository(tmp_path / "test.sqlite")
    for i in range(4):
        text = f"主体{i}采用共同方法"
        doc = DocumentDTO(
            id=f"d{i}",
            title=text,
            raw_text=text,
            normalized_text=text,
            content_hash=f"hash{i}",
            origin_group_id=f"origin{i % 2}",
            source_reliability=3,
        )
        repo.save_document(doc)
        claim = ClaimDTO(
            document_id=doc.id,
            subject=EntityRef(text=f"主体{i}", entity_id=f"e{i}"),
            event_status="actual",
            predicate="采用",
            object=EntityRef(text="共同方法"),
            evidence=Evidence(quote=text, start=0, end=len(text)),
        )
        claim_id = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim]))[0]
        repo.save_case(
            CaseDTO(
                id=f"c{i}",
                primary_entity_id=f"e{i}",
                action="采用共同方法",
                action_claim_ids=[claim_id],
                pattern_text="共同方法",
                source_origin_ids=[doc.origin_group_id],
            )
        )
    return repo


def test_promotion_and_stable_id(repo):
    from baseline.discovery import discover

    ids = discover(repo, Embedder(), Reviewer())
    pattern = repo.get_pattern(ids[0])
    assert pattern.status == "active"
    assert pattern.stats.distinct_primary_entities == 4
    assert pattern.stats.distinct_origin_groups == 2
    assert discover(repo, Embedder(), Reviewer()) == ids


def test_discovery_with_no_remaining_cases_retires_previous_pattern(repo, monkeypatch):
    from baseline.discovery import discover

    pattern_id = discover(repo, Embedder(), Reviewer())[0]
    monkeypatch.setattr(repo, "list_cases", list)
    assert discover(repo, Embedder(), Reviewer()) == []
    assert repo.get_pattern(pattern_id).status == "archived"


def test_promotion_checks_explain_actual_custom_thresholds_and_reviewer_result(repo):
    from baseline.discovery import discover

    pid = discover(repo, Embedder(), Reviewer(), min_entities=5, min_origins=3)[0]
    pattern = repo.get_pattern(pid)
    checks = {item.key: item for item in pattern.promotion_checks}
    assert checks["mechanism"].passed
    assert checks["evidence"].passed
    assert (checks["entities"].current, checks["entities"].required) == (4, 5)
    assert not checks["entities"].passed
    assert (checks["origins"].current, checks["origins"].required) == (2, 3)
    assert not checks["origins"].passed
    assert pattern.status == "candidate"


def test_feedback_replayed_before_promotion(repo):
    from baseline.discovery import discover
    from baseline.review import apply_feedback

    pattern_id = discover(repo, Embedder(), Reviewer())[0]
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="pattern",
            target_id=pattern_id,
            operation="exclude_case",
            payload={"case_id": "c0"},
        ),
    )
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="pattern",
            target_id=pattern_id,
            operation="mark_counterexample",
            payload={"case_id": "c1"},
        ),
    )
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="pattern",
            target_id=pattern_id,
            operation="rename_pattern",
            payload={"name": "人工名称"},
        ),
    )
    discover(repo, Embedder(), Reviewer())
    pattern = repo.get_pattern(pattern_id)
    links = {x.case_id: x for x in pattern.case_links}
    assert links["c0"].membership == "excluded"
    assert links["c1"].outcome == "against_effect"
    assert pattern.name == "人工名称"
    assert pattern.stats.distinct_primary_entities == 3
    assert pattern.status == "active"


def test_cannot_link_prevents_clustering(repo):
    from baseline.discovery import discover
    from baseline.review import apply_feedback

    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="case", target_id="c0", operation="cannot_link", payload={"case_id": "c1"}
        ),
    )
    ids = discover(repo, Embedder(), Reviewer())
    groups = [
        {x.case_id for x in repo.get_pattern(i).case_links if x.membership == "member"} for i in ids
    ]
    assert not any({"c0", "c1"} <= group for group in groups)


def test_unknown_origin_and_unreliable_quote_block_promotion(repo):
    from baseline.discovery import discover

    for doc in repo.list_documents():
        doc.origin_group_id = None
        repo.update_document(doc)
    pid = discover(repo, Embedder(), Reviewer())[0]
    assert repo.get_pattern(pid).stats.distinct_origin_groups == 0
    assert repo.get_pattern(pid).status == "candidate"
    for doc in repo.list_documents():
        doc.origin_group_id = doc.id
        doc.normalized_text = "引文已不匹配"
        repo.update_document(doc)
    discover(repo, Embedder(), Reviewer())
    assert repo.get_pattern(pid).status == "archived"


def test_transitive_constraint_conflict_is_explicit_and_no_patterns_written(repo):
    from baseline.discovery import discover
    from baseline.review import apply_feedback

    for a, b, op in [
        ("c0", "c1", "must_link"),
        ("c1", "c2", "must_link"),
        ("c0", "c2", "cannot_link"),
    ]:
        apply_feedback(
            repo, FeedbackDTO(target_type="case", target_id=a, operation=op, payload={"case_id": b})
        )
    with pytest.raises(ValueError, match="conflicting"):
        discover(repo, Embedder(), Reviewer())
    assert repo.list_patterns() == []
    assert len(repo.list_feedback()) == 3


def test_split_survives_repeated_discovery(repo):
    from baseline.discovery import discover
    from baseline.review import apply_feedback

    pid = discover(repo, Embedder(), Reviewer())[0]
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="pattern",
            target_id=pid,
            operation="split_pattern",
            payload={"case_ids": ["c0", "c1"]},
        ),
    )
    first = discover(repo, Embedder(), Reviewer())
    second = discover(repo, Embedder(), Reviewer())
    assert first == second
    groups = [
        {x.case_id for x in repo.get_pattern(i).case_links if x.membership == "member"}
        for i in second
    ]
    assert {"c0", "c1"} in groups
    assert {"c2", "c3"} in groups


def test_split_majority_survives_repeated_discovery(repo):
    from baseline.discovery import discover
    from baseline.review import apply_feedback

    pid = discover(repo, Embedder(), Reviewer())[0]
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="pattern",
            target_id=pid,
            operation="split_pattern",
            payload={"case_ids": ["c0", "c1", "c2"]},
        ),
    )
    first = discover(repo, Embedder(), Reviewer())
    second = discover(repo, Embedder(), Reviewer())
    groups = [
        {x.case_id for x in repo.get_pattern(i).case_links if x.membership == "member"}
        for i in second
    ]
    assert first == second
    assert {"c0", "c1", "c2"} in groups
    assert {"c3"} not in groups  # A singleton remains an ungrouped Case.


def test_merge_survives_repeated_discovery(repo):
    from baseline.discovery import discover
    from baseline.review import apply_feedback

    class SeparateEmbedder:
        def encode(self, texts):
            return [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0], [0.0, 1.0]]

    ids = discover(repo, SeparateEmbedder(), Reviewer())
    assert len(ids) == 2
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="pattern",
            target_id=ids[0],
            operation="merge_patterns",
            payload={"pattern_id": ids[1]},
        ),
    )
    first = discover(repo, SeparateEmbedder(), Reviewer())
    second = discover(repo, SeparateEmbedder(), Reviewer())
    assert first == second
    assert len(first) == 1
    assert len(repo.get_pattern(first[0]).case_links) == 4


def test_null_source_rating_does_not_block_valid_quotes(repo):
    from baseline.discovery import discover

    for doc in repo.list_documents():
        doc.source_reliability = None
        repo.update_document(doc)
    pid = discover(repo, Embedder(), Reviewer())[0]
    assert repo.get_pattern(pid).status == "active"


def test_mechanism_rejection_blocks_promotion(repo):
    from baseline.discovery import discover

    class RejectReviewer(Reviewer):
        def review(self, cases):
            result = super().review(cases)
            result.accepted = False
            return result

    assert discover(repo, Embedder(), RejectReviewer()) == []
    assert repo.list_patterns() == []


def test_case_needing_review_does_not_count_toward_promotion(repo):
    from baseline.discovery import discover

    case = repo.get_case("c0")
    case.review_state = "needs_review"
    repo.save_case(case)
    pid = discover(repo, Embedder(), Reviewer())[0]
    assert repo.get_pattern(pid).status == "active"
    assert {link.case_id for link in repo.get_pattern(pid).case_links} == {"c1", "c2", "c3"}


def test_missing_actual_action_defers_linked_component_but_not_other_cases(repo):
    from baseline.discovery import discover
    from baseline.review import apply_feedback

    case = repo.get_case("c0")
    claim = repo.get_claim(case.action_claim_ids[0])
    claim.event_status = None
    repo.save_claim(claim)
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="case", target_id="c0", operation="must_link", payload={"case_id": "c1"}
        ),
    )
    ids = discover(repo, Embedder(), Reviewer())
    members = {link.case_id for pid in ids for link in repo.get_pattern(pid).case_links}
    assert members == {"c2", "c3"}
    claim.event_status = "actual"
    repo.save_claim(claim)
    ids = discover(repo, Embedder(), Reviewer())
    groups = [{link.case_id for link in repo.get_pattern(pid).case_links} for pid in ids]
    assert any({"c0", "c1"} <= group for group in groups)


def test_all_missing_actual_actions_retires_previously_active_patterns(repo):
    from baseline.discovery import discover

    pid = discover(repo, Embedder(), Reviewer())[0]
    for claim in repo.list_claims():
        claim.event_status = None
        repo.save_claim(claim)
    assert discover(repo, Embedder(), Reviewer()) == []
    assert repo.get_pattern(pid).status == "archived"


@pytest.mark.parametrize(
    ("modality", "relation", "valid_quote", "expected"),
    [
        ("reported", "none", True, "observational_outcomes"),
        ("observed", "supported_by_comparison", True, "comparative_evidence"),
        ("reported", "asserted", True, "observational_outcomes"),
        ("forecast", "supported_by_comparison", True, "pattern_only"),
        ("hypothesis", "none", True, "pattern_only"),
        ("observed", "supported_by_comparison", False, "pattern_only"),
    ],
)
def test_evidence_level_requires_reliable_observed_outcome(
    repo, modality, relation, valid_quote, expected
):
    from baseline.discovery import discover

    text = "此次行动后结果上升"
    doc = DocumentDTO(
        id="outcome-doc",
        title=text,
        raw_text=text,
        normalized_text=text,
        content_hash="outcome-hash",
        origin_group_id="outcome-origin",
    )
    repo.save_document(doc)
    claim = ClaimDTO(
        document_id=doc.id,
        subject=EntityRef(text="主体0"),
        predicate="结果",
        object=EntityRef(text="上升"),
        modality=modality,
        event_status="actual",
        causal_relation=relation,
        evidence=Evidence(quote=text if valid_quote else "不匹配", start=0, end=len(text)),
    )
    claim_id = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim]))[0]
    case = repo.get_case("c0")
    case.outcome_claim_ids = [claim_id]
    repo.save_case(case)
    pid = discover(repo, Embedder(), Reviewer())[0]
    pattern = repo.get_pattern(pid)
    assert pattern.evidence_level == expected
    assert pattern.stats.cases_with_observed_outcomes == (0 if expected == "pattern_only" else 1)


def test_unrelated_context_origin_does_not_promote(repo):
    from baseline.discovery import discover

    for doc in repo.list_documents():
        doc.origin_group_id = "one-action-origin"
        repo.update_document(doc)
    text = "外部观察者提出一种看法"
    doc = DocumentDTO(
        id="context-doc",
        title="背景",
        raw_text=text,
        normalized_text=text,
        content_hash="context-hash",
        origin_group_id="unrelated-origin",
    )
    repo.save_document(doc)
    claim = ClaimDTO(
        document_id=doc.id,
        subject=EntityRef(text="观察者"),
        predicate="提出",
        object=EntityRef(text="看法"),
        modality="opinion",
        evidence=Evidence(quote=text, start=0, end=len(text)),
    )
    context_id = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim]))[0]
    case = repo.get_case("c0")
    case.context_claim_ids = [context_id]
    repo.save_case(case)
    pid = discover(repo, Embedder(), Reviewer())[0]
    pattern = repo.get_pattern(pid)
    assert pattern.stats.distinct_origin_groups == 1
    assert pattern.status == "candidate"


def test_retracted_action_claims_cannot_support_active_pattern(repo):
    from baseline.discovery import discover

    pid = discover(repo, Embedder(), Reviewer())[0]
    assert repo.get_pattern(pid).status == "active"
    for doc in repo.list_documents():
        repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[]))
    assert discover(repo, Embedder(), Reviewer()) == []
    pattern = repo.get_pattern(pid)
    assert pattern.status == "archived"
    assert len(pattern.case_links) == 4


def test_retracted_case_not_counted_even_if_outcome_remains_active(repo):
    from baseline.discovery import discover

    text = "独立结果报告显示增长"
    doc = DocumentDTO(
        id="result-doc",
        title="结果",
        raw_text=text,
        normalized_text=text,
        content_hash="result-hash",
        origin_group_id="result-origin",
    )
    repo.save_document(doc)
    claim = ClaimDTO(
        document_id=doc.id,
        subject=EntityRef(text="主体0"),
        predicate="报告",
        object=EntityRef(text="增长"),
        modality="reported",
        causal_relation="supported_by_comparison",
        event_status="actual",
        evidence=Evidence(quote=text, start=0, end=len(text)),
    )
    result_id = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim]))[0]
    case = repo.get_case("c0")
    case.outcome_claim_ids = [result_id]
    repo.save_case(case)
    pid = discover(repo, Embedder(), Reviewer())[0]
    assert repo.get_pattern(pid).stats.cases_with_observed_outcomes == 1
    repo.save_extraction(ExtractionResult(document_id="d0", claims=[]))
    assert discover(repo, Embedder(), Reviewer()) == [pid]
    pattern = repo.get_pattern(pid)
    assert pattern.stats.distinct_primary_entities == 3
    assert pattern.stats.cases_with_observed_outcomes == 0
    assert pattern.stats.cases_without_outcomes == 3
    assert pattern.evidence_level == "pattern_only"
    assert pattern.status == "active"
    assert {link.case_id for link in pattern.case_links} == {"c1", "c2", "c3"}


def test_reviewer_uses_final_members_including_counterexamples(repo):
    from baseline.discovery import ReviewResult, discover
    from baseline.review import apply_feedback

    class MembershipReviewer:
        def review(self, cases):
            ids = {case.id for case in cases}
            return ReviewResult(
                name="成员描述", summary=",".join(sorted(ids)), mechanism="共同机制",
                accepted="c0" not in ids and "c1" in ids,
                statement=PatternStatement(actor="企业", action="采用共同方法", text="企业采用共同方法。"),
                supporting_claim_ids={c.id: c.action_claim_ids for c in cases},
            )

    pid = discover(repo, Embedder(), Reviewer())[0]
    for operation, case_id in [("exclude_case", "c0"), ("mark_counterexample", "c1")]:
        apply_feedback(repo, FeedbackDTO(target_type="pattern", target_id=pid,
                                        operation=operation, payload={"case_id": case_id}))
    assert discover(repo, Embedder(), MembershipReviewer()) == [pid]
    pattern = repo.get_pattern(pid)
    assert pattern.status == "active"
    assert pattern.summary == "c1,c2,c3"
    assert {link.case_id: link.outcome for link in pattern.case_links}["c1"] == "against_effect"


def test_all_excluded_keeps_identity_and_decisions_on_later_discovery(repo):
    from baseline.discovery import discover
    from baseline.review import apply_feedback

    class NonemptyReviewer(Reviewer):
        def review(self, cases):
            assert cases
            return super().review(cases)

    pid = discover(repo, Embedder(), Reviewer())[0]
    for case_id in ("c0", "c1", "c2", "c3"):
        apply_feedback(repo, FeedbackDTO(target_type="pattern", target_id=pid,
                                        operation="exclude_case", payload={"case_id": case_id}))
    assert discover(repo, Embedder(), NonemptyReviewer()) == []
    assert repo.get_pattern(pid).status == "archived"
    assert discover(repo, Embedder(), NonemptyReviewer()) == []
    links = {link.case_id: link.membership for link in repo.get_pattern(pid).case_links}
    assert links == {"c0": "excluded", "c1": "excluded", "c2": "excluded", "c3": "excluded"}
    for case_id in ("c0", "c1"):
        apply_feedback(repo, FeedbackDTO(target_type="pattern", target_id=pid,
                                        operation="include_case", payload={"case_id": case_id}))
    assert discover(repo, Embedder(), NonemptyReviewer()) == [pid]
    assert {link.case_id: link.membership for link in repo.get_pattern(pid).case_links}["c0"] == "member"
