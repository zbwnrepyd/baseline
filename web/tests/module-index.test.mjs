import { test } from 'node:test'
import assert from 'node:assert/strict'
import { componentHarness, elements, byText } from './component-harness.mjs'
import { parseLocation, locationSearch, libraryBrowseParams } from '../src/navigation.mjs'

const page = items => ({ items, total: items.length, limit: 20, offset: 0, has_more: false })
const globals = {
  browseDocuments: async () => page([]), browseClaims: async () => page([]), browseCases: async () => page([]), browsePatterns: async () => page([]),
  libraryBrowseParams, message: String, FilterPicker() {}, Badge() {}, ClaimTags() {}, Empty() {}, Loading() {},
  claimSentence: () => '甲发布工具。', caseSentence: () => '甲发布工具。', promotionMissing: () => '缺少独立来源。',
}

test('Claim 与 Case 默认只显示搜索和扁平状态，主体来源选择按需打开', async () => {
  for (const kind of ['claims', 'cases']) {
    const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryPage', globals)
    const props = { kind, query: '', filters: {}, page: 1, onNavigate() {} }
    let tree = harness.render(props)
    assert.equal(elements(tree, node => node.props?.kind === 'entity' || node.props?.kind === 'document').length, 0)
    assert.equal(elements(tree, node => node.type === 'aside' || node.type === 'select').length, 0)
    assert.ok(byText(tree, '主体 / 来源'))
    byText(tree, '主体 / 来源').props.onClick()
    tree = harness.render(props)
    assert.equal(elements(tree, node => node.props?.kind === 'entity' || node.props?.kind === 'document').length, 2)
    harness.unmount()
  }
})

test('相似文本模式与收录日条件可随详情往返，并只提交适用参数', () => {
  const claim = { view: 'claims', query: '用工具吸引客户', page: 3, filters: { search_mode: 'related', entity_id: 'e' }, route: { kind: 'claim', id: 'c' } }
  assert.deepEqual(parseLocation(locationSearch(claim)), claim)
  const documents = { view: 'documents', query: '', page: 2, filters: { collection_day: '2026-11-18' }, route: { kind: 'document', id: 'd' } }
  assert.deepEqual(parseLocation(locationSearch(documents)), documents)
  assert.deepEqual(libraryBrowseParams('claims', claim.query, claim.filters, 3), { query: claim.query, search_mode: 'related', entity_id: 'e', limit: 20, offset: 40 })
  assert.deepEqual(libraryBrowseParams('documents', '', { collection_day: '2026-11-18', search_mode: 'related' }, 1), { query: '', collection_day: '2026-11-18', limit: 20, offset: 0 })
})

test('主导航为单层水平导航，保留采集入口与四类索引', async () => {
  const { readFileSync } = await import('node:fs')
  const source = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8')
  assert.equal(source.includes('<aside'), false)
  assert.ok(source.includes('<header className="app-header">'))
  for (const name of ['documents', 'claims', 'cases', 'patterns', 'capture']) assert.ok(source.includes(`view: '${name}'`))
})

test('资料索引按日读取统计，单日按20篇分页，不渲染摘要和统计元数据', async () => {
  const calls = [], opened = []
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'DocumentDay', {
    browseDocuments: async params => { calls.push(params); return { ...page([{id:'d', title:'文章标题', preview:'不要显示摘要', claim_count:42, status:'processed'}]), total: 21, has_more: true } },
    message: String, Loading() {}, Badge() {},
  })
  const props = { day: {day:'2026-11-18', document_count:21}, query:'文章', filters:{}, expanded:true, documentPage:1, onToggle() {}, onPage: number => opened.push(number), onOpen() {} }
  harness.render(props)
  await new Promise(resolve => setImmediate(resolve))
  const tree = harness.render(props)
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0])), { query:'文章', collection_day:'2026-11-18', limit:20, offset:0 })
  assert.ok(byText(tree, '文章标题'))
  assert.equal(byText(tree, '不要显示摘要'), undefined)
  byText(tree, '下一页').props.onClick()
  assert.deepEqual(opened, [2])
  harness.unmount()
})

test('最近发现没有记录时保留真实空态和发现入口，不拿历史库填充', async () => {
  const calls = []
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryPage', {
    ...globals, browseDiscoveryRuns: async params => { calls.push(params); return page([]) },
    browsePatterns: () => assert.fail('最近发现不得拿完整模式库补位'),
  })
  const props = { kind:'patterns', query:'', page:1, filters:{}, onNavigate() {}, onDiscover:async () => {} }
  harness.render(props)
  await new Promise(resolve => setImmediate(resolve))
  const tree = harness.render(props)
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0])), {mode:'live', limit:20, offset:0})
  assert.ok(byText(tree, '尚无发现记录。'))
  assert.ok(byText(tree, '发现模式'))
  assert.ok(byText(tree, '完整模式库'))
  harness.unmount()
})

test('日期目录的翻页与日内页码分别保留，查询改变清除日内位置', async () => {
  const { updateLibraryLocation } = await import('../src/navigation.mjs')
  const location = { view:'documents', query:'', page:3, filters:{status:'processed', collection_day:'2026-10-18', document_page:'2'}, route:null }
  const next = updateLibraryLocation(location, { filters:{...location.filters, document_page:'3'} })
  assert.equal(next.page, 3)
  const searched = updateLibraryLocation(location, {query:'新查询'})
  assert.deepEqual(searched.filters, {status:'processed'})
  assert.equal(searched.page, 1)
  assert.deepEqual(parseLocation(locationSearch(next)), next)
  assert.deepEqual(libraryBrowseParams('documents', '', next.filters, 1), {query:'', status:'processed', collection_day:'2026-10-18', limit:20, offset:0})
})

test('最近发现使用本轮快照成员，展开不会读取当前模式冒充历史', async () => {
  const opened = []
  const pattern = {id:'p', name:'模式', statement_text:'企业推出工具。', status:'candidate', evidence_level:'pattern_only', case_count:1, promotion_checks:[]}
  const change = {kind:'updated', pattern, members:[{case_id:'old-case', subject_name:'当时的主体'}], added_case_ids:['old-case'], removed_case_ids:[], outcome_changed_case_ids:[], definition_changed:false, evidence_changed:true}
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'PatternRow', {
    getPattern: () => assert.fail('历史快照不得读取当前模式'), promotionMissing: () => '缺少独立来源。', Badge() {}, Loading() {}, message:String,
  })
  const props = {item:pattern, change, onOpen:(...args) => opened.push(args)}
  let tree = harness.render(props)
  byText(tree, '展开成员与晋级').props.onClick()
  tree = harness.render(props)
  byText(tree, '当时的主体').props.onClick()
  assert.deepEqual(opened, [['case','old-case']])
  assert.ok(byText(tree, '缺少独立来源。'))
  harness.unmount()
})

test('历史发现轮次在地址中保留，打开详情和翻回列表不切回最新一轮', async () => {
  const { updateLibraryLocation } = await import('../src/navigation.mjs')
  const location = {view:'patterns', query:'', page:2, filters:{pattern_view:'recent', discovery_run:'older'}, route:{kind:'pattern', id:'p'}}
  assert.deepEqual(parseLocation(locationSearch(location)), location)
  const next = updateLibraryLocation({...location, route:null}, {filters:{pattern_view:'recent', discovery_run:'another'}})
  assert.equal(next.page, 2)
  assert.deepEqual(libraryBrowseParams('patterns', '', next.filters, 2), {query:'', limit:20, offset:20})
})

test('相关文本检索降级信息直接可见，并能在原条件下重试', async () => {
  const calls = []
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryPage', {
    ...globals, browseClaims: async params => {calls.push(params); return {...page([]), search_warning:'相似检索暂不可用，目前仅显示关键词结果。'}},
  })
  const props = {kind:'claims', query:'类似的做法', page:1, filters:{}, onNavigate() {}}
  harness.render(props)
  await new Promise(resolve => setImmediate(resolve))
  let tree = harness.render(props)
  assert.ok(elements(tree, n => n.props?.role === 'status' && JSON.stringify(n.props.children).includes('目前仅显示关键词结果')).length)
  byText(tree, '重试相似检索').props.onClick()
  harness.render(props)
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(calls.length, 2)
  assert.equal(calls[1].search_mode, 'related')
  harness.unmount()
})

test('待重新计算的模式展开后不把旧晋级检查显示为当前结果', async () => {
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'PatternRow', {promotionMissing:() => '等待重新计算。', Badge() {}, Loading() {}, message:String})
  const item = {id:'p', name:'模式', status:'needs_recompute', evidence_level:'pattern_only', case_count:1, promotion_checks:[{key:'entities',label:'旧检查', passed:true,current:3,required:3}]}
  const props = {item, change:{members:[], added_case_ids:[], removed_case_ids:[], outcome_changed_case_ids:[]}, onOpen() {}}
  let tree = harness.render(props)
  byText(tree, '展开成员与晋级').props.onClick()
  tree = harness.render(props)
  assert.equal(byText(tree, '已满足'), undefined)
  assert.ok(byText(tree, '等待重新计算。'))
})

test('发现完成不会覆盖等待期间用户切换到的列表与搜索条件', async () => {
  const { deferred, settle } = await import('./component-harness.mjs')
  const request = deferred(), navigations = []
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryPage', {...globals, browseDiscoveryRuns:async () => page([])})
  const props = {kind:'patterns', query:'', page:1, filters:{}, onNavigate:patch => navigations.push(patch), onDiscover:() => request.promise}
  let tree = harness.render(props)
  await settle()
  tree = harness.render(props)
  byText(tree, '发现模式').props.onClick()
  navigations.length = 0
  harness.render({...props, kind:'claims', query:'后来搜索的公司'})
  request.resolve()
  await settle()
  assert.equal(navigations.length, 0)
  harness.unmount()
})

test('日期目录越界后可回到有效的最后一页', async () => {
  const calls = []
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryPage', {...globals, browseDocumentDays:async () => ({...page([]), total:25, document_total:60})})
  const props = {kind:'documents', query:'', page:4, filters:{}, onNavigate:patch => calls.push(patch)}
  harness.render(props)
  await new Promise(resolve => setImmediate(resolve))
  const tree = harness.render(props)
  const back = elements(tree, n => n.type === 'button' && JSON.stringify(n.props.children).includes('回到第'))[0]
  assert.ok(back)
  back.props.onClick()
  assert.deepEqual(JSON.parse(JSON.stringify(calls)), [{page:2}])
})

test('资料标题保留处理状态，不恢复摘要及Claim或Case数量', async () => {
  const doc = {id:'d', title:'文章标题', status:'pending', preview:'不显示摘要', claim_count:99, case_count:88}
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'DocumentDay', {
    browseDocuments:async () => page([doc]), Badge() {}, Loading() {}, message:String,
  })
  const props = {day:{day:'2026-11-18', document_count:1}, query:'', filters:{}, expanded:true, documentPage:1, onToggle() {}, onPage() {}, onOpen() {}}
  harness.render(props); await new Promise(resolve => setImmediate(resolve)); const tree = harness.render(props)
  assert.ok(byText(tree, '文章标题'))
  assert.equal(elements(tree, n => n.props?.value === 'pending').length, 1)
  assert.equal(byText(tree, '不显示摘要'), undefined)
  assert.equal(elements(tree, n => typeof n.props?.children === 'number' && [99,88].includes(n.props.children)).length, 0)
  harness.unmount()
})
