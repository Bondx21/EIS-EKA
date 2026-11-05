// Optional replacement for the supplied proxy; deploy only after reviewing its configuration.
const routes = new Map([
  ['/api/health', 'GET'], ['/api/documents', 'GET'], ['/api/chat', 'POST'],
  ['/api/admin/login', 'POST'], ['/api/admin/session', 'GET'],
  ['/api/admin/logout', 'POST'], ['/api/admin/sources/pdf', 'POST'],
  ['/api/admin/sources/text', 'POST'], ['/api/admin/audit', 'GET'],
  ['/api/departments', 'GET'], ['/api/access/login', 'POST'],
  ['/api/access/session', 'GET'], ['/api/access/logout', 'POST'],
  ['/api/admin/sources/metadata', 'POST'], ['/api/kaizen', 'POST'],
])
const MAX_BODY = 10 * 1024 * 1024 + 64 * 1024
const permittedHeaders = new Set(['accept', 'content-type', 'authorization'])

function permittedQuery(url) {
  if (!url.search) return true
  // Only catalogue filtering accepts a query; credentials never belong in URLs.
  if (url.pathname !== '/api/documents') return false
  const entries = [...url.searchParams.entries()]
  return entries.length === 1 && entries[0][0] === 'department' && /^[a-z][a-z0-9_-]{0,39}$/.test(entries[0][1])
}

function reply(body, status, origin, extras = {}) {
  const headers = new Headers({ 'Content-Type': 'application/json', 'Cache-Control': 'no-store', Vary: 'Origin', ...extras })
  if (origin) headers.set('Access-Control-Allow-Origin', origin)
  return new Response(body === null ? null : JSON.stringify(body), { status, headers })
}

async function boundedBody(request) {
  const declared = Number(request.headers.get('Content-Length') || 0)
  if (declared > MAX_BODY) throw new RangeError('body too large')
  if (!request.body) return null
  const reader = request.body.getReader()
  const pieces = []
  let total = 0
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      total += value.byteLength
      if (total > MAX_BODY) {
        await reader.cancel()
        throw new RangeError('body too large')
      }
      pieces.push(value)
    }
  } finally { reader.releaseLock() }
  return new Blob(pieces)
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    const allowedOrigins = (env.ALLOWED_ORIGINS || '').split(',').map(x => x.trim()).filter(Boolean)
    const origin = request.headers.get('Origin')
    if (origin && !allowedOrigins.includes(origin)) return reply({ detail: 'Origin not allowed' }, 403, null)
    const expectedMethod = routes.get(url.pathname)
    if (!expectedMethod || !permittedQuery(url)) return reply({ detail: 'Route not found' }, 404, origin)
    if (request.method === 'OPTIONS') {
      const method = request.headers.get('Access-Control-Request-Method')
      const headers = (request.headers.get('Access-Control-Request-Headers') || '').split(',').map(x => x.trim().toLowerCase()).filter(Boolean)
      if (method !== expectedMethod || headers.some(x => !permittedHeaders.has(x))) {
        return reply({ detail: 'Preflight not allowed' }, 403, origin)
      }
      return reply(null, 204, origin, {
        'Access-Control-Allow-Methods': `${expectedMethod}, OPTIONS`,
        'Access-Control-Allow-Headers': 'Accept, Content-Type, Authorization',
        'Access-Control-Max-Age': '600',
      })
    }
    if (request.method !== expectedMethod) return reply({ detail: 'Method not allowed' }, 405, origin, { Allow: `${expectedMethod}, OPTIONS` })
    let backend
    try {
      backend = new URL(env.BACKEND_URL)
      if (backend.protocol !== 'https:' || backend.username || backend.password || backend.search || backend.hash || backend.pathname !== '/') throw new Error('bad backend')
    } catch { return reply({ detail: 'Proxy backend is not configured' }, 503, origin) }
    const headers = new Headers({ Accept: 'application/json' })
    for (const name of ['Content-Type', 'Authorization']) {
      const value = request.headers.get(name)
      if (value) headers.set(name, value)
    }
    let body
    try { body = expectedMethod === 'POST' ? await boundedBody(request) : undefined }
    catch (error) { return reply({ detail: error instanceof RangeError ? 'Request body is too large' : 'Request body could not be read' }, error instanceof RangeError ? 413 : 400, origin) }
    let upstream
    try {
      const target = new URL(url.pathname, backend)
      target.search = url.search
      upstream = await fetch(target, { method: expectedMethod, headers, body, redirect: 'manual' })
    } catch { return reply({ detail: 'Backend could not be reached' }, 502, origin) }
    if (upstream.status >= 300 && upstream.status < 400) return reply({ detail: 'Backend returned an unexpected redirect' }, 502, origin)
    const responseHeaders = new Headers({ 'Content-Type': upstream.headers.get('Content-Type') || 'application/json', 'Cache-Control': 'no-store', Vary: 'Origin' })
    if (origin) responseHeaders.set('Access-Control-Allow-Origin', origin)
    if (upstream.headers.has('Retry-After')) {
      responseHeaders.set('Retry-After', upstream.headers.get('Retry-After'))
      responseHeaders.set('Access-Control-Expose-Headers', 'Retry-After')
    }
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders })
  },
}
