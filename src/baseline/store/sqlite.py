import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from baseline.domain.models import (
    CaseDTO,
    ClaimDTO,
    DocumentDTO,
    EntityAliasDTO,
    EntityDTO,
    ExtractionResult,
    FeedbackDTO,
    PatternDTO,
    StoredCaseDraft,
    StoredClaimRef,
    new_id,
)


class SQLiteRepository:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def initialize(self) -> None:
        with self._session() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, content_hash TEXT NOT NULL UNIQUE,
                    source_url TEXT, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS entities (
                    id TEXT PRIMARY KEY, canonical_key TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS entities_key ON entities(canonical_key);
                CREATE TABLE IF NOT EXISTS entity_aliases (
                    id TEXT PRIMARY KEY, entity_id TEXT NOT NULL REFERENCES entities(id),
                    normalized_alias TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS aliases_key ON entity_aliases(normalized_alias);
                CREATE TABLE IF NOT EXISTS claims (
                    id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
                    active INTEGER NOT NULL DEFAULT 1, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS claims_document ON claims(document_id, active);
                CREATE TABLE IF NOT EXISTS case_drafts (
                    id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
                    case_id TEXT, active INTEGER NOT NULL DEFAULT 1, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS drafts_document ON case_drafts(document_id, active);
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY, primary_entity_id TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS case_claims (
                    case_id TEXT NOT NULL REFERENCES cases(id),
                    claim_id TEXT NOT NULL REFERENCES claims(id), role TEXT NOT NULL,
                    PRIMARY KEY(case_id, claim_id, role)
                );
                CREATE TABLE IF NOT EXISTS patterns (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pattern_cases (
                    pattern_id TEXT NOT NULL REFERENCES patterns(id),
                    case_id TEXT NOT NULL REFERENCES cases(id),
                    membership TEXT NOT NULL, outcome TEXT NOT NULL,
                    PRIMARY KEY(pattern_id, case_id)
                );
                CREATE TABLE IF NOT EXISTS pattern_versions (
                    pattern_id TEXT NOT NULL, version INTEGER NOT NULL,
                    payload TEXT NOT NULL, PRIMARY KEY(pattern_id, version)
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    id TEXT PRIMARY KEY, target_type TEXT NOT NULL, target_id TEXT NOT NULL,
                    operation TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS feedback_target ON feedback(target_type, target_id);
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS embeddings (
                    object_type TEXT NOT NULL, object_id TEXT NOT NULL,
                    model_id TEXT NOT NULL, content_hash TEXT NOT NULL, vector_blob BLOB NOT NULL,
                    PRIMARY KEY(object_type, object_id, model_id)
                );
                """
            )

    def save_document(self, document: DocumentDTO) -> DocumentDTO:
        with self._session() as db:
            row = db.execute(
                "SELECT payload FROM documents WHERE content_hash = ?", (document.content_hash,)
            ).fetchone()
            if row:
                return DocumentDTO.model_validate_json(row["payload"])
            db.execute(
                "INSERT INTO documents(id, content_hash, source_url, payload) VALUES (?, ?, ?, ?)",
                (document.id, document.content_hash, document.source_url, document.model_dump_json()),
            )
        return document

    def update_document(self, document: DocumentDTO) -> None:
        with self._session() as db:
            cursor = db.execute(
                "UPDATE documents SET source_url = ?, payload = ? WHERE id = ?",
                (document.source_url, document.model_dump_json(), document.id),
            )
            if not cursor.rowcount:
                raise LookupError(f"document not found: {document.id}")

    def get_document(self, document_id: str) -> DocumentDTO | None:
        return self._get("documents", DocumentDTO, document_id)

    def list_documents(self) -> list[DocumentDTO]:
        return self._list("documents", DocumentDTO)

    @staticmethod
    def _claim_key(claim: ClaimDTO) -> tuple:
        return (
            claim.subject.text.strip().casefold(),
            claim.predicate.strip().casefold(),
            claim.object.text.strip().casefold(),
            claim.event_time,
            json.dumps(claim.qualifiers, sort_keys=True, ensure_ascii=False),
            claim.evidence.quote,
        )

    def save_extraction(self, result: ExtractionResult) -> list[str]:
        with self._session() as db:
            row = db.execute(
                "SELECT payload FROM documents WHERE id = ?", (result.document_id,)
            ).fetchone()
            if not row:
                raise LookupError(f"document not found: {result.document_id}")
            document = DocumentDTO.model_validate_json(row["payload"])
            if result.origin_hint is not None:
                document.origin_hint = result.origin_hint
                db.execute(
                    "UPDATE documents SET payload = ? WHERE id = ?",
                    (document.model_dump_json(), document.id),
                )
            previous: dict[tuple, list[ClaimDTO]] = defaultdict(list)
            for old_row in db.execute(
                "SELECT payload FROM claims WHERE document_id = ? AND active = 1",
                (result.document_id,),
            ):
                old = ClaimDTO.model_validate_json(old_row["payload"])
                previous[self._claim_key(old)].append(old)
            if not result.errors:
                db.execute(
                    "UPDATE claims SET active = 0 WHERE document_id = ?", (result.document_id,)
                )
                db.execute(
                    "UPDATE case_drafts SET active = 0 WHERE document_id = ?", (result.document_id,)
                )
            claim_ids = []
            for claim in result.claims:
                claim = claim.model_copy(deep=True)
                start, end = claim.evidence.start, claim.evidence.end
                valid_quote = (
                    start is not None
                    and end is not None
                    and document.normalized_text[start:end] == claim.evidence.quote
                )
                if not valid_quote:
                    claim.review_state = "needs_review"
                matches = previous[self._claim_key(claim)]
                if valid_quote and len(matches) == 1:
                    claim.id = matches.pop().id
                else:
                    claim.id = claim.id or new_id()
                    if len(matches) > 1:
                        claim.review_state = "needs_review"
                claim_ids.append(claim.id)
                db.execute(
                    "INSERT INTO claims(id, document_id, active, payload) VALUES (?, ?, 1, ?) "
                    "ON CONFLICT(id) DO UPDATE SET active=1, payload=excluded.payload",
                    (claim.id, result.document_id, claim.model_dump_json()),
                )
            for draft in result.case_drafts:
                stored = StoredCaseDraft(
                    document_id=result.document_id,
                    draft=draft,
                    claim_refs=[
                        StoredClaimRef(claim_id=claim_ids[ref.claim_index], role=ref.role)
                        for ref in draft.claim_refs
                    ],
                )
                db.execute(
                    "INSERT INTO case_drafts(id, document_id, active, payload) VALUES (?, ?, 1, ?) "
                    "ON CONFLICT(id) DO UPDATE SET active=1, payload=excluded.payload",
                    (draft.id, result.document_id, stored.model_dump_json()),
                )
            return claim_ids

    def get_claim(self, claim_id: str) -> ClaimDTO | None:
        return self._get("claims", ClaimDTO, claim_id)

    def save_claim(self, claim: ClaimDTO) -> None:
        if claim.id is None:
            raise ValueError("persisted claim requires an id")
        with self._session() as db:
            cursor = db.execute(
                "UPDATE claims SET payload = ? WHERE id = ? AND document_id = ?",
                (claim.model_dump_json(), claim.id, claim.document_id),
            )
            if not cursor.rowcount:
                raise LookupError(f"claim not found: {claim.id}")

    def list_claims(self, document_id: str | None = None) -> list[ClaimDTO]:
        with self._session() as db:
            if document_id:
                rows = db.execute(
                    "SELECT payload FROM claims WHERE active = 1 AND document_id = ? ORDER BY rowid",
                    (document_id,),
                ).fetchall()
            else:
                rows = db.execute("SELECT payload FROM claims WHERE active = 1 ORDER BY rowid").fetchall()
        return [ClaimDTO.model_validate_json(row["payload"]) for row in rows]

    def list_case_drafts(self, document_id: str) -> list[StoredCaseDraft]:
        with self._session() as db:
            rows = db.execute(
                "SELECT payload FROM case_drafts WHERE document_id = ? AND active = 1 ORDER BY rowid",
                (document_id,),
            ).fetchall()
        return [StoredCaseDraft.model_validate_json(row["payload"]) for row in rows]

    def bind_case_draft(self, draft_id: str, case_id: str) -> None:
        with self._session() as db:
            row = db.execute("SELECT payload FROM case_drafts WHERE id = ?", (draft_id,)).fetchone()
            if row is None:
                raise LookupError(f"case draft not found: {draft_id}")
            stored = StoredCaseDraft.model_validate_json(row["payload"])
            stored.case_id = case_id
            db.execute(
                "UPDATE case_drafts SET case_id = ?, payload = ? WHERE id = ?",
                (case_id, stored.model_dump_json(), draft_id),
            )

    def save_entity(self, entity: EntityDTO) -> None:
        with self._session() as db:
            db.execute(
                "INSERT INTO entities(id, canonical_key, payload) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET canonical_key=excluded.canonical_key, payload=excluded.payload",
                (entity.id, entity.canonical_key, entity.model_dump_json()),
            )

    def list_entities(self) -> list[EntityDTO]:
        return self._list("entities", EntityDTO)

    def save_entity_alias(self, alias: EntityAliasDTO) -> None:
        with self._session() as db:
            db.execute(
                "INSERT INTO entity_aliases(id, entity_id, normalized_alias, payload) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                "entity_id=excluded.entity_id, normalized_alias=excluded.normalized_alias, "
                "payload=excluded.payload",
                (alias.id, alias.entity_id, alias.normalized_alias, alias.model_dump_json()),
            )

    def list_entity_aliases(self) -> list[EntityAliasDTO]:
        return self._list("entity_aliases", EntityAliasDTO)

    def save_case(self, case: CaseDTO) -> None:
        with self._session() as db:
            db.execute(
                "INSERT INTO cases(id, primary_entity_id, payload) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET primary_entity_id=excluded.primary_entity_id, payload=excluded.payload",
                (case.id, case.primary_entity_id, case.model_dump_json()),
            )
            db.execute("DELETE FROM case_claims WHERE case_id = ?", (case.id,))
            for role in ("action", "context", "outcome", "counter"):
                for claim_id in getattr(case, f"{role}_claim_ids"):
                    db.execute(
                        "INSERT INTO case_claims(case_id, claim_id, role) VALUES (?, ?, ?)",
                        (case.id, claim_id, role),
                    )

    def get_case(self, case_id: str) -> CaseDTO | None:
        return self._get("cases", CaseDTO, case_id)

    def list_cases(self) -> list[CaseDTO]:
        return self._list("cases", CaseDTO)

    def save_pattern(self, pattern: PatternDTO) -> None:
        with self._session() as db:
            db.execute(
                "INSERT INTO patterns(id, status, payload) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET status=excluded.status, payload=excluded.payload",
                (pattern.id, pattern.status, pattern.model_dump_json()),
            )
            db.execute("DELETE FROM pattern_cases WHERE pattern_id = ?", (pattern.id,))
            for link in pattern.case_links:
                db.execute(
                    "INSERT INTO pattern_cases(pattern_id, case_id, membership, outcome) VALUES (?, ?, ?, ?)",
                    (pattern.id, link.case_id, link.membership, link.outcome),
                )
            db.execute(
                "INSERT OR IGNORE INTO pattern_versions(pattern_id, version, payload) VALUES (?, ?, ?)",
                (pattern.id, pattern.version, pattern.model_dump_json()),
            )

    def get_pattern(self, pattern_id: str) -> PatternDTO | None:
        return self._get("patterns", PatternDTO, pattern_id)

    def list_patterns(self) -> list[PatternDTO]:
        return self._list("patterns", PatternDTO)

    def save_feedback(self, feedback: FeedbackDTO) -> None:
        with self._session() as db:
            db.execute(
                "INSERT INTO feedback(id, target_type, target_id, operation, payload) VALUES (?, ?, ?, ?, ?)",
                (feedback.id, feedback.target_type, feedback.target_id, feedback.operation,
                 feedback.model_dump_json()),
            )

    def list_feedback(self) -> list[FeedbackDTO]:
        return self._list("feedback", FeedbackDTO)

    def _get(self, table: str, model, object_id: str):
        with self._session() as db:
            row = db.execute(f"SELECT payload FROM {table} WHERE id = ?", (object_id,)).fetchone()
        return model.model_validate_json(row["payload"]) if row else None

    def _list(self, table: str, model):
        with self._session() as db:
            rows = db.execute(f"SELECT payload FROM {table} ORDER BY rowid").fetchall()
        return [model.model_validate_json(row["payload"]) for row in rows]
