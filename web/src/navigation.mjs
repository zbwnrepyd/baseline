const views = ['documents', 'claims', 'cases', 'patterns']
const kinds = ['document', 'claim', 'case', 'pattern']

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
  return { view, query: params.get('q') || '', page, route }
}

export function locationSearch(location) {
  const params = new URLSearchParams({ view: location.view })
  if (location.query) params.set('q', location.query)
  if (location.page > 1) params.set('page', String(location.page))
  if (location.route) {
    params.set(location.route.kind, location.route.id)
    if (location.route.kind === 'document' && location.route.claimId) params.set('document_claim', location.route.claimId)
  }
  return `?${params}`
}
