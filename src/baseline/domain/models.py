from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


def new_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


class SourceSegment(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    kind: Literal["body", "comment", "boilerplate", "unknown"]
    speaker: str | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def ordered_bounds(self):
        if self.end <= self.start:
            raise ValueError("source segment end must follow start")
        return self


class DocumentDTO(BaseModel):
    id: str = Field(default_factory=new_id)
    title: str
    raw_text: str
    normalized_text: str
    content_hash: str
    source_url: str | None = None
    source_kind: str = "unknown"
    extraction_mode: Literal["fixture", "live"] | None = None
    source_reliability: int | None = Field(default=None, ge=1, le=5)
    origin_group_id: str | None = None
    origin_hint: str | None = None
    published_at: str | None = None
    ingested_at: datetime = Field(default_factory=utc_now)
    status: Literal["pending", "processed", "failed"] = "pending"
    error: str | None = None
    source_segments: list[SourceSegment] = Field(default_factory=list)
    cleaning_version: str | None = None


class SourceImportItem(BaseModel):
    title: str
    document_id: str | None = None
    status: Literal["pending", "processed", "failed"] | None = None
    source_url: str | None = None
    error: str | None = None
    quote: str | None = None
    relation: Literal["support", "conflict", "context"] | None = None


class SourceImportBatch(BaseModel):
    items: list[SourceImportItem]


class EntityDTO(BaseModel):
    id: str = Field(default_factory=new_id)
    kind: str = "unknown"
    name: str
    canonical_key: str
    parent_company_id: str | None = None


class EntityAliasDTO(BaseModel):
    id: str = Field(default_factory=new_id)
    entity_id: str
    alias: str
    normalized_alias: str


class EntityRef(BaseModel):
    entity_id: str | None = None
    text: str
    kind: str = "unknown"
    resolved_name: str | None = None


class Evidence(BaseModel):
    quote: str = Field(min_length=1)
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def valid_range(self):
        if (self.start is None) != (self.end is None):
            raise ValueError("evidence offsets must both be present or absent")
        if self.start is not None and self.end is not None and self.end <= self.start:
            raise ValueError("evidence end must follow start")
        return self


class ClaimDTO(BaseModel):
    id: str | None = None
    document_id: str
    subject: EntityRef
    predicate: str = Field(min_length=1)
    object: EntityRef
    claim_kind: Literal["event", "metric", "statement"] = "statement"
    modality: Literal["observed", "reported", "opinion", "forecast", "hypothesis"] = "reported"
    event_status: Literal["actual", "planned", "negated", "uncertain"] | None = None
    event_time: str | None = None
    qualifiers: dict[str, Any] = Field(default_factory=dict)
    causal_relation: Literal["none", "asserted", "supported_by_comparison"] = "none"
    evidence: Evidence
    review_state: Literal["auto", "needs_review"] = "auto"
    source_section: Literal["body", "comment", "unknown"] = "unknown"
    speaker: str | None = None

    @model_validator(mode="after")
    def missing_offsets_need_review(self):
        if self.evidence.start is None or self.evidence.end is None:
            self.review_state = "needs_review"
        return self

    def feedback_anchor(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "quote": self.evidence.quote,
            "subject": self.subject.text,
            "object": self.object.text,
            "event_time": self.event_time,
        }


class ClaimRef(BaseModel):
    claim_index: int = Field(ge=0)
    role: Literal["action", "context", "outcome", "counter"]


class CaseDraft(BaseModel):
    id: str = Field(default_factory=new_id)
    subject_text: str = Field(min_length=1)
    time_start: str | None = None
    time_end: str | None = None
    problem: str | None = None
    action: str = Field(min_length=1)
    target: str | None = None
    mechanism_text: str | None = None
    context: str | None = None
    outcome_summary: str | None = None
    pattern_text: str = ""
    claim_refs: list[ClaimRef] = Field(default_factory=list)


class StoredClaimRef(BaseModel):
    claim_id: str
    role: Literal["action", "context", "outcome", "counter"]


class StoredCaseDraft(BaseModel):
    document_id: str
    draft: CaseDraft
    claim_refs: list[StoredClaimRef]
    case_id: str | None = None


class CaseBuildIssue(BaseModel):
    draft_id: str
    subject_text: str
    action: str
    claim_ids: list[str] = Field(default_factory=list)
    reason: str


class DocumentProcessingDTO(BaseModel):
    document_id: str
    claim_count: int
    case_draft_count: int
    case_count: int
    case_ids: list[str] = Field(default_factory=list)
    unbuilt_cases: list[CaseBuildIssue] = Field(default_factory=list)


class ExtractionError(BaseModel):
    segment_index: int = Field(ge=0)
    message: str


class ExtractionResult(BaseModel):
    document_id: str
    extractor_id: str = "unknown"
    prompt_version: str = "v1"
    origin_hint: str | None = None
    claims: list[ClaimDTO] = Field(default_factory=list)
    case_drafts: list[CaseDraft] = Field(default_factory=list)
    errors: list[ExtractionError] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_drafts(self):
        for draft in self.case_drafts:
            if not any(ref.role == "action" for ref in draft.claim_refs):
                raise ValueError("each case draft requires an action claim")
            if any(ref.claim_index >= len(self.claims) for ref in draft.claim_refs):
                raise ValueError("case draft references a missing claim")
        if any(claim.document_id != self.document_id for claim in self.claims):
            raise ValueError("claim document_id must match extraction document_id")
        return self


class CaseDTO(BaseModel):
    id: str = Field(default_factory=new_id)
    status: Literal["active", "superseded"] = "active"
    superseded_by: str | None = None
    primary_entity_id: str
    subject_name: str = ""
    actor_person_ids: list[str] = Field(default_factory=list)
    product_ids: list[str] = Field(default_factory=list)
    time_start: str | None = None
    time_end: str | None = None
    problem: str | None = None
    action: str
    target: str | None = None
    mechanism_text: str | None = None
    context: str | None = None
    action_claim_ids: list[str] = Field(default_factory=list)
    context_claim_ids: list[str] = Field(default_factory=list)
    outcome_claim_ids: list[str] = Field(default_factory=list)
    counter_claim_ids: list[str] = Field(default_factory=list)
    source_origin_ids: list[str] = Field(default_factory=list)
    outcome_summary: str | None = None
    pattern_text: str = ""
    review_state: Literal["auto", "needs_review"] = "auto"


class PatternCaseLink(BaseModel):
    case_id: str
    membership: Literal["member", "excluded"] = "member"
    outcome: Literal["supports_effect", "against_effect", "unknown"] = "unknown"


class DiscoveryCase(CaseDTO):
    """A comparison view grounded in the current action claims, never persisted as a Case."""

    action_claims: list[ClaimDTO] = Field(default_factory=list)
    context_claims: list[ClaimDTO] = Field(default_factory=list)


class PatternStatement(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    actor: str = Field(min_length=1)
    action: str = Field(min_length=1)
    target: str | None = None
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def statement_names_actor_and_action(self):
        if self.actor in {"主体", "该公司", "该企业", "该产品", "他们", "它们", "其"}:
            raise ValueError("pattern actor must name an explicit role or grounded entity")
        if self.actor not in self.text:
            raise ValueError("pattern statement must explicitly name its actor role")
        if self.action not in self.text:
            raise ValueError("pattern statement must explicitly name its action")
        return self


class PatternWitness(BaseModel):
    case_id: str
    claim_id: str
    document_id: str
    subject_entity_id: str
    subject_name: str
    subject_kind: str
    predicate: str
    object_text: str
    evidence_quote: str


class PatternStats(BaseModel):
    distinct_primary_entities: int = 0
    distinct_origin_groups: int = 0
    cases_with_observed_outcomes: int = 0
    cases_without_outcomes: int = 0


class PromotionCheck(BaseModel):
    key: str
    label: str
    passed: bool
    current: int | None = None
    required: int | None = None


class PatternDTO(BaseModel):
    id: str = Field(default_factory=new_id)
    name: str
    summary: str
    mechanism: str
    conditions: list[str] = Field(default_factory=list)
    generated_tags: list[str] = Field(default_factory=list)
    statement: PatternStatement | None = None
    witnesses: list[PatternWitness] = Field(default_factory=list)
    status: Literal[
        "candidate", "active", "needs_recompute", "disputed", "superseded", "archived"
    ] = "candidate"
    evidence_level: Literal[
        "pattern_only", "observational_outcomes", "comparative_evidence"
    ] = "pattern_only"
    case_links: list[PatternCaseLink] = Field(default_factory=list)
    stats: PatternStats = Field(default_factory=PatternStats)
    promotion_checks: list[PromotionCheck] = Field(default_factory=list)
    version: int = 1
    superseded_by: str | None = None


class DocumentSummaryDTO(BaseModel):
    id: str
    title: str
    preview: str
    status: str
    error: str | None
    source_url: str | None
    source_kind: str
    extraction_mode: Literal["fixture", "live"] | None
    origin_group_id: str | None
    origin_group_title: str | None
    ingested_at: datetime
    claim_count: int
    case_count: int


class ClaimSummaryDTO(BaseModel):
    id: str
    document_id: str
    document_title: str
    subject: EntityRef
    predicate: str
    object: EntityRef
    modality: str
    event_status: str | None
    event_time: str | None
    evidence_quote: str
    review_state: str
    document_ingested_at: datetime | None = None
    match_kind: Literal["keyword", "similar"] | None = None


class CaseSourceDTO(BaseModel):
    document_id: str
    document_title: str
    ingested_at: datetime
    claim_id: str


class CaseSummaryDTO(BaseModel):
    id: str
    subject_name: str
    action: str
    target: str | None
    outcome_summary: str | None
    review_state: str
    added_at: datetime | None = None
    primary_entity_id: str = ""
    sources: list[CaseSourceDTO] = Field(default_factory=list)
    match_kind: Literal["keyword", "similar"] | None = None


class PatternSummaryDTO(BaseModel):
    id: str
    name: str
    statement_text: str | None
    actor: str | None
    subject_names: list[str]
    status: str
    evidence_level: str
    case_count: int
    stats: PatternStats
    promotion_checks: list[PromotionCheck]


class OriginGroupDTO(BaseModel):
    id: str
    title: str


class EntityOptionDTO(BaseModel):
    id: str
    name: str
    kind: str


class BrowsePage[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
    has_more: bool
    search_warning: str | None = None


class DocumentDayDTO(BaseModel):
    day: str
    document_count: int


class DocumentDayPageDTO(BrowsePage[DocumentDayDTO]):
    document_total: int


class CaseDayDTO(BaseModel):
    day: str | None
    case_count: int


class CaseDayPageDTO(BrowsePage[CaseDayDTO]):
    case_total: int


class PatternMemberDTO(BaseModel):
    case_id: str
    subject_name: str


class PatternRunChangeDTO(BaseModel):
    kind: Literal["new", "updated", "retired"]
    pattern: PatternSummaryDTO
    previous_status: str | None = None
    members: list[PatternMemberDTO] = Field(default_factory=list)
    added_case_ids: list[str] = Field(default_factory=list)
    removed_case_ids: list[str] = Field(default_factory=list)
    outcome_changed_case_ids: list[str] = Field(default_factory=list)
    definition_changed: bool = False
    evidence_changed: bool = False
    promoted: bool = False


class DiscoveryRunSummaryDTO(BaseModel):
    id: str = Field(default_factory=new_id)
    mode: Literal["fixture", "live"]
    started_at: datetime
    completed_at: datetime
    input_revision: int
    pattern_ids: list[str]
    new_count: int
    updated_count: int
    retired_count: int
    unchanged_count: int
    changes: list[PatternRunChangeDTO] = Field(default_factory=list)


class DiscoveryRunDTO(DiscoveryRunSummaryDTO):
    snapshots: dict[str, PatternDTO] = Field(default_factory=dict)


class FeedbackDTO(BaseModel):
    id: str = Field(default_factory=new_id)
    target_type: Literal["claim", "entity", "document", "case", "pattern"]
    target_id: str
    operation: str
    payload: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
