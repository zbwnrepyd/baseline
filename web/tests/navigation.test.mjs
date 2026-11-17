import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseLocation, locationSearch } from '../src/navigation.mjs'

test('首页默认为采集，列表地址保留筛选和页码', () => {
  assert.deepEqual(parseLocation(''), { view: 'capture', query: '', page: 1, route: null })
  const location = { view: 'cases', query: '人工智能', page: 3, route: null }
  assert.deepEqual(parseLocation(locationSearch(location)), location)
})

test('兼容 MCP 文档深链以及旧多对象链接的最后对象', () => {
  assert.deepEqual(parseLocation('?view=documents&document=doc-1&document_claim=claim-1').route,
    { kind: 'document', id: 'doc-1', claimId: 'claim-1' })
  assert.deepEqual(parseLocation('?view=patterns&pattern=p&case=c&claim=q').route,
    { kind: 'claim', id: 'q' })
})
