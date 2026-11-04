export type Mode = 'dark' | 'light' | 'system'
export type ResolvedTheme = 'dark' | 'light'

export const THEME_KEY = 'eka-theme'
export const SYSTEM_QUERY = '(prefers-color-scheme: dark)'

export function getMode(): Mode {
  try {
    const value = localStorage.getItem(THEME_KEY)
    return value === 'dark' || value === 'light' || value === 'system' ? value : 'dark'
  } catch {
    return 'dark'
  }
}

export function resolve(mode: Mode): ResolvedTheme {
  if (mode !== 'system') return mode === 'light' ? 'light' : 'dark'
  try {
    return window.matchMedia(SYSTEM_QUERY).matches ? 'dark' : 'light'
  } catch {
    return 'dark'
  }
}

/** Storage can be blocked; the selected appearance still applies for this page. */
export function applyMode(mode: Mode): void {
  try {
    localStorage.setItem(THEME_KEY, mode)
  } catch {
    // Appearance remains usable without persistent browser storage.
  }
  document.documentElement.dataset.theme = resolve(mode)
  document.documentElement.style.colorScheme = resolve(mode)
  document.documentElement.style.backgroundColor = resolve(mode) === 'dark' ? '#141416' : '#f7f6f2'
  const favicon = document.querySelector<HTMLLinkElement>('link[rel="icon"]')
  if (favicon) favicon.href = resolve(mode) === 'dark' ? '/favicon-dark.svg' : '/favicon.svg'
}

/** Subscribe only in System mode, and detach when the mode or component changes. */
export function watchSystem(callback: () => void): () => void {
  try {
    const query = window.matchMedia(SYSTEM_QUERY)
    if (typeof query.addEventListener === 'function') {
      query.addEventListener('change', callback)
      return () => query.removeEventListener('change', callback)
    }
    query.addListener(callback)
    return () => query.removeListener(callback)
  } catch {
    return () => undefined
  }
}
