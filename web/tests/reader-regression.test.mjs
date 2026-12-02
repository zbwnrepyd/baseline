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
    const { OriginalText, ClaimContext } = await server.ssrLoadModule('/src/ui.tsx')
    const renderClaim = claim => renderToStaticMarkup(React.createElement(ClaimContext, { claim }))
    assert.equal(renderClaim({ modality: 'reported', event_status: null }), '')
    assert.equal(renderClaim({ modality: 'observed', event_status: 'actual' }), '')
    assert.match(renderClaim({ modality: 'forecast', event_status: 'planned' }), /来源的预测/)
    assert.match(renderClaim({ modality: 'reported', event_status: 'planned' }), /原文说的是计划/)
    assert.match(renderClaim({ modality: 'opinion', event_status: 'negated' }), /来源的观点。原文包含否定表述。/)
    const html = renderToStaticMarkup(React.createElement(OriginalText, { text: '😀甲行动乙行动', evidence: { quote: '行动', start: 5, end: 7 }, requested: true }))
    assert.match(html, /😀甲行动乙<mark>行动<\/mark>/)
    const ambiguous = renderToStaticMarkup(React.createElement(OriginalText, { text: '行动和行动', evidence: { quote: '行动' }, requested: true }))
    assert.match(ambiguous, /需核对/)
    assert.doesNotMatch(ambiguous, /<mark>/)
  } finally {
    await server.close()
  }
})

test('案例详情和关联证据使用连续句子，原文引句保留', async () => {
  const { componentHarness, elements, byText, settle } = await import('./component-harness.mjs')
  const model = await import('../src/view-model.mjs')
  const item = { id: 'case', subject_name: '京东', action: '发布', target: '东东', time_start: '2026年', time_end: null, context: '零售场景', problem: null, mechanism_text: '减少步骤', outcome_summary: '使用人数增加', action_claim_ids: ['c'], context_claim_ids: [], outcome_claim_ids: [], counter_claim_ids: [], review_state: 'auto' }
  const claim = { id: 'c', document_id: 'doc', subject: { text: '京东' }, predicate: '计划发布', object: { text: '东东' }, event_status: 'planned', modality: 'reported', evidence: { quote: '京东计划发布\n东东。' } }
  const harness = await componentHarness('../src/reader/ReaderPage.tsx', 'ReaderPage', {
    ...model, shouldRefreshDocument, getCase: async () => item, getClaim: async () => claim,
    browsePatterns: async () => ({ items: [], total: 0 }), message: String,
    Badge() {}, ClaimContext() {}, Detail() {}, Empty() {}, Loading() {}, OriginalText() {}, label: x => x,
  })
  const props = { route: { kind: 'case', id: 'case' }, attempts: {} }
  harness.render(props)
  await settle()
  let tree = harness.render(props)
  assert.equal(elements(tree, node => node.type === 'h2')[0].props.children, '京东发布。涉及东东。')
  assert.ok(byText(tree, '相关资料另外记录，使用人数增加。'))
  assert.equal(elements(tree, node => node.props?.title === '行动').length, 0)
  byText(tree, '证据').props.onClick()
  tree = harness.render(props)
  assert.ok(byText(tree, '京东计划发布东东。'))
  assert.ok(elements(tree, node => node.props?.claim === claim).length)
  assert.ok(byText(tree, claim.evidence.quote))
  harness.unmount()
})

test('陈述详情将限定写成段落，查看原文携带 Claim ID', async () => {
  const { componentHarness, elements, byText, settle } = await import('./component-harness.mjs')
  const model = await import('../src/view-model.mjs')
  const calls = []
  const claim = { id: 'c', document_id: 'doc', subject: { text: '京东' }, predicate: '发布', object: { text: '东东' }, event_time: null, event_status: 'planned', modality: 'reported', evidence: { quote: '原文\n不改写' }, qualifiers: { condition: '测试期间' }, causal_relation: 'none', review_state: 'needs_review' }
  const harness = await componentHarness('../src/reader/ReaderPage.tsx', 'ReaderPage', {
    ...model, shouldRefreshDocument, getClaim: async () => claim, getEvidence: async () => ({ title: '来源文章', context: '文章上下文' }),
    browseCases: async () => ({ items: [], total: 0 }), message: String,
    Badge() {}, ClaimContext() {}, Detail() {}, Empty() {}, Loading() {}, OriginalText() {}, label: x => x,
  })
  const props = { route: { kind: 'claim', id: 'c' }, attempts: {}, onOpen: (...args) => calls.push(args) }
  harness.render(props)
  await settle()
  const tree = harness.render(props)
  assert.equal(elements(tree, node => node.type === 'h2')[0].props.children, '京东发布东东。')
  assert.ok(elements(tree, node => node.props?.claim === claim).length)
  assert.ok(byText(tree, '主体待确认。'))
  assert.equal(elements(tree, node => node.type?.name === 'Badge').length, 0)
  assert.ok(byText(tree, '条件：测试期间。'))
  assert.ok(byText(tree, claim.evidence.quote))
  elements(tree, node => node.type === 'button' && Array.isArray(node.props.children) && node.props.children[0] === '查看原文 · ')[0].props.onClick()
  assert.deepEqual(calls, [['document', 'doc', 'c']])
  harness.unmount()
})

test('清洗预览保留原文坐标，只有选中的已归属评论参与处理', async () => {
  const { componentHarness, elements, byText, settle } = await import('./component-harness.mjs')
  const model = await import('../src/view-model.mjs')
  const calls = []
  const text = '😀正文。\n甲的留言。\n未知留言。'
  const doc = { id: 'doc', title: '文章', normalized_text: text, raw_text: text, status: 'processed', source_kind: 'text', source_segments: [{start: 0, end: 5, kind: 'body'}, {start: 5, end: 11, kind: 'comment', speaker: '甲'}, {start: 11, end: 16, kind: 'comment', speaker: null}] }
  const harness = await componentHarness('../src/reader/ReaderPage.tsx', 'ReaderPage', {
    ...model, shouldRefreshDocument, getDocument: async () => doc, getDocumentProcessing: async () => ({claim_count: 0, case_count: 0, case_draft_count: 0, unbuilt_cases: []}),
    listClaims: async () => [], browseCases: async () => ({items: [], total: 0}), browseOriginGroups: async () => ({items: []}), message: String,
    Badge() {}, ClaimContext() {}, Detail() {}, Empty() {}, Loading() {}, OriginalText() {}, label: x => x,
  })
  const props = { route: {kind: 'document', id: 'doc'}, attempts: {}, onProcess: async (...args) => { calls.push(args); return {} } }
  harness.render(props); await settle()
  let tree = harness.render(props)
  byText(tree, '处理与来源').props.onClick(); tree = harness.render(props)
  assert.ok(byText(tree, '甲的留言。\n'))
  assert.equal(elements(tree, n => n.type === 'select' && n.props['aria-label'] === '预览分段类型').length, 0)
  byText(tree, '评论').props.onClick(); tree = harness.render(props)
  assert.equal(elements(tree, n => n.type === 'details').length, 2)
  const filter = elements(tree, n => n.props?.['aria-label'] === '搜索分段或发言者')[0]
  filter.props.onChange({target: {value: '甲'}}); tree = harness.render(props)
  assert.equal(elements(tree, n => n.type === 'details').length, 1)
  const checks = elements(tree, n => n.type === 'input' && n.props.type === 'checkbox')
  assert.equal(checks.length, 1)
  checks[0].props.onChange({target: {checked: true}}); tree = harness.render(props)
  byText(tree, '重新处理').props.onClick(); await settle()
  assert.deepEqual(JSON.parse(JSON.stringify(calls)), [['doc', [5]]])
  harness.unmount()
})
