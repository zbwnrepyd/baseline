from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from baseline.domain.models import ClaimDTO, DocumentDTO, EntityRef, Evidence, ExtractionResult


def document():
    text = "甲推出工具并提高价格。"
    return DocumentDTO(title="材料", raw_text=text, normalized_text=text, content_hash="hash-1")


def claim(doc_id, predicate, obj):
    return ClaimDTO(
        document_id=doc_id,
        subject=EntityRef(text="甲"),
        predicate=predicate,
        object=EntityRef(text=obj),
        evidence=Evidence(quote="甲推出工具并提高价格。", start=0, end=11),
    )


def test_database_initialization_is_idempotent_and_import_deduplicates(tmp_path):
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    first = db.save_document(document())
    db.initialize()
    duplicate = db.save_document(document())
    assert duplicate.id == first.id
    assert len(db.list_documents()) == 1


def test_parallel_document_imports_return_the_same_id(tmp_path):
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    workers = 8
    start = Barrier(workers)

    def save(_):
        start.wait()
        return db.save_document(document()).id

    with ThreadPoolExecutor(max_workers=workers) as pool:
        assert len(set(pool.map(save, range(workers)))) == 1
    assert len(db.list_documents()) == 1


def test_reextract_preserves_each_claim_id_when_order_changes(tmp_path):
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    doc = db.save_document(document())
    initial = ExtractionResult(
        document_id=doc.id,
        claims=[claim(doc.id, "推出", "工具"), claim(doc.id, "提高", "价格")],
    )
    db.save_extraction(initial)
    before = {c.predicate: c.id for c in db.list_claims(doc.id)}
    rerun = ExtractionResult(
        document_id=doc.id,
        claims=[claim(doc.id, "提高", "价格"), claim(doc.id, "推出", "工具")],
    )
    db.save_extraction(rerun)
    after = {c.predicate: c.id for c in db.list_claims(doc.id)}
    assert before == after
    assert len(set(after.values())) == 2


def test_incorrect_quote_offsets_are_marked_for_review(tmp_path):
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    doc = db.save_document(document())
    item = claim(doc.id, "推出", "工具")
    item.evidence.start = 1
    item.evidence.end = 10
    db.save_extraction(ExtractionResult(document_id=doc.id, claims=[item]))
    assert db.list_claims(doc.id)[0].review_state == "needs_review"


def test_partial_extraction_keeps_previously_successful_claims(tmp_path):
    from baseline.domain.models import ExtractionError
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    doc = db.save_document(document())
    db.save_extraction(
        ExtractionResult(
            document_id=doc.id,
            claims=[claim(doc.id, "推出", "工具"), claim(doc.id, "提高", "价格")],
        )
    )
    db.save_extraction(
        ExtractionResult(
            document_id=doc.id,
            claims=[claim(doc.id, "推出", "工具")],
            errors=[ExtractionError(segment_index=1, message="invalid JSON")],
        )
    )
    assert {c.predicate for c in db.list_claims(doc.id)} == {"推出", "提高"}


def test_entity_alias_origin_hint_and_draft_binding_are_persisted(tmp_path):
    from baseline.domain.models import CaseDraft, ClaimRef, EntityAliasDTO, EntityDTO
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    doc = db.save_document(document())
    draft = CaseDraft(
        subject_text="甲", action="推出工具", claim_refs=[ClaimRef(claim_index=0, role="action")]
    )
    db.save_extraction(
        ExtractionResult(
            document_id=doc.id,
            origin_hint="采访原文",
            claims=[claim(doc.id, "推出", "工具")],
            case_drafts=[draft],
        )
    )
    entity = EntityDTO(name="甲", canonical_key="甲")
    db.save_entity(entity)
    db.save_entity_alias(EntityAliasDTO(entity_id=entity.id, alias="公司甲", normalized_alias="公司甲"))
    assert db.get_document(doc.id).origin_hint == "采访原文"
    assert db.list_entity_aliases()[0].entity_id == entity.id
    db.bind_case_draft(draft.id, "case-1")
    assert db.list_case_drafts(doc.id)[0].case_id == "case-1"

    saved = db.list_claims(doc.id)[0]
    saved.subject.entity_id = entity.id
    db.save_claim(saved)
    assert db.get_claim(saved.id).subject.entity_id == entity.id


def test_untrusted_claim_id_cannot_overwrite_another_document(tmp_path):
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    first_doc = db.save_document(document())
    first_id = db.save_extraction(
        ExtractionResult(document_id=first_doc.id, claims=[claim(first_doc.id, "推出", "工具")])
    )[0]
    text = "报道：甲推出工具并提高价格。"
    second_doc = db.save_document(
        DocumentDTO(title="另一篇", raw_text=text, normalized_text=text, content_hash="hash-2")
    )
    injected = claim(second_doc.id, "推出", "工具")
    injected.id = first_id
    injected.evidence.start = 3
    injected.evidence.end = 14
    second_id = db.save_extraction(ExtractionResult(document_id=second_doc.id, claims=[injected]))[0]
    assert second_id != first_id
    assert db.get_claim(first_id).document_id == first_doc.id
    assert db.get_claim(second_id).document_id == second_doc.id
