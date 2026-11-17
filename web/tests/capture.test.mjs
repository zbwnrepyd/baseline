import { test } from 'node:test'
import assert from 'node:assert/strict'
import { captureInput, sameDraft } from '../src/capture/input.mjs'

const draft = (text, extra = {}) => ({ text, title: '', sourceUrl: '', forceText: false, ...extra })

test('仅完整的 HTTP 或 HTTPS 链接按网页导入', () => {
  assert.deepEqual(captureInput(draft('  https://example.com/article  ')), { kind: 'url', url: 'https://example.com/article' })
  assert.deepEqual(captureInput(draft('https://example.com\n这里是一段文字')), { kind: 'text', text: 'https://example.com\n这里是一段文字' })
  assert.deepEqual(captureInput(draft('ftp://example.com')), { kind: 'text', text: 'ftp://example.com' })
})

test('可强制将链接作为文本，保留正文原样及选填信息', () => {
  assert.deepEqual(captureInput(draft(' https://example.com\n', { forceText: true, title: ' 标题 ', sourceUrl: ' https://source.example ' })), {
    kind: 'text', text: ' https://example.com\n', title: '标题', source_url: 'https://source.example',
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
