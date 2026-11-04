import { useCallback, useEffect, useRef, useState } from 'react'
import { AdminError, loginAdmin, logoutAdmin, verifyAdmin, type AdminSession } from '../admin-api'

export interface AdminAccess {
  session: AdminSession | null
  busy: boolean
  notice: string
  signIn: (username: string, password: string) => Promise<boolean>
  signOut: () => Promise<void>
  verify: () => Promise<void>
  unauthorized: (token: string) => void
}

/** Credentials and bearer tokens are deliberately kept only in this mounted React session. */
export function useAdminSession(apiBase: string): AdminAccess {
  const [stored, setStored] = useState<{base: string; session: AdminSession} | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const currentBase = useRef(apiBase)
  currentBase.current = apiBase
  const storedRef = useRef(stored)
  storedRef.current = stored
  const generation = useRef(0)
  const session = stored?.base === apiBase ? stored.session : null

  useEffect(() => { generation.current++; setStored(null); setBusy(false); setNotice('') }, [apiBase])
  useEffect(() => {
    if (!session) return
    const timer = setTimeout(() => {
      generation.current++; setStored(null); setBusy(false); setNotice('Your admin session expired. Sign in again to add sources.')
    }, Math.max(0, Date.parse(session.expires_at) - Date.now()))
    return () => clearTimeout(timer)
  }, [session])
  useEffect(() => () => { generation.current++ }, [])

  const unauthorized = useCallback((token: string) => {
    if (storedRef.current?.session.access_token !== token) return
    generation.current++; setStored(null); setBusy(false); setNotice('Your admin session expired or was revoked. Sign in again.')
  }, [])
  const signIn = async (username: string, password: string): Promise<boolean> => {
    const base = apiBase, id = ++generation.current
    setBusy(true); setNotice('')
    try {
      const next = await loginAdmin(base, username, password)
      if (id !== generation.current || currentBase.current !== base) return false
      setStored({ base, session: next }); return true
    } catch (error) {
      if (id === generation.current) setNotice(error instanceof Error ? error.message : 'Admin sign-in failed.')
      return false
    } finally { if (id === generation.current) setBusy(false) }
  }
  const signOut = async () => {
    const previous = session, base = apiBase, id = ++generation.current
    setStored(null); setNotice(''); setBusy(true)
    if (!previous) { setBusy(false); return }
    try {
      await logoutAdmin(base, previous.access_token)
      if (id === generation.current) setNotice('Signed out. Source entry is locked.')
    } catch {
      if (id === generation.current) setNotice('Signed out in this browser. The server could not confirm revocation; the previous session will expire automatically.')
    } finally { if (id === generation.current) setBusy(false) }
  }
  const verify = async () => {
    if (!session) return
    const previous = session, base = apiBase, id = ++generation.current
    setBusy(true); setNotice('')
    try {
      const identity = await verifyAdmin(base, previous.access_token)
      if (id === generation.current && currentBase.current === base) { setStored({base, session: {...previous,...identity}}); setNotice('The server confirmed your admin session.') }
    } catch (error) {
      if (id === generation.current) {
        if (error instanceof AdminError && error.status === 401) unauthorized(previous.access_token)
        else setNotice(error instanceof Error ? error.message : 'The session could not be verified.')
      }
    } finally { if (id === generation.current) setBusy(false) }
  }
  return { session, busy, notice, signIn, signOut, verify, unauthorized }
}
