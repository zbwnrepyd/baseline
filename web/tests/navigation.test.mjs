import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseLocation, locationSearch, libraryBrowseParams, updateLibraryLocation } from '../src/navigation.mjs'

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
    ['claims', { document_id: 'd/1', entity_id: 'e 1', search_mode: 'keyword' }],
    ['cases', { added_day: '2026-11-18', case_page: '2', case_sort: 'oldest' }],
    ['patterns', { entity_id: 'e 1', status: 'candidate' }],
  ]) {
    const location = { view, query: '京东', page: 3, filters, route: { kind: 'document', id: 'doc', claimId: 'claim' } }
    assert.deepEqual(parseLocation(locationSearch(location)), location)
  }
  assert.equal(parseLocation('?view=documents&entity_id=e&review_state=auto').filters, undefined)
})

test('案例日内请求只提交该日和搜索条件', () => {
  const { filters } = parseLocation('?view=cases&added_day=2026-11-18&case_sort=oldest&case_page=2&review_state=auto&entity_id=e&document_id=d')
  assert.deepEqual(filters, { added_day: '2026-11-18', case_sort: 'oldest', case_page: '2' })
  assert.deepEqual(libraryBrowseParams('cases', '发布', filters, 2), {
    query: '发布', added_day: '2026-11-18', search_mode: 'related', limit: 20, offset: 20,
  })
})

test('案例日期目录与日内各自分页，切换排序后从新顺序首页开始', () => {
  const location = parseLocation('?view=cases&page=4&added_day=2026-11-18&case_page=2')
  const picked = updateLibraryLocation(location, { filters: { added_day: 'undated' } })
  assert.equal(picked.page, 4)
  assert.deepEqual(picked.filters, { added_day: 'undated' })
  assert.deepEqual(updateLibraryLocation(location, { page: 5 }).filters, {})
  const sorted = updateLibraryLocation(location, { filters: { ...location.filters, case_sort: 'oldest' } })
  assert.equal(sorted.page, 1)
  assert.deepEqual(sorted.filters, { case_sort: 'oldest' })
})

test('改变条件自动回第一页，翻页和打开详情保留条件，清空回第一页', async () => {
  const { updateLibraryLocation, libraryBrowseParams } = await import('../src/navigation.mjs')
  const location = { view: 'claims', query: '发布', filters: { entity_id: 'e', document_id: 'd' }, page: 4, route: null }
  assert.deepEqual(updateLibraryLocation(location, { query: '购物' }), { ...location, query: '购物', page: 1 })
  assert.deepEqual(updateLibraryLocation(location, { filters: { entity_id: 'other' } }), { ...location, filters: { entity_id: 'other' }, page: 1 })
  assert.deepEqual(updateLibraryLocation(location, { page: 5 }), { ...location, page: 5 })
  assert.deepEqual(libraryBrowseParams('claims', '发布', location.filters, 4), { query: '发布', entity_id: 'e', document_id: 'd', search_mode: 'related', limit: 20, offset: 60 })
  assert.deepEqual(libraryBrowseParams('documents', '', { entity_id: 'e', source_kind: 'url' }, 1), { query: '', source_kind: 'url', limit: 20, offset: 0 })
})
