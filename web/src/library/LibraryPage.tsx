import { useEffect, useState } from 'react'
import {
  browseCaseDays, browseCases, browseClaims, browseDocumentDays, browseDocuments, browsePatterns, browseDiscoveryRuns, getPattern,
} from '../api'
import type {
  BrowsePage, CaseDaysPage, CaseSummary, ClaimSummary, DocumentSummary, DocumentDaysPage,
  LibraryPageProps, PatternSummary, Pattern, LibraryFilters, DiscoveryRun, DiscoveryChange,
} from '../types'
import { Badge, ClaimContext, Empty, Loading, message } from '../ui'
import { claimSentence, caseSentence, promotionMissing } from '../view-model.mjs'
import { libraryBrowseParams } from '../navigation.mjs'
import FilterPicker from './FilterPicker'
import './library.css'

const limit = 20
const emptyFilters: LibraryFilters = {}
const searchPlaceholders = {
  documents: '搜索文章标题或来源…', claims: '搜索关键词、人名、公司、事件，或描述类似的事…',
  cases: '搜索关键词、公司、行动，或描述类似的做法…', patterns: '搜索模式陈述或主体…',
}
type Open = LibraryPageProps['onOpen']
type Filter = (key: keyof LibraryFilters, value: string) => void
type Result =
  | { kind: 'documents'; data: DocumentDaysPage }
  | { kind: 'claims'; data: BrowsePage<ClaimSummary> }
  | { kind: 'cases'; data: CaseDaysPage }
  | { kind: 'patterns'; data: BrowsePage<PatternSummary> }
  | { kind: 'runs'; data: BrowsePage<DiscoveryRun> }

function sourceDate(value?: string) {
  const date = value ? new Date(value) : null
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai' }) : '日期未知'
}
function runDate(value: string) {
  return new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })
}

type DayContents =
  | { kind: 'documents'; data: BrowsePage<DocumentSummary> }
  | { kind: 'cases'; data: BrowsePage<CaseSummary> }

function LibraryDay({ kind, day, count, query, filters, expanded, itemPage, onToggle, onPage, onOpen }: {
  kind: DayContents['kind']; day: string; count: number
  query: string; filters: LibraryFilters; expanded: boolean; itemPage: number
  onToggle: () => void; onPage: (page: number) => void; onOpen: Open
}) {
  const [contents, setContents] = useState<DayContents | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    if (!expanded) return
    let cancelled = false
    setLoading(true)
    setError('')
    const load = async (): Promise<DayContents> => kind === 'cases' ? {
      kind, data: await browseCases(libraryBrowseParams(kind, query, { added_day: day, search_mode: filters.search_mode }, itemPage)),
    } : {
      kind, data: await browseDocuments({
        query, status: filters.status, source_kind: filters.source_kind,
        collection_day: day, limit, offset: (itemPage - 1) * limit,
      }),
    }
    load()
      .then(value => { if (!cancelled) setContents(value) })
      .catch(err => { if (!cancelled) setError(message(err)) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [kind, day, query, filters.status, filters.source_kind, filters.search_mode, itemPage, expanded, retry])
  const pages = Math.max(1, Math.ceil((contents?.data.total ?? count) / limit))
  return <section className="document-day">
    <h2><button type="button" className="document-day-heading" aria-expanded={expanded} onClick={onToggle}>
      <span className="document-day-arrow" aria-hidden="true">{expanded ? '−' : '+'}</span>
      {day === 'undated' ? '未记录新增日期' : <time dateTime={day}>{day.replaceAll('-', '/')}</time>}
      <span>{count} {kind === 'cases' ? '个案例' : '篇'}</span>
    </button></h2>
    {expanded && <div className="document-day-body">
      {error ? <p role="alert">{error}<button type="button" className="library-inline-link" onClick={() => setRetry(value => value + 1)}>重试</button></p> : loading ? <Loading /> : contents && <>
        {contents.kind === 'cases' ? <ul className="library-rows">
          {contents.data.items.map(item => <CaseRow key={item.id} item={item} onOpen={onOpen} />)}
        </ul> : <ul className="document-titles">
          {contents.data.items.map(doc => <li key={doc.id}>
            <button type="button" onClick={() => onOpen('document', doc.id)}>{doc.title}</button>
            <Badge value={doc.status} />
          </li>)}
        </ul>}
        {itemPage > pages ? <p>该页已无内容。<button type="button" className="library-inline-link" onClick={() => onPage(pages)}>回到第 {pages} 页</button></p> : pages > 1 && (
          <div className="library-pagination document-day-pagination">
            <button type="button" disabled={itemPage === 1} onClick={() => onPage(itemPage - 1)}>上一页</button>
            <span>{itemPage} / {pages}</span>
            <button type="button" disabled={!contents.data.has_more} onClick={() => onPage(itemPage + 1)}>下一页</button>
          </div>
        )}
      </>}
    </div>}
  </section>
}

function ClaimRow({ claim, onOpen, onFilter }: { claim: ClaimSummary; onOpen: Open; onFilter?: Filter }) {
  const entityId = claim.subject.entity_id
  return <li className="library-row">
    <button type="button" className="library-row-title library-claim-title" onClick={() => onOpen('claim', claim.id)}>{claimSentence(claim)}</button>
    <ClaimContext claim={claim} />
    {(claim.match_kind === 'similar' || (entityId && onFilter)) && <div className="library-row-meta">
      {claim.match_kind === 'similar' && <span className="library-match">相似描述</span>}
      {entityId && onFilter && (
        <button type="button" className="library-inline-link library-entity" onClick={() => onFilter('entity_id', entityId)}>
          {claim.subject.resolved_name || claim.subject.text}
        </button>
      )}
    </div>}
    <div className="library-source">
      出处：<button type="button" className="library-inline-link" onClick={() => onOpen('document', claim.document_id, claim.id)}>{claim.document_title}</button>
      <time dateTime={claim.document_ingested_at}>{sourceDate(claim.document_ingested_at)} 收录</time>
    </div>
    {claim.evidence_quote && <details className="library-quote"><summary>原文引句</summary><blockquote>{claim.evidence_quote}</blockquote></details>}
  </li>
}

function CaseRow({ item, onOpen }: { item: CaseSummary; onOpen: Open }) {
  return <li className="library-row">
    <button type="button" className="library-row-title" onClick={() => onOpen('case', item.id)}>{caseSentence(item)}</button>
    {item.match_kind === 'similar' && <div className="library-row-meta"><span className="library-match">相似描述</span></div>}
    {item.outcome_summary && <p className="library-outcome"><span>来源记录的观察结果：</span>{item.outcome_summary}</p>}
    <div className="library-sources">
      {item.sources?.map(source => <div className="library-source" key={source.document_id}>
        出处：<button type="button" className="library-inline-link" onClick={() => onOpen('document', source.document_id, source.claim_id)}>{source.document_title}</button>
        <time dateTime={source.ingested_at}>{sourceDate(source.ingested_at)} 收录</time>
      </div>)}
    </div>
  </li>
}

function PatternRow({ item, onOpen, change }: { item: PatternSummary; onOpen: Open; change?: DiscoveryChange }) {
  const [expanded, setExpanded] = useState(false)
  const [detail, setDetail] = useState<Pattern | null>(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    if (!expanded || change) return
    let cancelled = false
    setError('')
    getPattern(item.id)
      .then(value => { if (!cancelled) setDetail(value) })
      .catch(err => { if (!cancelled) setError(message(err)) })
    return () => { cancelled = true }
  }, [item.id, expanded, change, retry])
  const title = item.statement_text?.trim() || item.name
  const members = change ? change.members : detail?.case_links
    .filter(link => link.membership === 'member')
    .map(link => ({
      case_id: link.case_id,
      subject_name: detail.witnesses?.find(witness => witness.case_id === link.case_id)?.subject_name || '案例',
    }))
  return <li className="library-row pattern-row">
    <button type="button" className="library-row-title" onClick={() => onOpen('pattern', item.id)}>{title}</button>
    <div className="library-row-meta">
      <Badge value={item.status} /><Badge value={item.evidence_level} />
      {change?.promoted && <span className="library-change">本轮晋级</span>}
      <span>{item.case_count} 个案例</span>
    </div>
    <button type="button" className="library-inline-link library-expand" aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>{expanded ? '收起成员与晋级' : '展开成员与晋级'}</button>
    {expanded && <div className="pattern-expanded">
      <p>{promotionMissing(item)}</p>
      {item.status !== 'needs_recompute' && item.promotion_checks.length > 0 && (
        <ul className="pattern-checks">
          {item.promotion_checks.map(check => <li key={check.key}>
            <span>{check.passed ? '已满足' : '未满足'}</span>{check.label}
            {check.current !== null && check.required !== null && `（${check.current} / ${check.required}）`}
          </li>)}
        </ul>
      )}
      <h3>{change ? '本轮成员' : '模式成员'}</h3>
      {error ? <p role="alert">{error}<button type="button" className="library-inline-link" onClick={() => setRetry(value => value + 1)}>重试</button></p> : members ? (
        <ul className="pattern-members">
          {members.map((member, index) => <li key={member.case_id}>
            <button type="button" className="library-inline-link" onClick={() => onOpen('case', member.case_id)}>
              {member.subject_name === '案例' ? `案例 ${index + 1}` : member.subject_name}
            </button>
          </li>)}
        </ul>
      ) : <Loading />}
      {change && <div className="pattern-change-detail">
        {change.definition_changed && <p>模式表述有变化。</p>}{change.evidence_changed && <p>证据记录有变化。</p>}
        {change.added_case_ids.length > 0 && <p>新增 {change.added_case_ids.length} 个成员。</p>}
        {change.removed_case_ids.map((id, index) => <p key={id}><button type="button" className="library-inline-link" onClick={() => onOpen('case', id)}>查看移出的案例 {index + 1}</button></p>)}
        {change.outcome_changed_case_ids.map((id, index) => <p key={id}><button type="button" className="library-inline-link" onClick={() => onOpen('case', id)}>查看效果记录变化的案例 {index + 1}</button></p>)}
      </div>}
    </div>}
  </li>
}

export default function LibraryPage({ kind, query, page, filters = emptyFilters, onNavigate, onOpen, onDiscover }: LibraryPageProps) {
  const [result, setResult] = useState<Result | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  const [draft, setDraft] = useState(query)
  const [showPickers, setShowPickers] = useState(false)
  const [closedDay, setClosedDay] = useState('')
  const [discovering, setDiscovering] = useState(false)
  const [discoverError, setDiscoverError] = useState('')
  const recentPatterns = kind === 'patterns' && filters.pattern_view !== 'library'
  const caseIndex = kind === 'cases'
  const dayKey = caseIndex ? 'added_day' : 'collection_day'
  const dayPageKey = caseIndex ? 'case_page' : 'document_page'
  const oldestFirst = filters.case_sort === 'oldest'
  useEffect(() => { setDraft(query) }, [query])
  useEffect(() => { setShowPickers(false) }, [kind])
  useEffect(() => { setClosedDay('') }, [kind, query, page, filters.status, filters.source_kind, oldestFirst, filters.search_mode])
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    const params = libraryBrowseParams(kind, query, filters, page)
    const load = async (): Promise<Result> => {
      if (kind === 'documents') return {
        kind, data: await browseDocumentDays({
          query, status: filters.status, source_kind: filters.source_kind, limit, offset: (page - 1) * limit,
        }),
      }
      if (kind === 'claims') return { kind, data: await browseClaims(params) }
      if (kind === 'cases') return {
        kind, data: await browseCaseDays({
          query, search_mode: params.search_mode, sort: oldestFirst ? 'oldest' : undefined,
          limit, offset: (page - 1) * limit,
        }),
      }
      if (recentPatterns) return { kind: 'runs', data: await browseDiscoveryRuns({ mode: 'live', limit, offset: (page - 1) * limit }) }
      return { kind: 'patterns', data: await browsePatterns(params) }
    }
    load()
      .then(value => { if (!cancelled) setResult(value) })
      .catch(err => { if (!cancelled) setError(message(err)) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [
    kind, query, page, filters.status, filters.source_kind, filters.document_id, filters.entity_id,
    filters.search_mode, oldestFirst, recentPatterns, tick,
  ])
  function setFilter(key: keyof LibraryFilters, value: string) {
    const next = { ...filters, [key]: value }
    if (!value) delete next[key]
    if (key !== 'document_page') delete next.document_page
    onNavigate({ filters: next, page: 1 })
  }
  function statusFilter(key: keyof LibraryFilters, name: string, options: [string, string][]) {
    return <fieldset className="library-filter">
      <legend>{name}</legend>
      <div className="library-filter-tags">
        {[['', '全部'], ...options].map(([value, title]) => (
          <button type="button" key={value} aria-pressed={(filters[key] ?? '') === value}
            onClick={() => setFilter(key, filters[key] === value ? '' : value)}>{title}</button>
        ))}
      </div>
    </fieldset>
  }
  async function runDiscover() {
    if (discovering) return
    setDiscovering(true)
    setDiscoverError('')
    onNavigate({ query: '', filters: {}, page: 1 })
    try {
      await onDiscover()
      setTick(value => value + 1)
    } catch (err) {
      setDiscoverError(message(err))
    } finally {
      setDiscovering(false)
    }
  }
  const validResult = result && (recentPatterns ? result.kind === 'runs' : result.kind === kind) ? result : null
  const total = validResult?.data.total ?? 0
  const totalPages = Math.max(1, Math.ceil(total / limit))
  const hasFilters = query.trim() !== '' || Object.entries(filters).some(([key, value]) => key !== 'pattern_view' && Boolean(value))
  const runs = validResult?.kind === 'runs' ? validResult.data.items : []
  const run = runs.find(item => item.id === filters.discovery_run) ?? runs[0]
  const days = validResult?.kind === 'documents'
    ? validResult.data.items.map(item => ({ day: item.day, count: item.document_count }))
    : validResult?.kind === 'cases'
      ? validResult.data.items.map(item => ({ day: item.day ?? 'undated', count: item.case_count }))
      : []
  const activeDay = days.some(item => item.day === filters[dayKey]) ? filters[dayKey] : days[0]?.day
  const requestedItemPage = Number(filters[dayPageKey])
  const itemPage = Number.isSafeInteger(requestedItemPage) && requestedItemPage > 0 ? requestedItemPage : 1
  const warning = validResult?.data.search_warning
  function clearFilters() {
    setDraft('')
    setClosedDay('')
    onNavigate({ query: '', filters: kind === 'patterns' && !recentPatterns ? { pattern_view: 'library' } : {}, page: 1 })
  }

  function toggleDay(day: string) {
    if (activeDay === day && closedDay !== day) {
      setClosedDay(day)
    } else {
      setClosedDay('')
      if (filters[dayKey] !== day) {
        const next = { ...filters, [dayKey]: day }
        delete next[dayPageKey]
        onNavigate({ filters: next })
      }
    }
  }
  return <div className={`library-page library-${kind}`}>
    {kind === 'patterns' && <div className="pattern-view-tabs" aria-label="模式视图">
      <button type="button" aria-pressed={recentPatterns} onClick={() => onNavigate({ query: '', filters: {}, page: 1 })}>最近发现</button>
      <button type="button" aria-pressed={!recentPatterns} onClick={() => onNavigate({ query: '', filters: { pattern_view: 'library' }, page: 1 })}>完整模式库</button>
    </div>}
    <div className="library-toolbar">
      {!recentPatterns && <form className="library-search" onSubmit={event => {
        event.preventDefault()
        const next = draft.trim()
        setDraft(next)
        if (next !== query) onNavigate({ query: next, page: 1 })
      }}>
        <input type="search" value={draft} onChange={event => setDraft(event.target.value)} placeholder={searchPlaceholders[kind]} aria-label={caseIndex ? '搜索案例' : '关键词'} />
        <button type="submit">搜索</button>
      </form>}
      {kind === 'patterns' && (
        <button type="button" className="library-discover" disabled={discovering} onClick={() => void runDiscover()}>
          {discovering ? '正在计算…' : run || total > 0 ? '重新发现' : '发现模式'}
        </button>
      )}
    </div>
    {!recentPatterns && <div className="library-controls">
      {caseIndex ? <div className="case-filter-bar" role="group" aria-label="案例筛选">
        {query && <label className="case-keyword-filter">
          <input type="checkbox" checked={filters.search_mode === 'keyword'} onChange={event => setFilter('search_mode', event.target.checked ? 'keyword' : '')} />
          <span>仅关键词</span>
        </label>}
        {query && <button type="button" className="library-inline-link" onClick={() => onNavigate({
          query: '', filters: oldestFirst ? { case_sort: 'oldest' } : {}, page: 1,
        })}>清除搜索</button>}
        <select aria-label="新增日期排序" value={oldestFirst ? 'oldest' : 'newest'} onChange={event => setFilter('case_sort', event.target.value === 'oldest' ? 'oldest' : '')}>
          <option value="newest">最新新增优先</option>
          <option value="oldest">最早新增优先</option>
        </select>
      </div> : <>
        {kind === 'patterns' && statusFilter('status', '状态', [['candidate', '候选'], ['active', 'Baseline'], ['needs_recompute', '待重新计算'], ['disputed', '有争议'], ['superseded', '已替代'], ['archived', '已归档']])}
        <div className="library-control-links">
          {(kind === 'claims' || kind === 'patterns') && <button type="button" className="library-inline-link" aria-expanded={showPickers} onClick={() => setShowPickers(value => !value)}>{kind === 'patterns' ? '主体' : '主体 / 来源'}</button>}
          {kind === 'documents' && <details className="document-filters"><summary>筛选</summary>{statusFilter('status', '处理', [['pending', '待处理'], ['processed', '已处理'], ['failed', '处理失败']])}{statusFilter('source_kind', '采集', [['text', '粘贴文本'], ['url', '网页链接']])}</details>}
          {kind === 'claims' && query && <button type="button" className="library-inline-link" aria-pressed={filters.search_mode === 'keyword'} onClick={() => setFilter('search_mode', filters.search_mode === 'keyword' ? '' : 'keyword')}>{filters.search_mode === 'keyword' ? '仅关键词 · 切换相关文本' : '相关文本 · 仅用关键词'}</button>}
          {hasFilters && <button type="button" className="library-clear" onClick={clearFilters}>清除筛选</button>}
        </div>
        {!showPickers && (filters.entity_id || filters.document_id) && <div className="library-active-filters">
          {filters.entity_id && <FilterPicker kind="entity" value={filters.entity_id} selectionOnly onChange={value => setFilter('entity_id', value)} />}
          {filters.document_id && <FilterPicker kind="document" value={filters.document_id} selectionOnly onChange={value => setFilter('document_id', value)} />}
        </div>}
        {showPickers && <section className="library-inline-pickers" aria-label="主体与来源筛选">
          {kind === 'claims' && <FilterPicker kind="document" value={filters.document_id ?? ''} onChange={value => setFilter('document_id', value)} />}
          <FilterPicker kind="entity" value={filters.entity_id ?? ''} onChange={value => setFilter('entity_id', value)} />
        </section>}
      </>}
    </div>}
    {discoverError && <p className="library-error" role="alert">{discoverError}</p>}
    <section className="library-results" aria-label={recentPatterns ? '发现变化' : '索引结果'} aria-busy={loading}>
      {error ? <div className="library-error" role="alert"><p>{error}</p><button type="button" onClick={() => setTick(value => value + 1)}>重试</button></div> : loading ? <Loading /> : validResult && <>
        {warning && <p className="library-search-warning" role="status">{warning}<button type="button" className="library-inline-link" onClick={() => setTick(value => value + 1)}>重试相似检索</button></p>}
        {page > totalPages && total > 0 ? (
          <p>第 {page} 页已无内容。<button type="button" onClick={() => onNavigate({ page: totalPages })}>回到第 {totalPages} 页</button></p>
        ) : recentPatterns ? <>
          {run ? <>
            <div className="discovery-run-heading"><p>发现完成于 <time dateTime={run.completed_at}>{runDate(run.completed_at)}</time></p><details className="discovery-history"><summary>发现记录</summary><ul>{runs.map(item => <li key={item.id}><button type="button" aria-pressed={run.id === item.id} onClick={() => onNavigate({ filters: { ...filters, discovery_run: item.id } })}>{runDate(item.completed_at)}</button></li>)}</ul></details></div>
            {run.changes.length === 0 ? <p className="discovery-unchanged">本轮无变化。</p> : (['new', 'updated', 'retired'] as const).map(changeKind => {
              const changes = run.changes.filter(change => change.kind === changeKind)
              return changes.length > 0 && <section className="discovery-group" key={changeKind}><h2>{({new:'新增', updated:'更新', retired:'退出本轮'})[changeKind]} <span>{changes.length}</span></h2><ul className="library-rows">{changes.map(change => <PatternRow key={change.pattern.id} item={change.pattern} change={change} onOpen={onOpen} />)}</ul></section>
            })}
            {run.unchanged_count > 0 && run.changes.length > 0 && <p className="discovery-unchanged">另有 {run.unchanged_count} 个模式无变化。</p>}
          </> : <div className="library-empty"><p>尚无发现记录。</p><p>已有案例后，运行发现以记录本轮变化。</p></div>}
        </> : validResult.kind === 'documents' || validResult.kind === 'cases' ? <>
          <p className="library-count">{validResult.kind === 'cases' ? `${validResult.data.case_total} 个案例 · 按新增日期` : `${validResult.data.document_total} 篇文章 · 按收录日`}</p>
          {days.length ? days.map(({ day, count }) => <LibraryDay
            key={day} kind={validResult.kind} day={day} count={count} query={query} filters={filters}
            expanded={activeDay === day && closedDay !== day}
            itemPage={filters[dayKey] === day ? itemPage : 1}
            onToggle={() => toggleDay(day)}
            onPage={next => onNavigate({ filters: { ...filters, [dayKey]: day, [dayPageKey]: String(next) } })}
            onOpen={onOpen}
          />) : <Empty>{caseIndex ? (query ? '没有匹配的案例。' : '尚无案例。') : hasFilters ? '没有匹配的文章。' : '尚无资料。回到首页收集第一篇材料。'}</Empty>}
        </> : <>
          <p className="library-count">共 {total} 条</p>
          {total === 0 ? <Empty>{hasFilters ? '没有匹配的结果。' : kind === 'claims' ? '处理资料后，这里会出现陈述。' : '尚无模式。已有案例后可运行发现。'}</Empty> : <ul className="library-rows">{validResult.kind === 'claims' ? validResult.data.items.map(claim => <ClaimRow key={claim.id} claim={claim} onOpen={onOpen} onFilter={setFilter} />) : validResult.kind === 'patterns' ? validResult.data.items.map(item => <PatternRow key={item.id} item={item} onOpen={onOpen} />) : null}</ul>}
        </>}
        {totalPages > 1 && <div className="library-pagination"><button type="button" disabled={page <= 1} onClick={() => onNavigate({ page: page - 1 })}>上一页{kind === 'documents' || caseIndex ? '日期' : recentPatterns ? '记录' : ''}</button><span>第 {page} / {totalPages} 页</span><button type="button" disabled={page >= totalPages} onClick={() => onNavigate({ page: page + 1 })}>下一页{kind === 'documents' || caseIndex ? '日期' : recentPatterns ? '记录' : ''}</button></div>}
      </>}
    </section>
  </div>
}
