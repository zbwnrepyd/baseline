import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { evidenceRange, shouldRefreshDocument } from '../src/reader/reader-helpers.mjs'

test('使用 Python 字符偏移定位重复引句，并正确处理 emoji', () => {
  assert.deepEqual(evidenceRange('😀甲行动乙行动', { quote: '行动', start: 5, end: 7 }), { start: 6, end: 8 })
})

test('偏移失效需核对，无偏移时仅唯一引句可定位', () => {
  assert.equal(evidenceRange('前文行动后文', { quote: '行动', start: 0, end: 2 }), null)
  assert.deepEqual(evidenceRange('前文行动后文', { quote: '行动' }), { start: 2, end: 4 })
  assert.equal(evidenceRange('行动和行动', { quote: '行动' }), null)
  assert.equal(evidenceRange('没有原句', { quote: '行动' }), null)
})

test('仅当前文档从处理中变为结束时刷新详情', () => {
  assert.equal(shouldRefreshDocument('running', 'succeeded'), true)
  assert.equal(shouldRefreshDocument('running', 'failed'), true)
  assert.equal(shouldRefreshDocument(undefined, 'succeeded'), false)
  assert.equal(shouldRefreshDocument('succeeded', 'succeeded'), false)
})

test('原文组件标出正确引句，歧义位置显示需核对', async () => {
  const { createServer } = await import('vite')
  const React = await import('react')
  const { renderToStaticMarkup } = await import('react-dom/server')
  const server = await createServer({ root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true }, appType: 'custom', optimizeDeps: { noDiscovery: true, include: [] } })
  try {
    const { OriginalText } = await server.ssrLoadModule('/src/ui.tsx')
    const html = renderToStaticMarkup(React.createElement(OriginalText, { text: '😀甲行动乙行动', evidence: { quote: '行动', start: 5, end: 7 }, requested: true }))
    assert.match(html, /😀甲行动乙<mark>行动<\/mark>/)
    const ambiguous = renderToStaticMarkup(React.createElement(OriginalText, { text: '行动和行动', evidence: { quote: '行动' }, requested: true }))
    assert.match(ambiguous, /需核对/)
    assert.doesNotMatch(ambiguous, /<mark>/)
  } finally {
    await server.close()
  }
})
