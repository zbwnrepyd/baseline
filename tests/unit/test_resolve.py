from test_cases import prepare

from baseline.domain.models import DocumentDTO, EntityDTO, FeedbackDTO
from baseline.store.sqlite import SQLiteRepository


def test_entity_names_normalize_and_ambiguous_names_do_not_create_cases(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    repo.save_entity(EntityDTO(name="甲公司", canonical_key="甲公司", kind="company"))
    repo.save_entity(EntityDTO(name="甲公司", canonical_key="甲公司", kind="person"))
    doc, _, _ = prepare(repo, "one", "2026-01")
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == []


def test_source_group_feedback_is_replayed_and_unknown_remains_unknown(tmp_path):
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc = repo.save_document(DocumentDTO(title="one", raw_text="a", normalized_text="a", content_hash="a"))
    resolve_document(repo, doc.id)
    assert repo.get_document(doc.id).origin_group_id is None
    repo.save_feedback(FeedbackDTO(target_type="document", target_id=doc.id,
                                   operation="set_origin_group", payload={"origin_group_id": "source"}))
    resolve_document(repo, doc.id)
    assert repo.get_document(doc.id).origin_group_id == "source"


def test_same_origin_hint_collapses_reposts(tmp_path):
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    docs = [repo.save_document(DocumentDTO(title=str(i), raw_text=str(i), normalized_text=str(i),
                                           content_hash=str(i), origin_hint="Original source"))
            for i in range(2)]
    for doc in docs:
        resolve_document(repo, doc.id)
    assert repo.get_document(docs[0].id).origin_group_id == repo.get_document(docs[1].id).origin_group_id
    assert repo.get_document(docs[0].id).origin_group_id is not None
