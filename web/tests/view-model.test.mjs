import { test } from 'node:test'
import assert from 'node:assert/strict'
import { caseClaimGroups, caseIncludesClaim, confirmedOrigins, entityName, originalMention, originLabel, promotionMissing } from '../src/view-model.mjs'

test('以抽取模式识别演示数据并兼容旧记录', async () => {
  const { isFixtureDocument, extractionModeLabel } = await import('../src/view-model.mjs')
  assert.equal(isFixtureDocument({ source_kind: 'url', extraction_mode: 'fixture' }), true)
  assert.equal(isFixtureDocument({ source_kind: 'fixture', extraction_mode: null }), true)
  assert.equal(isFixtureDocument({ source_kind: 'official', extraction_mode: 'live' }), false)
  assert.equal(extractionModeLabel({ source_kind: 'url', extraction_mode: 'fixture' }), '虚构演示资料 · Fixture')
  assert.equal(extractionModeLabel({ source_kind: 'official', extraction_mode: 'live' }), '真实抽取 · Live')
  assert.equal(extractionModeLabel({ source_kind: 'official', extraction_mode: null }), '抽取方式未记录')
})

test('主体优先显示解析名称，保留代词原文', () => {
  const subject = { text: '他们', resolved_name: '贝时莱' }
  assert.equal(entityName(subject), '贝时莱')
  assert.equal(originalMention(subject), '他们')
  assert.equal(entityName({ text: '贝时莱', resolved_name: null }), '贝时莱')
  assert.equal(originalMention({ text: '贝时莱', resolved_name: '贝时莱' }), null)
})

test('晋级缺项读取后端门槛，不推测固定数量', () => {
  assert.equal(promotionMissing({ status: 'candidate', promotion_checks: [
    { key: 'entities', label: '独立主体', passed: false, current: 2, required: 5 },
    { key: 'origins', label: '独立来源', passed: true, current: 3, required: 2 },
    { key: 'action', label: '行动证据完整', passed: false, current: null, required: null },
  ] }), '独立主体（2 / 5）；行动证据完整')
  assert.equal(promotionMissing({ status: 'candidate' }), '请重新计算，读取晋级条件')
  assert.equal(promotionMissing({ status: 'active', promotion_checks: [{ passed: true }] }), '已满足')
})

test('行动、背景、结果、反面证据保留角色，空组不显示', () => {
  const item = { action_claim_ids: ['a'], context_claim_ids: [], outcome_claim_ids: ['a', 'b'], counter_claim_ids: ['c'] }
  assert.deepEqual(caseClaimGroups(item), [
    { role: 'action', label: '行动依据', ids: ['a'] },
    { role: 'outcome', label: '结果依据', ids: ['a', 'b'] },
    { role: 'counter', label: '反面证据', ids: ['c'] },
  ])
  assert.equal(caseIncludesClaim(item, 'c'), true)
  assert.equal(caseIncludesClaim(item, 'missing'), false)
})

test('来源确认按分组去重，界面用文档名称指认同源', () => {
  const docs = [
    { id: 'a', title: '首篇采访', origin_group_id: 'a' },
    { id: 'b', title: '转载', origin_group_id: 'a' },
    { id: 'c', title: '未知来源', origin_group_id: null },
  ]
  assert.deepEqual(confirmedOrigins(docs, 'c'), [{ id: 'a', title: '首篇采访' }])
  assert.equal(originLabel(docs[0], docs), '独立来源')
  assert.equal(originLabel(docs[1], docs), '与《首篇采访》同源')
  assert.equal(originLabel(docs[2], docs), '未确认')
})

test('打开关联对象时保留其他类型的当前对象，同类型替换', async () => {
  const { selectDetail } = await import('../src/view-model.mjs')
  const pattern = { kind: 'pattern', id: 'p' }
  const caseItem = { kind: 'case', id: 'c' }
  const claim = { kind: 'claim', id: 'q' }
  assert.deepEqual(selectDetail(selectDetail(selectDetail([], pattern), caseItem), claim), [pattern, caseItem, claim])
  assert.deepEqual(selectDetail([pattern, caseItem, claim], { kind: 'case', id: 'c2' }), [pattern, { kind: 'case', id: 'c2' }, claim])
})

test('待重算与有争议状态使用不同的标签', async () => {
  const { statusLabel } = await import('../src/view-model.mjs')
  assert.equal(statusLabel('needs_recompute'), '待重新计算')
  assert.equal(statusLabel('disputed'), '有争议')
})

test('待重算模式不把旧晋级检查作为当前结果', () => {
  assert.equal(promotionMissing({ status: 'needs_recompute', promotion_checks: [{ key: 'entities', label: '独立主体', passed: false, current: 1, required: 3 }] }), '待重新计算')
})

test('对象 URL 可恢复页面、多个已选对象和文档引句定位', async () => {
  const { detailLocationFromSearch, detailLocationSearch } = await import('../src/view-model.mjs')
  const location = {
    page: 'cases',
    routes: [
      { kind: 'pattern', id: 'p 1', scrollTop: 0 },
      { kind: 'case', id: 'c/2', scrollTop: 0 },
      { kind: 'claim', id: 'q-3', scrollTop: 0 },
      { kind: 'document', id: 'd-4', claimId: 'q-3', scrollTop: 0 },
    ],
  }
  assert.deepEqual(detailLocationFromSearch(detailLocationSearch(location.page, location.routes)), location)
  assert.deepEqual(detailLocationFromSearch('?view=documents&document=doc-123'), {
    page: 'documents', routes: [{ kind: 'document', id: 'doc-123', scrollTop: 0 }],
  })
})

test('对象 URL 忽略未知视图与空对象，并默认显示文档', async () => {
  const { detailLocationFromSearch } = await import('../src/view-model.mjs')
  assert.deepEqual(detailLocationFromSearch('?view=unknown&case=&document_claim=q'), { page: 'documents', routes: [] })
})
