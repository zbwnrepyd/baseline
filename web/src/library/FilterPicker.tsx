import { useEffect, useState } from 'react'
import { browseDocuments, browseEntities, getDocument } from '../api'
import { message } from '../ui'
import type { BrowsePage } from '../types'

type Option = { id: string; name: string; kind?: string; ingested_at?: string }
type Props = { kind: 'entity' | 'document'; value: string; onChange: (id: string) => void; selectionOnly?: boolean }

export default function FilterPicker({ kind, value, onChange, selectionOnly = false }: Props) {
  const name = kind === 'entity' ? '主体' : '来源文章'
  const optionLabel = (option: Option) => kind === 'entity' ? `${option.name} · ${option.kind || 'unknown'} · ${option.id.slice(0, 8)}` : option.name
  const dateLabel = (option: Option) => {
    const date = option.ingested_at ? new Date(option.ingested_at) : null
    return date && !Number.isNaN(date.getTime()) ? `${date.toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai' })} · 收录` : '收录时间未知'
  }
  const [draft, setDraft] = useState('')
  const [query, setQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [page, setPage] = useState<BrowsePage<Option> | null>(null)
  const [selected, setSelected] = useState<Option | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [selectionError, setSelectionError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let cancelled = false
    setSelected(null)
    setSelectionError('')
    if (!value) return
    const restore = async () => {
      if (kind === 'entity') {
        const data = await browseEntities({ entity_id: value, limit: selectionOnly ? 1 : 20, offset: 0 })
        const option = data.items.find(item => item.id === value)
        if (!option) throw new Error('已选主体不存在，请清除后重选。')
        if (!cancelled) setSelected(option)
      } else {
        const doc = await getDocument(value)
        if (!cancelled) setSelected({ id: doc.id, name: doc.title, ingested_at: doc.ingested_at })
      }
    }
    restore().catch(err => { if (!cancelled) setSelectionError(message(err)) })
    return () => { cancelled = true }
  }, [kind, value, retry, selectionOnly])

  useEffect(() => {
    if (selectionOnly) return
    let cancelled = false
    setLoading(true)
    setError('')
    setPage(null)
    const load = async () => {
      const params = { query, limit: 20, offset }
      if (kind === 'entity') return browseEntities(params)
      const data = await browseDocuments(params)
      return { ...data, items: data.items.map(doc => ({ id: doc.id, name: doc.title, ingested_at: doc.ingested_at })) }
    }
    load().then(data => { if (!cancelled) setPage(data) })
      .catch(err => { if (!cancelled) setError(message(err)) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [kind, query, offset, retry, selectionOnly])

  if (selectionOnly) return value ? (
    <span className="library-selected-filter" role="group" aria-label={`已选${name}`}>
      <span title={selected?.id === value ? optionLabel(selected) : undefined}>
        {selected?.id === value ? selected.name : selectionError ? `无法读取${name}` : `正在读取${name}…`}
      </span>
      <button type="button" aria-label={`清除${name}`} onClick={() => onChange('')}>×</button>
      {selectionError && <span className="library-filter-error" role="alert">
        {selectionError}<button type="button" onClick={() => setRetry(value => value + 1)}>重试</button>
      </span>}
    </span>
  ) : null

  return (
    <section className={`library-picker library-picker-${kind}`} role="group" aria-label={name}>
      <h3>{name}</h3>
      {value && <div className="library-picker-selected">
        <span>{selected?.id === value ? optionLabel(selected) : `正在读取已选${name}…`}</span>
        <button type="button" className="library-clear" aria-label={`清除${name}`} onClick={() => onChange('')}>×</button>
      </div>}
      {selectionError && <span className="library-filter-error" role="alert">{selectionError}<button type="button" onClick={() => setRetry(value => value + 1)}>重试</button></span>}
      <form onSubmit={event => { event.preventDefault(); setQuery(draft.trim()); setOffset(0) }}>
        <input type="search" aria-label={`搜索${name}`} placeholder={kind === 'entity' ? '名称或别名…' : '标题或来源…'} value={draft} onChange={event => setDraft(event.target.value)} />
        <button type="submit" aria-label={`查找${name}`}>搜索</button>
      </form>
      <button type="button" className="library-picker-all" aria-pressed={!value} onClick={() => onChange('')}>{`全部${name}`}</button>
      {error ? <p role="alert">{error}<button type="button" onClick={() => setRetry(value => value + 1)}>重试</button></p> : loading ? <p role="status">正在读取…</p> : (
        <>
          <ul className="library-picker-options" aria-label={`${name}选项`} tabIndex={0}>
            {page?.items.map((option, index) => <li key={option.id}>
              {kind === 'document' && (index === 0 || dateLabel(page.items[index - 1]) !== dateLabel(option)) && <p className="library-date-group">{dateLabel(option)}</p>}
              <button type="button" title={optionLabel(option)} aria-pressed={value === option.id} onClick={() => onChange(option.id)}>{optionLabel(option)}</button>
            </li>)}
          </ul>
          {page?.total === 0 && <p>没有匹配的{name}。</p>}
        </>
      )}
      <div className="library-picker-pagination">
        <button type="button" aria-label={`上一页${name}`} disabled={loading || offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>上一页</button>
        <span>{offset / 20 + 1}{page ? ` / ${Math.max(1, Math.ceil(page.total / 20))}` : ''}</span>
        <button type="button" aria-label={`下一页${name}`} disabled={loading || !page?.has_more} onClick={() => setOffset(offset + 20)}>下一页</button>
      </div>
    </section>
  )
}
