export const DEFAULT_API = 'https://eis-knowledge-proxy.akhandbharat080.workers.dev'
export const API_STORAGE_KEY = 'eka-api-url'
export const REQUEST_TIMEOUT_MS = 120_000

export interface Source {
  document: string
  page: number | null
  section: string | null
  version: string | null
  relevance: number | null
  excerpt: string | null
  title?: string | null
  company?: string | null
  source_url?: string | null
  published_at?: string | null
  corpus_type?: string | null
  department_ids?: string[]
  visibility?: 'public' | 'private'
}

export type AnswerMethod = 'conversation' | 'clarification' | 'source_excerpt'
export interface ChatResponse {
  answer: string
  grounded: boolean
  refusal_reason: string | null
  sources: Source[]
  suggested_questions?: string[]
  scope?: string | null
  department_scope?: string | null
  service_error?: string | null
  model_used?: string | null
  answer_method?: AnswerMethod
}

export interface Health {
  status: string
  indexed_sections: number
  documents: number
  embedding_model: string
  generation_model: string
  retrieval_mode?: 'hybrid' | 'lexical' | 'unavailable'
  embedding_status?: 'ready' | 'pending' | 'not_configured'
  searchable_sections?: number
  searchable_documents?: number
}

export type ApiErrorKind = 'timeout' | 'network' | 'http' | 'invalid' | 'url'
export class ApiError extends Error {
  constructor(public kind: ApiErrorKind, message: string, public status?: number) {
    super(message)
    this.name = 'ApiError'
  }
}

/** Configuration contains a public origin/path only. Credentials and token-bearing URLs are rejected. */
export function normalizeBase(value: string): string {
  let url: URL
  try { url = new URL(value.trim()) } catch {
    throw new ApiError('url', 'Enter a complete HTTP or HTTPS API base URL.')
  }
  if (!['http:', 'https:'].includes(url.protocol) || !url.hostname) {
    throw new ApiError('url', 'The API base URL must use HTTP or HTTPS.')
  }
  if (url.username || url.password || url.search || url.hash) {
    throw new ApiError('url', 'Use a public API base URL without credentials, query parameters, or a fragment. Never enter a key or token.')
  }
  return url.href.replace(/\/+$/, '')
}

export const environmentBase = (): string => {
  try {
    const location = globalThis.window?.location
    if (location && ['http:', 'https:'].includes(location.protocol)
      && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
      && document.head.querySelector('meta[name="eka-api"][content="same-origin"]')) {
      return location.origin
    }
    const value = import.meta.env.VITE_API_BASE_URL
    return typeof value === 'string' && value.trim() ? normalizeBase(value) : DEFAULT_API
  } catch { return DEFAULT_API }
}

export function getBase(): string {
  try {
    const stored = localStorage.getItem(API_STORAGE_KEY)
    return stored ? normalizeBase(stored) : environmentBase()
  } catch { return environmentBase() }
}

/** The caller must report false as a storage failure rather than claiming the setting was saved. */
export function setBase(value: string): boolean {
  const base = normalizeBase(value)
  try { localStorage.setItem(API_STORAGE_KEY, base); return true } catch { return false }
}

export function resetBase(): boolean {
  try { localStorage.removeItem(API_STORAGE_KEY); return true } catch { return false }
}

export const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
const textOrNull = (value: unknown): string | null => typeof value === 'string' && value.trim() ? value : null
const finiteNumber = (value: unknown): number | null => typeof value === 'number' && Number.isFinite(value) ? value : null

export function publicSourceUrl(value: unknown): string | null {
  if (typeof value !== 'string' || value.length > 2048) return null
  try {
    const url = new URL(value)
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : null
  } catch { return null }
}

/** Preserve every returned source position: removing malformed entries would link citations to the wrong passage. */
export function parseSource(value: unknown): Source {
  const source = isRecord(value) ? value : {}
  const page = finiteNumber(source.page)
  const parsed: Source = {
    document: textOrNull(source.document) ?? 'Document not reported',
    page: page !== null && Number.isInteger(page) && page > 0 ? page : null,
    section: textOrNull(source.section),
    version: textOrNull(source.version),
    relevance: finiteNumber(source.relevance),
    excerpt: textOrNull(source.excerpt),
  }
  for (const key of ['title', 'company', 'published_at', 'corpus_type'] as const) {
    if (key in source) parsed[key] = textOrNull(source[key])
  }
  if ('source_url' in source) parsed.source_url = publicSourceUrl(source.source_url)
  if (Array.isArray(source.department_ids)) parsed.department_ids = source.department_ids.filter((id):id is string => typeof id === 'string' && /^[a-z][a-z0-9_-]{0,39}$/.test(id))
  if (source.visibility === 'public' || source.visibility === 'private') parsed.visibility = source.visibility
  return parsed
}

export function parseChat(value: unknown): ChatResponse {
  if (!isRecord(value) || typeof value.answer !== 'string' || !value.answer.trim() || typeof value.grounded !== 'boolean') {
    throw new ApiError('invalid', 'The API returned an invalid chat response. Expected an answer and a boolean grounded flag. Please retry or check the API deployment.')
  }
  if (value.sources !== undefined && value.sources !== null && !Array.isArray(value.sources)) {
    throw new ApiError('invalid', 'The API returned an invalid sources list. Please retry or check the API deployment.')
  }
  const parsed: ChatResponse = {
    answer: value.answer,
    grounded: value.grounded,
    refusal_reason: textOrNull(value.refusal_reason),
    sources: Array.isArray(value.sources) ? value.sources.map(parseSource) : [],
  }
  if (Array.isArray(value.suggested_questions)) parsed.suggested_questions = [...new Set(value.suggested_questions.filter((entry): entry is string => typeof entry === 'string' && entry.trim().length >= 1 && entry.length <= 2000).map(entry => entry.trim()))].slice(0, 4)
  if ('scope' in value) parsed.scope = textOrNull(value.scope)
  if ('department_scope' in value) parsed.department_scope = textOrNull(value.department_scope)
  if ('service_error' in value) parsed.service_error = textOrNull(value.service_error)
  if ('model_used' in value) parsed.model_used = textOrNull(value.model_used)
  if (value.answer_method === 'source_excerpt') parsed.answer_method = value.answer_method
  if ((value.answer_method === 'conversation' || value.answer_method === 'clarification') && value.grounded === false && value.refusal_reason === null && Array.isArray(value.sources) && value.sources.length === 0 && !parsed.service_error) parsed.answer_method = value.answer_method
  return parsed
}

export function parseHealth(value: unknown): Health {
  const count = (number: unknown): number is number => typeof number === 'number' && Number.isSafeInteger(number) && number >= 0
  if (!isRecord(value) || typeof value.status !== 'string' || !value.status.trim() || !count(value.documents) || !count(value.indexed_sections)) {
    throw new ApiError('invalid', 'The API returned an invalid health response. Expected status and non-negative document and section counts; check the API base URL.')
  }
  const parsed: Health = {
    status: value.status,
    documents: value.documents,
    indexed_sections: value.indexed_sections,
    embedding_model: textOrNull(value.embedding_model) ?? 'Not reported',
    generation_model: textOrNull(value.generation_model) ?? 'Not reported',
  }
  if (value.retrieval_mode === 'hybrid' || value.retrieval_mode === 'lexical' || value.retrieval_mode === 'unavailable') parsed.retrieval_mode = value.retrieval_mode
  if (value.embedding_status === 'ready' || value.embedding_status === 'pending' || value.embedding_status === 'not_configured') parsed.embedding_status = value.embedding_status
  if (count(value.searchable_sections)) parsed.searchable_sections = value.searchable_sections
  if (count(value.searchable_documents)) parsed.searchable_documents = value.searchable_documents
  return parsed
}

export interface RequestOptions { timeoutMs?: number; signal?: AbortSignal; token?: string }
export interface QuestionContext { question: string }

export interface DocumentList {
  available: boolean
  documents: string[]
  reason?: string
  catalogue?: CatalogueDocument[]
  companies?: string[]
  database?: { engine: string; sources: number; chunks: number }
}

export interface CatalogueDocument extends Pick<Source, 'title' | 'company' | 'source_url' | 'published_at' | 'corpus_type' | 'department_ids' | 'visibility'> {
  document: string
  sections?: number
  status?: string
}

export async function publicRequest(path: string, init: RequestInit, base: string, options: RequestOptions = {}): Promise<unknown> {
  const safeBase = normalizeBase(base)
  if (options.token) {
    const url = new URL(safeBase)
    if (url.protocol !== 'https:' && !['localhost','127.0.0.1','[::1]'].includes(url.hostname)) throw new ApiError('url','Private knowledge requires HTTPS. HTTP is allowed only for local development.')
  }
  const controller = new AbortController()
  const timeoutMs = options.timeoutMs ?? REQUEST_TIMEOUT_MS
  let timer: ReturnType<typeof setTimeout> | undefined
  let onAbort: (() => void) | undefined
  const interruption = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      controller.abort()
      reject(new ApiError('timeout', 'The request timed out after waiting for the server. Render may need 30–60 seconds to wake up. Retry, or test the connection in Settings.'))
    }, timeoutMs)
    onAbort = () => {
      controller.abort()
      reject(new ApiError('network', 'The request was canceled. Please retry when ready.'))
    }
    if (options.signal?.aborted) onAbort()
    else options.signal?.addEventListener('abort', onAbort, { once: true })
  })
  const operation = async (): Promise<unknown> => {
    let response: Response
    try {
      response = await fetch(`${safeBase}${path}`, {
        ...init,
        signal: controller.signal,
        credentials: 'omit',
        cache: 'no-store',
        headers: { Accept: 'application/json', ...(init.method === 'POST' ? { 'Content-Type': 'application/json' } : {}), ...(options.token ? { Authorization: `Bearer ${options.token}` } : {}) },
      })
    } catch {
      if (controller.signal.aborted) {
        throw new ApiError(options.signal?.aborted ? 'network' : 'timeout', options.signal?.aborted ? 'The request was canceled. Please retry when ready.' : 'The request timed out. The server may be waking up; please retry.')
      }
      throw new ApiError('network', 'The API could not be reached. Check your connection and API URL. The browser cannot distinguish network failures from CORS blocks; allow this dashboard origin in backend CORS settings.')
    }
    if (!response.ok) {
      const help = response.status === 429 ? 'Too many requests; wait and retry.' : response.status >= 500 ? 'The server or proxy failed; wait for it to wake up and retry.' : response.status === 401 || response.status === 403 ? 'The server denied this request; check its access configuration.' : 'Check the API base URL and request compatibility.'
      throw new ApiError('http', `API returned HTTP ${response.status}. ${help}`, response.status)
    }
    let body: string
    try { body = await response.text() } catch {
      throw new ApiError(controller.signal.aborted ? 'timeout' : 'network', controller.signal.aborted ? 'The request timed out while reading the response. Please retry.' : 'The response could not be read. Check your connection and retry.')
    }
    try { return JSON.parse(body.replace(/^\uFEFF/, '')) as unknown } catch {
      throw new ApiError('invalid', 'The server returned invalid JSON. The API URL may point to a web page, or the proxy/server may have failed. Check Settings and retry.')
    }
  }
  try { return await Promise.race([operation(), interruption]) } finally {
    if (timer !== undefined) clearTimeout(timer)
    if (onAbort) options.signal?.removeEventListener('abort', onAbort)
  }
}

export async function fetchHealth(base = getBase(), options?: RequestOptions): Promise<Health> {
  return parseHealth(await publicRequest('/api/health', { method: 'GET' }, base, options))
}

/** Optional capability probe. Only actual returned names may populate the full-library view. */
export async function fetchDocumentList(base = getBase(), options?: RequestOptions): Promise<DocumentList> {
  let value: unknown
  try {
    value = await publicRequest('/api/documents', { method: 'GET' }, base, options)
  } catch (error) {
    if (error instanceof ApiError && error.kind === 'http' && [404, 405, 501].includes(error.status ?? 0)) {
      return { available: false, documents: [], reason: 'GET /api/documents is not available on this backend.' }
    }
    throw error
  }
  const entries: unknown = Array.isArray(value) ? value : isRecord(value) ? value.documents : undefined
  if (!Array.isArray(entries)) {
    throw new ApiError('invalid', 'The optional document-list endpoint returned an unsupported response. Expected an array of document names or an object with a documents array.')
  }
  const documents: string[] = []
  for (const entry of entries) {
    const candidate = typeof entry === 'string' ? entry : isRecord(entry) ? entry.document ?? entry.name : undefined
    if (typeof candidate !== 'string' || !candidate.trim()) {
      throw new ApiError('invalid', 'The optional document-list endpoint returned an invalid document name. Its availability could not be confirmed.')
    }
    documents.push(candidate.trim())
  }
  const result: DocumentList = { available: true, documents: [...new Set(documents)] }
  const count = (n: unknown): n is number => typeof n === 'number' && Number.isSafeInteger(n) && n >= 0
  if (isRecord(value)) {
    if (Array.isArray(value.catalogue)) {
      result.catalogue = value.catalogue.map(entry => {
        if (!isRecord(entry) || typeof entry.document !== 'string' || !entry.document.trim()) throw new ApiError('invalid', 'The API returned an invalid source catalogue entry.')
        const parsed = parseSource(entry)
        return { ...parsed, ...(count(entry.sections) ? {sections: entry.sections} : {}), ...(typeof entry.status === 'string' ? {status: entry.status} : {}) }
      })
    }
    if (Array.isArray(value.companies)) result.companies = [...new Set(value.companies.filter((entry): entry is string => typeof entry === 'string' && Boolean(entry.trim())).map(entry => entry.trim()))]
    if (isRecord(value.database) && typeof value.database.engine === 'string' && count(value.database.sources) && count(value.database.chunks)) result.database = {engine:value.database.engine,sources:value.database.sources,chunks:value.database.chunks}
  }
  return result
}

export async function askQuestion(question: string, department: string | null = null, top_k = 5, base = getBase(), options?: RequestOptions, company?: string | null, history: QuestionContext[] = []): Promise<ChatResponse> {
  const clean = question.trim()
  if (clean.length < 1 || clean.length > 2000 || !Number.isInteger(top_k) || top_k < 1 || top_k > 10) {
    throw new ApiError('invalid', 'Messages must contain 1–2000 characters; retrieved passages must be between 1 and 10.')
  }
  const context = history.filter(entry => typeof entry.question === 'string' && entry.question.trim()).slice(-6).map(entry => ({question:entry.question.trim().slice(0,1000)}))
  return parseChat(await publicRequest('/api/chat', { method: 'POST', body: JSON.stringify({ question: clean, top_k, department, ...(company ? {company} : {}), ...(context.length ? {history:context} : {}) }) }, base, options))
}
