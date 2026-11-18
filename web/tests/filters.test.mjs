import { test } from 'node:test'
import assert from 'node:assert/strict'
import { componentHarness, elements, byText, deferred, settle } from './component-harness.mjs'

const page = (items, offset = 0, total = items.length) => ({ items, total, limit: 20, offset, has_more: offset + items.length < total })

test('主体选项每次20条，搜索回首批，选中可清除，旧请求不会覆盖新结果', async () => {
  const requests = [], changes = []
  const harness = await componentHarness('../src/library/FilterPicker.tsx', 'FilterPicker', {
    browseEntities: params => { const request = deferred(); requests.push({ params, ...request }); return request.promise },
    browseDocuments: () => assert.fail('主体选择不能查询文章'), getDocument: () => assert.fail('不需要文章详情'),
    message: String,
  })
  let props = { kind: 'entity', value: '', onChange: value => changes.push(value) }
  let tree = harness.render(props)
  assert.deepEqual(JSON.parse(JSON.stringify(requests[0].params)), { query: '', limit: 20, offset: 0 })
  requests[0].resolve(page([{ id: 'e1', name: '第一主体', kind: 'company' }], 0, 22))
  await settle()
  tree = harness.render(props)
  byText(tree, '下一页').props.onClick()
  harness.render(props)
  assert.equal(requests[1].params.offset, 20)
  tree = harness.render(props)
  elements(tree, node => node.type === 'input')[0].props.onChange({ target: { value: '别名' } })
  tree = harness.render(props)
  elements(tree, node => node.type === 'form')[0].props.onSubmit({ preventDefault() {} })
  harness.render(props)
  assert.equal(requests[2].params.offset, 0)
  assert.equal(requests[2].params.query, '别名')
  requests[2].resolve(page([{ id: 'e2', name: '新主体', kind: 'person' }]))
  await settle()
  requests[1].resolve(page([{ id: 'old', name: '旧主体', kind: 'person' }]))
  await settle()
  tree = harness.render(props)
  assert.equal(byText(tree, '旧主体'), undefined)
  byText(tree, '新主体 · person · e2').props.onClick()
  assert.deepEqual(changes, ['e2'])
  props = { ...props, value: 'e2' }
  tree = harness.render(props)
  // The saved selection is restored by ID, independently of the option search.
  const restoring = requests.at(-1)
  assert.equal(restoring.params.entity_id, 'e2')
  restoring.resolve(page([{ id: 'e2', name: '新主体', kind: 'person' }]))
  await settle()
  tree = harness.render(props)
  assert.ok(byText(tree, '新主体 · person · e2'))
  elements(tree, node => node.props?.['aria-label'] === '清除主体')[0].props.onClick()
  assert.deepEqual(changes, ['e2', ''])
  harness.unmount()
})

test('来源文章选项使用文档分页和详情恢复，不使用独立来源组', async () => {
  const calls = [], selections = []
  const harness = await componentHarness('../src/library/FilterPicker.tsx', 'FilterPicker', {
    browseEntities: () => assert.fail('文章选择不能查询主体'),
    browseDocuments: async params => { calls.push(params); return page([{ id: 'doc-1', title: '采访原文' }]) },
    getDocument: async id => ({ id, title: '已选文章' }), message: String,
  })
  const props = { kind: 'document', value: 'saved-doc', onChange: id => selections.push(id) }
  harness.render(props)
  await settle()
  let tree = harness.render(props)
  assert.equal(calls[0].limit, 20)
  assert.equal(calls[0].offset, 0)
  byText(tree, '采访原文').props.onClick()
  assert.deepEqual(selections, ['doc-1'])
  harness.unmount()
})

test('列表将组合条件提交后端，筛选更改与清除回第一页', async () => {
  const { libraryBrowseParams } = await import('../src/navigation.mjs')
  const calls = [], navigations = []
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryPage', {
    browseClaims: async params => { calls.push(params); return page([], params.offset, 0) },
    browseDocuments: () => assert.fail(), browseCases: () => assert.fail(), browsePatterns: () => assert.fail(),
    libraryBrowseParams, message: String, FilterPicker() {}, Badge() {}, Empty() {}, Loading() {}, label: x => x,
    claimSentence() {}, caseSentence() {}, eventStatusLabel() {}, promotionMissing() {},
  })
  const filters = { document_id: 'doc', entity_id: 'entity', event_status: 'planned', review_state: 'needs_review' }
  const props = { kind: 'claims', query: '购物', page: 4, filters, onNavigate: patch => navigations.push(patch) }
  harness.render(props)
  await settle()
  let tree = harness.render(props)
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0])), { query: '购物', ...filters, search_mode: 'related', limit: 20, offset: 60 })
  const selectedTags = elements(tree, node => node.props?.selectionOnly === true)
  assert.equal(selectedTags.length, 2, '收起选择器后应恢复两个已选条件的名称')
  assert.deepEqual(selectedTags.map(node => node.props.value), ['entity', 'doc'])
  byText(tree, '主体 / 来源').props.onClick()
  tree = harness.render(props)
  const entityPicker = elements(tree, node => node.props?.kind === 'entity')[0]
  assert.ok(entityPicker, '陈述列表应有主体选择')
  entityPicker.props.onChange('new-entity')
  assert.deepEqual(JSON.parse(JSON.stringify(navigations[0])), { filters: { ...filters, entity_id: 'new-entity' }, page: 1 })
  byText(tree, '清除筛选').props.onClick()
  assert.deepEqual(JSON.parse(JSON.stringify(navigations[1])), { query: '', filters: {}, page: 1 })
  harness.unmount()
})

test('资料、案例与模式使用各自适用的服务端筛选组合', async () => {
  const { libraryBrowseParams } = await import('../src/navigation.mjs')
  for (const [kind, filters] of [
    ['documents', { status: 'processed', source_kind: 'url' }],
    ['cases', { entity_id: 'entity', document_id: 'doc', review_state: 'auto' }],
    ['patterns', { entity_id: 'entity', status: 'active', pattern_view: 'library' }],
  ]) {
    const calls = []
    const load = async params => { calls.push(params); return page([]) }
    const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryPage', {
      browseDocuments: load, browseDocumentDays: load, browseCases: load, browsePatterns: load, browseClaims: () => assert.fail(),
      libraryBrowseParams, message: String, FilterPicker() {}, Badge() {}, Empty() {}, Loading() {}, label: x => x,
      claimSentence() {}, caseSentence() {}, eventStatusLabel() {}, promotionMissing() {},
    })
    harness.render({ kind, filters, query: '词', page: 2 })
    await settle()
    const apiFilters = {...filters}
    delete apiFilters.pattern_view
    assert.deepEqual(JSON.parse(JSON.stringify(calls[0])), { query: '词', ...apiFilters, ...(kind === 'cases' ? {search_mode:'related'} : {}), limit: 20, offset: 20 })
    harness.unmount()
  }
})

test('选中项按ID恢复也隔离旧请求，切换主体不被旧名称覆盖', async () => {
  const requests = []
  const harness = await componentHarness('../src/library/FilterPicker.tsx', 'FilterPicker', {
    browseEntities: params => { const request = deferred(); requests.push({ params, ...request }); return request.promise },
    browseDocuments: () => assert.fail(), getDocument: () => assert.fail(), message: String,
  })
  harness.render({ kind: 'entity', value: 'old', onChange() {} })
  const props = { kind: 'entity', value: 'new', onChange() {} }
  harness.render(props)
  requests[1].resolve(page([{ id: 'new', name: '新名称', kind: 'company' }]))
  await settle()
  requests[0].resolve(page([{ id: 'old', name: '旧名称', kind: 'company' }]))
  await settle()
  const tree = harness.render(props)
  assert.ok(byText(tree, '新名称 · company · new'))
  assert.equal(byText(tree, '旧名称'), undefined)
  harness.unmount()
})

test('不同 ID 的同名主体在列表和已选项中可辨识', async () => {
  const options = [{id: '12345678-a', name: '同名', kind: 'company'}, {id: '87654321-b', name: '同名', kind: 'person'}]
  const harness = await componentHarness('../src/library/FilterPicker.tsx', 'FilterPicker', {browseEntities: async () => page(options), message: String})
  const props = {kind: 'entity', value: '', onChange() {}}
  harness.render(props); await settle(); let tree = harness.render(props)
  assert.ok(byText(tree, '同名 · company · 12345678'))
  assert.ok(byText(tree, '同名 · person · 87654321'))
  const selected = {...props, value: options[0].id}
  harness.render(selected); await settle(); tree = harness.render(selected)
  assert.ok(byText(tree, '同名 · company · 12345678'))
  assert.equal(elements(tree, n => n.props?.['aria-expanded'] !== undefined).length, 0)
  harness.unmount()
})


test('事件状态为直接可点标签，不出现下拉框，点击已选标签取消条件', async () => {
  const { libraryBrowseParams } = await import('../src/navigation.mjs')
  const changes = []
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryPage', {
    browseClaims: async () => page([]), libraryBrowseParams, message: String, FilterPicker() {}, Badge() {}, Empty() {}, Loading() {}, label: x => x,
  })
  const props = {kind: 'claims', query: '', page: 2, filters: {event_status: 'planned'}, onNavigate: p => changes.push(p)}
  const tree = harness.render(props)
  assert.equal(elements(tree, n => n.type === 'select').length, 0)
  assert.equal(elements(tree, n => n.type === 'aside').length, 0)
  const planned = byText(tree, '计划中')
  assert.equal(planned.props['aria-pressed'], true)
  planned.props.onClick()
  assert.deepEqual(JSON.parse(JSON.stringify(changes)), [{filters: {}, page: 1}])
  assert.ok(byText(tree, '未标注'))
  harness.unmount()
})

test('展开来源选项后按上海收录日期分组，并区分未知时间', async () => {
  const harness = await componentHarness('../src/library/FilterPicker.tsx', 'FilterPicker', {
    browseDocuments: async () => page([{id:'a', title:'晚间收录', ingested_at:'2026-11-17T17:00:00Z'}, {id:'b', title:'早间收录', ingested_at:'2026-11-17T01:00:00Z'}, {id:'c', title:'旧资料'}]), message: String,
  })
  const props = {kind:'document', value:'', onChange() {}}
  harness.render(props); await settle(); const tree = harness.render(props)
  assert.ok(byText(tree, '2026/11/18 · 收录'))
  assert.ok(byText(tree, '2026/11/17 · 收录'))
  assert.ok(byText(tree, '收录时间未知'))
  assert.ok(byText(tree, '晚间收录'))
  assert.equal(elements(tree, n => n.props?.['aria-expanded'] !== undefined).length, 0)
  harness.unmount()
})

test('紧凑已选主体仅按ID恢复名称，可清除且不加载选项列表', async () => {
  const calls = [], changes = []
  const harness = await componentHarness('../src/library/FilterPicker.tsx', 'FilterPicker', {
    browseEntities:async params => {calls.push(params); return page([{id:'entity', name:'实际主体名称', kind:'company'}])},
    browseDocuments:() => assert.fail('紧凑已选项不得加载文章选项'), message:String,
  })
  const props = {kind:'entity', value:'entity', selectionOnly:true, onChange:value => changes.push(value)}
  harness.render(props); await settle(); const tree = harness.render(props)
  assert.equal(calls.length, 1)
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0])), {entity_id:'entity', limit:1, offset:0})
  assert.ok(byText(tree, '实际主体名称'))
  assert.equal(elements(tree, n => n.type === 'input' || n.type === 'ul').length, 0)
  elements(tree, n => n.props?.['aria-label'] === '清除主体')[0].props.onClick()
  assert.deepEqual(changes, [''])
  harness.unmount()
})

test('紧凑来源标签切换ID时隔离旧请求，并显示实际文章标题', async () => {
  const requests = []
  let optionRequests = 0
  const harness = await componentHarness('../src/library/FilterPicker.tsx', 'FilterPicker', {
    getDocument:id => {const request = deferred(); requests.push({id, ...request}); return request.promise},
    browseDocuments:async () => {optionRequests++; return page([])}, message:String,
  })
  harness.render({kind:'document', value:'old', selectionOnly:true, onChange() {}})
  const props = {kind:'document', value:'new', selectionOnly:true, onChange() {}}
  harness.render(props)
  requests[1].resolve({id:'new', title:'当前文章标题'}); await settle()
  requests[0].resolve({id:'old', title:'旧文章标题'}); await settle()
  const tree = harness.render(props)
  assert.ok(byText(tree, '当前文章标题'))
  assert.equal(optionRequests, 0)
  assert.equal(byText(tree, '旧文章标题'), undefined)
  assert.equal(elements(tree, n => n.type === 'input' || n.type === 'ul').length, 0)
  harness.unmount()
})

test('无已选条件的紧凑模式不发起任何选项请求', async () => {
  let requests = 0
  const harness = await componentHarness('../src/library/FilterPicker.tsx', 'FilterPicker', {
    browseEntities:async () => {requests++; return page([])}, browseDocuments:async () => {requests++; return page([])}, message:String,
  })
  const props = {kind:'entity', value:'', selectionOnly:true, onChange() {}}
  harness.render(props); await settle()
  assert.equal(harness.render(props), null)
  assert.equal(requests, 0)
  harness.unmount()
})
