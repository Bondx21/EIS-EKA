import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { HISTORY_LIMIT, HISTORY_STORAGE_KEY, isConversationalReply, loadHistory, normalizeHistory, remove, saveHistory, searchHistory, upsert, type Convo, type Msg } from './history'

const convo = (id = 'one', updated = 10): Convo => ({ id, title: 'Machine breakdown', created: 1, updated, apiBase: 'https://example.com', messages: [{ id: `u-${id}`, role: 'user', text: 'What should operators do?', ts: 1 }, { id: `a-${id}`, role: 'assistant', text: 'A real saved reply', ts: 10, grounded: false, refusal: 'insufficient_evidence', sources: [{ document: 'maintenance.pdf', page: null, section: null, version: null, relevance: null, excerpt: null }], ms: 1500, feedback: 'up' }] })

beforeEach(() => localStorage.clear())
afterEach(() => vi.restoreAllMocks())

describe('browser-local history persistence', () => {
  it('round-trips the existing storage schema and grounding provenance', () => {
    expect(saveHistory([convo()])).toBe(true)
    expect(localStorage.getItem(HISTORY_STORAGE_KEY)).not.toBeNull()
    expect(loadHistory()).toEqual([convo()])
  })
  it.each(['conversation', 'clarification', 'source_excerpt'] as const)('round-trips %s answer provenance without changing null model metadata', answerMethod => {
    const entry: Convo = { ...convo(), messages: [{ id: 'reply', role: 'assistant', text: 'A stored reply', ts: 10, grounded: false, refusal: null, sources: [], modelUsed: null, answerMethod, suggestedQuestions: ['y'] }] }
    expect(saveHistory([entry])).toBe(true)
    expect(loadHistory()).toEqual([entry])
  })
  it('tolerates corrupt JSON and non-array root values', () => {
    localStorage.setItem(HISTORY_STORAGE_KEY, '{broken')
    expect(loadHistory()).toEqual([])
    localStorage.setItem(HISTORY_STORAGE_KEY, 'null')
    expect(loadHistory()).toEqual([])
  })
  it('normalizes malformed nested data without shifting source positions', () => {
    const loaded = normalizeHistory([null, {}, { id: 'partial', title: null, created: null, updated: Infinity, messages: [null, { role: 'user', text: 'Question', ts: null }, { role: 'assistant', text: 'Answer', grounded: 'true', sources: [null, { document: 'actual.pdf' }], ms: NaN }] }])
    expect(loaded).toHaveLength(1)
    expect(loaded[0].title).toBe('Question')
    expect(loaded[0].messages).toHaveLength(2)
    expect(loaded[0].messages[1].grounded).toBeUndefined()
    expect(loaded[0].messages[1].sources).toHaveLength(2)
    expect(loaded[0].messages[1].sources?.[1].document).toBe('actual.pdf')
    expect(loaded[0].messages[1].ms).toBeUndefined()
    expect(Number.isFinite(loaded[0].updated)).toBe(true)
  })
  it('supports existing history that predates API provenance', () => {
    const legacy = { ...convo(), apiBase: undefined }
    expect(normalizeHistory([legacy])[0].messages[1].grounded).toBe(false)
    expect(normalizeHistory([legacy])[0].apiBase).toBeUndefined()
  })
  it('discards unsafe URL metadata from historical entries', () => {
    expect(normalizeHistory([{ ...convo(), apiBase: 'https://example.com/?private=value' }])[0].apiBase).toBeUndefined()
  })
  it('reports blocked or full storage and still tolerates blocked reads', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('full') })
    expect(saveHistory([convo()])).toBe(false)
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new DOMException('blocked') })
    expect(loadHistory()).toEqual([])
  })
  it('caps browser history and removes duplicate IDs', () => {
    const many = Array.from({ length: HISTORY_LIMIT + 20 }, (_, index) => convo(String(index), index))
    expect(upsert(many, convo('latest', 500))).toHaveLength(HISTORY_LIMIT)
    expect(normalizeHistory([convo(), convo()])).toHaveLength(1)
  })
})

describe('conversational reply provenance', () => {
  const reply: Msg = { id: 'reply', role: 'assistant', text: 'How can I help?', ts: 10, answerMethod: 'conversation', grounded: false, refusal: null, sources: [] }
  it.each(['conversation', 'clarification'] as const)('recognizes the explicit %s response contract', answerMethod => {
    expect(isConversationalReply({ ...reply, answerMethod })).toBe(true)
  })
  it.each([
    { answerMethod: 'source_excerpt' as const },
    { answerMethod: undefined },
    { grounded: true },
    { grounded: undefined },
    { refusal: undefined },
    { refusal: 'insufficient_evidence' },
    { sources: undefined },
    { sources: convo().messages[1].sources },
    { error: true },
    { serviceError: 'quota_exhausted' },
  ])('retains evidence or failure guidance for conflicting metadata', invalid => {
    expect(isConversationalReply({ ...reply, ...invalid })).toBe(false)
  })
})

describe('history operations', () => {
  it('upserts one conversation and orders by most recently updated', () => {
    const list = upsert([convo('one', 1), convo('two', 2)], convo('one', 3))
    expect(list.map(entry => entry.id)).toEqual(['one', 'two'])
  })
  it('searches title, question, answer, and real source names', () => {
    const list = [convo()]
    for (const query of [' BREAKDOWN ', 'operators', 'saved reply', 'maintenance.pdf']) expect(searchHistory(list, query)).toEqual(list)
    expect(searchHistory(list, 'unmatched')).toEqual([])
    expect(searchHistory(list, '')).toEqual(list)
  })
  it('deletes only the selected local conversation', () => {
    expect(remove([convo('one'), convo('two')], 'one').map(entry => entry.id)).toEqual(['two'])
  })
})
