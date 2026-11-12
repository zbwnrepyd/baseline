import pytest
from pydantic import ValidationError


def test_extraction_requires_a_valid_action_claim_reference():
    from baseline.domain.models import CaseDraft, ClaimRef, ExtractionResult

    draft = CaseDraft(
        subject_text="甲", action="推出工具", claim_refs=[ClaimRef(claim_index=0, role="outcome")]
    )
    with pytest.raises(ValidationError, match="action"):
        ExtractionResult(document_id="doc-1", claims=[], case_drafts=[draft])


def test_pattern_membership_and_effect_are_independent():
    from baseline.domain.models import PatternCaseLink

    link = PatternCaseLink(case_id="case-1", membership="member", outcome="against_effect")
    assert link.membership == "member"
    assert link.outcome == "against_effect"


def test_missing_evidence_cannot_be_marked_automatic():
    from baseline.domain.models import ClaimDTO, EntityRef, Evidence

    claim = ClaimDTO(
        document_id="doc-1",
        subject=EntityRef(text="甲"),
        predicate="推出",
        object=EntityRef(text="工具"),
        evidence=Evidence(quote="甲推出工具"),
    )
    assert claim.review_state == "needs_review"
