import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { expect, it, vi } from 'vitest'
import App from './App'
import { DEFAULT_API } from './api'

it('refreshes health counts at sign-in and sign-out and keeps test connections anonymous', async () => {
  const employeeToken = 'fixture-reader-session'
  const healthRequests: { origin: string; bearer: string | null }[] = []
  const response = (value: unknown) => new Response(JSON.stringify(value))
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  vi.stubGlobal('fetch', async (input: string, init: RequestInit) => {
    const url = new URL(input)
    const bearer = new Headers(init.headers).get('Authorization')
    const signedIn = bearer === `Bearer ${employeeToken}`
    switch (url.pathname) {
      case '/api/health':
        healthRequests.push({ origin: url.origin, bearer })
        return response({ status: signedIn ? 'ok' : 'index_pending', documents: 0, indexed_sections: 0,
          retrieval_mode: signedIn ? 'lexical' : 'unavailable', searchable_documents: signedIn ? 2 : 0, searchable_sections: signedIn ? 7 : 0 })
      case '/api/access/login':
        return response({ username: 'reader', access_token: employeeToken, token_type: 'bearer', role: 'reader',
          department_ids: ['production'], expires_at: new Date(Date.now() + 60_000).toISOString() })
      case '/api/access/logout': return response({status: 'logged_out'})
      case '/api/documents': return response({ documents: [] })
      case '/api/departments':
        return response({ departments: [], access: { reader_login_enabled: true, authenticated: signedIn, role: signedIn ? 'reader' : 'public', department_ids: [] } })
      default: throw new Error('Unexpected fixture route')
    }
  })
  localStorage.clear()
  window.history.replaceState(null, '', '#access')
  const container = document.createElement('div')
  document.body.append(container)
  const root = createRoot(container)
  const click = async (selector: string) => {
    const button = container.querySelector<HTMLButtonElement>(selector)
    expect(button).toBeTruthy()
    await act(async () => button!.click())
  }
  const enter = async (id: string, value: string) => {
    const input = container.querySelector<HTMLInputElement>(id)!
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value)
      input.dispatchEvent(new Event('input', { bubbles: true }))
    })
  }
  try {
    await act(async () => root.render(<App />))
    expect(healthRequests.at(-1)).toEqual({ origin: DEFAULT_API, bearer: null })
    await enter('#employee-id', 'reader')
    await enter('#employee-password', 'fixture-password')
    await click('.employee-login-form button')
    expect(healthRequests.at(-1)).toEqual({ origin: DEFAULT_API, bearer: `Bearer ${employeeToken}` })
    await click('.connection-pill')
    expect([...container.querySelectorAll('.settings-aside dd')].map(item => item.textContent)).toEqual(['2', '7'])

    await enter('#api-base', 'https://another-api.example.test')
    await click('.settings-main button[type="button"].button-secondary')
    expect(healthRequests.at(-1)).toEqual({ origin: 'https://another-api.example.test', bearer: null })

    await click('.desktop-sidebar button[aria-label="Access Control"]')
    await click('.employee-login-panel .button-row button')
    expect(healthRequests.at(-1)).toEqual({ origin: DEFAULT_API, bearer: null })
    await click('.connection-pill')
    expect([...container.querySelectorAll('.settings-aside dd')].map(item => item.textContent)).toEqual(['0', '0'])
    expect(JSON.stringify(localStorage) + JSON.stringify(sessionStorage)).not.toContain(employeeToken)
  } finally {
    await act(async () => root.unmount())
    container.remove()
    window.history.replaceState(null, '', window.location.pathname)
    localStorage.clear()
    vi.unstubAllGlobals()
  }
})
