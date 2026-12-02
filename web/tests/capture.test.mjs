import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import { captureInput, sameDraft, singleUrl } from '../src/capture/input.mjs'
import { byText, componentHarness, deferred, elements, settle } from './component-harness.mjs'

const draft = (text, extra = {}) => ({ text, title: '', sourceUrl: '', forceText: false, ...extra })

test('仅完整的 HTTP 或 HTTPS 链接按网页导入', () => {
  assert.deepEqual(captureInput(draft('  https://example.com/article  ')), { kind: 'url', url: 'https://example.com/article' })
  assert.deepEqual(captureInput(draft('https://example.com\n这里是一段文字')), { kind: 'text', text: 'https://example.com\n这里是一段文字' })
  assert.deepEqual(captureInput(draft('ftp://example.com')), { kind: 'text', text: 'ftp://example.com' })
})

test('可强制将链接作为文本，保留正文原样及选填信息', () => {
  assert.deepEqual(captureInput(draft(' https://example.com\n', { forceText: true, title: ' 标题 ', sourceUrl: ' https://source.example ' })), {
    kind: 'text', text: ' https://example.com\n', title: '标题', source_url: 'https://source.example',
    resolveSources: false,
  })
})

test('空白输入不能提交', () => {
  assert.equal(captureInput(draft(' \n ')), null)
})

test('仅当前草稿与提交快照一致时才可清空', () => {
  const snapshot = draft('第一段')
  assert.equal(sameDraft(snapshot, draft('第一段')), true)
  assert.equal(sameDraft(snapshot, draft('下一段')), false)
  assert.equal(sameDraft(snapshot, draft('第一段', { title: '补充标题' })), false)
  assert.equal(sameDraft(snapshot, draft('第一段', { sourceUrl: 'https://example.com' })), false)
  assert.equal(sameDraft(snapshot, draft('第一段', { forceText: true })), false)
})

test('收集表单随文字提交 PDF，替换附件后保留新草稿', () => {
  const file = new File(['%PDF'], 'brief.pdf', { type: 'application/pdf' })
  const snapshot = draft('先核对第三页的说法', { pdf: file, title: '产品 brief' })
  assert.deepEqual(captureInput(snapshot), {
    kind: 'pdf', file, text: snapshot.text, title: snapshot.title,
  })
  assert.equal(sameDraft(snapshot, { ...snapshot, pdf: new File(['%PDF'], 'brief.pdf') }), false)
})

test('最近收集按上海收录日期分组，失败信息占第二行并保留重试', async () => {
  const harness = await componentHarness('../src/capture/CapturePage.tsx', 'CapturePage', {
    captureInput, sameDraft, singleUrl,
  })
  const base = { preview: '正文预览', status: 'processed', claim_count: 2, case_count: 1 }
  const docs = [
    { ...base, id: 'older', title: '前一天', ingested_at: '2026-11-29T15:59:00Z' },
    { ...base, id: 'newer', title: '后一天', ingested_at: '2026-11-29T16:01:00Z',
      status: 'failed', error: '长错误信息' },
    { ...base, id: 'same', title: '同一天', ingested_at: '2026-11-29T16:00:00Z' },
  ]
  let retried
  const tree = harness.render({ recent: docs, attempts: {}, onRetry: id => { retried = id } })
  assert.deepEqual(elements(tree, node => node.type === 'time').map(node => node.props.dateTime), [
    '2026-11-30', '2026-11-29',
  ])
  const rows = elements(tree, node => node.props?.className === 'capture-record')
  assert.ok(byText(rows[0], '后一天'))
  assert.ok(byText(rows[1], '同一天'))
  assert.ok(byText(rows[2], '前一天'))
  assert.equal(byText(rows[0], '正文预览'), undefined)
  assert.equal(byText(rows[0], '长错误信息').props.title, '长错误信息')
  byText(rows[0], '重试').props.onClick()
  assert.equal(retried, 'newer')
})

test('正文请求让后端识别结构化日报，单链接请求沿用原格式', async t => {
  const server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, ws: false },
    appType: 'custom', optimizeDeps: { noDiscovery: true, include: [] },
  })
  t.after(() => server.close())
  const calls = []
  const daily = { items: [] }
  const doc = { id: 'doc', title: '文章', status: 'pending' }
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    const body = JSON.parse(options.body)
    calls.push([path, body])
    return Response.json(body.url ? doc : daily)
  })
  const { importDocument } = await server.ssrLoadModule('/src/api.ts')
  assert.deepEqual(await importDocument({ kind: 'text', text: '正文', title: '标题' }), daily)
  assert.deepEqual(await importDocument({ kind: 'url', url: 'https://example.com/article' }), doc)
  assert.deepEqual(calls, [
    ['/api/documents', { text: '正文', title: '标题', resolve_sources: true }],
    ['/api/documents', { url: 'https://example.com/article' }],
  ])
})

test('日报部分失败时显示收录数量和失败原因，保留草稿直至重试成功', async () => {
  const harness = await componentHarness('../src/capture/CapturePage.tsx', 'CapturePage', { captureInput, sameDraft, singleUrl })
  const text = '# 新闻日报\n1. 第一条\n2. 第二条'
  const saved = { title: '第一条', document_id: 'saved', status: 'pending', source_url: 'https://example.com/a', error: null }
  const failed = { title: '第二条', document_id: null, status: null, source_url: null, error: '找不到原文' }
  const responses = [
    { items: [saved, failed] },
    { items: [saved, { ...failed, document_id: 'retried', status: 'pending', error: null }] },
  ]
  const props = { recent: [], attempts: {}, onImport: async () => responses.shift() }
  const textarea = tree => elements(tree, node => node.type === 'textarea')[0]
  const notice = (tree, role) => elements(tree, node => node.props?.role === role)[0]?.props.children
  textarea(harness.render(props)).props.onChange({ target: { value: text } })
  byText(harness.render(props), '仅保存').props.onClick()
  await settle()
  const partial = harness.render(props)
  assert.equal(textarea(partial).props.value, text)
  assert.match(notice(partial, 'status'), /已收录 1 条/)
  assert.match(notice(partial, 'alert'), /第二条.*找不到原文/)

  byText(partial, '仅保存').props.onClick()
  await settle()
  const complete = harness.render(props)
  assert.equal(textarea(complete).props.value, '')
  assert.match(notice(complete, 'status'), /已收录 2 条/)
  assert.equal(notice(complete, 'alert'), undefined)
})

test('日报提取逐篇进行，跳过已处理和重复文档，失败后继续，且仅保存不提取', async () => {
  const first = deferred()
  const calls = []
  const pending = { document_id: 'first', status: 'pending' }
  const result = {
    items: [
      pending, pending, { document_id: 'already_processed', status: 'processed' },
      { document_id: null, status: null }, { document_id: 'second', status: 'failed' },
    ],
  }
  const CapturePage = () => null
  const harness = await componentHarness('../src/main.tsx', 'App', {
    CapturePage, parseLocation: () => ({ view: 'capture', route: null }),
    document: { getElementById: () => ({}) }, createRoot: () => ({ render() {} }),
    window: { location: { search: '' }, addEventListener() {}, removeEventListener() {} },
    api: async () => ({}), ApiError: class extends Error {}, browseDocuments: async () => ({ items: [] }),
    importDocument: async () => result, message: String,
    processDocument: async id => {
      calls.push(id)
      if (id === 'first') {
        await first.promise
        throw new Error('提取失败')
      }
      return {}
    },
  })
  const { onImport } = elements(harness.render(), node => node.type === CapturePage)[0].props
  await onImport({ kind: 'text', text: '日报' }, false)
  assert.deepEqual(calls, [])
  assert.equal(await onImport({ kind: 'text', text: '日报' }, true), result)
  assert.deepEqual(calls, ['first'])
  first.resolve()
  await settle()
  assert.deepEqual(calls, ['first', 'second'])
  harness.unmount()
})
