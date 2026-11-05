import assert from 'node:assert/strict'
import { test } from 'node:test'
import proxy from './worker.mjs'
const origin = 'https://dashboard.example.com'
const env = { BACKEND_URL: 'https://backend.example.com', ALLOWED_ORIGINS: origin }
const req = (path, init = {}) => new Request('https://proxy.example.com' + path, { ...init, headers: { Origin: origin, ...init.headers } })

test('restricts routes, methods, queries and browser origins', async () => {
  assert.equal((await proxy.fetch(req('/api/admin/reindex', { method: 'POST' }), env)).status, 404)
  assert.equal((await proxy.fetch(req('/api/health?key=secret'), env)).status, 404)
  assert.equal((await proxy.fetch(req('/api/health', { method: 'POST' }), env)).status, 405)
  assert.equal((await proxy.fetch(req('/api/health', { headers: { Origin: 'https://evil.example.com' } }), env)).status, 403)
})
test('allows admin Authorization/multipart preflight and rejects other headers', async () => {
  const init = { method: 'OPTIONS', headers: { 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'authorization,content-type' } }
  const ok = await proxy.fetch(req('/api/admin/sources/pdf', init), env)
  assert.equal(ok.status, 204)
  assert.equal(ok.headers.get('Access-Control-Allow-Origin'), origin)
  assert.match(ok.headers.get('Access-Control-Allow-Headers'), /Authorization/)
  init.headers['Access-Control-Request-Headers'] = 'x-admin-key'
  assert.equal((await proxy.fetch(req('/api/admin/sources/pdf', init), env)).status, 403)
})
test('forwards bearer and multipart bytes without cookies or secret injection', async () => {
  const saved = globalThis.fetch
  try {
    globalThis.fetch = async (url, init) => {
      assert.equal(String(url), env.BACKEND_URL + '/api/admin/sources/pdf')
      assert.equal(init.headers.get('Authorization'), 'Bearer test-token')
      assert.equal(init.headers.get('Content-Type'), 'multipart/form-data; boundary=fixture')
      assert.equal(init.headers.get('Cookie'), null)
      assert.equal(init.headers.get('X-Admin-Key'), null)
      assert.equal(await init.body.text(), '--fixture\r\nfixture\r\n--fixture--')
      return new Response(JSON.stringify({ detail: 'Unauthorized' }), { status: 401, headers: { 'Set-Cookie': 'unwanted=1' } })
    }
    const response = await proxy.fetch(req('/api/admin/sources/pdf', { method: 'POST', headers: { Authorization: 'Bearer test-token', 'Content-Type': 'multipart/form-data; boundary=fixture', Cookie: 'secret', 'X-Admin-Key': 'secret' }, body: '--fixture\r\nfixture\r\n--fixture--' }), env)
    assert.equal(response.status, 401)
    assert.equal(response.headers.get('Set-Cookie'), null)
    assert.equal(response.headers.get('Cache-Control'), 'no-store')
  } finally { globalThis.fetch = saved }
})
test('bounds actual body even without Content-Length', async () => {
  const response = await proxy.fetch(req('/api/admin/sources/pdf', { method: 'POST', body: new Uint8Array(10 * 1024 * 1024 + 64 * 1024 + 1) }), env)
  assert.equal(response.status, 413)
})
test('fails closed for bad configuration and redirects', async () => {
  assert.equal((await proxy.fetch(req('/api/health'), { ...env, BACKEND_URL: 'http://backend.example.com' })).status, 503)
  const saved = globalThis.fetch
  try {
    globalThis.fetch = async () => new Response(null, { status: 302, headers: { Location: 'https://other.example.com' } })
    assert.equal((await proxy.fetch(req('/api/health'), env)).status, 502)
  } finally { globalThis.fetch = saved }
})

test('forwards departments and reader access routes with caller bearer only', async () => {
  const saved = globalThis.fetch
  const cases = [
    ['/api/departments', 'GET'], ['/api/access/login', 'POST'],
    ['/api/access/session', 'GET'], ['/api/access/logout', 'POST'],
  ]
  try {
    for (const [path, method] of cases) {
      globalThis.fetch = async (url, init) => {
        assert.equal(String(url), env.BACKEND_URL + path)
        assert.equal(init.method, method)
        assert.equal(init.headers.get('Authorization'), 'Bearer reader-fixture')
        assert.equal(init.headers.get('Cookie'), null)
        assert.equal(init.headers.get('X-Admin-Key'), null)
        if (method === 'POST') assert.equal(await init.body.text(), '{"fixture":true}')
        return new Response(JSON.stringify({ role: 'reader' }), { status: 200 })
      }
      const response = await proxy.fetch(req(path, { method, headers: { Authorization: 'Bearer reader-fixture', Cookie: 'ignored', 'X-Admin-Key': 'ignored', 'Content-Type': 'application/json' }, ...(method === 'POST' ? { body: '{"fixture":true}' } : {}) }), env)
      assert.equal(response.status, 200)
      assert.equal(response.headers.get('Access-Control-Allow-Origin'), origin)
      assert.equal(response.headers.get('Cache-Control'), 'no-store')
    }
  } finally { globalThis.fetch = saved }
})

test('allows reader, metadata and Kaizen Authorization JSON preflights only for their methods', async () => {
  for (const [path, method] of [['/api/departments', 'GET'], ['/api/access/session', 'GET'], ['/api/access/login', 'POST'], ['/api/access/logout', 'POST'], ['/api/admin/sources/metadata', 'POST'], ['/api/kaizen', 'POST']]) {
    const init = { method: 'OPTIONS', headers: { 'Access-Control-Request-Method': method, 'Access-Control-Request-Headers': 'Authorization, Content-Type' } }
    const response = await proxy.fetch(req(path, init), env)
    assert.equal(response.status, 204)
    assert.equal(response.headers.get('Access-Control-Allow-Methods'), `${method}, OPTIONS`)
    assert.equal(response.headers.get('Access-Control-Allow-Origin'), origin)
    assert.equal((await proxy.fetch(req(path, { ...init, headers: { ...init.headers, 'Access-Control-Request-Method': 'DELETE' } }), env)).status, 403)
  }
})

test('preserves protected metadata body and Kaizen question context without granting credentials', async () => {
  const saved = globalThis.fetch
  try {
    for (const path of ['/api/admin/sources/metadata', '/api/kaizen']) {
      const body = JSON.stringify(path.includes('metadata')
        ? { document: 'fixture.txt', department_ids: ['quality'], visibility: 'private' }
        : { question: 'Improve quality', company: 'Toyota Motor Corporation', department: 'quality', history: [{ question: 'Prior fixture question' }] })
      globalThis.fetch = async (url, init) => {
        assert.equal(String(url), env.BACKEND_URL + path)
        assert.equal(await init.body.text(), body)
        assert.equal(init.headers.get('Authorization'), 'Bearer caller-fixture')
        return new Response(JSON.stringify({ detail: 'Backend enforces caller scope' }), { status: 403, headers: { 'Set-Cookie': 'ignored=1' } })
      }
      const response = await proxy.fetch(req(path, { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer caller-fixture' }, body }), env)
      assert.equal(response.status, 403)
      assert.equal(response.headers.get('Set-Cookie'), null)
    }
  } finally { globalThis.fetch = saved }
})

test('forwards only one bounded department catalogue query and rejects secret or duplicate queries', async () => {
  const saved = globalThis.fetch
  try {
    globalThis.fetch = async (url, init) => {
      assert.equal(String(url), env.BACKEND_URL + '/api/documents?department=quality')
      assert.equal(init.headers.get('Authorization'), 'Bearer reader-fixture')
      return new Response('{"documents":[]}', { status: 200 })
    }
    assert.equal((await proxy.fetch(req('/api/documents?department=quality', { headers: { Authorization: 'Bearer reader-fixture' } }), env)).status, 200)
    for (const path of ['/api/documents?department=quality&department=hr', '/api/documents?token=fixture', '/api/documents?department=', '/api/documents?department=quality&key=fixture', '/api/chat?department=quality', '/api/access/session?token=fixture', '/api/kaizen?company=Toyota']) {
      assert.equal((await proxy.fetch(req(path), env)).status, 404)
    }
  } finally { globalThis.fetch = saved }
})

test('exposes Kaizen retry timing while keeping responses no-store', async () => {
  const saved = globalThis.fetch
  try {
    globalThis.fetch = async () => new Response('{"detail":"Rate limited"}', { status: 429, headers: { 'Retry-After': '60' } })
    const response = await proxy.fetch(req('/api/kaizen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"question":"fixture"}' }), env)
    assert.equal(response.status, 429)
    assert.equal(response.headers.get('Retry-After'), '60')
    assert.equal(response.headers.get('Access-Control-Expose-Headers'), 'Retry-After')
    assert.equal(response.headers.get('Cache-Control'), 'no-store')
    assert.equal((await proxy.fetch(req('/api/kaizen', { method: 'GET' }), env)).status, 405)
    assert.equal((await proxy.fetch(req('/api/admin/sources/metadata', { method: 'PATCH' }), env)).status, 405)
  } finally { globalThis.fetch = saved }
})
