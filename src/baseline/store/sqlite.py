import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from baseline.domain.models import (
    BrowsePage,
    CaseDayDTO,
    CaseDayPageDTO,
    CaseDTO,
    CaseSourceDTO,
    CaseSummaryDTO,
    ClaimDTO,
    ClaimSummaryDTO,
    DiscoveryRunDTO,
    DiscoveryRunSummaryDTO,
    DocumentDayDTO,
    DocumentDayPageDTO,
    DocumentDTO,
    DocumentSummaryDTO,
    EntityAliasDTO,
    EntityDTO,
    EntityOptionDTO,
    EntityRef,
    ExtractionResult,
    FeedbackDTO,
    OriginGroupDTO,
    PatternDTO,
    PatternStats,
    PatternSummaryDTO,
    PromotionCheck,
    StoredCaseDraft,
    StoredClaimRef,
    new_id,
    utc_now,
)

# Case timestamps are recorded in UTC. Omit fractions before SQLite's date conversion.
_CASE_ADDED_DAY = "date(substr(t.added_at, 1, 19), '+8 hours')"
_ACTIVE_CASE = "COALESCE(json_extract(t.payload, '$.status'), 'active') = 'active'"


class SQLiteRepository:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.create_function("casefold_text", 1, lambda value: value.casefold() if isinstance(value, str) else "")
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
                    id TEXT PRIMARY KEY, primary_entity_id TEXT NOT NULL, payload TEXT NOT NULL,
                    added_at TEXT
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
                CREATE TABLE IF NOT EXISTS discovery_runs (
                    id TEXT PRIMARY KEY, mode TEXT NOT NULL,
                    completed_at TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS runs_completed ON discovery_runs(mode, completed_at DESC);
                """
            )
            db.execute("BEGIN IMMEDIATE")
            if "added_at" not in {column["name"] for column in db.execute("PRAGMA table_info(cases)")}:
                db.execute("ALTER TABLE cases ADD COLUMN added_at TEXT")
            for table in ("documents", "claims", "cases", "feedback", "patterns"):
                for action in ("INSERT", "UPDATE", "DELETE"):
                    db.execute(
                        f"CREATE TRIGGER IF NOT EXISTS rev_{table}_{action.lower()} "
                        f"AFTER {action} ON {table} BEGIN "
                        "UPDATE discovery_revision SET revision = revision + 1 WHERE id = 1; END"
                    )

    def save_document(self, document: DocumentDTO) -> DocumentDTO:
        with self._session() as db:
            cursor = db.execute(
                """INSERT INTO documents(id, content_hash, source_url, payload) VALUES (?, ?, ?, ?)
                ON CONFLICT(content_hash) DO NOTHING""",
                (document.id, document.content_hash, document.source_url, document.model_dump_json()),
            )
            if cursor.rowcount:
                return document
            row = db.execute(
                "SELECT payload FROM documents WHERE content_hash = ?", (document.content_hash,)
            ).fetchone()
            saved = DocumentDTO.model_validate_json(row["payload"])
            if saved.source_url is None and document.source_url:
                saved = self._with_document_source(saved, document)
                db.execute(
                    "UPDATE documents SET source_url = ?, payload = ? WHERE id = ?",
                    (saved.source_url, saved.model_dump_json(), saved.id),
                )
            return saved

    def update_document(self, document: DocumentDTO) -> None:
        with self._session() as db:
            if document.source_url is None:
                # Processing may have started before a duplicate import supplied the source.
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT payload FROM documents WHERE id = ? AND source_url IS NOT NULL",
                    (document.id,),
                ).fetchone()
                if row:
                    source = DocumentDTO.model_validate_json(row["payload"])
                    document = self._with_document_source(document, source)
            cursor = db.execute(
                "UPDATE documents SET source_url = ?, payload = ? WHERE id = ?",
                (document.source_url, document.model_dump_json(), document.id),
            )
            if not cursor.rowcount:
                raise LookupError(f"document not found: {document.id}")

    @staticmethod
    def _with_document_source(document: DocumentDTO, source: DocumentDTO) -> DocumentDTO:
        return document.model_copy(update={
            "source_url": source.source_url,
            "source_kind": source.source_kind,
            "published_at": document.published_at or source.published_at,
        })

    def get_document(self, document_id: str) -> DocumentDTO | None:
        return self._get("documents", DocumentDTO, document_id)

    def list_documents(self) -> list[DocumentDTO]:
        return self._list("documents", DocumentDTO)

    def browse_library(
        self, kind: str, query: str, limit: int, offset: int, *,
        status: str | None = None, document_id: str | None = None,
        claim_id: str | None = None, case_id: str | None = None,
        entity_id: str | None = None, event_status: str | None = None,
        review_state: str | None = None, source_kind: str | None = None,
        collection_day: str | None = None, added_day: str | None = None,
    ) -> BrowsePage[DocumentSummaryDTO | ClaimSummaryDTO | CaseSummaryDTO | PatternSummaryDTO]:
        tables = {"documents": "documents", "claims": "claims", "cases": "cases", "patterns": "patterns"}
        table = tables[kind]
        conditions = []
        values: list[object] = []
        if collection_day is not None:
            conditions.append("date(json_extract(t.payload, '$.ingested_at'), '+8 hours') = ?")
            values.append(collection_day)
        if kind == "claims":
            conditions.append("t.active = 1")
        if kind == "cases":
            conditions.append(_ACTIVE_CASE)
            if added_day == "undated":
                conditions.append("t.added_at IS NULL")
            elif added_day is not None:
                conditions.append(f"{_CASE_ADDED_DAY} = ?")
                values.append(added_day)
        if kind == "patterns" and status is None:
            conditions.append("t.status NOT IN ('archived', 'superseded')")
        if status:
            conditions.append("json_extract(t.payload, '$.status') = ?")
            values.append(status)
        for field, value in (("event_status", event_status), ("review_state", review_state),
                             ("source_kind", source_kind)):
            if field == "event_status" and value == "unmarked":
                conditions.append("json_extract(t.payload, '$.event_status') IS NULL")
            elif value is not None:
                conditions.append(f"json_extract(t.payload, '$.{field}') = ?")
                values.append(value)
        if entity_id is not None:
            if kind == "patterns":
                conditions.append(
                    "EXISTS (SELECT 1 FROM pattern_cases pc JOIN cases cs ON cs.id=pc.case_id "
                    "WHERE pc.pattern_id=t.id AND pc.membership='member' "
                    "AND COALESCE(json_extract(cs.payload,'$.status'),'active')='active' "
                    "AND cs.primary_entity_id=?)"
                )
            else:
                conditions.append("json_extract(t.payload, '$.subject.entity_id') = ?"
                                  if kind == "claims" else "t.primary_entity_id = ?")
            values.append(entity_id)
        if document_id:
            conditions.append(
                "t.document_id = ?" if kind == "claims" else
                "EXISTS (SELECT 1 FROM case_claims cc JOIN claims c ON c.id = cc.claim_id "
                "WHERE cc.case_id = t.id AND cc.role = 'action' AND c.active = 1 AND c.document_id = ?)"
            )
            values.append(document_id)
        if claim_id:
            conditions.append("EXISTS (SELECT 1 FROM case_claims cc WHERE cc.case_id = t.id AND cc.claim_id = ?)")
            values.append(claim_id)
        if case_id:
            conditions.append("EXISTS (SELECT 1 FROM pattern_cases pc WHERE pc.pattern_id = t.id "
                              "AND pc.case_id = ? AND pc.membership = 'member')")
            values.append(case_id)
        if query.strip():
            fields = {
                "documents": ("title", "source_url", "normalized_text"),
                "claims": ("subject.text", "subject.resolved_name", "predicate", "object.text",
                           "object.resolved_name", "evidence.quote"),
                "cases": ("subject_name", "action", "target", "outcome_summary"),
                "patterns": ("name", "summary", "statement.text", "statement.actor"),
            }
            checks = [f"instr(casefold_text(json_extract(t.payload, '$.{field}')), ?) > 0"
                      for field in fields[kind]]
            if kind == "patterns":
                checks += [
                    ("EXISTS (SELECT 1 FROM json_each(t.payload, '$.generated_tags') tag "
                     "WHERE instr(casefold_text(tag.value), ?) > 0)"),
                    ("EXISTS (SELECT 1 FROM json_each(t.payload, '$.witnesses') witness "
                     "WHERE instr(casefold_text(json_extract(witness.value, '$.subject_name')), ?) > 0)"),
                ]
            conditions.append("(" + " OR ".join(checks) + ")")
            values.extend([query.strip().casefold()] * len(checks))
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        order = {
            "documents": "json_extract(t.payload, '$.ingested_at') DESC, t.id DESC",
            "cases": "t.added_at DESC, t.rowid, t.id",
        }.get(kind, "t.rowid, t.id")
        projections = {
            "documents": """t.id, json_extract(t.payload,'$.title') AS title,
                substr(json_extract(t.payload,'$.normalized_text'),1,120) AS preview,
                json_extract(t.payload,'$.status') AS status, json_extract(t.payload,'$.error') AS error,
                t.source_url, json_extract(t.payload,'$.source_kind') AS source_kind,
                json_extract(t.payload,'$.extraction_mode') AS extraction_mode,
                json_extract(t.payload,'$.origin_group_id') AS origin_group_id,
                (SELECT json_extract(d.payload,'$.title') FROM documents d
                 WHERE json_extract(d.payload,'$.origin_group_id') = json_extract(t.payload,'$.origin_group_id')
                 ORDER BY d.rowid LIMIT 1) AS origin_group_title,
                json_extract(t.payload,'$.ingested_at') AS ingested_at,
                (SELECT count(*) FROM claims c WHERE c.document_id=t.id AND c.active=1) AS claim_count,
                (SELECT count(DISTINCT cc.case_id) FROM case_claims cc
                 JOIN claims c ON c.id=cc.claim_id JOIN cases cs ON cs.id=cc.case_id
                 WHERE c.document_id=t.id AND c.active=1 AND cc.role='action'
                 AND COALESCE(json_extract(cs.payload,'$.status'),'active')='active') AS case_count""",
            "claims": """t.id, t.document_id, json_extract(d.payload,'$.title') AS document_title,
                json_extract(d.payload,'$.ingested_at') AS document_ingested_at,
                json_extract(t.payload,'$.subject') AS subject, json_extract(t.payload,'$.predicate') AS predicate,
                json_extract(t.payload,'$.object') AS object, json_extract(t.payload,'$.modality') AS modality,
                json_extract(t.payload,'$.event_status') AS event_status, json_extract(t.payload,'$.event_time') AS event_time,
                json_extract(t.payload,'$.evidence.quote') AS evidence_quote,
                json_extract(t.payload,'$.review_state') AS review_state""",
            "cases": """t.id, t.primary_entity_id, t.added_at, json_extract(t.payload,'$.subject_name') AS subject_name,
                json_extract(t.payload,'$.action') AS action, json_extract(t.payload,'$.target') AS target,
                json_extract(t.payload,'$.outcome_summary') AS outcome_summary,
                json_extract(t.payload,'$.review_state') AS review_state""",
            "patterns": """t.id, json_extract(t.payload,'$.name') AS name,
                json_extract(t.payload,'$.statement.text') AS statement_text,
                json_extract(t.payload,'$.statement.actor') AS actor, t.status,
                json_extract(t.payload,'$.evidence_level') AS evidence_level,
                (SELECT count(*) FROM pattern_cases pc WHERE pc.pattern_id=t.id AND pc.membership='member') AS case_count,
                json_extract(t.payload,'$.stats') AS stats,
                json_extract(t.payload,'$.promotion_checks') AS promotion_checks""",
        }
        join = " JOIN documents d ON d.id=t.document_id" if kind == "claims" else ""
        with self._session() as db:
            db.execute("BEGIN")
            total = db.execute(f"SELECT count(*) FROM {table} t{join}{where}", values).fetchone()[0]
            rows = db.execute(
                f"SELECT {projections[kind]} FROM {table} t{join}{where} ORDER BY {order} LIMIT ? OFFSET ?",
                [*values, limit, offset],
            ).fetchall()
            items = []
            for row in rows:
                data = dict(row)
                if kind == "documents":
                    items.append(DocumentSummaryDTO(**data))
                elif kind == "claims":
                    data["subject"] = EntityRef.model_validate_json(data["subject"])
                    data["object"] = EntityRef.model_validate_json(data["object"])
                    items.append(ClaimSummaryDTO(**data))
                elif kind == "cases":
                    sources = db.execute(
                        "SELECT d.id AS document_id, json_extract(d.payload,'$.title') AS document_title, "
                        "json_extract(d.payload,'$.ingested_at') AS ingested_at, min(c.id) AS claim_id "
                        "FROM case_claims cc JOIN claims c ON c.id=cc.claim_id "
                        "JOIN documents d ON d.id=c.document_id "
                        "WHERE cc.case_id=? AND cc.role='action' AND c.active=1 "
                        "GROUP BY d.id ORDER BY ingested_at DESC, d.id",
                        (data['id'],),
                    ).fetchall()
                    data['sources'] = [CaseSourceDTO(**dict(source)) for source in sources]
                    items.append(CaseSummaryDTO(**data))
                else:
                    witnesses = db.execute(
                        "SELECT value FROM patterns, json_each(patterns.payload,'$.witnesses') WHERE patterns.id=?",
                        (data["id"],),
                    ).fetchall()
                    subjects = {}
                    for witness_row in witnesses:
                        witness = json.loads(witness_row[0])
                        if witness.get("evidence_quote") and witness.get("subject_name"):
                            key = witness.get("subject_entity_id") or witness["subject_name"]
                            subjects.setdefault(key, witness["subject_name"])
                    data["subject_names"] = list(subjects.values())
                    data["stats"] = PatternStats.model_validate_json(data["stats"] or "{}")
                    data["promotion_checks"] = [PromotionCheck.model_validate(item) for item in json.loads(data["promotion_checks"] or "[]")]
                    items.append(PatternSummaryDTO(**data))
        return BrowsePage(items=items, total=total, limit=limit, offset=offset, has_more=offset + len(items) < total)

    def browse_document_days(
        self, query: str, limit: int, offset: int, *,
        status: str | None = None, source_kind: str | None = None,
    ) -> DocumentDayPageDTO:
        conditions, values = [], []
        for field, value in (("status", status), ("source_kind", source_kind)):
            if value is not None and (field != "status" or value):
                conditions.append(f"json_extract(payload, '$.{field}') = ?")
                values.append(value)
        if query.strip():
            conditions.append("(" + " OR ".join(
                f"instr(casefold_text(json_extract(payload, '$.{field}')), ?) > 0"
                for field in ("title", "source_url", "normalized_text")
            ) + ")")
            values.extend([query.strip().casefold()] * 3)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        grouped = (
            "SELECT date(json_extract(payload,'$.ingested_at'), '+8 hours') AS day, "
            "count(*) AS document_count FROM documents" + where + " GROUP BY day"
        )
        with self._session() as db:
            db.execute("BEGIN")
            totals = db.execute(
                f"SELECT count(*) AS days, coalesce(sum(document_count), 0) AS documents FROM ({grouped})",
                values,
            ).fetchone()
            rows = db.execute(
                grouped + " ORDER BY day DESC LIMIT ? OFFSET ?", [*values, limit, offset]
            ).fetchall()
        items = [DocumentDayDTO(**dict(row)) for row in rows]
        return DocumentDayPageDTO(
            items=items, total=totals['days'], document_total=totals['documents'],
            limit=limit, offset=offset, has_more=offset + len(items) < totals['days'],
        )

    def browse_case_days(self, limit: int, offset: int, *, oldest_first: bool = False) -> CaseDayPageDTO:
        grouped = (
            f"SELECT {_CASE_ADDED_DAY} AS day, count(*) AS case_count "
            f"FROM cases t WHERE {_ACTIVE_CASE} GROUP BY day"
        )
        direction = "ASC" if oldest_first else "DESC"
        with self._session() as db:
            db.execute("BEGIN")
            total, case_total = db.execute(
                f"SELECT count(*), coalesce(sum(case_count), 0) FROM ({grouped})",
            ).fetchone()
            rows = db.execute(
                f"{grouped} ORDER BY day IS NULL, day {direction} LIMIT ? OFFSET ?", (limit, offset),
            ).fetchall()
        return CaseDayPageDTO(
            items=[CaseDayDTO(**dict(row)) for row in rows], case_total=case_total,
            total=total, limit=limit, offset=offset, has_more=offset + len(rows) < total,
        )

    def browse_entities(
        self, query: str, limit: int, offset: int, *, entity_id: str | None = None
    ) -> BrowsePage[EntityOptionDTO]:
        conditions, values = [], []
        if entity_id is not None:
            conditions.append("e.id = ?")
            values.append(entity_id)
        if query.strip():
            conditions.append(
                "(instr(casefold_text(json_extract(e.payload,'$.name')),?) > 0 OR "
                "EXISTS (SELECT 1 FROM entity_aliases a WHERE a.entity_id=e.id "
                "AND instr(casefold_text(json_extract(a.payload,'$.alias')),?) > 0))"
            )
            values.extend([query.strip().casefold()] * 2)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        with self._session() as db:
            db.execute("BEGIN")
            total = db.execute("SELECT count(*) FROM entities e" + where, values).fetchone()[0]
            rows = db.execute(
                "SELECT e.id, json_extract(e.payload,'$.name') AS name, "
                "json_extract(e.payload,'$.kind') AS kind FROM entities e" + where
                + " ORDER BY name,e.id LIMIT ? OFFSET ?", [*values, limit, offset],
            ).fetchall()
        items = [EntityOptionDTO(**dict(row)) for row in rows]
        return BrowsePage(items=items, total=total, limit=limit, offset=offset,
                          has_more=offset + len(items) < total)

    def browse_origin_groups(self, query: str, limit: int, offset: int) -> BrowsePage[OriginGroupDTO]:
        base = """SELECT json_extract(payload,'$.origin_group_id') AS id,
                    min(json_extract(payload,'$.title')) AS title
                  FROM documents
                  WHERE json_extract(payload,'$.origin_group_id') IS NOT NULL
                    AND (instr(casefold_text(json_extract(payload,'$.title')),?) > 0
                      OR instr(casefold_text(json_extract(payload,'$.origin_group_id')),?) > 0)
                  GROUP BY json_extract(payload,'$.origin_group_id')"""
        with self._session() as db:
            needle = query.strip().casefold()
            total = db.execute(f"SELECT count(*) FROM ({base})", (needle, needle)).fetchone()[0]
            rows = db.execute(f"{base} ORDER BY title, id LIMIT ? OFFSET ?", (needle, needle, limit, offset)).fetchall()
        items = [OriginGroupDTO(**dict(row)) for row in rows]
        return BrowsePage(items=items, total=total, limit=limit, offset=offset, has_more=offset + len(items) < total)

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
            self._write_case(db, case)

    @staticmethod
    def _write_case(db: sqlite3.Connection, case: CaseDTO) -> None:
        db.execute(
            "INSERT INTO cases(id, primary_entity_id, payload, added_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET primary_entity_id=excluded.primary_entity_id, payload=excluded.payload",
            (case.id, case.primary_entity_id, case.model_dump_json(), utc_now().isoformat(timespec="microseconds")),
        )
        db.execute("DELETE FROM case_claims WHERE case_id = ?", (case.id,))
        for role in ("action", "context", "outcome", "counter"):
            db.executemany(
                "INSERT INTO case_claims(case_id, claim_id, role) VALUES (?, ?, ?)",
                ((case.id, claim_id, role) for claim_id in getattr(case, f"{role}_claim_ids")),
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
        self, patterns: Sequence[PatternDTO], *, expected_revision: int | None = None,
        completed_run: DiscoveryRunDTO | None = None,
    ) -> None:
        with self._session() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT revision FROM discovery_revision WHERE id = 1").fetchone()[0]
            if expected_revision is not None and current != expected_revision:
                raise RuntimeError("data changed during discovery; rerun discovery")
            for pattern in patterns:
                self._save_pattern(db, pattern)
            if completed_run is not None:
                db.execute(
                    "INSERT INTO discovery_runs(id,mode,completed_at,payload) VALUES (?,?,?,?)",
                    (completed_run.id, completed_run.mode, completed_run.completed_at.isoformat(),
                     completed_run.model_dump_json()),
                )

    def latest_discovery_run(self, mode: str) -> DiscoveryRunDTO | None:
        with self._session() as db:
            row = db.execute(
                "SELECT payload FROM discovery_runs WHERE mode=? ORDER BY completed_at DESC, rowid DESC LIMIT 1",
                (mode,),
            ).fetchone()
        return DiscoveryRunDTO.model_validate_json(row['payload']) if row else None

    def browse_discovery_runs(self, mode: str, limit: int, offset: int) -> BrowsePage[DiscoveryRunSummaryDTO]:
        with self._session() as db:
            db.execute("BEGIN")
            total = db.execute("SELECT count(*) FROM discovery_runs WHERE mode=?", (mode,)).fetchone()[0]
            rows = db.execute(
                "SELECT json_remove(payload,'$.snapshots') AS payload FROM discovery_runs WHERE mode=? "
                "ORDER BY completed_at DESC, rowid DESC LIMIT ? OFFSET ?", (mode, limit, offset),
            ).fetchall()
        items = [DiscoveryRunSummaryDTO.model_validate_json(row['payload']) for row in rows]
        return BrowsePage(items=items, total=total, limit=limit, offset=offset,
                          has_more=offset + len(items) < total)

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
                self._write_case(db, case)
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
