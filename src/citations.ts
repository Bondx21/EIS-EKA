import type { Source } from './api'

export type Part = { text: string } | { cite: string; index: number }

/** Citation navigation never asserts grounding. Only canonical IDs in the returned source array are linked. */
export function splitCitations(answer: string | null | undefined, sources: Source[] | null | undefined): Part[] {
  const text = typeof answer === 'string' ? answer : ''
  const count = Array.isArray(sources) ? sources.length : 0
  const parts: Part[] = []
  let last = 0
  for (const match of text.matchAll(/\[S([1-9]\d*)\]/g)) {
    const n = Number(match[1])
    if (!Number.isSafeInteger(n) || n > count) continue
    const at = match.index ?? 0
    if (at > last) parts.push({ text: text.slice(last, at) })
    parts.push({ cite: `S${n}`, index: n - 1 })
    last = at + match[0].length
  }
  if (last < text.length) parts.push({ text: text.slice(last) })
  return parts
}
