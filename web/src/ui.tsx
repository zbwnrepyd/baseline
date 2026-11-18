import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import { entityName, originalMention, statusLabel, eventStatusLabel } from './view-model.mjs'
import type { Claim, EntityRef } from './types'
import { evidenceRange } from './reader/reader-helpers.mjs'

const labels: Record<string, string> = {
  pending: '待处理', processed: '已处理', failed: '处理失败', candidate: '候选', active: 'Baseline',
  superseded: '已替代', archived: '已归档', auto: '自动', needs_review: '需核对',
  pattern_only: '行动模式', observational_outcomes: '有结果记录', comparative_evidence: '有对照证据',
  member: '已纳入', excluded: '已排除', supports_effect: '支持效果', against_effect: '效果反例', unknown: '结果未知',
  observed: '观察记录', reported: '来源报道', opinion: '观点', forecast: '预测', hypothesis: '假设',
}

export const label = (value: string) => labels[value] ?? statusLabel(value)
export const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

export function Badge({ value }: { value: string }) {
  return <span className={`badge ${value}`}>{label(value)}</span>
}

export function ClaimTags({ claim }: { claim: Pick<Claim, 'modality'> & { event_status?: string | null } }) {
  const notes: Record<string, string> = {
    actual: '原文记录已发生。', planned: '原文记录为计划。',
    negated: '原文否认或记录未实施的行动。', uncertain: '已标记为无法确定是否发生。',
  }
  return <span className="claim-tags">
    <Badge value={claim.modality} />
    <span className={`badge event-${claim.event_status || 'unmarked'}`} title={notes[claim.event_status || ''] || '尚未标注事件状态。'}>{eventStatusLabel(claim.event_status)}</span>
  </span>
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
