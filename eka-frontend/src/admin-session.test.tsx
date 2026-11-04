import React, { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useAdminSession, type AdminAccess } from './hooks/useAdminSession'

const base='https://admin.example.test'
const response=(body:unknown,status=200)=>new Response(JSON.stringify(body),{status})
const session=(token='test-session',expires=Date.now()+3_600_000)=>({username:'admin',access_token:token,token_type:'bearer',expires_at:new Date(expires).toISOString()})
let root:Root,container:HTMLDivElement,access:AdminAccess
function Harness({apiBase=base}:{apiBase?:string}){access=useAdminSession(apiBase);return <span>{access.session?.username ?? 'visitor'}</span>}
beforeEach(()=>{
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT',true)
  localStorage.clear();sessionStorage.clear()
  container=document.createElement('div');document.body.append(container);root=createRoot(container)
  act(()=>root.render(<Harness/>))
})
afterEach(()=>{act(()=>root.unmount());container.remove();vi.unstubAllGlobals();vi.restoreAllMocks();vi.useRealTimers()})
async function signIn(token='test-session',expires?:number){vi.stubGlobal('fetch',vi.fn().mockResolvedValue(response(session(token,expires))));await act(async()=>{await access.signIn('admin','secret-password')})}

describe('admin session boundaries',()=>{
  it('starts as a visitor and never persists the session or password',async()=>{
    expect(access.session).toBeNull()
    await signIn()
    expect(access.session?.username).toBe('admin')
    expect(localStorage.length).toBe(0);expect(sessionStorage.length).toBe(0)
    act(()=>root.unmount());root=createRoot(container);act(()=>root.render(<Harness/>))
    expect(access.session).toBeNull()
  })
  it('clears admin access when switching APIs',async()=>{
    await signIn();act(()=>root.render(<Harness apiBase="https://other.example.test"/>))
    expect(access.session).toBeNull()
  })
  it('ignores a delayed sign-in response from the previous API',async()=>{
    let finish!:(response:Response)=>void
    vi.stubGlobal('fetch',vi.fn().mockImplementation(()=>new Promise(resolve=>{finish=resolve})))
    let promise!:Promise<boolean>
    act(()=>{promise=access.signIn('admin','password')})
    act(()=>root.render(<Harness apiBase="https://other.example.test"/>))
    await act(async()=>{finish(response(session()));await promise})
    expect(access.session).toBeNull();expect(access.busy).toBe(false)
  })
  it('locks source entry automatically at expiry',async()=>{
    vi.useFakeTimers();await signIn('test-session',Date.now()+1000)
    await act(async()=>{await vi.advanceTimersByTimeAsync(1000)})
    expect(access.session).toBeNull();expect(access.notice).toContain('expired')
  })
  it('clears locally on sign-out even when revocation cannot reach the server',async()=>{
    await signIn();vi.stubGlobal('fetch',vi.fn().mockRejectedValue(new Error('offline')))
    await act(async()=>{await access.signOut()})
    expect(access.session).toBeNull();expect(access.notice).toContain('could not confirm revocation')
  })
  it('clears revoked sessions and prevents a stale failure from clearing a newer login',async()=>{
    await signIn('first');await signIn('second')
    act(()=>access.unauthorized('first'))
    expect(access.session?.access_token).toBe('second')
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(response({},401)))
    await act(async()=>{await access.verify()})
    expect(access.session).toBeNull();expect(access.notice).toContain('revoked')
  })
})
