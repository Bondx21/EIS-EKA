import { useEffect, useState } from 'react'
import { applyMode, getMode, THEME_KEY, watchSystem, type Mode } from '../theme'

export function useTheme(): { mode: Mode; setMode: (mode: Mode) => void } {
  const [mode, setMode] = useState<Mode>(getMode)

  useEffect(() => {
    applyMode(mode)
    if (mode === 'system') return watchSystem(() => applyMode('system'))
  }, [mode])

  useEffect(() => {
    const sync = (event: StorageEvent) => {
      if (event.key === THEME_KEY || event.key === null) setMode(getMode())
    }
    window.addEventListener('storage', sync)
    return () => window.removeEventListener('storage', sync)
  }, [])

  return { mode, setMode }
}
