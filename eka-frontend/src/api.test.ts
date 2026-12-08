import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { lexicalSearchNote } from './knowledge'
import { API_STORAGE_KEY, ApiError, DEFAULT_API, askQuestion, fetchDocumentList, fetchHealth, getBase, normalizeBase, parseChat, parseHealth, resetBase, setBase } from './api'

const health = { status: 'ok', documents: 2, indexed_sections: 10, embedding_model: 'embedding', generation_model: 'generation' }
const answer = { answer: 'An answer returned by the test API [S1].', grounded: false, refusal_reason: 'insufficient_evidence', sources: [{ document: 'procedure.pdf', page: 2, section: null, version: null, relevance: 0.6, excerpt: null }] }
const json = (body: unknown, status = 200): Response => new Response(JSON.stringify(body), { status })

beforeEach(() => localStorage.clear())
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); vi.useRealTimers() })

describe('API configuration', () => {
  it('preserves the existing public URL and storage key', () => {
    expect(getBase()).toBe(DEFAULT_API)
    expect(setBase(' https://example.com/proxy/// ')).toBe(true)
    expect(localStorage.getItem(API_STORAGE_KEY)).toBe('https://example.com/proxy')
    expect(getBase()).toBe('https://example.com/proxy')
    expect(resetBase()).toBe(true)
    expect(getBase()).toBe(DEFAULT_API)
  })
  it.each([
    ['http://localhost:8123', true],
    ['https://127.0.0.1:8123', true],
    ['http://[::1]:8123', true],
    ['https://dashboard.example.test', false],
    ['file:///local/eka', false],
  ])('uses a local launcher at %s only when the page identifies itself', (address, supported) => {
    const location = new URL(address as string)
    vi.stubGlobal('window', { location })
    expect(getBase()).toBe(DEFAULT_API)
    const marker = document.createElement('meta')
    marker.name = 'eka-api'
    marker.content = 'same-origin'
    document.head.append(marker)
    try {
      const expected = supported ? location.origin : DEFAULT_API
      expect(getBase()).toBe(expected)
      setBase('https://saved.example.test')
      expect(getBase()).toBe('https://saved.example.test')
      resetBase()
      expect(getBase()).toBe(expected)
    } finally { marker.remove() }
  })
  it.each(['file:///local', 'javascript:alert(1)', 'https://user:password@example.com', 'https://example.com?credential=example', 'https://example.com/#private', 'not a url'])('rejects unsafe base input %s', value => {
    expect(() => normalizeBase(value)).toThrow(ApiError)
    expect(() => setBase(value)).toThrow(ApiError)
    expect(localStorage.getItem(API_STORAGE_KEY)).toBeNull()
  })
  it('falls back from corrupt configuration without surfacing the stored value', () => {
    localStorage.setItem(API_STORAGE_KEY, 'broken')
    expect(getBase()).toBe(DEFAULT_API)
  })
  it('reports blocked browser storage rather than falsely claiming success', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('blocked') })
    expect(setBase('https://example.com')).toBe(false)
  })
})

describe('response validation', () => {
  it('preserves the actual grounding and refusal flags', () => {
    expect(parseChat(answer)).toMatchObject({ grounded: false, refusal_reason: 'insufficient_evidence' })
  })
  it('normalizes null source fields and preserves array position for citation mapping', () => {
    const parsed = parseChat({ answer: 'Answer [S2]', grounded: true, sources: [null, { document: 'actual.pdf', page: null, relevance: NaN }] })
    expect(parsed.sources).toHaveLength(2)
    expect(parsed.sources[0].document).toBe('Document not reported')
    expect(parsed.sources[1]).toMatchObject({ document: 'actual.pdf', page: null, relevance: null, excerpt: null })
  })
  it('handles absent or null sources without inventing passages', () => {
    expect(parseChat({ answer: 'No passages', grounded: false, sources: null }).sources).toEqual([])
  })
  it.each(['conversation', 'clarification'])('preserves explicit %s metadata and a truthful null model', answer_method => {
    expect(parseChat({ answer: 'How can I help?', answer_method, grounded: false, refusal_reason: null, sources: [], model_used: null })).toMatchObject({ answer_method, grounded: false, refusal_reason: null, sources: [], model_used: null })
  })
  it.each([
    { sources: null },
    { sources: undefined },
    { refusal_reason: undefined },
    { refusal_reason: '' },
    { refusal_reason: 'generation_error' },
    { grounded: true },
    { sources: answer.sources },
    { service_error: 'model_unavailable' },
  ])('does not turn incomplete or conflicting metadata into a conversational reply', invalid => {
    expect(parseChat({ answer: 'Reply', answer_method: 'conversation', grounded: false, refusal_reason: null, sources: [], ...invalid }).answer_method).toBeUndefined()
  })
  it('keeps actual source-excerpt answers and only valid follow-up messages', () => {
    const parsed = parseChat({ ...answer, answer_method: 'source_excerpt', suggested_questions: ['y', ' y ', '', ' ', 'x'.repeat(2001), 'Tell me more'] })
    expect(parsed.answer_method).toBe('source_excerpt')
    expect(parsed.suggested_questions).toEqual(['y', 'Tell me more'])
  })
  it.each([{ answer: null, grounded: true }, { answer: '', grounded: false }, { answer: 'text', grounded: 'true' }, { answer: 'text', grounded: true, sources: {} }])('rejects invalid chat data', body => {
    expect(() => parseChat(body)).toThrow(ApiError)
  })
  it('does not invent zero health counts for missing or malformed data', () => {
    expect(parseHealth(health)).toEqual(health)
    expect(() => parseHealth({ status: 'ok' })).toThrow(ApiError)
    expect(() => parseHealth({ ...health, documents: null })).toThrow(ApiError)
    expect(() => parseHealth({ ...health, indexed_sections: -1 })).toThrow(ApiError)
    expect(() => parseHealth({ ...health, documents: 1.5 })).toThrow(ApiError)
  })
  it('shows searchable documents independently of their semantic index', () => {
    const lexical = { ...health, documents: 0, indexed_sections: 0, retrieval_mode: 'lexical', searchable_documents: 4, searchable_sections: 96 }
    const result = parseHealth({ ...lexical, embedding_status: 'not_configured' })
    expect(result).toMatchObject({ documents: 0, indexed_sections: 0, searchable_documents: 4, searchable_sections: 96 })
    expect(lexicalSearchNote(result)).toBe('Keyword search is available. Semantic indexing is not configured.')
    expect(lexicalSearchNote(parseHealth({ ...lexical, embedding_status: 'pending' }))).toBe('Keyword search is available. Semantic indexing is pending.')
    expect(lexicalSearchNote(parseHealth({ ...lexical, status: 'index_pending' }))).toBe('Keyword search is available. Semantic indexing is pending.')
    expect(lexicalSearchNote(parseHealth({ ...lexical, searchable_sections: 0 }))).toBeUndefined()
    expect(lexicalSearchNote(parseHealth(health))).toBeUndefined()
  })
})

describe('real request contract and failures', () => {
  it('POSTs the backend contract and never infers grounding from citations', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(answer))
    vi.stubGlobal('fetch', fetchMock)
    const result = await askQuestion('  What is the procedure?  ', null, 5, 'https://example.com')
    expect(result.grounded).toBe(false)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('https://example.com/api/chat')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ question: 'What is the procedure?', top_k: 5, department: null })
    expect(init.credentials).toBe('omit')
    expect(init.headers).not.toHaveProperty('X-Admin-Key')
  })
  it('health is GET and avoids unnecessary content-type preflight', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(health))
    vi.stubGlobal('fetch', fetchMock)
    expect(await fetchHealth('https://example.com')).toEqual(health)
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: 'GET', headers: { Accept: 'application/json' } })
    expect(fetchMock.mock.calls[0][1].headers).not.toHaveProperty('Content-Type')
  })
  it('rejects invalid question bounds without calling the network', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    await expect(askQuestion(' \n\t ')).rejects.toMatchObject({ kind: 'invalid' })
    await expect(askQuestion('x'.repeat(2001))).rejects.toMatchObject({ kind: 'invalid' })
    await expect(askQuestion('valid question', null, 11)).rejects.toMatchObject({ kind: 'invalid' })
    expect(fetchMock).not.toHaveBeenCalled()
  })
  it.each(['y', 'Hi', 'x'.repeat(2000)])('accepts trimmed messages within the current bounds', async question => {
    const fetchMock = vi.fn().mockResolvedValue(json(answer))
    vi.stubGlobal('fetch', fetchMock)
    await askQuestion(` ${question} `)
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).question).toBe(question)
  })
  it('explains network/CORS failures without claiming to distinguish them', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(fetchHealth()).rejects.toMatchObject({ kind: 'network', message: expect.stringContaining('CORS') })
  })
  it('reports HTTP server failures without echoing potentially sensitive response bodies', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('private server detail', { status: 503 })))
    await expect(fetchHealth()).rejects.toMatchObject({ kind: 'http', status: 503, message: expect.stringContaining('HTTP 503') })
  })
  it('reports invalid JSON separately', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>proxy error</html>')))
    await expect(fetchHealth()).rejects.toMatchObject({ kind: 'invalid', message: expect.stringContaining('invalid JSON') })
  })
  it('times out a stalled request and aborts fetch', async () => {
    vi.useFakeTimers()
    const fetchMock = vi.fn().mockImplementation(() => new Promise(() => {}))
    vi.stubGlobal('fetch', fetchMock)
    const request = fetchHealth('https://example.com', { timeoutMs: 50 })
    const assertion = expect(request).rejects.toMatchObject({ kind: 'timeout' })
    await vi.advanceTimersByTimeAsync(50)
    await assertion
    expect(fetchMock.mock.calls[0][1].signal.aborted).toBe(true)
  })
  it('keeps the timeout active while the response body is stalled', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, text: () => new Promise(() => {}) }))
    const request = fetchHealth('https://example.com', { timeoutMs: 50 })
    const assertion = expect(request).rejects.toMatchObject({ kind: 'timeout' })
    await vi.advanceTimersByTimeAsync(50)
    await assertion
  })
  it('supports cancellation and cleans up the timer', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => new Promise(() => {})))
    const controller = new AbortController()
    const request = fetchHealth('https://example.com', { signal: controller.signal })
    const assertion = expect(request).rejects.toMatchObject({ kind: 'network', message: expect.stringContaining('canceled') })
    controller.abort()
    await assertion
    expect(vi.getTimerCount()).toBe(0)
  })
})

describe('optional document-list capability detection', () => {
  it.each([404, 405, 501])('reports HTTP %s as unavailable without inventing documents', async status => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status })))
    expect(await fetchDocumentList('https://example.com')).toMatchObject({ available: false, documents: [], reason: expect.stringContaining('not available') })
  })
  it('uses only real returned document-name strings and deduplicates names', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(['procedure.pdf', ' safety.pdf ', 'procedure.pdf']))
    vi.stubGlobal('fetch', fetchMock)
    expect(await fetchDocumentList('https://example.com')).toEqual({ available: true, documents: ['procedure.pdf', 'safety.pdf'] })
    expect(fetchMock.mock.calls[0][0]).toBe('https://example.com/api/documents')
    expect(fetchMock.mock.calls[0][1].method).toBe('GET')
    expect(fetchMock.mock.calls[0][1].headers).not.toHaveProperty('X-Admin-Key')
  })
  it('supports an actual documents array containing name or document fields', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({ documents: [{ document: 'operations.pdf' }, { name: 'inventory.pdf' }] })))
    expect(await fetchDocumentList()).toEqual({ available: true, documents: ['operations.pdf', 'inventory.pdf'] })
  })
  it('accepts a genuinely empty successful list as an available capability', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({ documents: [] })))
    expect(await fetchDocumentList()).toEqual({ available: true, documents: [] })
  })
  it.each([null, {}, { documents: null }, [''], [null], [{ title: 'not a supported name field' }]])('rejects unsupported successful response schemas', async body => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json(body)))
    await expect(fetchDocumentList()).rejects.toMatchObject({ kind: 'invalid' })
  })
  it('does not mistake permission failures for an absent endpoint', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 403 })))
    await expect(fetchDocumentList()).rejects.toMatchObject({ kind: 'http', status: 403 })
  })
  it('does not mistake network failures for an absent endpoint', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(fetchDocumentList()).rejects.toMatchObject({ kind: 'network' })
  })
})
