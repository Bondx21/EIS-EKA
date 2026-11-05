import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { answerGuidance, answerStatus } from './knowledge'
import { AskView } from './views/AskView'
import type { Convo } from './history'
;(globalThis as typeof globalThis & {IS_REACT_ACT_ENVIRONMENT:boolean}).IS_REACT_ACT_ENVIRONMENT=true
afterEach(()=>vi.unstubAllGlobals())

describe('truthful answer failure guidance',()=>{
  it.each(['embedding_error','llm_error','generation_error','invalid_evidence'])('distinguishes %s from absent facts',reason=>{
    expect(answerStatus(false,reason)).toBe('Answer temporarily unavailable')
    expect(answerGuidance(reason,5)).toContain('could not complete this answer reliably')
    expect(answerGuidance(reason,5)).not.toContain('do not establish the answer')
  })
  it('directs pending indexes and unknown companies to the correct recovery action',()=>{
    expect(answerStatus(false,'index_unavailable')).toContain('indexing')
    expect(answerGuidance('index_unavailable')).toContain('retry after indexing completes')
    expect(answerGuidance('unknown_company')).toContain('Choose a company from the current list')
    expect(answerStatus(false,'insufficient_evidence')).toBe('No supported answer yet')
    expect(answerGuidance('insufficient_evidence',5)).toContain('do not establish the answer')
  })
  it('separates model and quota failures from missing company knowledge',()=>{
    expect(answerStatus(false,'generation_error','model_unavailable')).toBe('Configured answer model unavailable')
    expect(answerGuidance('generation_error',5,'quota_exhausted')).toContain('billing or quota')
    expect(answerGuidance('generation_error',5,'model_unavailable')).toContain('model selection')
    expect(answerGuidance('embedding_error',0,'provider_access_denied')).toContain('model permissions')
  })
  it('refreshes actual company and public-source choices when returning from the library',async()=>{
    const empty={documents:[],catalogue:[],companies:[]}
    const ready={documents:['tps.txt'],catalogue:[{document:'tps.txt',company:'Toyota Motor Corporation',status:'indexed',corpus_type:'public_company_reference'}],companies:['Toyota Motor Corporation']}
    const fetchMock=vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(empty))).mockImplementation(()=>Promise.resolve(new Response(JSON.stringify(ready))))
    vi.stubGlobal('fetch',fetchMock)
    const element=document.createElement('div'),root=createRoot(element)
    const convo:Convo={id:'one',title:'New conversation',created:1,updated:1,messages:[]}
    const render=(active:boolean)=>root.render(<AskView convo={convo} apiBase="https://example.com" onUpdate={()=>{}} onBusyChange={()=>{}} toast={()=>{}} active={active}/>)
    await act(async()=>render(true))
    expect(element.querySelector('#company-scope')).toBeNull()
    await act(async()=>render(false))
    expect(fetchMock).toHaveBeenCalledTimes(1)
    await act(async()=>render(true))
    expect(element.querySelector('#company-scope')?.textContent).toContain('Toyota Motor Corporation')
    expect(element.textContent).toContain('Toyota public reference collection')
    expect(fetchMock).toHaveBeenCalledTimes(2)
    await act(async()=>root.unmount())
  })
})
