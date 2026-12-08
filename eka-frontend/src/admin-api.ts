import { isRecord, normalizeBase } from './api'

export const MAX_PDF_BYTES = 10 * 1024 * 1024
export const MAX_SOURCE_TEXT = 200_000
export interface AdminSession { access_token: string; token_type: 'bearer'; expires_at: string; username: string }
export interface AdminIdentity { username: string; expires_at: string }
export interface IngestionResult { status: 'indexed' | 'searchable'; document: string; indexed_sections: number; documents: number; added_sections: number }
export interface SourceClassification {company?:string;department_ids:string[];visibility:'public'|'private';title?:string}

export class AdminError extends Error {
  constructor(message: string, public status?: number, public uncertain = false) { super(message); this.name = 'AdminError' }
}

/** Passwords and short-lived bearer sessions travel only over HTTPS (or local development). */
export function adminBase(base: string): string {
  const safe = normalizeBase(base)
  const url = new URL(safe)
  if (url.protocol !== 'https:' && !['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)) {
    throw new AdminError('Admin sign-in requires HTTPS. HTTP is supported only on localhost for development.')
  }
  return safe
}

function identity(value: unknown): AdminIdentity {
  if (!isRecord(value) || typeof value.username !== 'string' || !value.username.trim() || typeof value.expires_at !== 'string' || !Number.isFinite(Date.parse(value.expires_at)) || Date.parse(value.expires_at) <= Date.now()) {
    throw new AdminError('The server returned an invalid or expired admin session. Check the backend deployment.')
  }
  return { username: value.username, expires_at: value.expires_at }
}

async function request(base: string, path: string, init: RequestInit, token?: string, mutation = false): Promise<unknown> {
  const origin = adminBase(base)
  const controller = new AbortController()
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let timer: ReturnType<typeof setTimeout> | undefined
  const uncertainty = mutation ? ' The upload status is unknown. Refresh the source catalogue before retrying; the server may have completed indexing.' : ''
  const interrupted = new Promise<never>((_, reject) => {
    timer = setTimeout(() => { controller.abort(); reject(new AdminError(`The admin request timed out.${uncertainty}`, undefined, mutation)) }, mutation ? 300_000 : 120_000)
  })
  const operation = async () => {
    let response: Response
    try { response = await fetch(`${origin}${path}`, { ...init, headers, credentials: 'omit', cache: 'no-store', signal: controller.signal }) }
    catch { throw new AdminError(`The admin API could not be reached. Check the API URL, connection, and proxy configuration.${uncertainty}`, undefined, mutation) }
    if (!response.ok) {
      const messages: Record<number, string> = {
        401: 'Your admin session has expired or the credentials are incorrect. Sign in again.',
        403: 'The server denied admin access. Check the proxy and backend access configuration.',
        404: 'Admin features are unavailable on this API. Deploy the updated backend and forward its admin routes through the proxy.',
        405: 'Admin features are unavailable on this API. Deploy the updated backend and forward its admin routes through the proxy.',
        409: 'This source already exists. Check the source catalogue before adding it again.',
        413: 'This source is too large. PDF uploads must be at most 10 MiB; source text at most 200,000 characters.',
        429: 'Too many sign-in attempts. Wait a few minutes before trying again.',
        503: mutation ? `The server could not complete indexing. Check its Gemini and storage configuration.${uncertainty}` : 'Admin features are not ready. Configure the admin ID and password hash on the backend and deploy the updated proxy.',
      }
      let detail = ''
      if ([400, 422].includes(response.status)) {
        try { const value: unknown = await response.json(); if (isRecord(value) && typeof value.detail === 'string') detail = value.detail.slice(0, 500) } catch { /* Use controlled fallback. */ }
      }
      const failedMutation = mutation && response.status >= 500
      throw new AdminError(detail || messages[response.status] || `Admin API returned HTTP ${response.status}.${failedMutation ? uncertainty : ' Please check the source and retry.'}`, response.status, failedMutation)
    }
    try { return await response.json() as unknown }
    catch { throw new AdminError(`The admin API returned an unreadable response.${uncertainty}`, undefined, mutation) }
  }
  try { return await Promise.race([operation(), interrupted]) } finally { clearTimeout(timer) }
}

export async function loginAdmin(base: string, username: string, password: string): Promise<AdminSession> {
  const value = await request(base, '/api/admin/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: username.trim(), password }) })
  const admin = identity(value)
  if (!isRecord(value) || typeof value.access_token !== 'string' || !value.access_token.trim() || value.token_type !== 'bearer') throw new AdminError('The server returned an invalid admin token. Check the backend deployment.')
  return { ...admin, access_token: value.access_token, token_type: 'bearer' }
}

export async function verifyAdmin(base: string, token: string): Promise<AdminIdentity> {
  return identity(await request(base, '/api/admin/session', { method: 'GET' }, token))
}

export async function logoutAdmin(base: string, token: string): Promise<void> {
  await request(base, '/api/admin/logout', { method: 'POST' }, token)
}

function ingestion(value: unknown): IngestionResult {
  const count = (n: unknown) => typeof n === 'number' && Number.isSafeInteger(n) && n >= 0
  if (!isRecord(value) || (value.status !== 'indexed' && value.status !== 'searchable') || typeof value.document !== 'string' || !value.document.trim() || !count(value.indexed_sections) || !count(value.documents) || !count(value.added_sections) || (value.added_sections as number) < 1) {
    throw new AdminError('The server did not confirm that the source is searchable. Refresh the source catalogue before retrying.', undefined, true)
  }
  return value as unknown as IngestionResult
}

export async function uploadPdf(base: string, token: string, file: File, classification?:SourceClassification): Promise<IngestionResult> {
  if (!file.name.toLowerCase().endsWith('.pdf') || file.size === 0 || file.size > MAX_PDF_BYTES) throw new AdminError('Choose a non-empty PDF file of at most 10 MiB.')
  const body = new FormData()
  body.append('file', file)
  if(classification){body.append('company',classification.company?.trim()||'');body.append('department_ids',classification.department_ids.join(','));body.append('visibility',classification.visibility);if(classification.title?.trim())body.append('title',classification.title.trim())}
  return ingestion(await request(base, '/api/admin/sources/pdf', { method: 'POST', body }, token, true))
}

export async function addText(base: string, token: string, title: string, text: string, classification?:SourceClassification): Promise<IngestionResult> {
  const cleanTitle = title.trim(), cleanText = text.trim()
  if (cleanTitle.length < 3 || cleanTitle.length > 120 || cleanText.length < 20 || text.length > MAX_SOURCE_TEXT) throw new AdminError('Enter a title of 3–120 characters and source text of 20–200,000 characters.')
  return ingestion(await request(base, '/api/admin/sources/text', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: cleanTitle, text: cleanText, ...(classification ? {company:classification.company?.trim()||null,department_ids:classification.department_ids,visibility:classification.visibility}: {}) }) }, token, true))
}

export async function updateSourceMetadata(base:string,token:string,document:string,classification:SourceClassification):Promise<void> {
  const value=await request(base,'/api/admin/sources/metadata',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({document,...classification,company:classification.company?.trim()||null})},token)
  if(!isRecord(value)||value.status!=='updated'||value.document!==document)throw new AdminError('The service did not confirm the source classification. Refresh the catalogue before retrying.')
}
