import { useEffect, useRef, useState } from 'react'
import { addText, AdminError, MAX_PDF_BYTES, MAX_SOURCE_TEXT, uploadPdf, type IngestionResult, type SourceClassification } from '../admin-api'
import type { Department } from '../access-api'
import { ClassificationFields } from './ClassificationFields'
import type { AdminAccess } from '../hooks/useAdminSession'
import { Badge } from './Ui'
import { Icon } from './Icon'

export function SourceEntry({admin, apiBase, onIndexed, checkCatalogue, openAccess,departments=[]}: {admin: AdminAccess; apiBase: string; onIndexed: () => void; checkCatalogue: () => Promise<boolean>; openAccess: () => void;departments?:Department[]}) {
  const [mode,setMode] = useState<'pdf'|'text'>('pdf')
  const [file,setFile] = useState<File|null>(null)
  const [title,setTitle] = useState('')
  const [text,setText] = useState('')
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [result,setResult] = useState<IngestionResult|null>(null)
  const [uncertain,setUncertain] = useState(false)
  const [checking,setChecking] = useState(false)
  const [classification,setClassification]=useState<SourceClassification>({company:'',department_ids:['general'],visibility:'private'})
  useEffect(()=>setClassification({company:'',department_ids:['general'],visibility:'private'}),[apiBase,admin.session?.access_token])
  const fileInput = useRef<HTMLInputElement>(null)
  const mounted = useRef(true)
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[])
  const identity = useRef({base:apiBase,token:admin.session?.access_token})
  identity.current = {base:apiBase,token:admin.session?.access_token}
  const canUpdate = (base:string,token:string) => mounted.current && identity.current.base===base && identity.current.token===token
  useEffect(()=>{setBusy(false);setError('');setResult(null);setFile(null);setTitle('');setText('');setUncertain(false);setChecking(false);if(fileInput.current)fileInput.current.value=''},[apiBase,admin.session?.access_token])

  const checkAgain = async () => {
    const token=admin.session?.access_token,base=apiBase
    if(!token || checking)return
    setChecking(true)
    const available = await checkCatalogue()
    if(!canUpdate(base,token))return
    setUncertain(!available); setChecking(false)
    if(available)setError('The catalogue has been refreshed. Check whether your source is listed before submitting it again.')
  }
  const submit = async () => {
    const session=admin.session
    if(!session || busy || uncertain)return
    const base=apiBase,token=session.access_token
    setBusy(true);setError('');setResult(null)
    try {
      if(mode==='pdf' && !file)throw new AdminError('Choose a PDF to upload.')
      if(!classification.department_ids.length)throw new AdminError('Choose at least one department for this source.')
      const next=mode==='pdf' ? await uploadPdf(base,token,file!,classification) : await addText(base,token,title,text,classification)
      if(!canUpdate(base,token))return
      setResult(next);setFile(null);setTitle('');setText('')
      if(fileInput.current)fileInput.current.value=''
      onIndexed()
    }catch(problem){
      if(problem instanceof AdminError && problem.status===401)admin.unauthorized(token)
      if(!canUpdate(base,token))return
      setError(problem instanceof Error ? problem.message : 'The source could not be added.')
      if(problem instanceof AdminError && problem.uncertain){setUncertain(true);setChecking(true);const available=await checkCatalogue();if(canUpdate(base,token)){setChecking(false);setUncertain(!available)}}
    }finally{if(canUpdate(base,token))setBusy(false)}
  }
  if(!admin.session)return <section className="panel source-locked"><div className="source-locked-copy"><Icon name="shield" size={22}/><div><h3>Add official sources</h3><p className="muted">Sign in as admin to upload a PDF or enter source text.</p></div></div><button className="button button-secondary" onClick={openAccess}>Admin sign-in<Icon name="arrow-right" size={16}/></button></section>

  return <section className="panel source-entry">
    <div className="section-heading"><div><p className="eyebrow">Admin workspace</p><h3>Add a source to the library</h3><p className="muted">New sources become available to Ask AI when the server confirms they are searchable.</p></div><Badge tone="success"><Icon name="shield" size={13}/>{admin.session.username}</Badge></div>
    <div className="source-tabs" role="group" aria-label="Source type"><button className={mode==='pdf'?'selected':''} type="button" aria-pressed={mode==='pdf'} disabled={busy} onClick={()=>{setMode('pdf');setError('');setResult(null)}}><Icon name="file" size={17}/>Upload PDF</button><button className={mode==='text'?'selected':''} type="button" aria-pressed={mode==='text'} disabled={busy} onClick={()=>{setMode('text');setError('');setResult(null)}}><Icon name="book" size={17}/>Enter text</button></div>
    <form className="source-form" onSubmit={event=>{event.preventDefault();void submit()}}>
      <ClassificationFields value={classification} onChange={setClassification} departments={departments} disabled={busy}/>
      {mode==='pdf' ? <div className="pdf-upload-box"><div className="admin-symbol"><Icon name="file" size={28}/></div><label className="field" htmlFor="source-pdf"><span>Choose a PDF document</span><input ref={fileInput} id="source-pdf" type="file" accept=".pdf,application/pdf" required disabled={busy} onChange={event=>{const picked=event.target.files?.[0]??null;setFile(picked);setError(picked && (picked.size>MAX_PDF_BYTES || picked.size===0 || !picked.name.toLowerCase().endsWith('.pdf'))?'Choose a non-empty PDF of at most 10 MiB.':'');setResult(null)}}/></label><p className="field-help muted">Up to 10 MiB and 300 pages. Use PDFs with selectable text; scanned images need OCR first.</p></div> : <>
        <label className="field" htmlFor="source-title"><span>Source title</span><input id="source-title" required minLength={3} maxLength={120} disabled={busy} value={title} onChange={event=>setTitle(event.target.value)} placeholder="For example, Machine maintenance procedure"/></label>
        <label className="field" htmlFor="source-text"><span>Official source text</span><textarea id="source-text" required minLength={20} maxLength={MAX_SOURCE_TEXT} rows={9} disabled={busy} value={text} onChange={event=>setText(event.target.value)} placeholder="Paste the policy, procedure, or reference information here…" aria-describedby="source-text-help"/></label><p id="source-text-help" className="field-help muted">20–200,000 characters. Include the facts and context you want the assistant to cite. <span className="source-count">{text.length.toLocaleString()} / 200,000</span></p>
      </>}
      {(error || uncertain) && <div className="note note-warning" role="alert"><Icon name="alert"/><div><p>{error || 'The previous upload status is unknown. Check the source catalogue before submitting another source.'}</p>{checking&&<p>Refreshing the source catalogue…</p>}{uncertain&&!checking&&<button type="button" className="text-button" onClick={()=>void checkAgain()}>Check source catalogue before retrying</button>}</div></div>}
      {result && <div className="note source-success" role="status"><Icon name="check-circle"/><div><strong>{result.status === 'searchable' ? 'Source saved and searchable' : 'Source indexed successfully'}</strong><p>{result.document} · {result.added_sections} new {result.added_sections === 1 ? 'section' : 'sections'}. {result.status === 'searchable' ? 'Available to Ask AI through keyword search.' : `Your library now has ${result.documents} documents.`}</p></div></div>}
      <div className="source-submit"><p className="muted">{busy?'Uploading and indexing. This can take a few minutes. Keep this page open.':'Add approved content for the selected audience.'}</p><button className="button" type="submit" disabled={busy || uncertain || checking || !classification.department_ids.length || (mode==='pdf'&&(!file||file.size>MAX_PDF_BYTES||file.size===0))}><Icon name={busy?'clock':'plus'} size={17}/>{busy?'Indexing source…':'Add & index source'}</button></div>
    </form>
  </section>
}
