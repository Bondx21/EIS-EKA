import { describe, expect, it } from 'vitest'
import type { Source } from './api'
import { splitCitations } from './citations'

const sources: Source[] = [1, 2].map(n => ({ document: `doc${n}.pdf`, page: n, section: null, version: null, relevance: null, excerpt: null }))

describe('citation mapping', () => {
  it('maps only returned source positions in their exact order', () => {
    expect(splitCitations('First [S2], then [S1].', sources)).toEqual([{ text: 'First ' }, { cite: 'S2', index: 1 }, { text: ', then ' }, { cite: 'S1', index: 0 }, { text: '.' }])
  })
  it('preserves invalid and out-of-range IDs as original plain text', () => {
    const text = '[S0] [S01] [S3] [S99999999999999999] [s1] [S-1] then [S2]'
    expect(splitCitations(text, sources)).toEqual([{ text: '[S0] [S01] [S3] [S99999999999999999] [s1] [S-1] then ' }, { cite: 'S2', index: 1 }])
  })
  it('does not link citation-looking text without returned sources', () => {
    expect(splitCitations('Claim [S1]', [])).toEqual([{ text: 'Claim [S1]' }])
  })
  it('handles null and empty fields safely', () => {
    expect(splitCitations(null, null)).toEqual([])
    expect(splitCitations('', sources)).toEqual([])
  })
  it('maps repeated citations independently', () => {
    expect(splitCitations('[S1][S1]', sources)).toEqual([{ cite: 'S1', index: 0 }, { cite: 'S1', index: 0 }])
  })
})
