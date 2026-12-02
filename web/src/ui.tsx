import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import { entityName, originalMention, statusLabel } from './view-model.mjs'
import type { Claim, EntityRef } from './types'
import { evidenceRange } from './reader/reader-helpers.mjs'

const labels: Record<string, string> = {
  pending: '待处理', processed: '已处理', failed: '处理失败', candidate: '候选', active: 'Baseline',
  superseded: '已替代', archived: '已归档', needs_review: '需核对',
  pattern_only: '行动模式', observational_outcomes: '有结果记录', comparative_evidence: '有对照证据',
  member: '已纳入', excluded: '已排除', supports_effect: '支持效果', against_effect: '效果反例', unknown: '结果未知',
}

export const label = (value: string) => labels[value] ?? statusLabel(value)
export const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

export function Badge({ value }: { value: string }) {
  return <span className={`badge ${value}`}>{label(value)}</span>
}

const claimFraming: Record<string, string> = {
  opinion: '这是来源的观点。', forecast: '这是来源的预测。', hypothesis: '这是来源提出的假设。',
}
const claimEventContext: Record<string, string> = {
  planned: '原文说的是计划。', negated: '原文包含否定表述。', uncertain: '原文未明确是否发生。',
}

export function ClaimContext({ claim }: { claim: Pick<Claim, 'modality'> & { event_status?: string | null } }) {
  const event = claim.modality === 'forecast' && claim.event_status === 'planned' ? '' : claimEventContext[claim.event_status ?? '']
  const text = (claimFraming[claim.modality] ?? '') + (event ?? '')
  return text ? <small className="claim-context">{text}</small> : null
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>
}

export function EntityName({ value }: { value: EntityRef }) {
  const original = originalMention(value)
  return <><span>{entityName(value)}</span>{original && <small className="original">原文：{original}</small>}</>
}

export function Detail({ title, text, note }: { title: string; text?: string | null; note?: string }) {
  if (!text?.trim()) return null
  return <section className="detail-section"><h3>{title}{note && <small>{note}</small>}</h3><p className="text-content">{text}</p></section>
}

export function Loading() {
  return <p className="loading" role="status">正在读取…</p>
}

export function OriginalText({ text, evidence, requested = false }: { text: string; evidence?: Claim['evidence']; requested?: boolean }) {
  const original = useRef<HTMLPreElement>(null)
  const match = evidenceRange(text, evidence)
  useEffect(() => {
    original.current?.querySelector('mark')?.scrollIntoView({ block: 'center' })
  }, [text, evidence?.quote, evidence?.start, evidence?.end])
  return <>{requested && !match && <p className="hint" role="status">原文引句位置需核对。</p>}<pre ref={original} className="original-text">{match ? <>{text.slice(0, match.start)}<mark>{text.slice(match.start, match.end)}</mark>{text.slice(match.end)}</> : text}</pre></>
}

export function ClaimQualifiers({ claim }: { claim: Claim }) {
  const values = Object.entries(claim.qualifiers ?? {}).filter(([, value]) => value !== null && value !== undefined && value !== '')
  if (!values.length) return null
  const names: Record<string, string> = { unit: '单位', value: '数值', period: '期间', metric: '指标', scope: '口径', currency: '币种', condition: '条件', time: '时间' }
  return <section className="detail-section"><h3>限定条件</h3><dl className="qualifiers">{values.map(([key, value]) => <><dt key={`${key}-k`}>{names[key] ?? key}</dt><dd key={`${key}-v`}>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd></>)}</dl></section>
}
