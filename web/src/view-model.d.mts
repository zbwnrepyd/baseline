import type { Case, Doc, EntityRef, Pattern, PromotionCheck } from './types'

export function entityName(ref: EntityRef): string
export function originalMention(ref: EntityRef): string | null
export function caseClaimGroups(item: Case): { role: string; label: string; ids: string[] }[]
export function caseIncludesClaim(item: Case, claimId: string): boolean
export function promotionCheckText(check: PromotionCheck): string
export function promotionMissing(pattern: Pattern): string
export function originLabel(doc: Doc, docs: Doc[]): string
export function confirmedOrigins(docs: Doc[], currentId: string): { id: string; title: string }[]
