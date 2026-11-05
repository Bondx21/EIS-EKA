import { afterEach, describe, expect, it, vi } from 'vitest'
import { askQuestion, fetchDocumentList, parseSource, publicSourceUrl } from './api'
import { normalizeHistory } from './history'

afterEach(()=>vi.unstubAllGlobals())
describe('real source metadata and scope',()=>{
  it('retains returned provenance and rejects executable or credential-bearing links',()=>{
    expect(publicSourceUrl('javascript:alert(1)')).toBeNull()
    expect(publicSourceUrl('https://secret:token@example.com/doc')).toBeNull()
    expect(publicSourceUrl('https://global.toyota/en/company/vision-and-philosophy/production-system/')).toMatch(/^https:/)
    expect(parseSource({document:'tps.txt',title:'Production system',company:'Toyota',source_url:'javascript:alert(1)',corpus_type:'public_company_reference'})).toMatchObject({title:'Production system',company:'Toyota',source_url:null,corpus_type:'public_company_reference'})
  })
  it('uses actual database counts and pending catalogue status',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response(JSON.stringify({documents:['tps.txt'],catalogue:[{document:'tps.txt',title:'TPS',company:'Toyota',status:'indexed',sections:10},{document:'safety.pdf',status:'pending',sections:0}],companies:['Toyota'],database:{engine:'sqlite',sources:2,chunks:10}}))))
    const result=await fetchDocumentList('https://example.com')
    expect(result.catalogue?.[1]).toMatchObject({document:'safety.pdf',status:'pending',sections:0})
    expect(result.database).toEqual({engine:'sqlite',sources:2,chunks:10})
    expect(result.documents).toEqual(['tps.txt'])
  })
  it('forwards selected company and only accepts bounded backend suggestions',async()=>{
    const fetchMock=vi.fn().mockResolvedValue(new Response(JSON.stringify({answer:'Not enough evidence.',grounded:false,sources:[],scope:'Toyota',suggested_questions:['How does Just-in-Time work?','x','How does Just-in-Time work?',42]})))
    vi.stubGlobal('fetch',fetchMock)
    const response=await askQuestion('How does Toyota work?',null,5,'https://example.com',undefined,'Toyota')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toMatchObject({company:'Toyota'})
    expect(response.suggested_questions).toEqual(['How does Just-in-Time work?','x'])
    expect(response.scope).toBe('Toyota')
  })
  it('preserves source and company provenance through history normalization',()=>{
    const history=normalizeHistory([{id:'one',title:'TPS',created:1,updated:2,company:'Toyota',messages:[{id:'a',role:'assistant',text:'Two pillars [S1]',ts:2,grounded:true,scope:'Toyota',suggestedQuestions:['What is jidoka?'],sources:[{document:'tps.txt',company:'Toyota',source_url:'https://global.toyota/'}]}]}])
    expect(history[0].company).toBe('Toyota')
    expect(history[0].messages[0]).toMatchObject({scope:'Toyota',suggestedQuestions:['What is jidoka?'],sources:[{company:'Toyota',source_url:'https://global.toyota/'}]})
  })
})
