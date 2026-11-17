import type { Case, Doc, EntityRef, Pattern, PromotionCheck, DetailRoute, Page } from './types'

export function entityName(ref: EntityRef): string
export function originalMention(ref: EntityRef): string | null
export function patternText(pattern: Pattern): string
export function patternNeedsDiscovery(pattern: Pattern): boolean
export function patternSubjects(pattern: Pattern): string[]
export function currentPatterns(patterns: Pattern[]): Pattern[]
export function eventStatusLabel(status?: string | null): string
export function caseClaimGroups(item: Case): { role: string; label: string; ids: string[] }[]
export function caseIncludesClaim(item: Case, claimId: string): boolean
export function promotionCheckText(check: PromotionCheck): string
export function promotionMissing(pattern: { status: string; promotion_checks?: PromotionCheck[] | null }): string
export function originLabel(doc: Doc, docs: Doc[]): string
export function confirmedOrigins(docs: Doc[], currentId: string): { id: string; title: string }[]

export function selectDetail(routes: DetailRoute[], route: DetailRoute): DetailRoute[]
export function statusLabel(status: string): string

export function detailLocationFromSearch(search: string): { page: Page; routes: DetailRoute[] }
export function detailLocationSearch(page: Page, routes: DetailRoute[]): string
export function isFixtureDocument(doc: { source_kind: string; extraction_mode?: string | null }): boolean
export function extractionModeLabel(doc: { source_kind: string; extraction_mode?: string | null }): string
