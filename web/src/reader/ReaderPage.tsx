import { useEffect, useRef, useState } from 'react'
import {
  browseCases,
  browseOriginGroups,
  browsePatterns,
  getCase,
  getClaim,
  getDocument,
  getDocumentProcessing,
  getEvidence,
  getPattern,
  listClaims,
  recordFeedback,
} from '../api'
import { formatApiError } from '../api-result.mjs'
import type {
  Case,
  CaseSummary,
  Claim,
  Doc,
  DocumentProcessing,
  Evidence,
  OriginGroup,
  Pattern,
  PatternSummary,
  ReaderPageProps,
} from '../types'
import { Badge, ClaimTags, Detail, Empty, Loading, OriginalText, message } from '../ui'
import {
  caseClaimGroups,
  caseSentence,
  caseParagraphs,
  claimSentence,
  claimParagraphs,
  entityName,
  extractionModeLabel,
  patternNeedsDiscovery,
  patternText,
  promotionCheckText,
  promotionMissing,
} from '../view-model.mjs'
import { shouldRefreshDocument } from './reader-helpers.mjs'
import './reader.css'

const kindLabel = (kind: ReaderPageProps['route']['kind']) =>
  ({ document: '文档 Document', claim: 'Claim', case: 'Case', pattern: 'Pattern / Baseline' })[kind]

export default function ReaderPage({
  route, onOpen, onBack, onProcess, onDiscover, attempts, onChanged,
}: ReaderPageProps) {
  const [doc, setDoc] = useState<Doc | null>(null)
  const [processing, setProcessing] = useState<DocumentProcessing | null>(null)
  const [docClaims, setDocClaims] = useState<Claim[]>([])
  const [docCases, setDocCases] = useState<CaseSummary[]>([])
  const [originGroups, setOriginGroups] = useState<OriginGroup[]>([])
  const [pageInfo, setPageInfo] = useState<Record<string, { total: number; has_more: boolean }>>({})
  const [moreBusy, setMoreBusy] = useState(false)

  const [claim, setClaim] = useState<Claim | null>(null)
  const [evidence, setEvidence] = useState<Evidence | null>(null)
  const [claimCases, setClaimCases] = useState<CaseSummary[]>([])

  const [caseItem, setCaseItem] = useState<Case | null>(null)
  const [caseClaims, setCaseClaims] = useState<Record<string, Claim>>({})
  const [casePatterns, setCasePatterns] = useState<PatternSummary[]>([])

  const [pattern, setPattern] = useState<Pattern | null>(null)
  const [patternCases, setPatternCases] = useState<Record<string, Case>>({})

  const [tab, setTab] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [processingBusy, setProcessingBusy] = useState(false)
  const [processError, setProcessError] = useState('')
  const [processNotice, setProcessNotice] = useState('')

  const [originValue, setOriginValue] = useState('')
  const [subjectValue, setSubjectValue] = useState('')
  const [selectedComments, setSelectedComments] = useState<number[]>([])
  const [segmentKind, setSegmentKind] = useState('')
  const [segmentQuery, setSegmentQuery] = useState('')

  const requestRef = useRef(0)
  const currentRoute = useRef(route)
  currentRoute.current = route
  const previousAttempt = useRef<{ id: string; state?: string } | null>(null)

  async function load(kind: ReaderPageProps['route']['kind'], id: string, refresh = false) {
    const request = ++requestRef.current
    if (!refresh) setLoading(true)
    setError('')
    if (!refresh) {
      setProcessingBusy(false)
      setProcessError('')
      setProcessNotice('')
      setDoc(null)
      setSelectedComments([])
      setSegmentKind('')
      setSegmentQuery('')
      setProcessing(null)
      setDocClaims([])
      setDocCases([])
      setOriginGroups([])
      setClaim(null)
      setEvidence(null)
      setClaimCases([])
      setCaseItem(null)
      setCaseClaims({})
      setCasePatterns([])
      setPattern(null)
      setPatternCases({})
      setTab(kind === 'document' && route.claimId ? 1 : 0)
      setPageInfo({})
    }

    try {
      if (kind === 'document') {
        const [d, proc, claims, casesPage, originPage] = await Promise.all([
          getDocument(id),
          getDocumentProcessing(id),
          listClaims(id),
          browseCases({ document_id: id, limit: 100 }),
          browseOriginGroups({ limit: 100 }),
        ])
        if (requestRef.current !== request) return
        setDoc(d)
        setProcessing(proc)
        setDocClaims(claims)
        setDocCases(casesPage.items)
        setOriginGroups(originPage.items)
        setPageInfo({ docCases: casesPage, originGroups: originPage })
        setOriginValue(d.origin_group_id ?? '')
      } else if (kind === 'claim') {
        const [c, ev, casesPage] = await Promise.all([
          getClaim(id),
          getEvidence(id),
          browseCases({ claim_id: id, limit: 100 }),
        ])
        if (requestRef.current !== request) return
        setClaim(c)
        setEvidence(ev)
        setClaimCases(casesPage.items)
        setPageInfo({ claimCases: casesPage })
        setSubjectValue(entityName(c.subject))
      } else if (kind === 'case') {
        const c = await getCase(id)
        if (requestRef.current !== request) return
        setCaseItem(c)
        const claimIds = [...new Set(caseClaimGroups(c).flatMap(group => group.ids))]
        const [claims, patternsPage] = await Promise.all([
          Promise.all(claimIds.map(claimId => getClaim(claimId))),
          browsePatterns({ case_id: id, limit: 100 }),
        ])
        if (requestRef.current !== request) return
        const claimMap: Record<string, Claim> = {}
        for (const item of claims) claimMap[item.id] = item
        setCaseClaims(claimMap)
        setCasePatterns(patternsPage.items)
        setPageInfo({ casePatterns: patternsPage })
      } else {
        const p = await getPattern(id)
        if (requestRef.current !== request) return
        setPattern(p)
        const cases = await Promise.all(p.case_links.map(link => getCase(link.case_id)))
        if (requestRef.current !== request) return
        const caseMap: Record<string, Case> = {}
        for (const item of cases) caseMap[item.id] = item
        setPatternCases(caseMap)
      }
    } catch (err) {
      if (requestRef.current !== request) return
      setError(message(err))
    } finally {
      if (requestRef.current === request) setLoading(false)
    }
  }

  useEffect(() => {
    void load(route.kind, route.id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route.kind, route.id, route.claimId])

  const attempt = route.kind === 'document' ? attempts[route.id] : undefined
  useEffect(() => {
    const previous = previousAttempt.current
    if (route.kind === 'document' && previous?.id === route.id && shouldRefreshDocument(previous.state, attempt?.state)) {
      void load('document', route.id, true)
    }
    previousAttempt.current = route.kind === 'document' ? { id: route.id, state: attempt?.state } : null
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route.kind, route.id, attempt?.state])

  async function loadMore(kind: 'docCases' | 'claimCases' | 'casePatterns' | 'originGroups') {
    if (moreBusy) return
    const request = requestRef.current
    setMoreBusy(true)
    setError('')
    try {
      if (kind === 'originGroups') {
        const page = await browseOriginGroups({ limit: 100, offset: originGroups.length })
        if (requestRef.current !== request) return
        setOriginGroups(items => [...items, ...page.items])
        setPageInfo(info => ({ ...info, [kind]: page }))
      } else if (kind === 'casePatterns') {
        const page = await browsePatterns({ case_id: route.id, limit: 100, offset: casePatterns.length })
        if (requestRef.current !== request) return
        setCasePatterns(items => [...items, ...page.items])
        setPageInfo(info => ({ ...info, [kind]: page }))
      } else {
        const page = await browseCases({ ...(kind === 'docCases' ? { document_id: route.id } : { claim_id: route.id }), limit: 100, offset: kind === 'docCases' ? docCases.length : claimCases.length })
        if (requestRef.current !== request) return
        if (kind === 'docCases') setDocCases(items => [...items, ...page.items])
        else setClaimCases(items => [...items, ...page.items])
        setPageInfo(info => ({ ...info, [kind]: page }))
      }
    } catch (err) {
      if (requestRef.current === request) setError(message(err))
    } finally {
      setMoreBusy(false)
    }
  }

  function moreButton(kind: 'docCases' | 'claimCases' | 'casePatterns' | 'originGroups') {
    return pageInfo[kind]?.has_more ? <button type="button" disabled={moreBusy} onClick={() => void loadMore(kind)}>加载更多</button> : null
  }

  async function handleProcess() {
    if (!doc) return
    const documentId = doc.id
    const isCurrentDocument = () => currentRoute.current.kind === 'document' && currentRoute.current.id === documentId
    setProcessingBusy(true)
    setProcessError('')
    setProcessNotice('')
    try {
      const result = await onProcess(documentId, selectedComments)
      if (!isCurrentDocument()) return
      if (Array.isArray(result.errors) && result.errors.length) {
        setProcessError(`部分分段处理失败：${formatApiError(result.errors, '请重试')}`)
      } else {
        setProcessNotice('处理完成。')
      }
      const [d, proc, claims, casesPage] = await Promise.all([
        getDocument(documentId),
        getDocumentProcessing(documentId),
        listClaims(documentId),
        browseCases({ document_id: documentId, limit: 100 }),
      ])
      if (!isCurrentDocument()) return
      setDoc(d)
      setProcessing(proc)
      setDocClaims(claims)
      setDocCases(casesPage.items)
      setPageInfo(info => ({ ...info, docCases: casesPage }))
    } catch (err) {
      if (isCurrentDocument()) setProcessError(message(err))
    } finally {
      if (isCurrentDocument()) setProcessingBusy(false)
    }
  }

  async function reloadPattern(id: string) {
    const refreshed = await getPattern(id)
    const cases = await Promise.all(refreshed.case_links.map(link => getCase(link.case_id)))
    const caseMap: Record<string, Case> = {}
    for (const item of cases) caseMap[item.id] = item
    setPattern(refreshed)
    setPatternCases(caseMap)
  }

  async function saveOrigin(value: string | null) {
    if (!doc) return
    setBusy(true)
    setError('')
    try {
      await recordFeedback({
        target_type: 'document',
        target_id: doc.id,
        operation: 'set_origin_group',
        payload: { origin_group_id: value },
      })
      onChanged()
      const refreshed = await getDocument(doc.id)
      setDoc(refreshed)
      setOriginValue(refreshed.origin_group_id ?? '')
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  async function saveSubject(name: string) {
    if (!claim) return
    setBusy(true)
    setError('')
    try {
      await recordFeedback({
        target_type: 'claim',
        target_id: claim.id,
        operation: 'correct_claim',
        payload: {
          changes: { subject: { ...claim.subject, entity_id: null, resolved_name: name }, review_state: 'auto' },
        },
      })
      onChanged()
      const refreshed = await getClaim(claim.id)
      setClaim(refreshed)
      setSubjectValue(entityName(refreshed.subject))
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  async function caseFeedback(caseId: string, operation: 'include_case' | 'exclude_case' | 'mark_counterexample') {
    if (!pattern) return
    setBusy(true)
    setError('')
    try {
      await recordFeedback({ target_type: 'pattern', target_id: pattern.id, operation, payload: { case_id: caseId } })
      onChanged()
      await reloadPattern(pattern.id)
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  async function handleDiscover() {
    setBusy(true)
    setError('')
    try {
      await onDiscover()
      onChanged()
      await reloadPattern(route.id)
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  const running = processingBusy || attempt?.state === 'running'
  const attemptError = attempt && attempt.state === 'failed' ? attempt.error : undefined
  const highlightEvidence = route.claimId ? docClaims.find(item => item.id === route.claimId)?.evidence : undefined
  const currentOriginUnknown = doc != null && doc.origin_group_id != null && doc.origin_group_id !== doc.id && !originGroups.some(group => group.id === doc.origin_group_id)
  const caseGroups = caseItem ? caseClaimGroups(caseItem) : []
  const sourcePoints = Array.from(doc?.normalized_text || doc?.raw_text || '')
  const segmentText = (segment: { start: number; end: number }) => sourcePoints.slice(segment.start, segment.end).join('')
  const visibleSegments = doc?.source_segments?.filter(segment =>
    (!segmentKind || segment.kind === segmentKind) &&
    (!segmentQuery.trim() || `${segment.speaker || ''} ${segmentText(segment)}`.toLocaleLowerCase().includes(segmentQuery.trim().toLocaleLowerCase()))) ?? []

  return (
    <div className="reader-page">
      <div className="reader-toolbar">
        <button type="button" className="reader-back" onClick={onBack}>← 返回</button>
        <span className="reader-kind">{kindLabel(route.kind)}</span>
        {route.kind === 'document' && doc && (
          <button type="button" className="reader-process" disabled={running} onClick={() => void handleProcess()}>
            {running ? '正在处理…' : doc.status === 'pending' ? '处理文档' : '重新处理'}
          </button>
        )}
      </div>

      {error && <div className="alert error" role="alert"><span>{error}</span></div>}

      {loading && <Loading />}

      {!loading && route.kind === 'document' && doc && (
        <article>
          <header className="reader-header">
            <h2>{doc.title}</h2>
            <div className="reader-meta">
              <Badge value={doc.status} />
              <span>{extractionModeLabel(doc)}</span>
              {attempt?.state === 'running' && <span className="reader-working">正在处理…</span>}
            </div>
            {doc.error && <p className="error-text">{doc.error}</p>}
            {attemptError && <p className="error-text">{attemptError}</p>}
          </header>

          <div className="reader-tabs" role="tablist">
            {['提取结果', '原文', '处理与来源'].map((name, i) => (
              <button type="button" key={name} className={`reader-tab${tab === i ? ' active' : ''}`} aria-current={tab === i ? 'page' : undefined} onClick={() => setTab(i)}>{name}</button>
            ))}
          </div>

          <div className="reader-body">
            {tab === 0 && (
              <>
                <section className="detail-section">
                  <p className="reader-summary">
                    {processing?.claim_count ?? 0} 条 Claim · {processing?.case_draft_count ?? 0} 个行动草稿 → {processing?.case_count ?? 0} 个 Case
                  </p>
                </section>

                {processing && processing.unbuilt_cases.length > 0 && (
                  <section className="detail-section">
                    <h3>未组装的行动草稿（{processing.unbuilt_cases.length}）</h3>
                    <div className="unbuilt">
                      {processing.unbuilt_cases.map(draft => (
                        <div key={draft.draft_id}>
                          <p><strong>{draft.subject_text}</strong> · {draft.action}</p>
                          {draft.reason && <p className="error-text">{draft.reason}</p>}
                          {draft.claim_ids.length > 0 && (
                            <ul className="linked-list">
                              {draft.claim_ids.map(claimId => {
                                const c = docClaims.find(item => item.id === claimId)
                                return (
                                  <li key={claimId}>
                                    {c ? (
                                      <><button type="button" className="link" onClick={() => onOpen('claim', claimId)}>
                                        {claimSentence(c)}
                                      </button>
                                      <ClaimTags claim={c} /></>
                                    ) : (
                                      <span className="muted">关联陈述暂不可用</span>
                                    )}
                                  </li>
                                )
                              })}
                            </ul>
                          )}
                        </div>
                      ))}
                    </div>
                  </section>
                )}

                {docCases.length > 0 && (
                  <section className="detail-section">
                    <h3>本篇 Case（{pageInfo.docCases?.total ?? docCases.length}）</h3>
                    <ul className="linked-list">
                      {docCases.map(c => (
                        <li key={c.id}>
                          <button type="button" className="link" onClick={() => onOpen('case', c.id)}>{caseSentence(c)}</button>
                        </li>
                      ))}
                    </ul>
                    {moreButton('docCases')}
                  </section>
                )}

                {docClaims.length > 0 && (
                  <section className="detail-section">
                    <h3>本篇 Claim（{docClaims.length}）</h3>
                    <ul className="linked-list">
                      {docClaims.map(c => (
                        <li key={c.id}>
                          <button type="button" className="link" onClick={() => onOpen('claim', c.id)}>
                            {claimSentence(c)}
                          </button>
                          <ClaimTags claim={c} />
                          {c.evidence.quote && <blockquote>{c.evidence.quote}</blockquote>}
                        </li>
                      ))}
                    </ul>
                  </section>
                )}

                {doc.status === 'pending' && docClaims.length === 0 && <Empty>尚未处理。点击处理使用真实模型抽取。</Empty>}
              </>
            )}

            {tab === 1 && (
              <section className="detail-section">
                <OriginalText text={doc.normalized_text || doc.raw_text} evidence={highlightEvidence} requested={Boolean(route.claimId)} />
              </section>
            )}

            {tab === 2 && (
              <>
                <section className="detail-section">
                  <dl className="reader-facts">
                    <dt>状态</dt>
                    <dd><Badge value={doc.status} /></dd>
                    <dt>抽取方式</dt>
                    <dd>{extractionModeLabel(doc)}</dd>
                    {doc.published_at && (
                      <>
                        <dt>发布时间</dt>
                        <dd>{doc.published_at}</dd>
                      </>
                    )}
                    <dt>来源</dt>
                    <dd>
                      {doc.source_url ? <a href={doc.source_url} target="_blank" rel="noreferrer">查看来源 ↗</a> : '粘贴正文'}
                      <span className="muted">（{doc.source_kind}）</span>
                    </dd>
                    {doc.error && (
                      <>
                        <dt>错误</dt>
                        <dd className="error-text">{doc.error}</dd>
                      </>
                    )}
                  </dl>
                </section>

                <section className="detail-section">
                  <h3>正文与评论</h3>
                  <p className="hint">正文默认参与抽取。评论默认排除；可勾选有明确发言者的内容。原始文字始终保留，留言不自动算作独立来源。</p>
                  {!doc.source_segments?.length && <p className="hint">尚无清洗预览，重新处理后可查看。</p>}
                  {!!doc.source_segments?.length && <div className="source-preview-filters">
                    <div className="source-preview-tags" role="group" aria-label="预览分段类型">
                      {[['', '全部分段'], ['body', '正文'], ['comment', '评论'], ['boilerplate', '页面控件或媒体占位'], ['unknown', '需核对的文字']].map(([value, title]) => <button type="button" key={value} aria-pressed={segmentKind === value} onClick={() => setSegmentKind(segmentKind === value ? '' : value)}>{title}</button>)}
                    </div>
                    <input type="search" aria-label="搜索分段或发言者" placeholder="搜索文字或发言者…" value={segmentQuery} onChange={event => setSegmentQuery(event.target.value)} />
                    <span className="hint">{visibleSegments.length} / {doc.source_segments.length} 段</span>
                  </div>}
                  {visibleSegments.map(segment => (
                    <details key={segment.start} className="source-segment">
                      <summary>
                        {({ body: '正文', comment: '评论', boilerplate: '页面控件或媒体占位', unknown: '需核对的文字' })[segment.kind]}
                        {segment.speaker ? ` · ${segment.speaker}` : segment.kind === 'comment' ? ' · 发言者未确认' : ''}
                        {` · ${segment.end - segment.start} 字`}
                      </summary>
                      {segment.reason && <p className="hint">{segment.reason}</p>}
                      <pre className="text-content">{segmentText(segment)}</pre>
                      {segment.kind === 'comment' && segment.speaker && <label className="comment-choice">
                        <input type="checkbox" disabled={running} checked={selectedComments.includes(segment.start)} onChange={event => setSelectedComments(values => event.target.checked ? [...new Set([...values, segment.start])] : values.filter(value => value !== segment.start))} />
                        本次处理包含这段评论
                      </label>}
                    </details>
                  ))}
                  {selectedComments.length > 0 && <p className="hint">本次将包含 {selectedComments.length} 段评论。</p>}
                </section>

                <section className="detail-section">
                  <h3>处理</h3>
                  <p className="hint">使用真实模型抽取 Claim，并组装具有主体和行动证据的 Case。</p>
                  <div className="reader-actions">
                    <button type="button" className="reader-process" disabled={running} onClick={() => void handleProcess()}>
                      {running ? '正在处理…' : doc.status === 'pending' ? '处理文档' : '重新处理'}
                    </button>
                  </div>
                  {processError && <p className="error-text reader-process-message" role="alert">{processError}</p>}
                  {processNotice && <p className="reader-notice reader-process-message" role="status">{processNotice}</p>}
                </section>

                <section className="detail-section">
                  <h3>来源分组</h3>
                  <p className="hint">同一原始来源的转载归为一组；未确认来源不增加独立来源数。</p>
                  <div className="inline-form">
                    <select aria-label="确认来源分组" value={originValue} onChange={event => setOriginValue(event.target.value)}>
                      <option value="">未确认</option>
                      <option value={doc.id}>独立来源</option>
                      {originGroups.filter(group => group.id !== doc.id).map(group => (
                        <option key={group.id} value={group.id}>与《{group.title}》同源</option>
                      ))}
                      {currentOriginUnknown && <option value={doc.origin_group_id ?? ''}>当前已确认来源</option>}
                    </select>
                    <button type="button" disabled={busy || originValue === (doc.origin_group_id ?? '')} onClick={() => void saveOrigin(originValue || null)}>保存来源确认</button>
                  </div>
                  {moreButton('originGroups')}
                </section>
              </>
            )}
          </div>
        </article>
      )}
      {!loading && route.kind === 'document' && !doc && !error && <Empty>该文档暂不可用，请刷新后重试。</Empty>}

      {!loading && route.kind === 'claim' && claim && (
        <article>
          <header className="reader-header">
            <h2>{claimSentence(claim)}</h2>
            <div className="reader-meta">
              <Badge value={claim.review_state} />
              <ClaimTags claim={claim} />
              {claim.event_time && <span>{claim.event_time}</span>}
              {claim.source_section === 'comment' && <span>评论来源 · {claim.speaker || '发言者未确认'}</span>}
            </div>
          </header>

          <div className="reader-body">
            <section className="detail-section">
              <h3>原文引句</h3>
              <blockquote className="evidence-quote">{claim.evidence.quote}</blockquote>
              <button type="button" className="link" onClick={() => onOpen('document', claim.document_id, claim.id)}>
                查看原文 · {evidence?.title ?? '来源文档'}
              </button>
            </section>

            <section className="detail-section">
              <h3>主体修正</h3>
              <p className="hint">原文称呼：{claim.subject.text}</p>
              <form className="inline-form" onSubmit={event => { event.preventDefault(); const name = subjectValue.trim(); if (name) void saveSubject(name) }}>
                <label>解析主体<input required value={subjectValue} onChange={event => setSubjectValue(event.target.value)} /></label>
                <button type="submit" disabled={busy || !subjectValue.trim() || subjectValue.trim() === entityName(claim.subject)}>保存修正</button>
              </form>
            </section>

            {(claimParagraphs(claim).length > 0 || evidence?.context) && (
              <section className="detail-section reader-narrative">
                {claimParagraphs(claim).map((text, i) => <p key={i}>{text}</p>)}
                {evidence?.context && <p className="text-content">上下文记录：{evidence.context}</p>}
              </section>
            )}

            {claimCases.length > 0 && (
              <section className="detail-section">
                <h3>相关案例（{pageInfo.claimCases?.total ?? claimCases.length}）</h3>
                <ul className="linked-list">
                  {claimCases.map(c => (
                    <li key={c.id}>
                      <button type="button" className="link" onClick={() => onOpen('case', c.id)}>{caseSentence(c)}</button>
                    </li>
                  ))}
                </ul>
                    {moreButton('claimCases')}
              </section>
            )}
          </div>
        </article>
      )}
      {!loading && route.kind === 'claim' && !claim && !error && <Empty>该 Claim 暂不可用，请刷新后重试。</Empty>}

      {!loading && route.kind === 'case' && caseItem && (
        <article>
          <header className="reader-header">
            <h2>{caseSentence(caseItem)}</h2>
            <div className="reader-meta">
              {caseItem.review_state === 'needs_review' && <Badge value="needs_review" />}
              {(caseItem.time_start || caseItem.time_end) && <span>{[caseItem.time_start, caseItem.time_end].filter(Boolean).join(' 至 ')}</span>}
              {!caseItem.outcome_summary && <span>无结果记录</span>}
            </div>
          </header>

          <div className="reader-tabs" role="tablist">
            {['案例', '证据'].map((name, i) => (
              <button type="button" key={name} className={`reader-tab${tab === i ? ' active' : ''}`} aria-current={tab === i ? 'page' : undefined} onClick={() => setTab(i)}>{name}</button>
            ))}
          </div>

          <div className="reader-body">
            {tab === 0 && (
              <>
                {caseParagraphs(caseItem).length > 0 && <section className="detail-section reader-narrative">
                  {caseParagraphs(caseItem).map((text, i) => <p key={i}>{text}</p>)}
                </section>}

                {casePatterns.length > 0 && (
                  <section className="detail-section">
                    <h3>关联 Pattern（{pageInfo.casePatterns?.total ?? casePatterns.length}）</h3>
                    <ul className="linked-list">
                      {casePatterns.map(p => (
                        <li key={p.id}>
                          <button type="button" className="link" onClick={() => onOpen('pattern', p.id)}>{p.statement_text || p.name}</button>
                          {p.status && <Badge value={p.status} />}
                        </li>
                      ))}
                    </ul>
                    {moreButton('casePatterns')}
                  </section>
                )}
              </>
            )}

            {tab === 1 && (caseGroups.length === 0 ? (
              <Empty>暂无证据。</Empty>
            ) : caseGroups.map(group => (
              <section className="detail-section" key={group.role}>
                <h3>{group.label}（{group.ids.length}）</h3>
                <ul className="linked-list">
                  {group.ids.map(claimId => {
                    const c = caseClaims[claimId]
                    return (
                      <li key={claimId}>
                        {c ? (
                          <>
                            <button type="button" className="link" onClick={() => onOpen('claim', claimId)}>
                              {claimSentence(c)}
                            </button>
                            <ClaimTags claim={c} />
                            <blockquote>{c.evidence.quote}</blockquote>
                          </>
                        ) : (
                          <span className="muted">关联陈述暂不可用</span>
                        )}
                      </li>
                    )
                  })}
                </ul>
              </section>
            )))}
          </div>
        </article>
      )}
      {!loading && route.kind === 'case' && !caseItem && !error && <Empty>该 Case 暂不可用，请刷新后重试。</Empty>}

      {!loading && route.kind === 'pattern' && pattern && (
        <article>
          <header className="reader-header">
            <h2>{patternText(pattern)}</h2>
            <div className="reader-meta">
              {patternNeedsDiscovery(pattern) ? <span className="muted">需重新发现</span> : <><Badge value={pattern.status} /><Badge value={pattern.evidence_level} /></>}
              <span>版本 {pattern.version}</span>
            </div>
          </header>

          <div className="reader-tabs" role="tablist">
            {['概览', '案例与反例', '证据与门槛'].map((name, i) => (
              <button type="button" key={name} className={`reader-tab${tab === i ? ' active' : ''}`} aria-current={tab === i ? 'page' : undefined} onClick={() => setTab(i)}>{name}</button>
            ))}
          </div>

          <div className="reader-body">
            {tab === 0 && (
              <>
                {patternNeedsDiscovery(pattern) && <p className="hint">该记录尚无带主体及证据绑定的模式陈述，需重新发现。</p>}
                <Detail title="模式名称" text={pattern.name} />
                {pattern.statement ? (
                  <section className="detail-section">
                    <h3>模式结构</h3>
                    <dl className="qualifiers">
                      <dt>主体角色</dt>
                      <dd>{pattern.statement.actor}</dd>
                      <dt>行动</dt>
                      <dd>{pattern.statement.action}</dd>
                      <dt>对象</dt>
                      <dd>{pattern.statement.target || '未限定'}</dd>
                    </dl>
                  </section>
                ) : null}
                <Detail title={patternNeedsDiscovery(pattern) ? '历史概述' : '概述'} text={pattern.summary} />
                <Detail title={patternNeedsDiscovery(pattern) ? '历史解释' : '解释'} note="可能原因" text={pattern.mechanism} />
                <Detail title="适用条件" text={pattern.conditions.filter(Boolean).join('；')} />
                <Detail title="标签" text={pattern.generated_tags.filter(Boolean).join('、')} />
              </>
            )}

            {tab === 1 && (
              <>
                <p className="hint">是否属于模式与效果评价分别保存。效果反例仍可属于模式。</p>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>案例行动</th><th>归属</th><th>效果</th><th>反馈</th></tr></thead>
                    <tbody>
                      {pattern.case_links.map(link => {
                        const c = patternCases[link.case_id]
                        return (
                          <tr key={link.case_id}>
                            <td><button type="button" className="link" onClick={() => onOpen('case', link.case_id)}>{c ? caseSentence(c) : '查看 Case'}</button></td>
                            <td><Badge value={link.membership} /></td>
                            <td><Badge value={link.outcome} /></td>
                            <td>
                              <div className="feedback-actions">
                                <button type="button" disabled={busy} onClick={() => void caseFeedback(link.case_id, link.membership === 'excluded' ? 'include_case' : 'exclude_case')}>
                                  {link.membership === 'excluded' ? '重新纳入' : '排除'}
                                </button>
                                <button type="button" disabled={busy || link.outcome === 'against_effect'} onClick={() => void caseFeedback(link.case_id, 'mark_counterexample')}>
                                  标为反例
                                </button>
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </>
            )}

            {tab === 2 && (
              <>
                <section className="detail-section">
                  <h3>模式行动证据</h3>
                  <ul className="linked-list">
                    {(pattern.witnesses ?? []).map(witness => (
                      <li key={`${witness.case_id}:${witness.claim_id}`}>
                        <button type="button" className="link" onClick={() => onOpen('claim', witness.claim_id)}>
                          {witness.subject_name} · {witness.predicate} · {witness.object_text}
                        </button>
                        {witness.evidence_quote && <blockquote>{witness.evidence_quote}</blockquote>}
                        <small>
                          <button type="button" className="link" onClick={() => onOpen('document', witness.document_id, witness.claim_id)}>查看来源文档</button>
                        </small>
                      </li>
                    ))}
                  </ul>
                </section>

                <section className="detail-section">
                  <h3>证据计数{(patternNeedsDiscovery(pattern) || pattern.status === 'needs_recompute') && <small>上次计算结果</small>}</h3>
                  <p>{pattern.stats.distinct_primary_entities} 个独立主体 · {pattern.stats.distinct_origin_groups} 组独立来源</p>
                  <p className="hint">{pattern.stats.cases_with_observed_outcomes} 个 Case 有结果 · {pattern.stats.cases_without_outcomes} 个无结果</p>
                </section>

                <section className="detail-section">
                  <h3>Baseline 晋级条件</h3>
                  {patternNeedsDiscovery(pattern) ? (
                    <p className="muted">需重新发现，生成带主体及证据绑定的模式。</p>
                  ) : pattern.status === 'needs_recompute' ? (
                    <p className="muted">待重新计算</p>
                  ) : pattern.promotion_checks?.length ? (
                    <>
                      <ul className="checks">
                        {pattern.promotion_checks.map(check => (
                          <li key={check.key}>
                            <span className={check.passed ? 'check-pass' : 'check-fail'}>{check.passed ? '已满足' : '未满足'}</span>
                            <span>{promotionCheckText(check)}</span>
                          </li>
                        ))}
                      </ul>
                      <p className="hint">{promotionMissing(pattern)}</p>
                    </>
                  ) : (
                    <p className="muted">请重新计算，读取晋级条件。</p>
                  )}
                </section>

                <div className="reader-actions">
                  <button type="button" className="reader-process" disabled={busy} onClick={() => void handleDiscover()}>重新计算</button>
                </div>
              </>
            )}
          </div>
        </article>
      )}
      {!loading && route.kind === 'pattern' && !pattern && !error && <Empty>该 Pattern 暂不可用，请刷新后重试。</Empty>}
    </div>
  )
}
