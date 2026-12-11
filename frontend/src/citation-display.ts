import type { Citation } from './types'

export function citationNumber(id: string) {
  return /^S(\d+)$/.exec(id)?.[1] ?? id
}

export function visibleReviewNotes(text: string) {
  const notes = [...new Set(text.split('\n').map((line) => line.trim().replace(/^-\s*/, '')).filter((line) =>
    line && !/^(?:(?:[A-Z]+-\d+:\s*)?(?:formatting|tense):|not provided:\s*input required from the agency\.?$)/i.test(line),
  ))]
  return notes.filter((note) =>
    !notes.some((other) => other.startsWith(note + ' ') && /[.!?]$/.test(note)),
  ).join('\n')
}


export function readableSourceUrl(source: Pick<Citation, 'url' | 'label' | 'metadata'>) {
  if (!source.url) return null
  try {
    const original = new URL(source.url)
    if (original.hostname !== 'www.ecfr.gov' && original.hostname !== 'ecfr.gov') return source.url
    const match = /^\/api\/versioner\/v1\/full\/(\d{4}-\d{2}-\d{2})\/title-(\d+)\.xml$/.exec(original.pathname)
    if (!match) return source.url
    const [, date, title] = match
    const part = original.searchParams.get('part')
    const candidate = original.searchParams.get('section') || /\b(\d+\.\d+)\b/.exec(source.metadata?.section || source.label)?.[1]
    const section = candidate && /^\d+\.\d+$/.test(candidate) ? candidate : undefined
    return `https://www.ecfr.gov/on/${date}/title-${title}${part && /^\d+$/.test(part) ? `/part-${part}` : ''}${section ? `/section-${section}` : ''}`
  } catch {
    return source.url
  }
}
