import { useRef, useState } from 'react'
import type { CapturePageProps, DocumentSummary, ProcessingAttempt } from '../types'
import { captureInput, sameDraft, singleUrl, type CaptureDraft } from './input.mjs'
import './capture.css'

const emptyDraft = (): CaptureDraft => ({ text: '', title: '', sourceUrl: '', forceText: false })

function recordState(doc: DocumentSummary, attempt?: ProcessingAttempt) {
  if (attempt?.state === 'running') return { label: '正在提取', tone: 'working' }
  if (attempt?.state === 'failed') return { label: '提取失败', tone: 'error' }
  if (attempt?.state === 'succeeded') return { label: '提取完成', tone: 'done' }
  if (doc.status === 'failed') return { label: '处理失败', tone: 'error' }
  if (doc.status === 'processed') return { label: '已提取', tone: 'done' }
  return { label: '已保存', tone: 'saved' }
}

export default function CapturePage({ recent, attempts, onImport, onOpenDocument, onRetry }: CapturePageProps) {
  const [draft, setDraft] = useState<CaptureDraft>(emptyDraft)
  const draftRef = useRef(draft)
  const savingRef = useRef(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const url = singleUrl(draft.text)

  function updateDraft(patch: Partial<CaptureDraft>) {
    const next = { ...draftRef.current, ...patch }
    draftRef.current = next
    setDraft(next)
    setError('')
    setNotice('')
  }

  async function submit(extract: boolean) {
    if (savingRef.current) return
    const snapshot = { ...draftRef.current }
    const input = captureInput(snapshot)
    if (!input) {
      setError('请先粘贴一段材料或链接。')
      textareaRef.current?.focus()
      return
    }
    savingRef.current = true
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await onImport(input, extract)
      if (sameDraft(draftRef.current, snapshot)) {
        const next = emptyDraft()
        draftRef.current = next
        setDraft(next)
      }
      setNotice(extract ? '已保存，提取状态会显示在下方。' : '已保存到资料库。')
      textareaRef.current?.focus()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      savingRef.current = false
      setSaving(false)
    }
  }

  return <div className="capture-page">
    <header className="capture-heading">
      <span className="capture-eyebrow">收集 · 整理 · 发现</span>
      <h1>把有价值的材料收进来</h1>
      <p>一段话、一篇文章，或者一个链接。先记录下来，再慢慢发现其中的线索。</p>
    </header>

    <form className="capture-composer" noValidate onSubmit={event => { event.preventDefault(); void submit(true) }}>
      <label htmlFor="capture-text" className="capture-label">添加资料</label>
      <textarea
        id="capture-text"
        ref={textareaRef}
        value={draft.text}
        onChange={event => updateDraft({ text: event.target.value })}
        onKeyDown={event => {
          if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
            event.preventDefault()
            void submit(true)
          }
        }}
        placeholder="粘贴一段话、整篇文章或公开链接…"
        aria-describedby="capture-input-hint"
      />
      <div className="capture-input-meta" id="capture-input-hint">
        {url ? <span>识别为{draft.forceText ? '文本' : '网页链接'} · <button type="button" className="capture-inline-action" onClick={() => updateDraft({ forceText: !draft.forceText })}>{draft.forceText ? '按网页读取' : '按文本保存'}</button></span> : <span>保留原文，提取其中的陈述和行动线索</span>}
        <span className="capture-shortcut">⌘ / Ctrl + Enter 提交</span>
      </div>
      {(!url || draft.forceText) && <details className="capture-details">
        <summary>补充信息 <span>选填</span></summary>
        <div className="capture-extra">
          <label>标题<input value={draft.title} onChange={event => updateDraft({ title: event.target.value })} placeholder="留空时自动生成" /></label>
          <label>来源链接<input value={draft.sourceUrl} onChange={event => updateDraft({ sourceUrl: event.target.value })} placeholder="https://" type="url" /></label>
        </div>
      </details>}
      {error && <p className="capture-message capture-error" role="alert">{error}</p>}
      {notice && <p className="capture-message capture-success" role="status">{notice}</p>}
      <div className="capture-actions">
        <button className="capture-primary" type="submit" disabled={saving}>{saving ? '正在保存…' : '保存并提取'}</button>
        <button className="capture-secondary" type="button" disabled={saving} onClick={() => void submit(false)}>仅保存</button>
      </div>
    </form>

    <section className="capture-recent" aria-labelledby="capture-recent-title">
      <div className="capture-section-heading"><div><span className="capture-eyebrow">RECENT</span><h2 id="capture-recent-title">最近收集</h2></div><span>最近 5 条</span></div>
      {recent.length === 0 ? <div className="capture-empty">还没有收集记录。粘贴第一段材料，开始积累你的资料库。</div> : <ul className="capture-records">
        {recent.slice(0, 5).map(doc => {
          const attempt = attempts[doc.id]
          const state = recordState(doc, attempt)
          const report = attempt?.report
          const errorText = attempt ? (attempt.state === 'failed' ? attempt.error : null) : doc.status === 'failed' ? doc.error : null
          return <li className="capture-record" key={doc.id}>
            <button type="button" className="capture-record-main" onClick={() => onOpenDocument(doc.id)}>
              <span className="capture-record-title">{doc.title}</span>
              {doc.preview && <span className="capture-record-preview">{doc.preview}</span>}
            </button>
            <div className="capture-record-side">
              <span className={`capture-status capture-status-${state.tone}`}><span aria-hidden="true" />{state.label}</span>
              {(attempt?.state === 'succeeded' || doc.status === 'processed' || report) && <span className="capture-count">{report?.claim_count ?? doc.claim_count} 条陈述 · {report?.case_count ?? doc.case_count} 个案例</span>}
              {state.tone === 'error' && <button type="button" className="capture-inline-action" onClick={() => onRetry(doc.id)}>重试</button>}
            </div>
            {errorText && <p className="capture-record-error">{errorText}</p>}
          </li>
        })}
      </ul>}
    </section>
  </div>
}
