import React, { useCallback, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { collectPages, ensureProcessSuccess, formatApiError } from './api-result.mjs'
import { caseClaimGroups, caseIncludesClaim, confirmedOrigins, currentPatterns, entityName, eventStatusLabel, originalMention, originLabel, patternNeedsDiscovery, patternSubjects, patternText, promotionCheckText, promotionMissing, selectDetail, statusLabel, detailLocationFromSearch, detailLocationSearch, isFixtureDocument, extractionModeLabel } from './view-model.mjs'
import type { Case, Claim, DetailRoute, Doc, DocumentProcessing, EntityRef, Evidence, Page, Pattern, ProcessResult } from './types'
import './style.css'

const pages: { id: Page; name: string; explanation: string }[] = [
  { id: 'documents', name: '文档 Document', explanation: '导入文章，保留原文与来源。' },
  { id: 'claims', name: 'Claim', explanation: '来源作出的陈述，以主体、关系、对象和原文引句保存。' },
  { id: 'cases', name: 'Case', explanation: '某主体采取的一项行动，分别关联背景、结果与反面证据。' },
  { id: 'patterns', name: 'Pattern / Baseline', explanation: '从有证据的行动陈述归纳重复做法，保留具体主体和原文；满足门槛后成为 Baseline。' },
]
const labels: Record<string, string> = {
  pending: '待处理', processed: '已处理', failed: '处理失败', candidate: '候选', active: 'Baseline',
  superseded: '已替代', archived: '已归档', auto: '自动', needs_review: '需核对',
  pattern_only: '行动模式', observational_outcomes: '有结果记录', comparative_evidence: '有对照证据',
  member: '已纳入', excluded: '已排除', supports_effect: '支持效果', against_effect: '效果反例', unknown: '结果未知',
  observed: '观察记录', reported: '来源报道', opinion: '观点', forecast: '预测', hypothesis: '假设',
}
const label = (value: string) => labels[value] ?? statusLabel(value)
const message = (error: unknown) => error instanceof Error ? error.message : String(error)

async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, { ...options, headers: { 'Content-Type': 'application/json', ...options?.headers } })
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try { const body = await response.json(); detail = formatApiError(body.detail ?? body, detail) } catch { /* retain HTTP status */ }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}
const post = <T,>(path: string, body: unknown) => api<T>(path, { method: 'POST', body: JSON.stringify(body) })
const pathFor = (kind: string, id: string) => `/${kind}/${encodeURIComponent(id)}`
function Badge({ value }: { value: string }) { return <span className={`badge ${value}`}>{label(value)}</span> }
function Empty({ children }: { children: React.ReactNode }) { return <p className="empty">{children}</p> }
function EntityName({ value }: { value: EntityRef }) {
  const original = originalMention(value)
  return <><span>{entityName(value)}</span>{original && <small className="original">原文：{original}</small>}</>
}
function Detail({ title, text, note }: { title: string; text?: string | null; note?: string }) {
  if (!text?.trim()) return null
  return <section className="detail-section"><h3>{title}{note && <small>{note}</small>}</h3><p className="text-content">{text}</p></section>
}

function App() {
  const initialLocation = useRef(detailLocationFromSearch(window.location.search)).current
  const [page, setPage] = useState<Page>(initialLocation.page)
  const [docs, setDocs] = useState<Doc[]>([])
  const [claims, setClaims] = useState<Claim[]>([])
  const [cases, setCases] = useState<Case[]>([])
  const [patterns, setPatterns] = useState<Pattern[]>([])
  const [health, setHealth] = useState(false)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [revision, setRevision] = useState(0)
  const [keywords, setKeywords] = useState<Record<Page, string>>({ documents: '', claims: '', cases: '', patterns: '' })
  const [filterDoc, setFilterDoc] = useState('')
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [sourceUrl, setSourceUrl] = useState('')
  const [inputType, setInputType] = useState<'text' | 'url'>('text')
  const [routes, setRoutes] = useState<DetailRoute[]>(initialLocation.routes)
  const [detailDoc, setDetailDoc] = useState<Doc | null>(null)
  const [processing, setProcessing] = useState<DocumentProcessing | null>(null)
  const [documentCases, setDocumentCases] = useState<Case[]>([])
  const [detailCase, setDetailCase] = useState<Case | null>(null)
  const [detailClaim, setDetailClaim] = useState<Claim | null>(null)
  const [detailPattern, setDetailPattern] = useState<Pattern | null>(null)
  const [patternCases, setPatternCases] = useState<Case[]>([])
  const [evidence, setEvidence] = useState<{ id: string; value: Evidence } | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const openedKind = useRef<DetailRoute['kind'] | null>(initialLocation.routes.at(-1)?.kind ?? null)

  useEffect(() => {
    const onPopState = () => {
      const location = detailLocationFromSearch(window.location.search)
      openedKind.current = location.routes.at(-1)?.kind ?? null
      setPage(location.page); setRoutes(location.routes)
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])
  useEffect(() => {
    const search = detailLocationSearch(page, routes)
    if (window.location.search !== search) window.history.replaceState(null, '', `${window.location.pathname}${search}${window.location.hash}`)
  }, [page, routes])

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      const [, documents, allClaims, allCases, allPatterns] = await Promise.all([
        api('/health'), api<Doc[]>('/documents'), api<Claim[]>('/claims'),
        collectPages((offset, limit) => api<Case[]>(`/cases?limit=${limit}&offset=${offset}`)),
        collectPages((offset, limit) => api<Pattern[]>(`/patterns?limit=${limit}&offset=${offset}`)),
      ])
      setDocs(documents); setClaims(allClaims); setCases(allCases); setPatterns(allPatterns)
      setHealth(true); setRevision(value => value + 1)
    } catch (error) { setHealth(false); throw error } finally { setLoading(false) }
  }, [])
  useEffect(() => { void refresh().catch(error => setError(message(error))) }, [refresh])

  async function action(fn: () => Promise<unknown>, success: string) {
    setBusy(true); setError(''); setNotice('')
    try { await fn(); await refresh(); setNotice(success) }
    catch (error) { await refresh().catch(() => {}); setError(message(error)) }
    finally { setBusy(false) }
  }
  function openDetail(kind: DetailRoute['kind'], id: string, claimId?: string) {
    openedKind.current = kind
    setRoutes(previous => selectDetail(previous, { kind, id, claimId, scrollTop: 0 }))
  }
  useEffect(() => {
    if (openedKind.current) {
      document.querySelector(`[data-detail-kind="${openedKind.current}"]`)?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
      openedKind.current = null
    }
  }, [routes])
  useEffect(() => {
    let cancelled = false
    if (!routes.length) return
    setDetailLoading(true)
    const load = async (route: DetailRoute) => {
      if (route.kind === 'document') {
        const [doc, result] = await Promise.all([api<Doc>(pathFor('documents', route.id)), api<DocumentProcessing>(`${pathFor('documents', route.id)}/processing`)])
        const related = await Promise.all(result.case_ids.map(id => api<Case>(pathFor('cases', id))))
        if (!cancelled) { setDetailDoc(doc); setProcessing(result); setDocumentCases(related) }
      } else if (route.kind === 'case') {
        const item = await api<Case>(pathFor('cases', route.id)); if (!cancelled) setDetailCase(item)
      } else if (route.kind === 'pattern') {
        const item = await api<Pattern>(pathFor('patterns', route.id))
        const related = await Promise.all(item.case_links.map(link => api<Case>(pathFor('cases', link.case_id))))
        if (!cancelled) { setDetailPattern(item); setPatternCases(related) }
      } else {
        const [claim, result] = await Promise.all([api<Claim>(pathFor('claims', route.id)), api<Evidence>(pathFor('evidence', route.id))])
        if (!cancelled) { setDetailClaim(claim); setEvidence({ id: route.id, value: result }) }
      }
    }
    void Promise.all(routes.map(load)).catch(error => { if (!cancelled) setError(message(error)) }).finally(() => { if (!cancelled) setDetailLoading(false) })
    return () => { cancelled = true }
  }, [routes, revision])

  async function processDocument(doc: Doc) {
    openDetail('document', doc.id)
    await action(async () => {
      try { return ensureProcessSuccess(await post<ProcessResult>('/process', { document_id: doc.id, mode: 'live' })) }
      catch (error) { throw new Error(`处理未完成，已保存的结果仍可查看：${message(error)}`) }
    }, '处理完成。文档产物已显示在下方。')
  }
  function discover() { void action(() => post('/discover', { mode: 'live' }), '模式已重新计算。') }
  function feedback(patternId: string, caseId: string, operation: string) {
    void action(() => post('/feedback', { target_type: 'pattern', target_id: patternId, operation, payload: { case_id: caseId } }), '反馈已记录，待重新计算模式后更新归属与效果。')
  }
  const docById = (id: string) => docs.find(doc => doc.id === id)
  const caseById = (id: string) => cases.find(item => item.id === id)
  const claimById = (id: string) => claims.find(item => item.id === id) ?? (detailClaim?.id === id ? detailClaim : undefined)
  const claimTitle = (claim: Claim) => `${entityName(claim.subject)} ${claim.predicate} ${entityName(claim.object)}`
  const relatedCases = (claimId: string) => cases.filter(item => caseIncludesClaim(item, claimId))
  const visiblePatterns = currentPatterns(patterns)
  const counts: Record<Page, number> = { documents: docs.length, claims: claims.length, cases: cases.length, patterns: visiblePatterns.length }
  const currentPage = pages.find(item => item.id === page)!
  const matches = (...values: (string | null | undefined)[]) => values.join(' ').toLocaleLowerCase().includes(keywords[page].trim().toLocaleLowerCase())
  const filteredDocs = docs.filter(doc => matches(doc.title, doc.source_url))
  const filteredClaims = claims.filter(claim => (!filterDoc || claim.document_id === filterDoc) && matches(entityName(claim.subject), claim.subject.text, claim.predicate, entityName(claim.object), claim.evidence.quote))
  const filteredCases = cases.filter(item => matches(item.subject_name, item.action, item.target, item.outcome_summary))
  const filteredPatterns = visiblePatterns.filter(item => matches(patternText(item), item.name, item.statement?.actor, item.summary, ...patternSubjects(item), ...item.generated_tags))

  function ClaimLinks({ ids }: { ids: string[] }) {
    return <ul className="linked-list">{ids.map(id => {
      const claim = claimById(id)
      return <li key={id}>{claim ? <><button className="link" onClick={() => openDetail('claim', id)}>{claimTitle(claim)}</button><blockquote>{claim.evidence.quote}</blockquote><small>{docById(claim.document_id)?.title ?? '来源文档'}</small></> : <span className="muted">关联陈述暂不可用</span>}</li>
    })}</ul>
  }
  function CaseLinks({ items }: { items: Case[] }) {
    return <div className="table-wrap case-links"><table><thead><tr><th>主体</th><th>行动</th></tr></thead><tbody>{items.map(item => <tr key={item.id}><td><button className="link" onClick={() => openDetail('case', item.id)}>{item.subject_name || '主体待确认'}</button></td><td>{item.action}</td></tr>)}</tbody></table></div>
  }
  function PatternChecks({ item }: { item: Pattern }) {
    return <section className="detail-section"><h3>Baseline 晋级条件</h3>{patternNeedsDiscovery(item) ? <p className="muted">需重新发现，生成带主体及证据绑定的模式。</p> : item.status === 'needs_recompute' ? <p className="muted">待重新计算</p> : item.promotion_checks?.length ? <ul className="checks">{item.promotion_checks.map(check => <li key={check.key}><span className={check.passed ? 'check-pass' : 'check-fail'}>{check.passed ? '已满足' : '未满足'}</span><span>{promotionCheckText(check)}</span></li>)}</ul> : <p className="muted">请重新计算，读取晋级条件。</p>}</section>
  }

  return <div className="app">
    <header className="app-header"><strong>Baseline</strong><div className="header-actions"><span className={health ? 'connection online' : 'connection'}>{health ? '服务已连接' : '服务未连接'}</span><button disabled={loading} onClick={() => { setError(''); void refresh().catch(error => setError(message(error))) }}>刷新</button></div></header>
    <nav className="stage-nav" aria-label="对象列表">{pages.map(item => <React.Fragment key={item.id}><button aria-current={page === item.id ? 'page' : undefined} className={page === item.id ? 'selected' : ''} onClick={() => setPage(item.id)}>{item.name}<span>{counts[item.id]}</span></button></React.Fragment>)}</nav>
    <main>
      <div className="page-heading"><div><h1>{currentPage.name}</h1><p>{currentPage.explanation}</p></div>{page === 'patterns' && <button className="primary" disabled={busy || !cases.length} onClick={discover}>{patterns.length ? '重新计算' : '发现模式'}</button>}</div>
      {error && <div className="alert error" role="alert"><span>{error}</span><button aria-label="关闭错误" onClick={() => setError('')}>×</button></div>}
      {notice && <div className="alert success" role="status"><span>{notice}</span><button aria-label="关闭提示" onClick={() => setNotice('')}>×</button></div>}
      {loading && <p className="loading" role="status">正在读取…</p>}
      {page === 'documents' && <>
        <section className="import-section"><h2>导入文档</h2><form onSubmit={event => {
          event.preventDefault()
          void action(async () => {
            const imported = await post<Doc>('/documents', inputType === 'text' ? { title, text: content, ...(sourceUrl ? { source_url: sourceUrl } : {}) } : { title, url: content })
            setTitle(''); setContent(''); setSourceUrl(''); openDetail('document', imported.id)
          }, '文档已导入。点击处理后使用真实模型抽取。')
        }}><div className="form-row"><label>标题<input required value={title} onChange={event => setTitle(event.target.value)} /></label><label>导入方式<select value={inputType} onChange={event => { setInputType(event.target.value as 'text' | 'url'); setContent('') }}><option value="text">粘贴正文</option><option value="url">公开链接</option></select></label></div><label>{inputType === 'text' ? '正文' : '公开链接'}{inputType === 'text' ? <textarea required value={content} onChange={event => setContent(event.target.value)} /> : <input required type="url" value={content} onChange={event => setContent(event.target.value)} placeholder="https://" />}</label>{inputType === 'text' && <label>来源链接（选填）<input type="url" value={sourceUrl} onChange={event => setSourceUrl(event.target.value)} placeholder="https://" /></label>}<button className="primary" disabled={busy}>导入</button></form></section>
      </>}
      <div className="table-toolbar"><label className="filter"><span>筛选</span><input type="search" aria-label="当前列表关键词" placeholder="当前列表关键词" value={keywords[page]} onChange={event => setKeywords(previous => ({ ...previous, [page]: event.target.value }))} /></label>{page === 'claims' && <label className="filter"><span>文档</span><select aria-label="按文档筛选" value={filterDoc} onChange={event => setFilterDoc(event.target.value)}><option value="">全部文档</option>{docs.map(doc => <option key={doc.id} value={doc.id}>{doc.title}</option>)}</select></label>}</div>
      {page === 'documents' && <>
        <div className="table-wrap"><table><thead><tr><th>标题</th><th>状态</th><th>Claim</th><th>来源</th><th>来源分组</th><th>处理</th></tr></thead><tbody>{filteredDocs.map(doc => <tr key={doc.id}><td><button className="link" onClick={() => openDetail('document', doc.id)}>{doc.title}</button><small className={isFixtureDocument(doc) ? 'fixture-note' : 'muted'}>{extractionModeLabel(doc)}</small>{doc.error && <small className="error-text">{doc.error}</small>}</td><td><Badge value={doc.status} /></td><td>{claims.filter(claim => claim.document_id === doc.id).length}</td><td>{doc.source_url ? <a className="source-link" href={doc.source_url} target="_blank" rel="noreferrer">来源链接 ↗</a> : '粘贴正文'}</td><td><button className="link secondary-link" onClick={() => openDetail('document', doc.id)}>{originLabel(doc, docs)}</button></td><td><button disabled={busy} onClick={() => void processDocument(doc)}>{doc.status === 'pending' ? '处理' : '重新处理'}</button></td></tr>)}</tbody></table></div>
        {!filteredDocs.length && <Empty>{docs.length ? '没有匹配的文档。' : health ? '暂无文档。导入正文或链接后开始处理。' : '后端未连接。'}</Empty>}
      </>}
      {page === 'claims' && <>
        <div className="table-wrap"><table><thead><tr><th>主体</th><th>关系</th><th>对象</th><th>陈述方式 / 事件状态</th><th>时间</th><th>来源</th><th>原文证据</th></tr></thead><tbody>{filteredClaims.map(claim => <tr key={claim.id}><td><button className="link" onClick={() => openDetail('claim', claim.id)}><EntityName value={claim.subject} /></button>{claim.review_state === 'needs_review' && <Badge value="needs_review" />}</td><td>{claim.predicate}</td><td><EntityName value={claim.object} /></td><td>{label(claim.modality)}<small>{eventStatusLabel(claim.event_status)}</small></td><td className="nowrap">{claim.event_time || '—'}</td><td><button className="link secondary-link" onClick={() => openDetail('document', claim.document_id, claim.id)}>{docById(claim.document_id)?.title ?? '来源文档'}</button></td><td className="quote-cell"><button className="link quote-link" onClick={() => openDetail('claim', claim.id)}>{claim.evidence.quote}</button></td></tr>)}</tbody></table></div>
        {!filteredClaims.length && <Empty>{claims.length ? '没有匹配的 Claim。' : '处理文档后，可在这里查看来源陈述。'}</Empty>}
      </>}
      {page === 'cases' && <>
        <div className="table-wrap"><table><thead><tr><th>主体</th><th>行动</th><th>对象</th><th>结果</th><th>核对</th><th>Pattern</th></tr></thead><tbody>{filteredCases.map(item => {
          const linkedPatterns = visiblePatterns.filter(pattern => pattern.case_links.some(link => link.case_id === item.id && link.membership === 'member'))
          return <tr key={item.id}><td><button className="link" onClick={() => openDetail('case', item.id)}>{item.subject_name || '主体待确认'}</button></td><td>{item.action}</td><td>{item.target || '—'}</td><td>{item.outcome_summary || <span className="muted">未记录</span>}</td><td>{item.review_state === 'needs_review' ? <Badge value="needs_review" /> : '—'}</td><td>{linkedPatterns.length ? linkedPatterns.map(pattern => <button className="link block-link" key={pattern.id} onClick={() => openDetail('pattern', pattern.id)}>{patternText(pattern)}{patternNeedsDiscovery(pattern) && <small>需重新发现</small>}</button>) : <span className="muted">未归类</span>}</td></tr>
        })}</tbody></table></div>
        {!filteredCases.length && <Empty>{cases.length ? '没有匹配的 Case。' : '暂无 Case。文档处理后，具有主体和行动的草稿会组装为 Case。'}</Empty>}
      </>}
      {page === 'patterns' && <>
        <div className="table-wrap"><table><thead><tr><th>模式陈述</th><th>主体角色</th><th>证据主体</th><th>状态</th><th>案例</th><th>独立主体</th><th>独立来源</th><th>晋级缺项</th></tr></thead><tbody>{filteredPatterns.map(item => <tr key={item.id}><td><button className="link" onClick={() => openDetail('pattern', item.id)}>{patternText(item)}</button>{item.statement && <small>{item.name}</small>}</td><td>{item.statement?.actor || '需重新发现'}</td><td>{patternSubjects(item).join('、') || '未绑定'}</td><td>{patternNeedsDiscovery(item) ? <span className="muted">需重新发现</span> : <Badge value={item.status} />}</td><td>{item.case_links.filter(link => link.membership === 'member').length}</td><td>{item.stats.distinct_primary_entities}</td><td>{item.stats.distinct_origin_groups}</td><td>{patternNeedsDiscovery(item) ? '需重新发现' : promotionMissing(item)}</td></tr>)}</tbody></table></div>
        {!filteredPatterns.length && <Empty>{visiblePatterns.length ? '没有匹配的 Pattern。' : '暂无当前 Pattern。已有 Case 后，运行发现模式。'}</Empty>}
        {patterns.length > visiblePatterns.length && <p className="hint">已隐藏 {patterns.length - visiblePatterns.length} 个已替代或归档记录，可通过关联 Case 的详情查看历史。</p>}
      </>}
    {routes.length > 0 && <section className="detail-grid" aria-label="已选对象与证据">{routes.map(route => {
      const selectedClaim = route.kind === 'claim' ? claimById(route.id) : null
      return <aside className="detail-panel" key={`${route.kind}:${route.id}`} data-detail-kind={route.kind} aria-label={`${route.kind} 详情`}><div className="detail-nav"><strong>{route.kind === 'document' ? 'Document' : route.kind === 'claim' ? 'Claim' : route.kind === 'case' ? 'Case' : 'Pattern / Baseline'}</strong><button onClick={() => setRoutes(previous => previous.filter(item => item.kind !== route.kind))} aria-label={`关闭 ${route.kind} 详情`}>关闭</button></div><div className="detail-body">
      {detailLoading && <p className="loading">正在读取详情…</p>}
      {route.kind === 'document' && detailDoc?.id === route.id && <>
        {error && <div className="alert error" role="alert">{error}</div>}
        <h2>{detailDoc.title}</h2><div className="detail-meta"><Badge value={detailDoc.status} /><span className={isFixtureDocument(detailDoc) ? 'fixture-note' : 'muted'}>{extractionModeLabel(detailDoc)}</span>{detailDoc.published_at && <span>{detailDoc.published_at}</span>}{detailDoc.source_url && <a href={detailDoc.source_url} target="_blank" rel="noreferrer">来源链接 ↗</a>}</div>
        {detailDoc.error && <p className="error-text">{detailDoc.error}</p>}
        {route.claimId && <section className="detail-section"><h3>原文</h3><OriginalText text={detailDoc.normalized_text || detailDoc.raw_text} quote={claimById(route.claimId)?.evidence.quote} /></section>}
        <div className="detail-actions"><button disabled={busy} onClick={() => void processDocument(detailDoc)}>{detailDoc.status === 'pending' ? '处理文档' : '重新处理'}</button></div>
        {processing && <section className="detail-section"><h3>处理产物</h3><p>{processing.claim_count} 条 Claim · {processing.case_draft_count} 个行动草稿 → {processing.case_count} 个 Case</p>{processing.unbuilt_cases.length > 0 && <div className="unbuilt"><h4>{processing.unbuilt_cases.length} 个草稿未组装为 Case</h4>{processing.unbuilt_cases.map(draft => <div key={draft.draft_id}><p><strong>{draft.subject_text}</strong> · {draft.action}</p><p className="error-text">{draft.reason}</p><ClaimLinks ids={draft.claim_ids} /></div>)}</div>}</section>}
        <OriginEditor key={detailDoc.id} doc={detailDoc} docs={docs} busy={busy} save={value => action(() => post('/feedback', { target_type: 'document', target_id: detailDoc.id, operation: 'set_origin_group', payload: { origin_group_id: value } }), '来源确认已保存，请重新计算模式。')} />
        {!!processing?.case_ids.length && <section className="detail-section"><h3>本篇 Case（{processing.case_count}）</h3><CaseLinks items={documentCases} /></section>}
        {claims.some(claim => claim.document_id === detailDoc.id) && <section className="detail-section"><h3>本篇 Claim（{processing?.claim_count ?? claims.filter(claim => claim.document_id === detailDoc.id).length}）</h3><button onClick={() => { setFilterDoc(detailDoc.id); setPage('claims') }}>在列表中查看本篇 Claim</button><div className="table-wrap document-claims"><table><thead><tr><th>主体</th><th>关系</th><th>对象</th><th>陈述方式 / 事件状态</th><th>原文</th></tr></thead><tbody>{claims.filter(claim => claim.document_id === detailDoc.id).map(claim => <tr key={claim.id}><td><button className="link" onClick={() => openDetail('claim', claim.id)}><EntityName value={claim.subject} /></button></td><td>{claim.predicate}</td><td><EntityName value={claim.object} /></td><td>{label(claim.modality)}<small>{eventStatusLabel(claim.event_status)}</small></td><td><button className="link quote-link" onClick={() => openDetail('claim', claim.id)}>{claim.evidence.quote}</button></td></tr>)}</tbody></table></div></section>}
        {!route.claimId && <section className="detail-section"><h3>原文</h3><OriginalText text={detailDoc.normalized_text || detailDoc.raw_text} /></section>}
      </>}
      {selectedClaim && <>
        <h2>{claimTitle(selectedClaim)}</h2><div className="detail-meta"><Badge value={selectedClaim.review_state} /><span>陈述方式：{label(selectedClaim.modality)}</span><span>事件状态：{eventStatusLabel(selectedClaim.event_status)}</span>{selectedClaim.event_time && <span>{selectedClaim.event_time}</span>}</div>
        <section className="detail-section"><h3>原文引句</h3><blockquote className="evidence-quote">{selectedClaim.evidence.quote}</blockquote><button className="link" onClick={() => openDetail('document', selectedClaim.document_id, selectedClaim.id)}>查看原文 · {docById(selectedClaim.document_id)?.title ?? '来源文档'}</button></section>
        <SubjectEditor key={selectedClaim.id} claim={selectedClaim} busy={busy} save={name => action(() => post('/feedback', { target_type: 'claim', target_id: selectedClaim.id, operation: 'correct_claim', payload: { changes: { subject: { ...selectedClaim.subject, entity_id: null, resolved_name: name }, review_state: 'auto' } } }), '主体修正已保存，并已重新解析、组装相关 Case。请重新计算模式。')} />
        {evidence?.id === selectedClaim.id && evidence.value.context && <Detail title="上下文" text={evidence.value.context} />}
        <ClaimQualifiers claim={selectedClaim} />
        {selectedClaim.causal_relation !== 'none' && <Detail title="因果表述" text={selectedClaim.causal_relation === 'asserted' ? '来源声称存在因果关系。' : '来源提供了对照证据。'} />}
        {!!relatedCases(selectedClaim.id).length && <section className="detail-section"><h3>关联 Case</h3><CaseLinks items={relatedCases(selectedClaim.id)} /></section>}
      </>}
      {route.kind === 'claim' && !selectedClaim && !loading && <Empty>该 Claim 暂不可用，请刷新后重试。</Empty>}
      {route.kind === 'case' && detailCase?.id === route.id && <>
        <h2>{detailCase.subject_name || '主体待确认'}</h2>{detailCase.review_state === 'needs_review' && <Badge value="needs_review" />}
        <Detail title="时间" text={[detailCase.time_start, detailCase.time_end].filter(Boolean).join(' 至 ')} /><Detail title="行动" text={detailCase.action} /><Detail title="对象" text={detailCase.target} /><Detail title="问题" text={detailCase.problem} /><Detail title="解释" note="可能原因" text={detailCase.mechanism_text} /><Detail title="背景" text={detailCase.context} /><Detail title="结果" text={detailCase.outcome_summary} />
        {caseClaimGroups(detailCase).map(group => <section className="detail-section" key={group.role}><h3>{group.label}（{group.ids.length}）</h3><ClaimLinks ids={group.ids} /></section>)}
        {patterns.some(item => item.case_links.some(link => link.case_id === detailCase.id)) && <section className="detail-section"><h3>关联 Pattern</h3><ul className="linked-list">{patterns.filter(item => item.case_links.some(link => link.case_id === detailCase.id)).map(item => <li key={item.id}><button className="link" onClick={() => openDetail('pattern', item.id)}>{patternText(item)}{patternNeedsDiscovery(item) && <small>需重新发现</small>}</button> {!patternNeedsDiscovery(item) && <Badge value={item.status} />} <Badge value={item.case_links.find(link => link.case_id === detailCase.id)!.membership} /></li>)}</ul></section>}
      </>}
      {route.kind === 'pattern' && detailPattern?.id === route.id && <>
        <h2>{patternText(detailPattern)}</h2><div className="detail-meta">{patternNeedsDiscovery(detailPattern) ? <span className="muted">需重新发现</span> : <><Badge value={detailPattern.status} /><Badge value={detailPattern.evidence_level} /></>}<span>版本 {detailPattern.version}</span></div>
        {detailPattern.statement ? <>
          <Detail title="模式名称" text={detailPattern.name} />
          <section className="detail-section"><h3>模式结构</h3><dl className="qualifiers"><dt>主体角色</dt><dd>{detailPattern.statement.actor}</dd><dt>行动</dt><dd>{detailPattern.statement.action}</dd><dt>对象</dt><dd>{detailPattern.statement.target || '未限定'}</dd></dl></section>
        </> : <p className="hint">该记录尚无带主体及证据绑定的模式陈述，需重新发现。以下内容为历史计算结果。</p>}
        <Detail title={patternNeedsDiscovery(detailPattern) ? '历史概述' : '概述'} text={detailPattern.summary} /><Detail title={patternNeedsDiscovery(detailPattern) ? '历史解释' : '解释'} note="可能原因" text={detailPattern.mechanism} /><Detail title="适用条件" text={detailPattern.conditions.filter(Boolean).join('；')} /><Detail title="标签" text={detailPattern.generated_tags.filter(Boolean).join('、')} />
        <section className="detail-section"><h3>模式行动证据</h3><p>{patternSubjects(detailPattern).join('、') || '尚未绑定具体主体与原文证据。'}</p><ul className="linked-list">{(detailPattern.witnesses ?? []).map(witness => <li key={`${witness.case_id}:${witness.claim_id}`}>
          <button className="link" onClick={() => openDetail('claim', witness.claim_id)}>{witness.subject_name} · {witness.predicate} · {witness.object_text}</button>
          <blockquote>{witness.evidence_quote}</blockquote>
          <small><button className="link" onClick={() => openDetail('case', witness.case_id)}>查看 Case</button> · <button className="link" onClick={() => openDetail('document', witness.document_id, witness.claim_id)}>{docById(witness.document_id)?.title ?? '查看来源文档'}</button></small>
        </li>)}</ul></section>
        <section className="detail-section"><h3>证据计数{(patternNeedsDiscovery(detailPattern) || detailPattern.status === 'needs_recompute') && <small>上次计算结果</small>}</h3><p>{detailPattern.stats.distinct_primary_entities} 个独立主体 · {detailPattern.stats.distinct_origin_groups} 组独立来源</p><p className="hint">{detailPattern.stats.cases_with_observed_outcomes} 个 Case 有结果 · {detailPattern.stats.cases_without_outcomes} 个无结果</p></section>
        <PatternChecks item={detailPattern} />
        <section className="detail-section"><h3>关联 Case</h3><p className="hint">是否属于模式与效果评价分别保存。效果反例仍可属于模式。</p><div className="table-wrap"><table><thead><tr><th>主体</th><th>行动</th><th>归属</th><th>效果</th><th>反馈</th></tr></thead><tbody>{detailPattern.case_links.map(link => {
          const item = patternCases.find(item => item.id === link.case_id) ?? caseById(link.case_id)
          return <tr key={link.case_id}><td><button className="link" onClick={() => openDetail('case', link.case_id)}>{item?.subject_name || '查看 Case'}</button></td><td>{item?.action ?? '—'}</td><td><Badge value={link.membership} /></td><td><Badge value={link.outcome} /></td><td><div className="feedback-actions"><button disabled={busy} onClick={() => feedback(detailPattern.id, link.case_id, link.membership === 'excluded' ? 'include_case' : 'exclude_case')}>{link.membership === 'excluded' ? '重新纳入' : '排除'}</button><button disabled={busy || link.outcome === 'against_effect'} onClick={() => feedback(detailPattern.id, link.case_id, 'mark_counterexample')}>标为反例</button></div></td></tr>
        })}</tbody></table></div></section><div className="detail-actions"><button disabled={busy} onClick={discover}>重新计算</button></div>
      </>}
    </div></aside>
    })}</section>}
    </main>
  </div>
}

function OriginEditor({ doc, docs, busy, save }: { doc: Doc; docs: Doc[]; busy: boolean; save: (value: string | null) => Promise<void> }) {
  const [value, setValue] = useState(doc.origin_group_id ?? '')
  useEffect(() => setValue(doc.origin_group_id ?? ''), [doc.origin_group_id])
  const groups = confirmedOrigins(docs, doc.id).filter(group => group.id !== doc.id)
  return <section className="detail-section"><h3>来源分组</h3><p className="hint">同一原始来源的转载归为一组；未确认来源不增加独立来源数。</p><div className="inline-form"><select aria-label="确认来源分组" value={value} onChange={event => setValue(event.target.value)}><option value="">未确认</option><option value={doc.id}>独立来源</option>{groups.map(group => <option key={group.id} value={group.id}>与《{group.title}》同源</option>)}{doc.origin_group_id && doc.origin_group_id !== doc.id && !groups.some(group => group.id === doc.origin_group_id) && <option value={doc.origin_group_id}>当前已确认来源</option>}</select><button disabled={busy || value === (doc.origin_group_id ?? '')} onClick={() => void save(value || null)}>保存来源确认</button></div></section>
}
function SubjectEditor({ claim, busy, save }: { claim: Claim; busy: boolean; save: (name: string) => Promise<void> }) {
  const [name, setName] = useState(entityName(claim.subject))
  useEffect(() => setName(entityName(claim.subject)), [claim.subject.resolved_name, claim.subject.text])
  return <section className="detail-section"><h3>主体修正</h3><p className="hint">原文称呼：{claim.subject.text}</p><form className="inline-form" onSubmit={event => { event.preventDefault(); if (name.trim()) void save(name.trim()) }}><label>解析主体<input required value={name} onChange={event => setName(event.target.value)} /></label><button disabled={busy || !name.trim() || name.trim() === entityName(claim.subject)}>保存修正</button></form></section>
}
function OriginalText({ text, quote }: { text: string; quote?: string }) {
  const original = useRef<HTMLPreElement>(null)
  const match = quote ? text.indexOf(quote) : -1
  useEffect(() => {
    const container = original.current
    const mark = container?.querySelector('mark')
    if (container && mark) container.scrollTop += mark.getBoundingClientRect().top - container.getBoundingClientRect().top - container.clientHeight / 2
  }, [text, quote])
  return <pre ref={original} className="original-text">{match >= 0 && quote ? <>{text.slice(0, match)}<mark>{quote}</mark>{text.slice(match + quote.length)}</> : text}</pre>
}

function ClaimQualifiers({ claim }: { claim: Claim }) {
  const values = Object.entries(claim.qualifiers ?? {}).filter(([, value]) => value !== null && value !== undefined && value !== '')
  if (!values.length) return null
  const names: Record<string, string> = { unit: '单位', value: '数值', period: '期间', metric: '指标', scope: '口径', currency: '币种', condition: '条件', time: '时间' }
  return <section className="detail-section"><h3>限定条件</h3><dl className="qualifiers">{values.map(([key, value]) => <React.Fragment key={key}><dt>{names[key] ?? key}</dt><dd>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd></React.Fragment>)}</dl></section>
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>)
