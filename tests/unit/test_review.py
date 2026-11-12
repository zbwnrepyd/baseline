import pytest

from baseline.domain.models import (
    ClaimDTO,
    DocumentDTO,
    EntityDTO,
    EntityRef,
    Evidence,
    ExtractionResult,
    FeedbackDTO,
)
from baseline.store.sqlite import SQLiteRepository


@pytest.fixture
def repo(tmp_path):
    repo = SQLiteRepository(tmp_path / "review.sqlite")
    text = "甲公司采用工具"
    doc = DocumentDTO(
        id="doc",
        title="文档",
        raw_text=text,
        normalized_text=text,
        content_hash="doc-hash",
        origin_group_id="old",
    )
    repo.save_document(doc)
    claim = ClaimDTO(
        document_id=doc.id,
        subject=EntityRef(text="甲公司"),
        predicate="采用",
        object=EntityRef(text="工具"),
        evidence=Evidence(quote=text, start=0, end=len(text)),
    )
    claim_id = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim]))[0]
    repo.save_entity(EntityDTO(id="entity", name="甲公司", canonical_key="甲公司"))
    return repo, claim_id


def test_upstream_feedback_replays_after_reextraction(repo):
    from baseline.review import apply_feedback, replay_upstream_feedback

    repo, claim_id = repo
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="claim",
            target_id=claim_id,
            operation="correct_claim",
            payload={"changes": {"predicate": "试用"}},
        ),
    )
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="claim",
            target_id=claim_id,
            operation="link_entity",
            payload={"role": "subject", "entity_id": "entity"},
        ),
    )
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="document",
            target_id="doc",
            operation="set_origin_group",
            payload={"origin_group_id": "verified-origin"},
        ),
    )
    claim = repo.get_claim(claim_id)
    assert claim.predicate == "试用"
    assert claim.subject.entity_id == "entity"
    assert repo.get_document("doc").origin_group_id == "verified-origin"

    claim.predicate = "采用"
    claim.subject.entity_id = None
    claim.id = None
    repo.save_extraction(ExtractionResult(document_id="doc", claims=[claim]))
    assert repo.list_claims("doc")[0].id != claim_id
    doc = repo.get_document("doc")
    doc.origin_group_id = "old"
    repo.update_document(doc)
    replay_upstream_feedback(repo)
    active_claim = repo.list_claims("doc")[0]
    assert active_claim.predicate == "试用"
    assert active_claim.subject.entity_id == "entity"
    assert repo.get_document("doc").origin_group_id == "verified-origin"


def test_upstream_feedback_rejects_invalid_reference_before_logging(repo):
    from baseline.review import apply_feedback

    repo, claim_id = repo
    with pytest.raises(LookupError):
        apply_feedback(
            repo,
            FeedbackDTO(
                target_type="claim",
                target_id=claim_id,
                operation="link_entity",
                payload={"role": "subject", "entity_id": "missing"},
            ),
        )
    assert repo.list_feedback() == []


def test_reextraction_ambiguity_requires_review(repo):
    from baseline.review import apply_feedback, replay_upstream_feedback

    repo, claim_id = repo
    apply_feedback(
        repo,
        FeedbackDTO(
            target_type="claim",
            target_id=claim_id,
            operation="correct_claim",
            payload={"changes": {"predicate": "试用"}},
        ),
    )
    claim = repo.get_claim(claim_id)
    claim.predicate = "采用"
    claim.id = None
    repo.save_extraction(
        ExtractionResult(document_id="doc", claims=[claim, claim.model_copy(deep=True)])
    )
    with pytest.raises(ValueError, match="ambiguous"):
        replay_upstream_feedback(repo)
    assert all(item.predicate == "采用" for item in repo.list_claims("doc"))
