import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import CapturePage from './capture/CapturePage'
import LibraryPage from './library/LibraryPage'
import ReaderPage from './reader/ReaderPage'
import { parseLocation, locationSearch, updateLibraryLocation } from './navigation.mjs'
import type { Location } from './navigation.mjs'
import { ApiError, api, browseDocuments, discoverPatterns, importDocument, processDocument } from './api'
import { formatApiError } from './api-result.mjs'
import type { CaptureInput, CaptureItem, CaptureResult, DetailRoute, DocumentSummary, ProcessResult, ProcessingAttempt, View, LibraryNavigation } from './types'
import { message } from './ui'
import './style.css'

const NAV: { view: View; label: string; plus?: boolean }[] = [
  { view: 'documents', label: '资料' },
  { view: 'claims', label: '陈述 Claim' },
  { view: 'cases', label: '案例 Case' },
  { view: 'patterns', label: '模式 / Baseline' },
  { view: 'capture', label: '收集材料', plus: true },
]

function App() {
  const [location, setLocation] = useState<Location>(() => parseLocation(window.location.search))
  const [health, setHealth] = useState(false)
  const [recent, setRecent] = useState<DocumentSummary[]>([])
  const [attempts, setAttempts] = useState<Record<string, ProcessingAttempt>>({})
  const [notice, setNotice] = useState('')
  const processing = useRef(new Map<string, Promise<ProcessResult>>())

  const applyLocation = (next: Location, resetScroll = true) => {
    window.history.replaceState({ ...window.history.state, scrollY: window.scrollY }, '')
    setLocation(next)
    window.history.pushState({ baseline: true }, '', `${window.location.pathname}${locationSearch(next)}`)
    if (resetScroll) window.scrollTo(0, 0)
  }

  useEffect(() => {
    const onPopState = (event: PopStateEvent) => {
      setLocation(parseLocation(window.location.search))
      requestAnimationFrame(() => window.scrollTo(0, event.state?.scrollY ?? 0))
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  async function refreshRecent() {
    try {
      const page = await browseDocuments({ limit: 5 })
      setRecent(page.items)
    } catch {
      setHealth(false)
    }
  }

  useEffect(() => {
    let alive = true
    api('/health').then(() => { if (alive) setHealth(true) }).catch(() => { if (alive) setHealth(false) })
    void refreshRecent()
    return () => { alive = false }
  }, [])

  const goToView = (view: View) => applyLocation({ view, query: '', page: 1, route: null })
  const openObject = (kind: DetailRoute['kind'], id: string, claimId?: string) =>
    applyLocation({ ...location, route: { kind, id, claimId } })
  const backToList = () => {
    if (window.history.state?.baseline) window.history.back()
    else applyLocation({ ...location, route: null })
  }
  const navigateList = (patch: LibraryNavigation) =>
    applyLocation(updateLibraryLocation(location, patch), patch.filters === undefined)

  async function runImport(input: CaptureInput, extract: boolean): Promise<CaptureResult> {
    const result = await importDocument(input)
    void refreshRecent()
    if (extract) {
      if ('items' in result) void processImportedItems(result.items)
      else if (result.status !== 'processed') void runProcess(result.id).catch(() => {})
    }
    return result
  }

  async function processImportedItems(items: CaptureItem[]) {
    const documentIds = new Set<string>()
    for (const item of items) {
      if (item.document_id && item.status !== 'processed') documentIds.add(item.document_id)
    }
    for (const id of documentIds) {
      await runProcess(id).catch(() => {})
    }
  }

  function runProcess(documentId: string, includeCommentStarts: number[] = []): Promise<ProcessResult> {
    const existing = processing.current.get(documentId)
    if (existing) return existing
    const request = (async () => {
      setAttempts(previous => ({ ...previous, [documentId]: { state: 'running' } }))
      try {
        const result = await processDocument(documentId, includeCommentStarts)
        setAttempts(previous => ({ ...previous, [documentId]: { state: 'succeeded', report: result } }))
        await refreshRecent()
        return result
      } catch (err) {
        if (err instanceof ApiError && err.detail && typeof err.detail === 'object' && 'document_id' in (err.detail as object)) {
          const report = err.detail as ProcessResult
          const summary = Array.isArray(report.errors) && report.errors.length
            ? `部分分段处理失败：${formatApiError(report.errors, '请重试')}`
            : message(err)
          setAttempts(previous => ({ ...previous, [documentId]: { state: 'failed', report, error: summary } }))
          await refreshRecent()
          return report
        }
        setAttempts(previous => ({ ...previous, [documentId]: { state: 'failed', error: message(err) } }))
        await refreshRecent()
        throw err
      } finally {
        processing.current.delete(documentId)
      }
    })()
    processing.current.set(documentId, request)
    return request
  }

  async function runDiscover(): Promise<void> {
    await discoverPatterns()
    await refreshRecent()
    setNotice('模式已重新计算。')
  }

  const view = location.view
  const showReader = location.route != null

  return (
    <div className="app">
      <header className="app-header">
        <div className="app-header-inner">
          <button type="button" className="brand" onClick={() => goToView('capture')}>Baseline</button>
          <nav aria-label="主导航">
            {NAV.map(item => (
              <button
                key={item.view}
                type="button"
                className={`nav-item${item.plus ? ' nav-capture' : ''}${view === item.view ? ' active' : ''}`}
                aria-current={view === item.view ? 'page' : undefined}
                onClick={() => goToView(item.view)}
              >
                {item.plus && <span className="nav-plus">＋</span>}
                {item.label}
              </button>
            ))}
          </nav>
          <span className={health ? 'connection online' : 'connection'}>{health ? '服务已连接' : '服务未连接'}</span>
        </div>
      </header>

      <main className="main">
        {notice && (
          <div className="alert success" role="status">
            <span>{notice}</span>
            <button type="button" aria-label="关闭提示" onClick={() => setNotice('')}>×</button>
          </div>
        )}

        <div hidden={view !== 'capture' || showReader}>
          <CapturePage
            recent={recent}
            attempts={attempts}
            onImport={runImport}
            onOpenDocument={id => openObject('document', id)}
            onRetry={id => void runProcess(id).catch(() => {})}
          />
        </div>

        {showReader && (
          <ReaderPage
            route={location.route!}
            onOpen={openObject}
            onBack={backToList}
            onProcess={runProcess}
            onDiscover={runDiscover}
            attempts={attempts}
            onChanged={() => void refreshRecent()}
          />
        )}

        {view !== 'capture' && !showReader && (
          <LibraryPage
            kind={view}
            query={location.query}
            page={location.page}
            filters={location.filters}
            onNavigate={navigateList}
            onOpen={openObject}
            onDiscover={runDiscover}
          />
        )}
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
