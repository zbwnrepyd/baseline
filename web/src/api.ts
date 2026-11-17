import { formatApiError } from './api-result.mjs'
import type {
  BrowsePage, CaptureInput, Case, CaseSummary, Claim, ClaimSummary, Doc,
  DocumentProcessing, DocumentSummary, Evidence, OriginGroup, Pattern, PatternSummary, ProcessResult,
} from './types'

export class ApiError extends Error {
  constructor(message: string, public detail: unknown) { super(message) }
}

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, { ...options, headers: { 'Content-Type': 'application/json', ...options?.headers } })
  if (!response.ok) {
    let detail: unknown = null
    try { const body = await response.json(); detail = body.detail ?? body } catch { /* retain HTTP status */ }
    throw new ApiError(formatApiError(detail, `${response.status} ${response.statusText}`), detail)
  }
  return response.json() as Promise<T>
}

export const post = <T,>(path: string, body: unknown) => api<T>(path, { method: 'POST', body: JSON.stringify(body) })

type QueryValue = string | number | null | undefined
function queryString(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== '') search.set(key, String(value))
  }
  const encoded = search.toString()
  return encoded ? `?${encoded}` : ''
}

type BrowseParams = { query?: string; limit?: number; offset?: number }
type DocumentsParams = BrowseParams & { status?: string }
type ClaimsParams = BrowseParams & { document_id?: string }
type CasesParams = BrowseParams & { document_id?: string; claim_id?: string }
type PatternsParams = BrowseParams & { status?: string; case_id?: string }

export const browseDocuments = (params: DocumentsParams = {}) =>
  api<BrowsePage<DocumentSummary>>(`/library/documents${queryString(params)}`)
export const browseClaims = (params: ClaimsParams = {}) =>
  api<BrowsePage<ClaimSummary>>(`/library/claims${queryString(params)}`)
export const browseCases = (params: CasesParams = {}) =>
  api<BrowsePage<CaseSummary>>(`/library/cases${queryString(params)}`)
export const browsePatterns = (params: PatternsParams = {}) =>
  api<BrowsePage<PatternSummary>>(`/library/patterns${queryString(params)}`)
export const browseOriginGroups = (params: BrowseParams = {}) =>
  api<BrowsePage<OriginGroup>>(`/origin-groups${queryString(params)}`)

export const getDocument = (id: string) => api<Doc>(`/documents/${encodeURIComponent(id)}`)
export const getDocumentProcessing = (id: string) => api<DocumentProcessing>(`/documents/${encodeURIComponent(id)}/processing`)
export const getClaim = (id: string) => api<Claim>(`/claims/${encodeURIComponent(id)}`)
export const getCase = (id: string) => api<Case>(`/cases/${encodeURIComponent(id)}`)
export const getPattern = (id: string) => api<Pattern>(`/patterns/${encodeURIComponent(id)}`)
export const getEvidence = (id: string) => api<Evidence>(`/evidence/${encodeURIComponent(id)}`)
export const listClaims = (documentId?: string) =>
  api<Claim[]>(`/claims${documentId ? `?document_id=${encodeURIComponent(documentId)}` : ''}`)

export function importDocument(input: CaptureInput): Promise<Doc> {
  const body = input.kind === 'url'
    ? { url: input.url }
    : { text: input.text, ...(input.title ? { title: input.title } : {}), ...(input.source_url ? { source_url: input.source_url } : {}) }
  return post<Doc>('/documents', body)
}

export const processDocument = (id: string) =>
  post<ProcessResult>('/process', { document_id: id, mode: 'live' })

export const discoverPatterns = () => post<{ pattern_ids: string[] }>('/discover', { mode: 'live' })

export const recordFeedback = (body: Record<string, unknown>) => post<{ id: string; status: string }>('/feedback', body)
