import { isRecord, normalizeBase, parseSource, type ApiErrorKind, type Source, type AnswerMethod } from './api'

export const HISTORY_STORAGE_KEY = 'eka-history-v1'
export const HISTORY_LIMIT = 200

export interface Msg {
  id: string
  role: 'user' | 'assistant'
  text: string
  ts: number
  grounded?: boolean
  refusal?: string | null
  sources?: Source[]
  ms?: number
  error?: boolean
  errorKind?: ApiErrorKind
  feedback?: 'up' | 'down'
  suggestedQuestions?: string[]
  scope?: string | null
  departmentScope?: string | null
  serviceError?: string | null
  modelUsed?: string | null
  answerMethod?: AnswerMethod
}

export function isConversationalReply(message: Msg): boolean {
  return !message.error && !message.serviceError && (message.answerMethod==='conversation'||message.answerMethod==='clarification') && message.grounded===false && message.refusal===null && Array.isArray(message.sources) && message.sources.length===0
}

export interface Convo {
  id: string
  title: string
  created: number
  updated: number
  messages: Msg[]
  apiBase?: string
  company?: string | null
  department?: string | null
  privateAccess?: boolean
  privateSessionId?: string
}

export const uid = (): string => globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`
const timestamp = (value: unknown, fallback = 0): number => typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 8.64e15 ? value : fallback

function normalizeMessage(value: unknown, fallbackTime: number): Msg | null {
  if (!isRecord(value) || (value.role !== 'user' && value.role !== 'assistant') || typeof value.text !== 'string') return null
  const message: Msg = {
    id: typeof value.id === 'string' && value.id ? value.id : uid(),
    role: value.role,
    text: value.text,
    ts: timestamp(value.ts, fallbackTime),
  }
  if (typeof value.grounded === 'boolean') message.grounded = value.grounded
  if (typeof value.refusal === 'string' || value.refusal === null) message.refusal = value.refusal
  if (Array.isArray(value.sources)) message.sources = value.sources.map(parseSource)
  if (typeof value.ms === 'number' && Number.isFinite(value.ms) && value.ms >= 0) message.ms = value.ms
  if (typeof value.error === 'boolean') message.error = value.error
  if (['timeout', 'network', 'http', 'invalid', 'url'].includes(String(value.errorKind))) message.errorKind = value.errorKind as ApiErrorKind
  if (value.feedback === 'up' || value.feedback === 'down') message.feedback = value.feedback
  if (Array.isArray(value.suggestedQuestions)) message.suggestedQuestions = value.suggestedQuestions.filter((entry): entry is string => typeof entry === 'string' && entry.trim().length >= 1 && entry.length <= 2000).slice(0,4)
  if (typeof value.scope === 'string' || value.scope === null) message.scope = value.scope
  if (typeof value.departmentScope === 'string' || value.departmentScope === null) message.departmentScope = value.departmentScope
  if (typeof value.serviceError === 'string' || value.serviceError === null) message.serviceError = value.serviceError
  if (typeof value.modelUsed === 'string' || value.modelUsed === null) message.modelUsed = value.modelUsed
  if (value.answerMethod==='conversation'||value.answerMethod==='clarification'||value.answerMethod==='source_excerpt') message.answerMethod=value.answerMethod
  return message
}

export function normalizeHistory(value: unknown): Convo[] {
  if (!Array.isArray(value)) return []
  const seen = new Set<string>()
  const conversations: Convo[] = []
  for (const entry of value) {
    if (!isRecord(entry) || typeof entry.id !== 'string' || !entry.id || !Array.isArray(entry.messages) || seen.has(entry.id)) continue
    const created = timestamp(entry.created)
    const messages = entry.messages.map(message => normalizeMessage(message, created)).filter((message): message is Msg => message !== null)
    if (!messages.length) continue
    const conversation: Convo = {
      id: entry.id,
      title: typeof entry.title === 'string' && entry.title.trim() ? entry.title : messages.find(message => message.role === 'user')?.text.slice(0, 80) || 'Conversation',
      created,
      updated: timestamp(entry.updated, created),
      messages,
    }
    if (typeof entry.apiBase === 'string') {
      try { conversation.apiBase = normalizeBase(entry.apiBase) } catch { /* Discard unsafe historical URL metadata. */ }
    }
    if (typeof entry.company === 'string' || entry.company === null) conversation.company = entry.company
    if (typeof entry.department === 'string' || entry.department === null) conversation.department = entry.department
    if (entry.privateAccess === true) continue
    seen.add(entry.id)
    conversations.push(conversation)
    if (conversations.length >= HISTORY_LIMIT) break
  }
  return conversations.sort((a, b) => b.updated - a.updated)
}

export function loadHistory(): Convo[] {
  try { return normalizeHistory(JSON.parse(localStorage.getItem(HISTORY_STORAGE_KEY) || '[]')) } catch { return [] }
}

export function saveHistory(list: Convo[]): boolean {
  try { localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(normalizeHistory(list.filter(entry=>!entry.privateAccess)))); return true } catch { return false }
}

export const upsert = (list: Convo[], conversation: Convo): Convo[] =>
  [conversation, ...list.filter(entry => entry.id !== conversation.id)].sort((a, b) => b.updated - a.updated).slice(0, HISTORY_LIMIT)
export const remove = (list: Convo[], id: string): Convo[] => list.filter(entry => entry.id !== id)
export function searchHistory(list: Convo[], query: string): Convo[] {
  const search = query.trim().toLocaleLowerCase()
  return search ? list.filter(entry => entry.title.toLocaleLowerCase().includes(search) || entry.messages.some(message => message.text.toLocaleLowerCase().includes(search) || message.sources?.some(source => source.document.toLocaleLowerCase().includes(search)))) : list
}
