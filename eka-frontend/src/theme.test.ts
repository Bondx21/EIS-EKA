import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { applyMode, getMode, resolve, SYSTEM_QUERY, THEME_KEY, watchSystem } from './theme'

function media(matches: boolean) {
  const listeners = new Set<() => void>()
  const query = {
    matches,
    media: SYSTEM_QUERY,
    addEventListener: vi.fn((_event: string, callback: () => void) => listeners.add(callback)),
    removeEventListener: vi.fn((_event: string, callback: () => void) => listeners.delete(callback)),
  }
  vi.stubGlobal('matchMedia', vi.fn(() => query))
  return { query, emit: () => listeners.forEach(callback => callback()) }
}

beforeEach(() => {
  localStorage.clear()
  document.documentElement.removeAttribute('data-theme')
  media(false)
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('theme persistence', () => {
  it('starts dark for empty or unrecognized storage', () => {
    expect(getMode()).toBe('dark')
    localStorage.setItem(THEME_KEY, 'invalid')
    expect(getMode()).toBe('dark')
  })

  it.each(['dark', 'light', 'system'] as const)('persists %s across reads', mode => {
    applyMode(mode)
    expect(localStorage.getItem(THEME_KEY)).toBe(mode)
    expect(getMode()).toBe(mode)
  })

  it('keeps explicit light and dark independent of the operating system', () => {
    media(true)
    expect(resolve('light')).toBe('light')
    media(false)
    expect(resolve('dark')).toBe('dark')
  })

  it('resolves System from the current operating system preference', () => {
    media(true)
    expect(resolve('system')).toBe('dark')
    media(false)
    expect(resolve('system')).toBe('light')
  })

  it('updates System live and removes its listener', () => {
    const { query, emit } = media(false)
    applyMode('system')
    const stop = watchSystem(() => applyMode('system'))
    expect(document.documentElement.dataset.theme).toBe('light')
    query.matches = true
    emit()
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem(THEME_KEY)).toBe('system')
    stop()
    expect(query.removeEventListener).toHaveBeenCalledOnce()
    query.matches = false
    emit()
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('applies appearance when localStorage reads and writes are blocked', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new DOMException('Blocked', 'SecurityError') })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('Blocked', 'SecurityError') })
    expect(getMode()).toBe('dark')
    expect(() => applyMode('light')).not.toThrow()
    expect(document.documentElement.dataset.theme).toBe('light')
  })

  it('falls back safely if matchMedia is unavailable', () => {
    vi.stubGlobal('matchMedia', undefined)
    expect(resolve('system')).toBe('dark')
    expect(() => watchSystem(() => undefined)()).not.toThrow()
  })
})
