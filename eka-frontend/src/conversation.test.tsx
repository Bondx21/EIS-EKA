import React, { act, useState } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AskView } from './views/AskView'
import { AnalyticsView } from './views/AnalyticsView'
import { HistoryView } from './views/HistoryView'
import type { Convo, Msg } from './history'

const base = 'https://knowledge.example.test'
const reply: Msg = { id: 'reply', role: 'assistant', text: 'How can I help?', ts: 10, answerMethod: 'conversation', grounded: false, refusal: null, sources: [], modelUsed: null }
const conversation = (messages: Msg[] = []): Convo => ({ id: 'chat', title: 'Chat', created: 1, updated: 10, apiBase: base, messages })
const json = (body: unknown): Response => new Response(JSON.stringify(body))
let root: Root | undefined
let container: HTMLDivElement | undefined

beforeEach(() => vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true))
afterEach(async () => {
  if (root) await act(async () => root?.unmount())
  container?.remove()
  root = undefined
  container = undefined
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

function renderAnswer(message: Msg): HTMLDivElement {
  const element = document.createElement('div')
  element.innerHTML = renderToStaticMarkup(<AskView convo={conversation([message])} apiBase={base} onUpdate={() => {}} onBusyChange={() => {}} toast={() => {}} />)
  return element
}

async function renderInteractive(initial: Convo): Promise<HTMLDivElement> {
  container = document.createElement('div')
  document.body.append(container)
  root = createRoot(container)
  function Harness() {
    const [convo, setConvo] = useState(initial)
    return <AskView convo={convo} apiBase={base} onUpdate={setConvo} onBusyChange={() => {}} toast={() => {}} />
  }
  await act(async () => root?.render(<Harness />))
  return container
}

async function enterMessage(element: HTMLElement, text: string) {
  const textarea = element.querySelector('textarea') as HTMLTextAreaElement
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')?.set?.call(textarea, text)
    textarea.dispatchEvent(new Event('input', { bubbles: true }))
  })
  return textarea
}

describe('conversational answer presentation', () => {
  it.each(['conversation', 'clarification'] as const)('renders a valid %s reply with normal answer actions', answerMethod => {
    const element = renderAnswer({ ...reply, answerMethod })
    expect(element.querySelector('.message-body')?.textContent).toBe(reply.text)
    expect(element.querySelector('.evidence-status')).toBeNull()
    expect(element.querySelector('.answer-next-step')).toBeNull()
    expect(element.querySelector('.answer-technical')).toBeNull()
    expect(element.querySelector('[aria-label="Copy answer"]')).not.toBeNull()
    expect(element.querySelector('[title="Helpful"]')).not.toBeNull()
  })
  it.each([
    { refusal: 'insufficient_evidence' },
    { sources: [{ document: 'policy.pdf', page: 1, section: null, version: null, relevance: null, excerpt: 'Related evidence' }] },
    { serviceError: 'model_unavailable' },
    { sources: undefined },
  ])('preserves evidence guidance for inconsistent conversational metadata', invalid => {
    const element = renderAnswer({ ...reply, ...invalid })
    expect(element.querySelector('.evidence-status')).not.toBeNull()
    expect(element.querySelector('.answer-next-step')).not.toBeNull()
    expect(element.querySelector('.answer-technical')).not.toBeNull()
  })
  it('retains request failure and retry guidance despite a conversational marker', () => {
    const element = renderAnswer({ ...reply, error: true, errorKind: 'network' })
    expect(element.textContent).toContain('Request failed')
    expect(element.textContent).toContain('Retry this question')
  })
})

describe('short messages and follow-up context', () => {
  it('submits a one-character message and displays the actual conversational reply', async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => Promise.resolve(json(url.endsWith('/api/chat') ? { answer: 'How can I help?', answer_method: 'conversation', grounded: false, refusal_reason: null, sources: [], model_used: null } : [])))
    vi.stubGlobal('fetch', fetchMock)
    const element = await renderInteractive(conversation())
    const send = element.querySelector('.composer-send') as HTMLButtonElement
    expect(send.disabled).toBe(true)
    await enterMessage(element, ' y ')
    expect(send.disabled).toBe(false)
    await act(async () => send.click())
    const chat = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/api/chat'))
    expect(JSON.parse(chat?.[1].body).question).toBe('y')
    expect(element.querySelector('.message-assistant .message-body')?.textContent).toBe('How can I help?')
    expect(element.querySelector('.evidence-status')).toBeNull()
    expect(element.querySelector('.answer-next-step')).toBeNull()
  })
  it('keeps blank messages disabled and rejects an empty Enter submission locally', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json([]))
    vi.stubGlobal('fetch', fetchMock)
    const element = await renderInteractive(conversation())
    const textarea = await enterMessage(element, '  \n ')
    expect((element.querySelector('.composer-send') as HTMLButtonElement).disabled).toBe(true)
    await act(async () => textarea.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })))
    expect(element.querySelector('#composer-validation')?.textContent).toContain('between 1 and 2,000 characters')
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('/api/chat'))).toBe(false)
  })
  it('sends the last six prior user messages, trims their bounds, and excludes all assistant text', async () => {
    const messages: Msg[] = Array.from({ length: 9 }, (_, index) => [
      { id: `user-${index}`, role: 'user' as const, text: `Prior question ${index} ${'x'.repeat(1200)}`, ts: index + 1 },
      { ...reply, id: `assistant-${index}`, text: `Assistant context ${index}` },
    ]).flat()
    const fetchMock = vi.fn().mockImplementation((url: string) => Promise.resolve(json(url.endsWith('/api/chat') ? { answer: 'A factual response', grounded: true, refusal_reason: null, sources: [] } : [])))
    vi.stubGlobal('fetch', fetchMock)
    const element = await renderInteractive(conversation(messages))
    await enterMessage(element, 'Tell me more')
    await act(async () => (element.querySelector('.composer-send') as HTMLButtonElement).click())
    const chat = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/api/chat'))
    const body = JSON.parse(chat?.[1].body)
    expect(body.history).toEqual(messages.filter(message => message.role === 'user').slice(-6).map(message => ({ question: message.text.slice(0, 1000) })))
    expect(JSON.stringify(body)).not.toContain('Assistant context')
    expect(body.question).toBe('Tell me more')
    expect(element.querySelectorAll('.evidence-status')).toHaveLength(1)
  })
})

describe('factual answer analytics', () => {
  it('counts completed conversational replies in history without factual warning badges', () => {
    const social: Msg[] = [reply, { ...reply, id: 'clarification', answerMethod: 'clarification' }]
    const mixed: Msg[] = [...social, { ...reply, id: 'grounded', answerMethod: undefined, grounded: true }, { ...reply, id: 'refused', refusal: 'insufficient_evidence' }]
    const element = document.createElement('div')
    element.innerHTML = renderToStaticMarkup(<HistoryView history={[conversation(mixed), { ...conversation(social), id: 'social' }]} onReopen={() => {}} onDelete={() => {}} onClear={() => {}} />)
    const cards = element.querySelectorAll('.history-card')
    expect(cards[0].querySelector('.history-meta')?.textContent).toContain('4 answers')
    expect([...cards[0].querySelectorAll('.badge')].map(node => node.textContent)).toEqual(['1 grounded', '1 not grounded'])
    expect(cards[1].querySelector('.history-meta')?.textContent).toContain('2 answers')
    expect(cards[1].querySelector('.badge')).toBeNull()
    expect(cards[1].querySelector('.history-preview')?.textContent).toBe(reply.text)
  })
  it('excludes social and clarification replies from factual counts, grounding, and response times', () => {
    const messages: Msg[] = [
      { ...reply, ms: 100_000 },
      { ...reply, id: 'clarification', answerMethod: 'clarification', ms: 100_000 },
      { ...reply, id: 'grounded', answerMethod: undefined, grounded: true, ms: 4000 },
      { ...reply, id: 'refused', refusal: 'insufficient_evidence', ms: 8000 },
    ]
    const element = document.createElement('div')
    element.innerHTML = renderToStaticMarkup(<AnalyticsView health={{ state: 'idle' }} history={[conversation(messages)]} refresh={() => {}} />)
    const metric = (label: string) => [...element.querySelectorAll('.metric')].find(node => node.querySelector('.metric-label')?.textContent === label)?.querySelector('.metric-value')?.textContent
    expect(metric('Completed answers')).toBe('2')
    expect(metric('Grounded / not grounded')).toBe('1 / 1')
    expect(metric('Average response time')).toBe('6.0 s')
    expect(element.querySelector('.grounding-bar')?.getAttribute('aria-label')).toBe('1 grounded answers and 1 not grounded answers')
  })
})
