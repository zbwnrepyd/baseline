import pytest
from pydantic import ValidationError

from baseline.discovery import ReviewResult, discover
from baseline.domain.models import (
    CaseDTO,
    ClaimDTO,
    DocumentDTO,
    EntityRef,
    Evidence,
    ExtractionResult,
    PatternStatement,
)
from baseline.store.sqlite import SQLiteRepository


class SameVectors:
    def __init__(self):
        self.texts = []

    def encode(self, texts):
        self.texts = list(texts)
        return [[1.0, 0.0] for _ in texts]


class GroundedReviewer:
    def __init__(self, accepted=True):
        self.accepted = accepted
        self.received = []

    def review(self, cases):
        self.received = cases
        return ReviewResult(
            name="免费工具触达用户", summary="企业发布免费工具，让潜在用户接触产品。",
            mechanism="结果与作用机制仍需另行验证", accepted=self.accepted,
            statement=PatternStatement(actor="企业", action="发布免费工具",
                                       target="潜在用户", text="企业发布免费工具，让潜在用户接触产品。"),
            supporting_claim_ids={c.id: c.action_claim_ids for c in cases},
        )


def add(repo, index, *, event_status="actual", pattern_text="自由摘要", extra_action=False):
    text = f"企业{index}发布免费工具。企业{index}提高价格。"
    doc = repo.save_document(DocumentDTO(
        title=text, raw_text=text, normalized_text=text, content_hash=str(index),
        origin_group_id=f"origin-{index}",
    ))
    quote = f"企业{index}发布免费工具。"
    claim = ClaimDTO(
        document_id=doc.id, subject=EntityRef(text=f"企业{index}", kind="company", entity_id=f"e{index}"),
        predicate="发布", object=EntityRef(text="免费工具"), modality="reported",
        event_status=event_status, evidence=Evidence(quote=quote, start=0, end=len(quote)),
    )
    claims = [claim]
    if extra_action:
        quote2 = f"企业{index}提高价格。"
        claims.append(claim.model_copy(update={
            "predicate": "提高", "object": EntityRef(text="价格"),
            "evidence": Evidence(quote=quote2, start=len(quote), end=len(text)),
        }))
    ids = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=claims))
    repo.save_case(CaseDTO(
        id=f"c{index}", primary_entity_id=f"e{index}", subject_name=f"企业{index}",
        action="模型摘要", action_claim_ids=ids, pattern_text=pattern_text,
    ))


def test_single_action_is_a_case_not_a_discovered_pattern(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    add(repo, 0)
    reviewer = GroundedReviewer()
    assert discover(repo, SameVectors(), reviewer) == []
    assert reviewer.received == []
    assert repo.list_patterns() == []


@pytest.mark.parametrize("status", ["planned", "negated", "uncertain", None])
def test_reported_does_not_mean_action_actually_happened(tmp_path, status):
    repo = SQLiteRepository(tmp_path / "db")
    for i in range(3):
        add(repo, i, event_status=status)
    assert discover(repo, SameVectors(), GroundedReviewer()) == []


def test_rejected_similarity_group_is_not_published_as_a_pattern(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    for i in range(3):
        add(repo, i)
    assert discover(repo, SameVectors(), GroundedReviewer(accepted=False)) == []
    assert repo.list_patterns() == []


def test_discovery_uses_claim_relations_and_persists_subject_witnesses(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    for i in range(3):
        add(repo, i, pattern_text="主题相同但完全无关的旧摘要")
    embedder, reviewer = SameVectors(), GroundedReviewer()
    pid = discover(repo, embedder, reviewer)[0]
    assert all("主题相同" not in t and "发布" in t and "免费工具" in t for t in embedder.texts)
    assert all(c.action_claims[0].evidence.quote for c in reviewer.received)
    pattern = repo.get_pattern(pid)
    assert pattern.statement.actor in pattern.statement.text
    assert len(pattern.witnesses) == 3
    assert {w.subject_name for w in pattern.witnesses} == {"企业0", "企业1", "企业2"}
    for witness in pattern.witnesses:
        claim = repo.get_claim(witness.claim_id)
        assert witness.document_id == claim.document_id
        assert witness.evidence_quote == claim.evidence.quote


def test_bundle_of_unrelated_actions_cannot_supply_one_pattern_member(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    for i in range(3):
        add(repo, i, extra_action=True)
    assert discover(repo, SameVectors(), GroundedReviewer()) == []


def test_copies_of_same_undated_action_do_not_establish_repetition(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    for i in range(3):
        add(repo, i)
        claim = repo.list_claims()[i]
        claim.subject.entity_id = "same-entity"
        repo.save_claim(claim)
        case = repo.get_case(f"c{i}")
        case.primary_entity_id = "same-entity"
        repo.save_case(case)
    assert discover(repo, SameVectors(), GroundedReviewer()) == []


def test_reviewer_cannot_support_a_member_with_another_members_claim(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    for i in range(3):
        add(repo, i)

    class WrongSupport(GroundedReviewer):
        def review(self, cases):
            result = super().review(cases)
            result.supporting_claim_ids[cases[0].id] = cases[1].action_claim_ids
            return result

    with pytest.raises(ValueError, match="member's actual action claims"):
        discover(repo, SameVectors(), WrongSupport())
    assert repo.list_patterns() == []


def test_pattern_cannot_use_an_unresolved_pronoun_as_its_actor():
    with pytest.raises(ValidationError, match="actor"):
        PatternStatement(actor="主体", action="采用方法", text="主体采用方法。")


@pytest.mark.parametrize("values", [
    {"actor": " ", "action": "发布免费工具", "text": "发布免费工具。"},
    {"actor": "企业", "action": " ", "text": "企业发布免费工具。"},
    {"actor": "企业", "action": "发布免费工具", "text": " "},
    {"actor": "企业", "action": "发布免费工具", "text": "企业。"},
])
def test_pattern_statement_requires_explicit_actor_and_action(values):
    with pytest.raises(ValidationError):
        PatternStatement(**values)


def test_pattern_statement_strips_surrounding_whitespace():
    statement = PatternStatement(actor=" 企业 ", action=" 发布免费工具 ", text=" 企业发布免费工具。 ")
    assert statement.actor == "企业"
    assert statement.action == "发布免费工具"
    assert statement.text == "企业发布免费工具。"


def test_reported_planned_result_does_not_count_as_observed_effect(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    for i in range(3):
        add(repo, i)
    claim = repo.list_claims()[0].model_copy(deep=True)
    claim.id = None
    claim.predicate = "计划达到"
    claim.event_status = "planned"
    claim.causal_relation = "supported_by_comparison"
    ids = repo.save_extraction(ExtractionResult(
        document_id=claim.document_id, claims=[repo.list_claims()[0], claim],
    ))
    case = repo.get_case("c0")
    case.outcome_claim_ids = [ids[1]]
    repo.save_case(case)
    pid = discover(repo, SameVectors(), GroundedReviewer())[0]
    pattern = repo.get_pattern(pid)
    assert pattern.evidence_level == "pattern_only"
    assert pattern.stats.cases_with_observed_outcomes == 0


def test_synonymous_action_evidence_does_not_disqualify_a_case(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    for i in range(3):
        add(repo, i)
        first = repo.get_claim(repo.get_case(f"c{i}").action_claim_ids[0])
        # Two descriptions of the same action retain their source claims.
        alternative = first.model_copy(deep=True, update={"predicate": "上线", "id": None})
        ids = repo.save_extraction(ExtractionResult(document_id=first.document_id, claims=[first, alternative]))
        case = repo.get_case(f"c{i}")
        case.action_claim_ids = ids
        repo.save_case(case)
    assert len(discover(repo, SameVectors(), GroundedReviewer())) == 1
