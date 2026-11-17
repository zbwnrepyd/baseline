export function singleUrl(text) {
  const value = text.trim()
  if (!value || /\s/.test(value)) return null
  try {
    const url = new URL(value)
    return url.protocol === 'http:' || url.protocol === 'https:' ? value : null
  } catch {
    return null
  }
}

export function captureInput(draft) {
  if (!draft.text.trim()) return null
  const url = singleUrl(draft.text)
  if (url && !draft.forceText) return { kind: 'url', url }
  return {
    kind: 'text',
    text: draft.text,
    ...(draft.title.trim() ? { title: draft.title.trim() } : {}),
    ...(draft.sourceUrl.trim() ? { source_url: draft.sourceUrl.trim() } : {}),
  }
}

export function sameDraft(a, b) {
  return a.text === b.text && a.title === b.title && a.sourceUrl === b.sourceUrl && a.forceText === b.forceText
}
