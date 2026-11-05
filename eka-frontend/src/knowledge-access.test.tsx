import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchDepartments, loginReader, type ReaderSession } from './access-api'
import { askQuestion, parseChat, parseSource } from './api'
import { addText, uploadPdf, updateSourceMetadata } from './admin-api'
import { saveHistory, loadHistory, type Convo } from './history'
import { useReaderSession, type ReaderAccess } from './hooks/useReaderSession'
const base='https://knowledge.example.test',json=(body:unknown,status=200)=>new Response(JSON.stringify(body),{status})
const session=(expires=Date.now()+60_000):ReaderSession=>({username:'employee',expires_at:new Date(expires).toISOString(),role:'reader',department_ids:['production'],access_token:'reader-test-token',token_type:'bearer'})
beforeEach(()=>{localStorage.clear();sessionStorage.clear();vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT',true)})
afterEach(()=>{vi.unstubAllGlobals();vi.restoreAllMocks();vi.useRealTimers()})
describe('departmental request boundaries',()=>{
  it('sends bounded question context and bearer access without cookies',async()=>{
    const fetchMock=vi.fn().mockResolvedValue(json({answer:'A supported answer',grounded:true,sources:[],department_scope:'production'}));vi.stubGlobal('fetch',fetchMock)
    const result=await askQuestion('How should we improve it?','production',5,base,{token:'reader-test-token'},'Example',Array.from({length:9},(_,i)=>({question:`Question ${i} ${'x'.repeat(1200)}`})))
    const init=fetchMock.mock.calls[0][1],body=JSON.parse(init.body)
    expect(init.headers.Authorization).toBe('Bearer reader-test-token');expect(init.credentials).toBe('omit');expect(init.cache).toBe('no-store')
    expect(body.department).toBe('production');expect(body.history).toHaveLength(6);expect(body.history.every((entry:{question:string})=>entry.question.length<=1000)).toBe(true);expect(result.department_scope).toBe('production')
  })
  it('does not send a private token to remote HTTP',async()=>{const fetchMock=vi.fn();vi.stubGlobal('fetch',fetchMock);await expect(askQuestion('A valid question',null,5,'http://remote.test',{token:'secret'})).rejects.toMatchObject({kind:'url'});expect(fetchMock).not.toHaveBeenCalled()})
  it('loads actual departments and principal permissions',async()=>{const fetchMock=vi.fn().mockResolvedValue(json({departments:[{id:'production',name:'Production'}],access:{reader_login_enabled:true,authenticated:true,role:'reader',department_ids:['production']}}));vi.stubGlobal('fetch',fetchMock);expect(await fetchDepartments(base,{token:'reader-test-token'})).toMatchObject({access:{role:'reader',department_ids:['production']}});expect(fetchMock.mock.calls[0][1].headers.Authorization).toContain('reader-test-token')})
  it('retains source classification and actual department scope',()=>{expect(parseSource({document:'private.pdf',visibility:'private',department_ids:['production','invalid id']})).toMatchObject({visibility:'private',department_ids:['production']});expect(parseChat({answer:'Answer',grounded:false,department_scope:'quality'}).department_scope).toBe('quality')})
  it('submits explicit audience and departments for text, PDF and metadata',async()=>{
    const fetchMock=vi.fn().mockResolvedValueOnce(json({status:'indexed',document:'policy.pdf',documents:1,indexed_sections:2,added_sections:2})).mockResolvedValueOnce(json({status:'indexed',document:'policy.pdf',documents:1,indexed_sections:2,added_sections:2})).mockResolvedValueOnce(json({status:'updated',document:'policy.pdf'}));vi.stubGlobal('fetch',fetchMock)
    const classification={company:'Example',department_ids:['production','quality'],visibility:'private' as const}
    await addText(base,'admin-token','Policy','An official source with sufficient content.',classification);expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toMatchObject(classification)
    await uploadPdf(base,'admin-token',new File(['%PDF-test'],'policy.pdf'),classification);const body=fetchMock.mock.calls[1][1].body as FormData;expect(body.get('department_ids')).toBe('production,quality');expect(body.get('visibility')).toBe('private')
    await updateSourceMetadata(base,'admin-token','policy.pdf',{...classification,visibility:'public'});expect(JSON.parse(fetchMock.mock.calls[2][1].body)).toMatchObject({document:'policy.pdf',visibility:'public'})
  })
})
describe('private session retention',()=>{
  it('excludes signed-in conversation content from localStorage and reload',()=>{const publicChat:Convo={id:'public',title:'Public question',created:1,updated:2,messages:[{id:'one',role:'assistant',text:'Public evidence',ts:2}]};const privateChat:Convo={...publicChat,id:'private',privateAccess:true,messages:[{id:'two',role:'assistant',text:'Confidential evidence',ts:2}]};expect(saveHistory([privateChat,publicChat])).toBe(true);expect(JSON.stringify(loadHistory())).not.toContain('Confidential');expect(loadHistory()).toEqual([publicChat]);expect(localStorage.getItem('eka-history-v1')).not.toContain('Confidential')})
  it('keeps employee credentials out of storage and clears sessions on API changes and expiry',async()=>{
    vi.useFakeTimers();let access!:ReaderAccess;function Harness({apiBase=base}:{apiBase?:string}){access=useReaderSession(apiBase);return <span>{access.session?.username||'visitor'}</span>}
    const container=document.createElement('div'),root=createRoot(container);await act(async()=>root.render(<Harness/>));vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json(session(Date.now()+1000))));await act(async()=>{await access.signIn('employee','private-password')});expect(access.session?.role).toBe('reader');expect(localStorage.length).toBe(0);expect(sessionStorage.length).toBe(0)
    await act(async()=>{await vi.advanceTimersByTimeAsync(1000)});expect(access.session).toBeNull()
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json(session())));await act(async()=>{await access.signIn('employee','private-password')});await act(async()=>root.render(<Harness apiBase="https://other.example.test"/>));expect(access.session).toBeNull();await act(async()=>root.unmount())
  })
  it('uses employee credentials only for the selected HTTPS service',async()=>{const fetchMock=vi.fn().mockResolvedValue(json(session()));vi.stubGlobal('fetch',fetchMock);await loginReader(base,' employee ',' password ');expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({username:'employee',password:' password '});expect(fetchMock.mock.calls[0][1].credentials).toBe('omit');expect(localStorage.length).toBe(0)})
})
