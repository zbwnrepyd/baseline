const views = ['documents', 'claims', 'cases', 'patterns']
const kinds = ['document', 'claim', 'case', 'pattern']
const filterKeys = {
  documents: ['status', 'source_kind', 'collection_day', 'document_page'],
  claims: ['document_id', 'entity_id', 'search_mode'],
  cases: ['added_day', 'case_page', 'case_sort', 'search_mode'],
  patterns: ['entity_id', 'status', 'pattern_view', 'discovery_run'],
}

function filtersFor(view, filters = {}) {
  return Object.fromEntries((filterKeys[view] ?? []).filter(key => filters[key]).map(key => [key, filters[key]]))
}

export function libraryBrowseParams(view, query, filters, page) {
  const selected = filtersFor(view, filters)
  delete selected.document_page
  delete selected.case_page
  delete selected.case_sort
  delete selected.pattern_view
  delete selected.discovery_run
  if ((view === 'claims' || view === 'cases') && query.trim()) selected.search_mode = filters?.search_mode === 'keyword' ? 'keyword' : 'related'
  else delete selected.search_mode
  return { query, ...selected, limit: 20, offset: (page - 1) * 20 }
}

export function updateLibraryLocation(location, patch) {
  const dayPosition = {
    documents: { conditions: ['status', 'source_kind'], day: 'collection_day', page: 'document_page' },
    cases: { conditions: ['case_sort', 'search_mode'], day: 'added_day', page: 'case_page' },
  }[location.view]
  const dayPositionOnly = dayPosition && !('query' in patch) && 'filters' in patch
    && dayPosition.conditions.every(key => (patch.filters?.[key] || '') === (location.filters?.[key] || ''))
  const runSelectionOnly = location.view === 'patterns' && !('query' in patch) && 'filters' in patch
    && ['status', 'entity_id', 'pattern_view'].every(key => (patch.filters?.[key] || '') === (location.filters?.[key] || ''))
  const changed = 'query' in patch || ('filters' in patch && !dayPositionOnly && !runSelectionOnly)
  const next = { ...location, ...patch, page: changed ? 1 : patch.page ?? location.page, route: null }
  if (dayPosition && (changed || 'page' in patch) && next.filters) {
    next.filters = { ...next.filters }
    delete next.filters[dayPosition.day]
    delete next.filters[dayPosition.page]
  }
  if (location.view === 'patterns' && 'page' in patch && next.filters) {
    next.filters = { ...next.filters }
    delete next.filters.discovery_run
  }
  return next
}

export function parseLocation(search) {
  const params = new URLSearchParams(search)
  const requested = params.get('view')
  const view = views.includes(requested) ? requested : 'capture'
  const pageValue = Number(params.get('page'))
  const page = Number.isSafeInteger(pageValue) && pageValue > 0 ? pageValue : 1
  let route = null
  for (const [kind, id] of params) {
    if (kinds.includes(kind) && id) route = { kind, id }
  }
  if (route?.kind === 'document' && params.get('document_claim')) route.claimId = params.get('document_claim')
  const filters = filtersFor(view, Object.fromEntries(params))
  return { view, query: params.get('q') || '', page, route, ...(Object.keys(filters).length ? { filters } : {}) }
}

export function locationSearch(location) {
  const params = new URLSearchParams({ view: location.view })
  if (location.query) params.set('q', location.query)
  for (const [key, value] of Object.entries(filtersFor(location.view, location.filters))) params.set(key, value)
  if (location.page > 1) params.set('page', String(location.page))
  if (location.route) {
    params.set(location.route.kind, location.route.id)
    if (location.route.kind === 'document' && location.route.claimId) params.set('document_claim', location.route.claimId)
  }
  return `?${params}`
}
