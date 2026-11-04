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
