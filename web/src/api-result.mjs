export async function collectPages(fetchPage) {
  const limit = 100
  const results = []
  for (let offset = 0; ; offset += limit) {
    const page = await fetchPage(offset, limit)
    results.push(...page)
    if (page.length < limit) return results
  }
}

export function formatApiError(detail, fallback) {
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object' && !Array.isArray(detail) && Array.isArray(detail.errors)) return formatApiError(detail.errors, fallback)
  if (Array.isArray(detail)) {
    const messages = detail.map(item => {
      if (typeof item === 'string') return item
      if (!item || typeof item !== 'object') return JSON.stringify(item)
      const message = item.message ?? item.msg
      if (typeof message !== 'string') return JSON.stringify(item)
      if (typeof item.segment_index === 'number') return `第 ${item.segment_index + 1} 段：${message}`
      if (Array.isArray(item.loc)) return `${item.loc.join('.')}：${message}`
      return message
    })
    return messages.join('；') || fallback
  }
  return detail == null ? fallback : JSON.stringify(detail)
}

export function ensureProcessSuccess(result) {
  if (Array.isArray(result.errors) && result.errors.length) {
    throw new Error(`部分分段处理失败：${formatApiError(result.errors, '请重试')}`)
  }
  return result
}
