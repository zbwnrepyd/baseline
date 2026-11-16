import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterator, Sequence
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
                CREATE TABLE IF NOT EXISTS discovery_revision (
                    id INTEGER PRIMARY KEY CHECK(id = 1), revision INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO discovery_revision(id, revision) VALUES (1, 0);
                """
            )
            for table in ("documents", "claims", "cases", "feedback", "patterns"):
                for action in ("INSERT", "UPDATE", "DELETE"):
                    db.execute(
                        f"CREATE TRIGGER IF NOT EXISTS rev_{table}_{action.lower()} "
                        f"AFTER {action} ON {table} BEGIN "
                        "UPDATE discovery_revision SET revision = revision + 1 WHERE id = 1; END"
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
            db.execute("BEGIN IMMEDIATE")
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
            protected = set()
            for row in db.execute("SELECT payload FROM feedback WHERE operation IN ('merge_cases', 'split_case')"):
                feedback = FeedbackDTO.model_validate_json(row["payload"])
                protected.update(feedback.payload.get("_case_ids", []))
            prior_drafts = [StoredCaseDraft.model_validate_json(row["payload"])
                            for row in db.execute(
                                "SELECT payload FROM case_drafts WHERE document_id = ? AND active = 1",
                                (result.document_id,))]
            controlled_drafts = [draft for draft in prior_drafts if draft.case_id in protected]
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
                    claim.id = new_id()
                    if len(matches) > 1:
                        claim.review_state = "needs_review"
                claim_ids.append(claim.id)
                db.execute(
                    "INSERT INTO claims(id, document_id, active, payload) VALUES (?, ?, 1, ?) "
                    "ON CONFLICT(id) DO UPDATE SET active=1, payload=excluded.payload",
                    (claim.id, result.document_id, claim.model_dump_json()),
                )
            matched_controlled = set()
            prior_by_id = {stored.draft.id: stored for stored in prior_drafts}
            for draft in result.case_drafts:
                action_ids = {claim_ids[ref.claim_index] for ref in draft.claim_refs if ref.role == "action"}
                matches = [old for old in controlled_drafts
                           if {ref.claim_id for ref in old.claim_refs if ref.role == "action"} == action_ids]
                if len(matches) > 1 or (matches and matches[0].draft.id in matched_controlled):
                    raise ValueError("case feedback draft match is ambiguous; review required")
                if matches:
                    old_draft = matches[0].draft
                    stable_fields = ("subject_text", "time_start", "time_end", "action", "pattern_text")
                    if any(getattr(old_draft, field) != getattr(draft, field) for field in stable_fields):
                        raise ValueError("case feedback draft changed; review required")
                    matched_controlled.add(old_draft.id)
                stored = StoredCaseDraft(
                    document_id=result.document_id,
                    draft=draft,
                    case_id=(matches[0].case_id if matches else
                             prior_by_id[draft.id].case_id if draft.id in prior_by_id else None),
                    claim_refs=[
                        StoredClaimRef(claim_id=claim_ids[ref.claim_index], role=ref.role)
                        for ref in draft.claim_refs
                    ],
                )
                db.execute(
                    "INSERT INTO case_drafts(id, document_id, case_id, active, payload) VALUES (?, ?, ?, 1, ?) "
                    "ON CONFLICT(id) DO UPDATE SET case_id=excluded.case_id, active=1, payload=excluded.payload",
                    (draft.id, result.document_id, stored.case_id, stored.model_dump_json()),
                )
            if len(matched_controlled) != len(controlled_drafts):
                raise ValueError("case feedback draft match is missing; review required")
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

    def list_case_drafts(
        self, document_id: str, *, include_inactive: bool = False
    ) -> list[StoredCaseDraft]:
        with self._session() as db:
            rows = db.execute(
                "SELECT payload FROM case_drafts WHERE document_id = ? AND (? OR active = 1) ORDER BY rowid",
                (document_id, include_inactive),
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
        return [case for case in self._list("cases", CaseDTO) if case.status == "active"]

    def save_pattern(self, pattern: PatternDTO) -> None:
        self.save_patterns([pattern])

    def discovery_revision(self) -> int:
        with self._session() as db:
            return db.execute("SELECT revision FROM discovery_revision WHERE id = 1").fetchone()[0]

    def save_patterns(
        self, patterns: Sequence[PatternDTO], *, expected_revision: int | None = None
    ) -> None:
        with self._session() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT revision FROM discovery_revision WHERE id = 1").fetchone()[0]
            if expected_revision is not None and current != expected_revision:
                raise RuntimeError("data changed during discovery; rerun discovery")
            for pattern in patterns:
                self._save_pattern(db, pattern)

    @staticmethod
    def _save_pattern(db: sqlite3.Connection, pattern: PatternDTO) -> None:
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

    def apply_case_feedback(self, feedback: FeedbackDTO) -> None:
        """Atomically merge a source case or split selected draft IDs from a case.

        merge_cases: target_id is retained, payload.case_id is superseded.
        split_case: target_id is retained, payload.draft_ids move to a new case.
        Pattern-linked cases and cases with existing decisions require review.
        """
        if feedback.target_type != "case" or feedback.operation not in {"merge_cases", "split_case"}:
            raise ValueError("invalid case feedback")
        with self._session() as db:
            db.execute("BEGIN IMMEDIATE")

            def get_case(case_id: str) -> CaseDTO:
                row = db.execute("SELECT payload FROM cases WHERE id = ?", (case_id,)).fetchone()
                if not row:
                    raise LookupError(f"case not found: {case_id}")
                case = CaseDTO.model_validate_json(row["payload"])
                if case.status != "active":
                    raise ValueError("case is not active")
                return case

            target = get_case(feedback.target_id)
            source = None
            if feedback.operation == "merge_cases":
                source_id = feedback.payload.get("case_id")
                if not isinstance(source_id, str) or not source_id or source_id == target.id:
                    raise ValueError("merge_cases requires a different case_id")
                source = get_case(source_id)
                if source.primary_entity_id != target.primary_entity_id:
                    raise ValueError("cannot merge cases with different primary entities")
            ids = {target.id} | ({source.id} if source else set())
            for case_id in ids:
                if db.execute("SELECT 1 FROM pattern_cases WHERE case_id = ?", (case_id,)).fetchone():
                    raise ValueError("case has pattern links; review required")
            for row in db.execute("SELECT payload FROM feedback"):
                old = FeedbackDTO.model_validate_json(row["payload"])
                referenced = {old.target_id} | set(old.payload.get("_case_ids", []))
                if isinstance(old.payload.get("case_id"), str):
                    referenced.add(old.payload["case_id"])
                if old.target_type == "case" and ids & referenced:
                    raise ValueError("case has existing feedback; review required")
            placeholders = ",".join("?" for _ in ids)
            drafts = [StoredCaseDraft.model_validate_json(row["payload"]) for row in db.execute(
                f"SELECT payload FROM case_drafts WHERE active = 1 AND case_id IN ({placeholders})",
                tuple(ids))]
            roles = ("action", "context", "outcome", "counter")
            for case in (target, source) if source else (target,):
                group = [draft for draft in drafts if draft.case_id == case.id]
                if not group:
                    raise ValueError("case has no bound drafts; review required")
                refs = {(ref.claim_id, ref.role) for draft in group for ref in draft.claim_refs}
                actual = {(claim_id, role) for role in roles for claim_id in getattr(case, f"{role}_claim_ids")}
                if refs != actual or not any(role == "action" for _, role in refs):
                    raise ValueError("case evidence is not fully represented by drafts; review required")
            if source:
                moved = [draft for draft in drafts if draft.case_id == source.id]
                retained = [draft for draft in drafts if draft.case_id == target.id] + moved
                source.status, source.superseded_by = "superseded", target.id
                changed = [target, source]
                destination = target
            else:
                selected = feedback.payload.get("draft_ids")
                if not isinstance(selected, list) or not selected or any(not isinstance(x, str) for x in selected):
                    raise ValueError("split_case requires a nonempty list of draft_ids")
                selected = set(selected)
                all_ids = {draft.draft.id for draft in drafts}
                if not selected < all_ids:
                    raise ValueError("split_case requires a proper subset of bound drafts")
                moved = [draft for draft in drafts if draft.draft.id in selected]
                retained = [draft for draft in drafts if draft.draft.id not in selected]
                left = {(ref.claim_id, ref.role) for draft in moved for ref in draft.claim_refs}
                right = {(ref.claim_id, ref.role) for draft in retained for ref in draft.claim_refs}
                if left & right or not all(any(ref.role == "action" for d in group for ref in d.claim_refs)
                                           for group in (moved, retained)):
                    raise ValueError("split has shared evidence or missing action; review required")
                destination = target.model_copy(deep=True, update={"id": new_id()})
                changed = [target, destination]
                ids.add(destination.id)
            def assign(case: CaseDTO, group: list[StoredCaseDraft]) -> None:
                for role in roles:
                    setattr(case, f"{role}_claim_ids", sorted({ref.claim_id for draft in group
                                                             for ref in draft.claim_refs if ref.role == role}))
                case.source_origin_ids = sorted({doc.origin_group_id for draft in group
                    if (doc_row := db.execute("SELECT payload FROM documents WHERE id = ?",
                                              (draft.document_id,)).fetchone())
                    if (doc := DocumentDTO.model_validate_json(doc_row["payload"])).origin_group_id})
            assign(target, retained)
            if source is None:
                assign(destination, moved)
                for case, group in ((target, retained), (destination, moved)):
                    draft = group[0].draft
                    for field in ("time_start", "time_end", "problem", "action", "target", "mechanism_text",
                                  "context", "outcome_summary", "pattern_text"):
                        setattr(case, field, getattr(draft, field))
            for case in changed:
                db.execute("INSERT INTO cases(id, primary_entity_id, payload) VALUES (?, ?, ?) "
                           "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload, "
                           "primary_entity_id=excluded.primary_entity_id",
                           (case.id, case.primary_entity_id, case.model_dump_json()))
                db.execute("DELETE FROM case_claims WHERE case_id = ?", (case.id,))
                for role in roles:
                    for claim_id in getattr(case, f"{role}_claim_ids"):
                        db.execute("INSERT INTO case_claims(case_id, claim_id, role) VALUES (?, ?, ?)",
                                   (case.id, claim_id, role))
            for draft in moved:
                draft.case_id = destination.id
                db.execute("UPDATE case_drafts SET case_id = ?, payload = ? WHERE id = ?",
                           (destination.id, draft.model_dump_json(), draft.draft.id))
            feedback.payload["_case_ids"] = sorted(ids)
            db.execute("INSERT INTO feedback(id, target_type, target_id, operation, payload) VALUES (?, ?, ?, ?, ?)",
                       (feedback.id, feedback.target_type, feedback.target_id, feedback.operation,
                        feedback.model_dump_json()))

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
