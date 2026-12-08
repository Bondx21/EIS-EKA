import { useEffect, useRef, useState } from 'react'
import { ApiError, askQuestion, fetchDocumentList } from '../api'
import type { DepartmentState } from '../hooks/useDepartments'
import { uid, isConversationalReply, type Convo, type Msg } from '../history'
import type { Toast } from '../types'
import { Icon, Logo } from '../components/Icon'
import { Badge } from '../components/Ui'
import { SourcePanel } from '../components/SourcePanel'
import { AnswerText } from '../components/AnswerText'
import { answerStatus, answerGuidance } from '../knowledge'

const prompts = [
  { icon: 'settings', title: 'Machine breakdown', text: 'What should an operator do during a machine breakdown?', note: 'Find the next steps to take' },
  { icon: 'check-circle', title: 'Product quality', text: 'How is a product defect handled?', note: 'Understand the defect procedure' },
  { icon: 'shield', title: 'Workplace safety', text: 'What PPE is required before entering the production floor?', note: 'Check the production floor requirements' },
  { icon: 'layers', title: 'Inventory handling', text: 'What is the procedure for inventory handling?', note: 'Look up handling guidelines' },
] as const

const manufacturingPrompts = [
  {icon:'layers',title:'Production principles',text:'What are the two pillars of the Toyota Production System?'},
  {icon:'settings',title:'Just-in-Time',text:'How does Toyota explain Just-in-Time production?'},
  {icon:'shield',title:'Supplier safety',text:'What does Toyota ask suppliers to do for employee safety and health?'},
  {icon:'check-circle',title:'Green procurement',text:'What are Toyota’s environmental expectations for suppliers?'},
] as const

interface AskViewProps { convo: Convo; apiBase: string; onUpdate: (conversation: Convo) => void; onBusyChange: (busy: boolean) => void; toast: Toast; openLibrary?: () => void; active?:boolean; catalogueRevision?:number;token?:string;departments?:DepartmentState;onUnauthorized?:(token:string)=>void }
const dateInfo = (timestamp: number) => {
  const date = new Date(timestamp)
  return timestamp > 0 && Number.isFinite(date.getTime()) ? { iso: date.toISOString(), text: date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }), full: date.toLocaleString() } : { iso: undefined, text: 'Time unavailable', full: 'Timestamp unavailable' }
}

export function AskView({ convo, apiBase, onUpdate, onBusyChange, toast, openLibrary, active=true, catalogueRevision,token,departments,onUnauthorized }: AskViewProps) {
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [waking, setWaking] = useState(false)
  const [validation, setValidation] = useState('')
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(null)
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null)
  const [revealToken, setRevealToken] = useState(0)
  const [evidenceOpen, setEvidenceOpen] = useState(false)
  const [company,setCompany] = useState(convo.company || '')
  const [department,setDepartment] = useState(convo.department || '')
  const [companies,setCompanies] = useState<string[]>([])
  const [publicReference,setPublicReference] = useState(false)
  const current = useRef(convo)
  const running = useRef(false)
  const mounted = useRef(true)
  const requestGeneration=useRef(0),principal=useRef(token);principal.current=token
  const controller = useRef<AbortController | null>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const composer = useRef<HTMLTextAreaElement>(null)
  const slowTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const evidenceDialog = useRef<HTMLDialogElement>(null)
  const evidenceOpener = useRef<HTMLElement | null>(null)
  current.current = convo

  useEffect(() => {
    setDraft(''); setValidation(''); setSelectedMessageId(null); setSelectedIndex(null); setRevealToken(0); setEvidenceOpen(false); setCompany(convo.company || '');setDepartment(convo.department||'')
  }, [convo.id])
  useEffect(()=>{
    if(!active)return
    const requestController = new AbortController()
    setCompanies([]);setPublicReference(false)
    void fetchDocumentList(apiBase,{signal:requestController.signal,token}).then(result=>{
      if(requestController.signal.aborted)return
      setCompanies(result.companies || [])
      setPublicReference(Boolean(result.catalogue?.some(source=>(source.status==='indexed'||source.status==='searchable') && source.corpus_type==='public_company_reference' && source.company?.toLowerCase().includes('toyota'))))
    }).catch(error=>{if(error instanceof ApiError&&error.status===401&&token)onUnauthorized?.(token)})
    return()=>requestController.abort()
  },[apiBase,active,catalogueRevision,token])
  useEffect(()=>{requestGeneration.current++;controller.current?.abort();running.current=false;setBusy(false);setWaking(false);onBusyChange(false);setEvidenceOpen(false);setSelectedMessageId(null);setSelectedIndex(null)},[token])
  useEffect(()=>{setCompany('');setEvidenceOpen(false)},[apiBase])
  useEffect(()=>{if(!active)setEvidenceOpen(false)},[active])
  useEffect(() => {
    const dialog = evidenceDialog.current
    if (!dialog) return
    if (evidenceOpen && active) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') dialog.showModal()
        else dialog.setAttribute('open', '')
      }
    } else {
      if (dialog.open) {
        if (typeof dialog.close === 'function') dialog.close()
        else dialog.removeAttribute('open')
      }
      if (evidenceOpener.current?.isConnected && active) evidenceOpener.current.focus({preventScroll:true})
      evidenceOpener.current = null
    }
  }, [evidenceOpen, active])
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; controller.current?.abort(); if (slowTimer.current) clearTimeout(slowTimer.current) }
  }, [])
  useEffect(() => {
    const element = scroll.current
    if (element) element.scrollTop = element.scrollHeight
  }, [convo.messages.length, busy])
  useEffect(() => {
    const element = composer.current
    if (!element) return
    element.style.height = 'auto'
    element.style.height = `${Math.max(76, Math.min(element.scrollHeight, 200))}px`
  }, [draft, convo.messages.length])

  const publish = (conversation: Convo) => { current.current = conversation; onUpdate(conversation) }
  const request = async (question: string, retryId?: string) => {
    if (running.current) return
    const clean = question.trim()
    if (clean.length < 1 || clean.length > 2000) { setValidation('Enter a message between 1 and 2,000 characters.'); composer.current?.focus(); return }
    const previous = current.current
    const differentApi = Boolean(previous.apiBase && previous.apiBase !== apiBase)
    const differentScope = previous.messages.length > 0 && (previous.company || '') !== company
    const differentDepartment=previous.messages.length>0&&(previous.department||'')!==department
    const differentAccess=previous.messages.length>0&&Boolean(previous.privateAccess)!==Boolean(token)
    const original = differentApi || differentScope || differentDepartment || differentAccess ? { id: uid(), title: 'New conversation', created: Date.now(), updated: Date.now(), messages: [], apiBase, company:company||null,department:department||null,privateAccess:Boolean(token) } : previous
    if (differentApi || differentScope || differentDepartment || differentAccess) { retryId = undefined; toast(differentApi ? 'Starting a separate conversation for the currently saved API.' : 'Starting a new conversation for the selected knowledge scope.') }
    const retryIndex = retryId ? original.messages.findIndex(message => message.id === retryId && message.error) : -1
    if (retryId && retryIndex < 0) return
    running.current = true; setBusy(true); onBusyChange(true); setWaking(false); setValidation('')
    const generation=++requestGeneration.current,usedToken=token
    const start = performance.now()
    const requestController = new AbortController(); controller.current = requestController
    slowTimer.current = setTimeout(() => { if (mounted.current) setWaking(true) }, 12_000)
    const sentAt = Date.now()
    const conversation: Convo = {
      ...original,
      apiBase: original.apiBase ?? apiBase,
      company:company||null,
      department:department||null,
      privateAccess:Boolean(token),
      title: original.messages.length ? original.title : clean.slice(0, 80),
      updated: sentAt,
      messages: retryId ? original.messages.filter(message => message.id !== retryId) : [...original.messages, { id: uid(), role: 'user', text: clean, ts: sentAt }],
    }
    publish(conversation)
    if (!retryId) setDraft('')
    try {
      const contextMessages=retryIndex>=0?original.messages.slice(0,Math.max(0,retryIndex-1)):original.messages
      const context=contextMessages.filter(message=>message.role==='user').slice(-6).map(message=>({question:message.text}))
      const result = await askQuestion(clean, department||null, 5, apiBase, { signal: requestController.signal,token }, company || null,context)
      if (!mounted.current||generation!==requestGeneration.current||principal.current!==usedToken) return
      const answer: Msg = { id: retryId ?? uid(), role: 'assistant', text: result.answer, ts: Date.now(), grounded: result.grounded, refusal: result.refusal_reason, sources: result.sources, ms: Math.round(performance.now() - start), ...(result.suggested_questions ? {suggestedQuestions:result.suggested_questions} : {}), ...('scope' in result ? {scope:result.scope} : {}), ...('department_scope' in result?{departmentScope:result.department_scope}:{}), ...('service_error' in result?{serviceError:result.service_error}:{}), ...('model_used' in result?{modelUsed:result.model_used}:{}), ...(result.answer_method?{answerMethod:result.answer_method}:{}) }
      const latest = current.current
      const messages = [...latest.messages]
      if (retryIndex >= 0) messages.splice(retryIndex, 0, answer)
      else messages.push(answer)
      publish({ ...latest, messages, updated: Date.now() })
      setSelectedMessageId(answer.id); setSelectedIndex(null); setRevealToken(0)
    } catch (error) {
      if (!mounted.current||generation!==requestGeneration.current) return
      if(error instanceof ApiError&&error.status===401&&usedToken){onUnauthorized?.(usedToken);return}
      const failure: Msg = { id: retryId ?? uid(), role: 'assistant', text: error instanceof ApiError ? error.message : 'The request could not complete. Please retry or test the connection in Settings.', ts: Date.now(), error: true, errorKind: error instanceof ApiError ? error.kind : 'network' }
      const latest = current.current
      const messages = [...latest.messages]
      if (retryIndex >= 0) messages.splice(retryIndex, 0, failure)
      else messages.push(failure)
      publish({ ...latest, messages, updated: Date.now() })
      setSelectedMessageId(failure.id); setSelectedIndex(null); setRevealToken(0)
    } finally {
      if (slowTimer.current) clearTimeout(slowTimer.current)
      if(generation===requestGeneration.current){controller.current = null; running.current = false
      if (mounted.current) { setBusy(false); setWaking(false); onBusyChange(false) }}
    }
  }
  const retry = (message: Msg) => {
    const messages = current.current.messages
    const index = messages.findIndex(entry => entry.id === message.id)
    const question = messages.slice(0, index).reverse().find(entry => entry.role === 'user')
    if (question) void request(question.text, message.id)
    else toast('The original question is unavailable. Enter your question again.')
  }
  const rate = (id: string, value: 'up' | 'down') => {
    const latest = current.current
    publish({ ...latest, messages: latest.messages.map(message => message.id === id ? { ...message, feedback: message.feedback === value ? undefined : value } : message) })
    toast('Feedback recorded for this browser session')
  }
  const copy = async (text: string) => {
    try { if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable'); await navigator.clipboard.writeText(text); toast('Answer copied') }
    catch { toast('Copy unavailable. Select the answer and copy it manually.') }
  }
  const selectSources = (messageId: string, index: number | null) => {
    if (!evidenceOpen) evidenceOpener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setSelectedMessageId(messageId); setSelectedIndex(index); setRevealToken(value => value + 1); setEvidenceOpen(true)
  }
  const latestAssistant = [...convo.messages].reverse().find(message => message.role === 'assistant')
  const shownMessage = convo.messages.find(message => message.id === selectedMessageId) ?? latestAssistant
  const backendSuggestions = latestAssistant?.suggestedQuestions || []
  const followups = !latestAssistant?.error && backendSuggestions.length ? backendSuggestions : latestAssistant?.grounded === true && !latestAssistant.error ? [...new Set([...new Set((latestAssistant.sources ?? []).map(source => source.title || source.document).filter(name => name && name !== 'Document not reported'))].slice(0, 2).map(name => `What does "${name}" say about this topic?`.slice(0, 2000)))] : []
  const shownPrompts = publicReference ? manufacturingPrompts : prompts
  const scopeControl = <>{companies.length > 0 ? <div className="chat-company-picker"><label className="sr-only" htmlFor="company-scope">Company scope</label><Icon name="department" size={15}/><select id="company-scope" value={company} disabled={busy} onChange={event=>setCompany(event.target.value)}><option value="">All companies</option>{companies.map(name=><option key={name} value={name}>{name}</option>)}</select></div> : <span className="composer-source-label"><Icon name="book" size={15}/>Company knowledge</span>}{Boolean(departments?.data?.departments.length)&&<div className="chat-company-picker"><label className="sr-only" htmlFor="department-scope">Department scope</label><select id="department-scope" value={department} disabled={busy} onChange={event=>setDepartment(event.target.value)}><option value="">All accessible departments</option>{departments?.data?.departments.map(entry=><option key={entry.id} value={entry.id}>{entry.name}</option>)}</select></div>}</>

  const composerForm = <div className="chat-composer-dock"><form className={`composer chat-composer${busy ? ' composer-busy' : ''}`} onSubmit={event => { event.preventDefault(); void request(draft) }}>
    <label className="sr-only" htmlFor="question-composer">Ask a question about company documents</label>
    <textarea id="question-composer" className="composer-textarea" ref={composer} value={draft} maxLength={2000} placeholder="Ask EKA anything about your documents…" rows={2} aria-describedby="composer-help composer-validation" onChange={event => { setDraft(event.target.value); setValidation('') }} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) { event.preventDefault(); void request(draft) } }} />
    <div className="composer-bottom">
      <div className="composer-tools">{openLibrary&&<button className="composer-library-button" type="button" onClick={openLibrary} aria-label="Browse source library" title="Browse source library"><Icon name="plus" size={20}/></button>}{scopeControl}</div>
      {draft.length > 1700 && <span className="composer-count">{draft.length}/2000</span>}
      <button className="button composer-send" type="submit" disabled={busy || draft.trim().length < 1} aria-label={busy ? 'Waiting for the API answer' : 'Send question to the live API'} title={busy?'Waiting for an answer':'Send question'}><span className="sr-only">{busy ? 'Asking…' : 'Ask AI'}</span>{busy ? <span className="send-pending" aria-hidden="true"/> : <Icon name="arrow-up-right" size={21}/>}</button>
    </div>
    {validation && <p className="field-error" id="composer-validation" role="alert">{validation}</p>}
  </form><p className="composer-hint" id="composer-help"><kbd>Enter</kbd> to send · <kbd>Shift + Enter</kbd> for a new line</p></div>

  return <div className={`ask-layout chat-first-layout${convo.messages.length === 0 ? ' ask-layout-empty' : ' ask-layout-thread'}`}>
    <div className="ask-main">
      {!convo.messages.length && <section className="ask-welcome">
        <div className="welcome-mark" aria-hidden="true"><span className="welcome-mark-ring"/><Logo size={52}/></div>
        <p className="welcome-eyebrow">ENTERPRISE KNOWLEDGE ASSISTANT</p>
        <h2>What would you like<br className="welcome-line-break"/> to know?</h2>
        <p className="welcome-description">Clear answers from your company’s documents.<br/>The sources are always one click away.</p>
        {composerForm}
        <section className="prompt-section" aria-label="Suggested questions">
          <div className="prompt-grid">{shownPrompts.map((prompt, index) => <button className="prompt-card" style={{animationDelay:`${90 + index * 55}ms`}} key={prompt.title} onClick={() => void request(prompt.text)} disabled={busy}>
            <span className="prompt-icon"><Icon name={prompt.icon} size={18} /></span>
            <span className="prompt-content"><strong>{prompt.title}</strong><span>{prompt.text}</span></span>
            <Icon name="arrow-up-right" size={15} />
          </button>)}</div>
        </section>
        {publicReference&&<p className="public-reference-note"><Icon name="globe" size={13}/>Toyota public reference collection</p>}
      </section>}
      {convo.apiBase && convo.apiBase !== apiBase && <div className="note chat-api-note"><Icon name="info" size={16}/><p>This conversation used a different API. A new question starts a separate conversation with your saved connection.</p></div>}
      {convo.messages.length > 0 && <div className="thread-scroll" ref={scroll}><div className="conversation-thread" role="log" aria-live="polite" aria-relevant="additions">{convo.messages.map((message, index) => {
        const time = dateInfo(message.ts)
        const assistant = message.role === 'assistant'
        const conversational = assistant && isConversationalReply(message)
        return <article className={`chat-message ${assistant ? 'message-assistant' : 'message-user'}${message.error ? ' message-error' : ''}`} aria-label={assistant?'EKA answer':'Your question'} key={`${message.id}-${index}`}><div className="message-heading"><span className={`message-avatar${assistant ? ' assistant-avatar' : ''}`}>{assistant ? <Logo size={29}/> : <Icon name="ask" size={17} />}</span><span className="message-author">{assistant ? 'EKA' : 'You'}</span><time className="message-time" dateTime={time.iso} title={time.full}>{time.text}</time>{typeof message.ms === 'number' && <span className="message-duration">{(message.ms / 1000).toFixed(1)} s</span>}</div>
          {assistant && !message.error && !conversational && <div className={`answer-status evidence-status ${message.grounded===false?'evidence-incomplete':''}`}><span className="evidence-status-icon"><Icon name={message.grounded === true ? 'check-circle' : 'info'} size={14} /></span><span>{answerStatus(message.grounded,message.refusal,message.serviceError)}</span>{message.scope&&<span className="evidence-scope">{message.scope}</span>}</div>}
          {message.error && <div className="answer-status"><Badge tone="danger"><Icon name="alert" size={14} />Request failed</Badge></div>}
          <div className="message-body" role={message.error ? 'alert' : undefined}>{assistant && !message.error ? <AnswerText text={message.text} sources={message.sources} onCitation={index=>selectSources(message.id,index)}/> : <span>{message.text}</span>}</div>
          {assistant && !message.error && !conversational && message.grounded===false && <div className="answer-next-step"><p>{answerGuidance(message.refusal,message.sources?.length,message.serviceError)}</p><div>{Boolean(message.sources?.length)&&<button className="text-button" onClick={()=>selectSources(message.id,null)}>Inspect related passages<Icon name="arrow-right" size={13}/></button>}{openLibrary&&<button className="text-button" onClick={openLibrary}>Explore source library<Icon name="arrow-right" size={13}/></button>}<button className="text-button" onClick={()=>composer.current?.focus()}>Refine your question<Icon name="arrow-right" size={13}/></button></div></div>}
          {assistant && !message.error && !conversational && <details className="answer-technical"><summary>Answer details</summary><dl><div><dt>Backend grounding</dt><dd>{message.grounded===true?'true':message.grounded===false?'false':'Not recorded'}</dd></div>{message.refusal&&<div><dt>Reason</dt><dd><code>{message.refusal}</code></dd></div>}{message.modelUsed&&<div><dt>Answer model</dt><dd>{message.modelUsed}</dd></div>}{message.departmentScope&&<div><dt>Department</dt><dd>{message.departmentScope}</dd></div>}<div><dt>Retrieved passages</dt><dd>{message.sources?.length ?? 0}</dd></div></dl></details>}
          {assistant && <div className="answer-actions">{message.error ? <button className="text-button" disabled={busy} onClick={() => retry(message)}><Icon name="refresh" size={15} />Retry this question</button> : <><button className="text-button chat-action-icon" aria-label="Copy answer" title="Copy answer" onClick={() => void copy(message.text)}><Icon name="copy" size={16} /><span className="sr-only">Copy answer</span></button><button className="text-button chat-action-icon" aria-pressed={message.feedback === 'up'} title="Helpful" aria-label="Mark answer helpful, stored in this browser" onClick={() => rate(message.id, 'up')}><Icon name="thumbs-up" size={16} /><span className="sr-only">Helpful</span></button><button className="text-button chat-action-icon" aria-pressed={message.feedback === 'down'} title="Not helpful" aria-label="Mark answer not helpful, stored in this browser" onClick={() => rate(message.id, 'down')}><Icon name="thumbs-down" size={16} /><span className="sr-only">Not helpful</span></button>{Boolean(message.sources?.length) && <button className="text-button view-sources-button" aria-haspopup="dialog" onClick={() => selectSources(message.id, null)}><Icon name="book" size={15} />{message.sources?.length} sources<Icon name="chevron-right" size={13}/></button>}</>}</div>}
        </article>
      })}{busy && <div className="request-loading" role="status" aria-live="polite"><span className="loading-mark" aria-hidden="true"><Logo size={28}/></span><div className="loading-copy"><strong>{waking ? 'Still waiting for the service…' : 'Finding the right sources'}<span className="thinking-dots" aria-hidden="true"><i/><i/><i/></span></strong><p>{waking ? 'The service may be waking up. Your request stays open for up to 120 seconds.' : 'Searching available documents and checking the evidence.'}</p></div></div>}</div></div>}
      {convo.messages.length > 0 && <div className="thread-bottom-area">{followups.length > 0 && !busy && <div className="followup-section"><p>Keep exploring</p><div className="followup-buttons">{followups.map(followup => <button className="followup-button" key={followup} onClick={() => void request(followup)}><Icon name="arrow-up-right" size={14} /><span>{followup}</span></button>)}</div></div>}{composerForm}</div>}
      <p className="ask-disclaimer"><Icon name="shield" size={12} />{token?'Private-session conversations stay in memory and clear when access changes.':'EKA answers from accessible documents.'} Verify critical instructions with the official source.</p>
    </div>
    <dialog className="chat-evidence-dialog" ref={evidenceDialog} aria-labelledby="chat-evidence-title" onCancel={event=>{event.preventDefault();setEvidenceOpen(false)}} onClose={()=>setEvidenceOpen(false)} onClick={event=>{if(event.target===event.currentTarget){const bounds=event.currentTarget.getBoundingClientRect();if(event.clientX<bounds.left||event.clientX>bounds.right||event.clientY<bounds.top||event.clientY>bounds.bottom)setEvidenceOpen(false)}}}>
      <div className="chat-evidence-heading"><div><p className="eyebrow">Behind the answer</p><h2 id="chat-evidence-title">{shownMessage?.grounded===false?'Related passages':'Source details'}</h2></div><button className="icon-button" aria-label="Close source details" onClick={()=>setEvidenceOpen(false)} autoFocus><Icon name="close" size={19}/></button></div>
      {evidenceOpen && active && <SourcePanel key={shownMessage?.id ?? 'empty'} sources={shownMessage?.sources ?? []} messageId={shownMessage?.id} grounded={shownMessage?.grounded} selectedIndex={selectedIndex} revealToken={revealToken} toast={toast} />}
    </dialog>
  </div>
}
