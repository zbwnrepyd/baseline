import pytest

from baseline.domain.models import ExtractionResult, FeedbackDTO
from baseline.services.commands import CommandService
from baseline.services.demo import demo_records
from baseline.store.sqlite import SQLiteRepository


def test_other_document_still_processes_when_old_feedback_cannot_be_replayed(tmp_path):
    repo = SQLiteRepository(tmp_path / "feedback.sqlite3")
    service = CommandService(repo)
    first, second = demo_records()[:2]
    document_a = service.import_document(title=first.title, text=first.text)
    service.process(document_a.id, "fixture")
    claim = repo.list_claims(document_a.id)[0]
    service.record_feedback(FeedbackDTO(
        target_type="claim", target_id=claim.id, operation="correct_claim",
        payload={"changes": {"predicate": "修正后的行动"}},
    ))
    repo.save_extraction(ExtractionResult(document_id=document_a.id))

    document_b = service.import_document(title=second.title, text=second.text)
    report = service.process(document_b.id, "fixture")
    assert report["case_count"] == 1
    assert repo.get_document(document_b.id).status == "processed"

    from baseline.review import replay_upstream_feedback

    with pytest.raises(ValueError, match="missing or ambiguous"):
        replay_upstream_feedback(repo, document_a.id)
