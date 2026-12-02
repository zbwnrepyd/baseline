import { test } from 'node:test'
import assert from 'node:assert/strict'
import { componentHarness, elements, byText, settle } from './component-harness.mjs'
import { claimSentence, caseSentence } from '../src/view-model.mjs'
import { libraryBrowseParams } from '../src/navigation.mjs'

const harness = await componentHarness('../src/library/LibraryPage.tsx', 'ClaimRow', {
  claimSentence, ClaimContext() {}, ClaimTags() {}, Badge() {},
})
const ClaimRow = props => harness.render(props)

test('陈述来源跳转携带陈述 ID，供原文定位', () => {
  const calls = []
  const claim = {
    id: 'claim-1', document_id: 'doc-1', document_title: '资料',
    subject: { text: '主体' }, predicate: '行动', object: { text: '对象' },
    modality: 'asserted', event_status: 'actual', evidence_quote: '原文',
  }
  const row = ClaimRow({ claim, onOpen: (...args) => calls.push(args) })
  const sourceLink = elements(row, n => n.type === 'button' && n.props.children === '资料')[0]
  sourceLink.props.onClick()
  assert.deepEqual(calls, [['document', 'doc-1', 'claim-1']])
})


test('Claim 行保留陈述语境和来源入口，移除内部审核标签', () => {
  const claim = {id:'c', document_id:'d', document_title:'来源文章', subject:{text:'甲'}, predicate:'尚未发布', object:{text:'工具'}, event_status:'negated', modality:'reported', review_state:'auto'}
  const row = ClaimRow({claim, onOpen() {}})
  assert.equal(row.props.children[0].props.children, '甲尚未发布工具。')
  assert.equal(elements(row, n => n.type?.name === 'ClaimTags').length, 0)
  assert.equal(elements(row, n => n.type?.name === 'ClaimContext' && n.props.claim === claim).length, 1)
  assert.ok(elements(row, n => n.type === 'button' && n.props.children === '来源文章').length)
})


test('Case 行显示来源文章与上海收录日，点击直达行动原文引句', async () => {
  const calls = []
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'CaseRow', {caseSentence, Badge() {}})
  const item = {id:'case', primary_entity_id:'e', subject_name:'甲', action:'推出工具', review_state:'auto', sources:[{document_id:'doc', document_title:'文章出处', ingested_at:'2026-11-17T17:00:00Z', claim_id:'action-claim'}]}
  const tree = harness.render({item, onOpen:(...args) => calls.push(args)})
  byText(tree, '文章出处').props.onClick()
  assert.deepEqual(calls, [['document','doc','action-claim']])
  assert.ok(elements(tree, n => n.type === 'time' && n.props.dateTime === item.sources[0].ingested_at).length)
  const time = elements(tree, n => n.type === 'time')[0]
  assert.ok(JSON.stringify(time.props.children).includes('2026/11/18'))
})

test('案例用日期目录筛选，顶栏只保留搜索和日期排序', async () => {
  const requests = [], navigations = []
  const props = { kind: 'cases', query: '', page: 2, filters: {}, onNavigate: next => navigations.push(next) }
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryPage', {
    libraryBrowseParams, message: String, Loading() {}, Empty() {}, FilterPicker() {},
    browseCases: async () => ({ items: [], total: 0 }),
    async browseCaseDays(params) {
      requests.push(params)
      return { items: [{ day: '2026-11-18', case_count: 4 }, { day: null, case_count: 1 }], total: 45, case_total: 124 }
    },
  })
  harness.render(props)
  await settle()
  let tree = harness.render(props)
  assert.equal(elements(tree, node => node.type === 'input' && node.props.type === 'date').length, 0)
  for (const label of ['审核', '案例主体', '来源文章']) assert.equal(byText(tree, label), undefined)
  const groups = elements(tree, node => node.props?.kind === 'cases' && node.props?.day)
  assert.deepEqual(groups.map(node => [node.props.day, node.props.expanded]), [['2026-11-18', true], ['undated', false]])
  groups[1].props.onToggle()
  assert.deepEqual(JSON.parse(JSON.stringify(navigations[0])), { filters: { added_day: 'undated' } })
  const sort = elements(tree, node => node.type === 'select' && node.props['aria-label'] === '新增日期排序')[0]
  sort.props.onChange({ target: { value: 'oldest' } })
  tree = harness.render({ ...props, ...navigations[1] })
  assert.equal(requests.at(-1).sort, 'oldest')
  assert.equal(requests.at(-1).offset, 0)
})

test('展开旧案例分组才读取日内分页，搜索条件随日内请求提交', async () => {
  const requests = []
  const harness = await componentHarness('../src/library/LibraryPage.tsx', 'LibraryDay', {
    libraryBrowseParams, message: String, Loading() {},
    async browseCases(params) {
      requests.push(params)
      return { items: [{ id: 'old-case' }], total: 21, has_more: false }
    },
  })
  const props = { kind: 'cases', day: 'undated', count: 21, query: '发布', filters: { search_mode: 'keyword' }, itemPage: 2 }
  harness.render({ ...props, expanded: false })
  assert.deepEqual(requests, [])
  harness.render({ ...props, expanded: true })
  await settle()
  const tree = harness.render({ ...props, expanded: true })
  assert.deepEqual(requests[0], { query: '发布', added_day: 'undated', search_mode: 'keyword', limit: 20, offset: 20 })
  assert.ok(elements(tree, node => node.props?.item?.id === 'old-case').length)
  assert.equal(byText(tree, '下一页').props.disabled, true)
})
