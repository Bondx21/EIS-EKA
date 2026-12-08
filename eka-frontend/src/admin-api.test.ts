import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { addText, adminBase, AdminError, loginAdmin, logoutAdmin, MAX_PDF_BYTES, uploadPdf, verifyAdmin } from './admin-api'

const base='https://admin.example.test'
const session=()=>({username:'library-admin',access_token:'test-session-token',token_type:'bearer',expires_at:new Date(Date.now()+3_600_000).toISOString()})
const indexed={status:'indexed',document:'procedure.pdf',documents:3,indexed_sections:8,added_sections:2}
const json=(body:unknown,status=200)=>new Response(JSON.stringify(body),{status})
beforeEach(()=>{localStorage.clear();sessionStorage.clear()})
afterEach(()=>{vi.unstubAllGlobals();vi.restoreAllMocks();vi.useRealTimers()})

describe('admin transport and validation',()=>{
  it('allows HTTPS and local development but rejects credentials over remote HTTP',()=>{
    expect(adminBase('https://example.test/')).toBe('https://example.test')
    expect(adminBase('http://localhost:8000')).toBe('http://localhost:8000')
    expect(()=>adminBase('http://example.test')).toThrow('requires HTTPS')
  })
  it('sends credentials only to the explicit API and does not persist them',async()=>{
    const fetchMock=vi.fn().mockResolvedValue(json(session()))
    vi.stubGlobal('fetch',fetchMock)
    const result=await loginAdmin(base,' library-admin ',' password with spaces ')
    expect(result.username).toBe('library-admin')
    const [url,init]=fetchMock.mock.calls[0]
    expect(url).toBe(`${base}/api/admin/login`)
    expect(JSON.parse(init.body)).toEqual({username:'library-admin',password:' password with spaces '})
    expect(init.credentials).toBe('omit')
    expect(localStorage.length).toBe(0);expect(sessionStorage.length).toBe(0)
  })
  it.each([404,405,503])('reports undeployed login capability for HTTP %s',async status=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({},status)))
    await expect(loginAdmin(base,'admin','password')).rejects.toThrow(/backend/)
  })
  it('rejects expired or malformed tokens',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({...session(),expires_at:new Date(Date.now()-100).toISOString()})))
    await expect(loginAdmin(base,'admin','password')).rejects.toThrow(/expired/)
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({...session(),token_type:'unknown'})))
    await expect(loginAdmin(base,'admin','password')).rejects.toThrow(/invalid admin token/)
  })
  it('passes bearer authorization for verification and revocation',async()=>{
    const fetchMock=vi.fn().mockResolvedValueOnce(json(session())).mockResolvedValueOnce(json({status:'logged_out'}))
    vi.stubGlobal('fetch',fetchMock)
    await verifyAdmin(base,'opaque-token');await logoutAdmin(base,'opaque-token')
    for(const call of fetchMock.mock.calls){expect(call[1].headers.get('Authorization')).toBe('Bearer opaque-token');expect(call[1].credentials).toBe('omit')}
  })
  it('uploads multipart with bearer authorization and lets the browser set its boundary',async()=>{
    const fetchMock=vi.fn().mockResolvedValue(json(indexed));vi.stubGlobal('fetch',fetchMock)
    const file=new File(['%PDF-test'],'procedure.pdf',{type:'application/pdf'})
    await expect(uploadPdf(base,'opaque-token',file)).resolves.toEqual(indexed)
    const init=fetchMock.mock.calls[0][1]
    expect(init.body).toBeInstanceOf(FormData)
    expect(init.body.get('file').name).toBe('procedure.pdf')
    expect(init.headers.has('Content-Type')).toBe(false)
    expect(init.headers.get('Authorization')).toBe('Bearer opaque-token')
  })
  it('rejects invalid PDF names, empty data, and oversize before sending a request',async()=>{
    const fetchMock=vi.fn();vi.stubGlobal('fetch',fetchMock)
    for(const file of [new File(['text'],'bad.txt'),new File([],'empty.pdf'),new File([new Uint8Array(MAX_PDF_BYTES+1)],'large.pdf')])await expect(uploadPdf(base,'token',file)).rejects.toThrow(/non-empty PDF/)
    expect(fetchMock).not.toHaveBeenCalled()
  })
  it('submits text using the server contract and rejects empty or excessive source content',async()=>{
    const fetchMock=vi.fn().mockResolvedValue(json(indexed));vi.stubGlobal('fetch',fetchMock)
    await addText(base,'token',' Procedure ','An official procedure with sufficient information.')
    const init=fetchMock.mock.calls[0][1]
    expect(JSON.parse(init.body)).toEqual({title:'Procedure',text:'An official procedure with sufficient information.'})
    expect(init.headers.get('Content-Type')).toBe('application/json')
    await expect(addText(base,'token','x','short')).rejects.toThrow(/3–120/)
    await expect(addText(base,'token','title','x'.repeat(200_001))).rejects.toThrow(/200,000/)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
  it('recognizes keyword-searchable text and PDFs when semantic indexing is unavailable',async()=>{
    const searchable = { ...indexed, status: 'searchable', indexed_sections: 0 }
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => json(searchable)))
    await expect(addText(base, 'token', 'Procedure', 'An official procedure with sufficient information.')).resolves.toEqual(searchable)
    await expect(uploadPdf(base, 'token', new File(['%PDF-test'], 'procedure.pdf'))).resolves.toEqual(searchable)
  })
  it('preserves HTTP401 for session invalidation and HTTP409 for duplicate guidance',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({},401)))
    await expect(addText(base,'token','title','Official information long enough to index.')).rejects.toMatchObject({status:401,uncertain:false})
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({},409)))
    await expect(addText(base,'token','title','Official information long enough to index.')).rejects.toMatchObject({status:409,uncertain:false})
  })
  it('treats unavailable indexing and unreadable success as unknown outcomes requiring a catalogue check',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({},503)))
    await expect(addText(base,'token','title','Official information long enough to index.')).rejects.toMatchObject({status:503,uncertain:true,message:expect.stringContaining('storage')})
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({...indexed,status:'accepted'})))
    await expect(addText(base,'token','title','Official information long enough to index.')).rejects.toMatchObject({uncertain:true})
  })
  it('times out ingestion without automatically retrying and reports an unknown outcome',async()=>{
    vi.useFakeTimers()
    const fetchMock=vi.fn().mockImplementation(()=>new Promise(()=>{}));vi.stubGlobal('fetch',fetchMock)
    const request=addText(base,'token','title','Official information long enough to index.')
    const assertion=expect(request).rejects.toMatchObject({uncertain:true,message:expect.stringContaining('status is unknown')})
    await vi.advanceTimersByTimeAsync(300_000);await assertion
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})
