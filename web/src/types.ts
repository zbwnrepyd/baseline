export type Mode = 'fixture' | 'live'
export type Page = 'documents' | 'claims' | 'cases' | 'patterns'
export type View = Page | 'capture'

export type EntityRef = {
  text: string
  entity_id?: string | null
  kind?: string
  resolved_name?: string | null
}

export type Doc = {
  id: string
  title: string
  raw_text: string
  normalized_text: string
  source_segments?: { start: number; end: number; kind: 'body' | 'comment' | 'boilerplate' | 'unknown'; speaker?: string | null; reason?: string | null }[]
  cleaning_version?: string | null
  source_url: string | null
  source_kind: string
  extraction_mode?: Mode | null
  origin_group_id: string | null
  origin_hint: string | null
  published_at: string | null
  ingested_at: string
  status: string
  error: string | null
}

export type Claim = {
  id: string
  document_id: string
  subject: EntityRef
  predicate: string
  object: EntityRef
  event_time: string | null
  modality: string
  event_status?: 'actual' | 'planned' | 'negated' | 'uncertain' | null
  claim_kind: string
  qualifiers: Record<string, unknown>
  causal_relation: string
  evidence: { quote: string; start?: number | null; end?: number | null }
  source_section?: 'body' | 'comment' | 'unknown'
  speaker?: string | null
  review_state: string
}

export type Case = {
  id: string
  subject_name: string
  time_start: string | null
  time_end: string | null
  problem: string | null
  action: string
  target: string | null
  mechanism_text: string | null
  context: string | null
  outcome_summary: string | null
  action_claim_ids: string[]
  context_claim_ids: string[]
  outcome_claim_ids: string[]
  counter_claim_ids: string[]
  review_state: string
}

export type PromotionCheck = {
  key: string
  label: string
  passed: boolean
  current: number | null
  required: number | null
}

export type Pattern = {
  id: string
  name: string
  summary: string
  statement?: { actor: string; action: string; target: string | null; text: string } | null
  witnesses?: {
    case_id: string
    claim_id: string
    document_id: string
    subject_entity_id: string
    subject_name: string
    subject_kind: string
    predicate: string
    object_text: string
    evidence_quote: string
  }[]
  mechanism: string
  conditions: string[]
  generated_tags: string[]
  status: string
  evidence_level: string
  version: number
  case_links: { case_id: string; membership: string; outcome: string }[]
  stats: {
    distinct_primary_entities: number
    distinct_origin_groups: number
    cases_with_observed_outcomes: number
    cases_without_outcomes: number
  }
  promotion_checks?: PromotionCheck[] | null
}

export type DocumentProcessing = {
  document_id: string
  claim_count: number
  case_draft_count: number
  case_count: number
  case_ids: string[]
  unbuilt_cases: {
    draft_id: string
    subject_text: string
    action: string
    claim_ids: string[]
    reason: string
  }[]
}

export type ProcessResult = DocumentProcessing & { mode: Mode; errors?: unknown[] }
export type Evidence = {
  claim_id: string
  document_id: string
  title: string
  source_url: string | null
  published_at: string | null
  quote: string
  start: number | null
  end: number | null
  context: string | null
  review_state: string
}

export type DetailRoute = {
  kind: 'document' | 'claim' | 'case' | 'pattern'
  id: string
  scrollTop?: number
  claimId?: string
}

export type BrowsePage<T> = { items: T[]; total: number; limit: number; offset: number; has_more: boolean; search_warning?: string | null }
export type DocumentSummary = {
  id: string; title: string; preview: string; status: string; error: string | null
  source_url: string | null; source_kind: string; extraction_mode: Mode | null
  origin_group_id: string | null; origin_group_title: string | null; ingested_at: string
  claim_count: number; case_count: number
}
export type ClaimSummary = {
  id: string; document_id: string; document_title: string; document_ingested_at: string; subject: EntityRef; predicate: string
  object: EntityRef; modality: string; event_status: string | null; event_time: string | null
  evidence_quote: string; review_state: string; match_kind?: 'keyword' | 'similar' | null
}
export type CaseSummary = {
  id: string; primary_entity_id: string; subject_name: string; action: string; target: string | null
  outcome_summary: string | null; review_state: string; match_kind?: 'keyword' | 'similar' | null
  added_at: string | null
  sources: { document_id: string; document_title: string; ingested_at: string; claim_id: string }[]
}
export type PatternSummary = {
  id: string; name: string; statement_text: string | null; actor: string | null
  subject_names: string[]; status: string; evidence_level: string; case_count: number
  stats: Pattern['stats']; promotion_checks: PromotionCheck[]
}
export type DocumentDaySummary = { day: string; document_count: number }
export type DocumentDaysPage = BrowsePage<DocumentDaySummary> & { document_total: number }
export type CaseDaysPage = BrowsePage<{ day: string | null; case_count: number }> & { case_total: number }
export type DiscoveryChange = {
  kind: 'new' | 'updated' | 'retired'; pattern: PatternSummary; previous_status: string | null
  members: { case_id: string; subject_name: string }[]
  added_case_ids: string[]; removed_case_ids: string[]; outcome_changed_case_ids: string[]
  definition_changed: boolean; evidence_changed: boolean; promoted: boolean
}
export type DiscoveryRun = {
  id: string; mode: Mode; started_at: string; completed_at: string; input_revision: number
  pattern_ids: string[]; new_count: number; updated_count: number; retired_count: number; unchanged_count: number
  changes: DiscoveryChange[]
}
export type CaptureInput =
  | { kind: 'text'; text: string; title?: string; source_url?: string; resolveSources?: false }
  | { kind: 'url'; url: string }
  | { kind: 'pdf'; file: File; text?: string; title?: string; source_url?: string }
export type CaptureItem = {
  title: string
  document_id: string | null
  status: 'pending' | 'processed' | 'failed' | null
  source_url: string | null
  error: string | null
  quote?: string | null
  relation?: 'support' | 'conflict' | 'context' | null
}
export type CaptureResult = Doc | { items: CaptureItem[] }
export type ProcessingAttempt = {
  state: 'running' | 'succeeded' | 'failed'; error?: string; report?: DocumentProcessing
}
export type OriginGroup = { id: string; title: string }

export type CapturePageProps = {
  recent: DocumentSummary[]
  attempts: Record<string, ProcessingAttempt>
  onImport: (input: CaptureInput, extract: boolean) => Promise<CaptureResult>
  onOpenDocument: (id: string) => void
  onRetry: (id: string) => void
}

export type EntityOption = { id: string; name: string; kind: string }
export type LibraryFilters = {
  status?: string; source_kind?: string; document_id?: string; entity_id?: string
  collection_day?: string; document_page?: string; added_day?: string
  case_page?: string; case_sort?: 'oldest' | 'newest'
  search_mode?: 'keyword' | 'related'; pattern_view?: 'recent' | 'library'; discovery_run?: string
}
export type LibraryNavigation = { query?: string; page?: number; filters?: LibraryFilters }

export type LibraryPageProps = {
  kind: Page
  query: string
  page: number
  filters?: LibraryFilters
  onNavigate: (patch: LibraryNavigation) => void
  onOpen: (kind: DetailRoute['kind'], id: string, claimId?: string) => void
  onDiscover: () => Promise<void>
}

export type ReaderPageProps = {
  route: DetailRoute
  onOpen: (kind: DetailRoute['kind'], id: string, claimId?: string) => void
  onBack: () => void
  onProcess: (documentId: string, includeCommentStarts?: number[]) => Promise<ProcessResult>
  onDiscover: () => Promise<void>
  attempts: Record<string, ProcessingAttempt>
  onChanged: () => void
}
