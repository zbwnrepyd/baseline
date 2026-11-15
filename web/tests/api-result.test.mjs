import { test } from 'node:test'
import assert from 'node:assert/strict'
import { formatApiError, ensureProcessSuccess } from '../src/api-result.mjs'

test('分段错误数组显示分段和错误信息', () => {
  assert.equal(formatApiError([{segment_index: 0, message: '证据不匹配'}, {segment_index: 2, message: '解析失败'}], '422'), '第 1 段：证据不匹配；第 3 段：解析失败')
})
test('请求验证错误数组显示具体信息', () => {
  assert.equal(formatApiError([{loc: ['body', 'mode'], msg: '无效模式'}], '422'), 'body.mode：无效模式')
})
test('成功响应若含分段错误仍视作失败', () => {
  assert.throws(() => ensureProcessSuccess({errors: [{segment_index: 1, message: '超时'}]}), /第 2 段：超时/)
})
test('无分段错误的处理结果通过', () => {
  const result = {errors: [], claim_count: 1}
  assert.equal(ensureProcessSuccess(result), result)
})

test('处理报告中的分段错误显示具体原因', () => {
  assert.equal(formatApiError({ document_id: 'd', claim_count: 2, errors: [{ segment_index: 1, message: '超时' }] }, '422'), '第 2 段：超时')
})

test('列表读取全部页，包含第 100 条之后的对象', async () => {
  const { collectPages } = await import('../src/api-result.mjs')
  const objects = Array.from({ length: 101 }, (_, id) => ({ id }))
  const offsets = []
  const result = await collectPages(async (offset, limit) => {
    offsets.push(offset)
    return objects.slice(offset, offset + limit)
  })
  assert.deepEqual(offsets, [0, 100])
  assert.deepEqual(result, objects)
})
