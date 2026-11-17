import { useEffect, useState } from 'react'
import { browseCases, browseClaims, browseDocuments, browsePatterns } from '../api'
import type {
  CaseSummary, ClaimSummary, DocumentSummary, LibraryPageProps, PatternSummary,
} from '../types'
import { Badge, Empty, EntityName, Loading, label, message } from '../ui'
import { eventStatusLabel, promotionMissing } from '../view-model.mjs'
import './library.css'

const limit = 20

const emptyHints: Record<LibraryPageProps['kind'], string> = {
  documents: '回到首页粘贴第一段材料。',
  claims: '处理资料后这里会出现陈述。',
  cases: '有主体与行动的草稿会组装为案例。',
  patterns: '已有案例后运行发现模式。',
}

const searchPlaceholders: Record<LibraryPageProps['kind'], string> = {
  documents: '搜索标题或来源…',
  claims: '搜索主体、关系或原文…',
  cases: '搜索主体、行动或结果…',
  patterns: '搜索模式陈述或主体…',
}

type Result =
  | { kind: 'documents'; items: DocumentSummary[]; total: number }
  | { kind: 'claims'; items: ClaimSummary[]; total: number }
  | { kind: 'cases'; items: CaseSummary[]; total: number }
  | { kind: 'patterns'; items: PatternSummary[]; total: number }

type Open = LibraryPageProps['onOpen']

function documentOriginLabel(doc: DocumentSummary): string {
  if (!doc.origin_group_id) return '未确认'
  if (doc.origin_group_id === doc.id) return '独立来源'
  return '已确认来源'
}

function DocumentRow({ doc, onOpen }: { doc: DocumentSummary; onOpen: Open }) {
  return (
    <li className="library-row">
      <button type="button" className="library-row-title" onClick={() => onOpen('document', doc.id)}>
        {doc.title}
      </button>
      {doc.preview && <p className="library-row-preview">{doc.preview}</p>}
      <div className="library-row-meta">
        <Badge value={doc.status} />
        {doc.source_kind && <span className="library-meta">{doc.source_kind}</span>}
        <span className="library-meta">{doc.claim_count} 条陈述 · {doc.case_count} 个案例</span>
        <span className="library-meta">{documentOriginLabel(doc)}</span>
      </div>
    </li>
  )
}

function ClaimRow({ claim, onOpen }: { claim: ClaimSummary; onOpen: Open }) {
  return (
    <li className="library-row">
      <button type="button" className="library-row-title library-claim-title" onClick={() => onOpen('claim', claim.id)}>
        <EntityName value={claim.subject} />
        <span className="library-predicate">{claim.predicate}</span>
        <EntityName value={claim.object} />
      </button>
      <div className="library-row-meta">
        <span className="library-meta">{label(claim.modality)}</span>
        <span className="library-meta">{eventStatusLabel(claim.event_status)}</span>
        <span className="library-meta">
          来源：
          <button type="button" className="library-inline-link" onClick={() => onOpen('document', claim.document_id, claim.id)}>
            {claim.document_title}
          </button>
        </span>
      </div>
      {claim.evidence_quote && <p className="library-row-quote">{claim.evidence_quote}</p>}
    </li>
  )
}

function CaseRow({ item, onOpen }: { item: CaseSummary; onOpen: Open }) {
  return (
    <li className="library-row">
      <button type="button" className="library-row-title" onClick={() => onOpen('case', item.id)}>
        {item.subject_name || '主体待确认'}
      </button>
      <div className="library-row-meta">
        <span className="library-meta"><span className="library-meta-label">行动</span>{item.action}</span>
        {item.target && <span className="library-meta"><span className="library-meta-label">对象</span>{item.target}</span>}
        {item.outcome_summary && <span className="library-meta"><span className="library-meta-label">结果</span>{item.outcome_summary}</span>}
        <Badge value={item.review_state} />
      </div>
    </li>
  )
}

function PatternRow({ item, onOpen }: { item: PatternSummary; onOpen: Open }) {
  const title = item.statement_text?.trim() || item.name
  const showName = item.statement_text?.trim() && item.statement_text.trim() !== item.name
  return (
    <li className="library-row">
      <button type="button" className="library-row-title" onClick={() => onOpen('pattern', item.id)}>
        {title}
      </button>
      {showName && <span className="library-pattern-name">{item.name}</span>}
      <div className="library-row-meta">
        <span className="library-meta"><span className="library-meta-label">主体角色</span>{item.actor ?? '待发现'}</span>
        <span className="library-meta"><span className="library-meta-label">证据主体</span>{item.subject_names.join('、') || '未绑定'}</span>
        <Badge value={item.status} />
        <Badge value={item.evidence_level} />
        <span className="library-meta">
          {item.case_count} 个案例 · 独立主体 {item.stats.distinct_primary_entities} · 独立来源 {item.stats.distinct_origin_groups}
        </span>
      </div>
      <p className="library-row-promotion">{promotionMissing(item)}</p>
    </li>
  )
}

function renderRows(kind: LibraryPageProps['kind'], result: Result, onOpen: Open) {
  if (kind !== result.kind) return null
  switch (result.kind) {
    case 'documents':
      return result.items.map(doc => <DocumentRow key={doc.id} doc={doc} onOpen={onOpen} />)
    case 'claims':
      return result.items.map(claim => <ClaimRow key={claim.id} claim={claim} onOpen={onOpen} />)
    case 'cases':
      return result.items.map(item => <CaseRow key={item.id} item={item} onOpen={onOpen} />)
    case 'patterns':
      return result.items.map(item => <PatternRow key={item.id} item={item} onOpen={onOpen} />)
  }
}

export default function LibraryPage({ kind, query, page, onNavigate, onOpen, onDiscover }: LibraryPageProps) {
  const [result, setResult] = useState<Result | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  const [draft, setDraft] = useState(query)
  const [discovering, setDiscovering] = useState(false)
  const [discoverError, setDiscoverError] = useState('')

  useEffect(() => setDraft(query), [query])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    const params = { query, limit, offset: (page - 1) * limit }
    const load = async () => {
      if (kind === 'documents') {
        const data = await browseDocuments(params)
        if (!cancelled) setResult({ kind: 'documents', items: data.items, total: data.total })
      } else if (kind === 'claims') {
        const data = await browseClaims(params)
        if (!cancelled) setResult({ kind: 'claims', items: data.items, total: data.total })
      } else if (kind === 'cases') {
        const data = await browseCases(params)
        if (!cancelled) setResult({ kind: 'cases', items: data.items, total: data.total })
      } else {
        const data = await browsePatterns(params)
        if (!cancelled) setResult({ kind: 'patterns', items: data.items, total: data.total })
      }
    }
    load().catch(err => { if (!cancelled) setError(message(err)) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [kind, query, page, tick])

  function submitSearch() {
    const next = draft.trim()
    setDraft(next)
    if (next !== query) onNavigate({ query: next, page: 1 })
  }

  function clearQuery() {
    setDraft('')
    if (query) onNavigate({ query: '', page: 1 })
  }

  async function runDiscover() {
    if (discovering) return
    setDiscovering(true)
    setDiscoverError('')
    try {
      await onDiscover()
      setTick(value => value + 1)
    } catch (err) {
      setDiscoverError(message(err))
    } finally {
      setDiscovering(false)
    }
  }

  const total = result && result.kind === kind ? result.total : 0
  const totalPages = total === 0 ? 1 : Math.max(1, Math.ceil(total / limit))
  const outOfRange = total > 0 && page > totalPages
  const hasQuery = query.trim() !== ''

  return (
    <div className="library-page">
      <div className="library-toolbar">
        <form className="library-search" onSubmit={event => { event.preventDefault(); submitSearch() }}>
          <input
            type="search"
            value={draft}
            onChange={event => setDraft(event.target.value)}
            placeholder={searchPlaceholders[kind]}
            aria-label="关键词"
          />
          {hasQuery && <button type="button" className="library-clear" onClick={clearQuery}>清除</button>}
        </form>
        {kind === 'patterns' && (
          <button type="button" className="library-discover" disabled={discovering} onClick={() => void runDiscover()}>
            {discovering ? '正在计算…' : total > 0 ? '重新计算' : '发现模式'}
          </button>
        )}
      </div>
      {discoverError && <p className="library-discover-error" role="alert">{discoverError}</p>}

      {error ? (
        <div className="library-error" role="alert">
          <p>{error}</p>
          <button type="button" onClick={() => setTick(value => value + 1)}>重试</button>
        </div>
      ) : loading ? (
        <Loading />
      ) : (
        <>
          <div className="library-summary"><span className="library-count">共 {total} 条</span></div>
          {outOfRange ? (
            <div className="library-out-of-range">
              <p>第 {page} 页已无内容。</p>
              <button type="button" onClick={() => onNavigate({ page: totalPages })}>回到第 {totalPages} 页</button>
            </div>
          ) : total === 0 ? (
            <Empty>{hasQuery ? '没有匹配的结果。' : <>尚无内容<span className="library-empty-hint">{emptyHints[kind]}</span></>}</Empty>
          ) : result && result.kind === kind ? (
            <>
              <ul className="library-rows">{renderRows(kind, result, onOpen)}</ul>
              <div className="library-pagination">
                <button type="button" disabled={page <= 1} onClick={() => onNavigate({ page: page - 1 })}>上一页</button>
                <span className="library-page-indicator">第 {page} / {totalPages} 页</span>
                <button type="button" disabled={page >= totalPages} onClick={() => onNavigate({ page: page + 1 })}>下一页</button>
              </div>
            </>
          ) : (
            <Loading />
          )}
        </>
      )}
    </div>
  )
}
