export type Mode = 'fixture' | 'live'
export type Page = 'documents' | 'claims' | 'cases' | 'patterns'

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
export type Evidence = { context: string | null; published_at: string | null }

export type DetailRoute = {
  kind: 'document' | 'claim' | 'case' | 'pattern'
  id: string
  scrollTop: number
  claimId?: string
}
