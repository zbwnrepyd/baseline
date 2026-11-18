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

test('四类筛选随详情 URL 往返，只保留当前列表适用条件', () => {
  for (const [view, filters] of [
    ['documents', { status: 'processed', source_kind: 'text' }],
    ['claims', { document_id: 'd/1', entity_id: 'e 1', event_status: 'planned', review_state: 'needs_review' }],
    ['cases', { document_id: 'd/1', entity_id: 'e 1', review_state: 'auto' }],
    ['patterns', { entity_id: 'e 1', status: 'candidate' }],
  ]) {
    const location = { view, query: '京东', page: 3, filters, route: { kind: 'document', id: 'doc', claimId: 'claim' } }
    assert.deepEqual(parseLocation(locationSearch(location)), location)
  }
  assert.equal(parseLocation('?view=documents&entity_id=e&review_state=auto').filters, undefined)
})

test('改变条件自动回第一页，翻页和打开详情保留条件，清空回第一页', async () => {
  const { updateLibraryLocation, libraryBrowseParams } = await import('../src/navigation.mjs')
  const location = { view: 'claims', query: '发布', filters: { entity_id: 'e', event_status: 'actual' }, page: 4, route: null }
  assert.deepEqual(updateLibraryLocation(location, { query: '购物' }), { ...location, query: '购物', page: 1 })
  assert.deepEqual(updateLibraryLocation(location, { filters: { entity_id: 'other' } }), { ...location, filters: { entity_id: 'other' }, page: 1 })
  assert.deepEqual(updateLibraryLocation(location, { page: 5 }), { ...location, page: 5 })
  assert.deepEqual(libraryBrowseParams('claims', '发布', location.filters, 4), { query: '发布', entity_id: 'e', event_status: 'actual', search_mode: 'related', limit: 20, offset: 60 })
  assert.deepEqual(libraryBrowseParams('documents', '', { entity_id: 'e', source_kind: 'url' }, 1), { query: '', source_kind: 'url', limit: 20, offset: 0 })
})
