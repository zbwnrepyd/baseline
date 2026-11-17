export function evidenceRange(text, evidence) {
  const quote = evidence?.quote
  if (!quote) return null
  const { start, end } = evidence
  if (start != null || end != null) {
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end <= start) return null
    const points = Array.from(text)
    if (end > points.length || points.slice(start, end).join('') !== quote) return null
    return { start: points.slice(0, start).join('').length, end: points.slice(0, end).join('').length }
  }
  const index = text.indexOf(quote)
  if (index < 0 || text.indexOf(quote, index + 1) !== -1) return null
  return { start: index, end: index + quote.length }
}

export function shouldRefreshDocument(previous, current) {
  return previous === 'running' && (current === 'succeeded' || current === 'failed')
}
