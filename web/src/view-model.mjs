export function entityName(ref) {
  return ref.resolved_name?.trim() || ref.text
}

export function originalMention(ref) {
  return entityName(ref) !== ref.text ? ref.text : null
}

export function patternText(pattern) {
  return pattern.statement?.text?.trim() || pattern.name
}

export function patternNeedsDiscovery(pattern) {
  return !pattern.statement?.text?.trim()
}

export function patternSubjects(pattern) {
  const subjects = new Map()
  for (const witness of pattern.witnesses ?? []) {
    if (!witness.evidence_quote?.trim() || !witness.subject_name?.trim()) continue
    const key = witness.subject_entity_id || `${witness.subject_kind}:${witness.subject_name}`
    if (!subjects.has(key)) subjects.set(key, witness.subject_name)
  }
  return [...subjects.values()]
}

export function currentPatterns(patterns) {
  return patterns.filter(pattern => !['superseded', 'archived'].includes(pattern.status))
}

export function eventStatusLabel(status) {
  return { actual: '已发生', planned: '计划中', negated: '未发生', uncertain: '状态不明' }[status] ?? '事件状态未标注'
}

export function caseClaimGroups(item) {
  return [
    { role: 'action', label: '行动依据', ids: item.action_claim_ids },
    { role: 'context', label: '背景依据', ids: item.context_claim_ids },
    { role: 'outcome', label: '结果依据', ids: item.outcome_claim_ids },
    { role: 'counter', label: '反面证据', ids: item.counter_claim_ids },
  ].filter(group => group.ids.length > 0)
}

export function caseIncludesClaim(item, claimId) {
  return caseClaimGroups(item).some(group => group.ids.includes(claimId))
}

export function promotionCheckText(check) {
  return check.current !== null && check.required !== null
    ? `${check.label}（${check.current} / ${check.required}）`
    : check.label
}

export function promotionMissing(pattern) {
  if (pattern.status === 'needs_recompute') return '待重新计算'
  if (!pattern.promotion_checks?.length) return '请重新计算，读取晋级条件'
  const missing = pattern.promotion_checks.filter(check => !check.passed)
  if (missing.length) return missing.map(promotionCheckText).join('；')
  return pattern.status === 'active' ? '已满足' : '条件已满足，待重新计算'
}

export function originLabel(doc, docs) {
  if (!doc.origin_group_id) return '未确认'
  if (doc.origin_group_id === doc.id) return '独立来源'
  const peer = docs.find(item => item.id !== doc.id && item.origin_group_id === doc.origin_group_id)
  return peer ? `与《${peer.title}》同源` : '已确认来源'
}

export function confirmedOrigins(docs, currentId) {
  const groups = new Map()
  for (const doc of docs) {
    if (doc.id !== currentId && doc.origin_group_id && !groups.has(doc.origin_group_id)) {
      groups.set(doc.origin_group_id, { id: doc.origin_group_id, title: doc.title })
    }
  }
  return [...groups.values()]
}

export function selectDetail(routes, route) {
  const index = routes.findIndex(item => item.kind === route.kind)
  return index < 0 ? [...routes, route] : routes.map((item, i) => i === index ? route : item)
}

export function isFixtureDocument(doc) {
  return doc.source_kind === 'fixture' || doc.extraction_mode === 'fixture'
}

export function extractionModeLabel(doc) {
  if (isFixtureDocument(doc)) return '虚构演示资料 · Fixture'
  return doc.extraction_mode === 'live' ? '真实抽取 · Live' : '抽取方式未记录'
}

export function statusLabel(status) {
  return { needs_recompute: '待重新计算', disputed: '有争议' }[status] ?? status
}

export function detailLocationFromSearch(search) {
  const params = new URLSearchParams(search)
  const view = params.get('view')
  const page = ['documents', 'claims', 'cases', 'patterns'].includes(view) ? view : 'documents'
  let routes = []
  for (const [kind, id] of params) {
    if (['document', 'claim', 'case', 'pattern'].includes(kind) && id) {
      routes = selectDetail(routes, { kind, id, scrollTop: 0 })
    }
  }
  const documentClaim = params.get('document_claim')
  if (documentClaim) routes = routes.map(route => route.kind === 'document' ? { ...route, claimId: documentClaim } : route)
  return { page, routes }
}

export function detailLocationSearch(page, routes) {
  const params = new URLSearchParams({ view: page })
  for (const route of routes) {
    params.set(route.kind, route.id)
    if (route.kind === 'document' && route.claimId) params.set('document_claim', route.claimId)
  }
  return `?${params.toString()}`
}
