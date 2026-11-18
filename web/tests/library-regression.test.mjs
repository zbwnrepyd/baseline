import { test } from 'node:test'
import assert from 'node:assert/strict'
import { componentHarness, elements, byText } from './component-harness.mjs'
import { claimSentence, caseSentence } from '../src/view-model.mjs'

const harness = await componentHarness('../src/library/LibraryPage.tsx', 'ClaimRow', {
  claimSentence, ClaimTags() {}, Badge() {},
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


test('Claim 行正文与状态标签分开，来源入口保持直接可见', () => {
  const claim = {id:'c', document_id:'d', document_title:'来源文章', subject:{text:'甲'}, predicate:'尚未发布', object:{text:'工具'}, event_status:'negated', modality:'reported', review_state:'auto'}
  const row = ClaimRow({claim, onOpen() {}})
  assert.equal(row.props.children[0].props.children, '甲尚未发布工具。')
  assert.equal(elements(row, n => n.props?.claim === claim).length, 1)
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
