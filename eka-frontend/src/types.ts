import type { Health } from './api'

export interface HealthState {
  state: 'idle' | 'checking' | 'ok' | 'error'
  at?: number
  data?: Health
  error?: string
  base?: string
  waking?: boolean
}
export type Toast = (message: string) => void
export type View = 'ask' | 'kaizen' | 'library' | 'department' | 'history' | 'access' | 'analytics' | 'settings'
