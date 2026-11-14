import { test } from 'node:test'
import assert from 'node:assert/strict'
import { caseClaimGroups, caseIncludesClaim, confirmedOrigins, entityName, originalMention, originLabel, promotionMissing } from '../src/view-model.mjs'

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
