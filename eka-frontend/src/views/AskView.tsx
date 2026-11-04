import { useEffect, useRef, useState } from 'react'
import { ApiError, askQuestion, fetchDocumentList } from '../api'
import { uid, type Convo, type Msg } from '../history'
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

interface AskViewProps { convo: Convo; apiBase: string; onUpdate: (conversation: Convo) => void; onBusyChange: (busy: boolean) => void; toast: Toast; openLibrary?: () => void; active?:boolean; catalogueRevision?:number }
const dateInfo = (timestamp: number) => {
  const date = new Date(timestamp)
  return timestamp > 0 && Number.isFinite(date.getTime()) ? { iso: date.toISOString(), text: date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }), full: date.toLocaleString() } : { iso: undefined, text: 'Time unavailable', full: 'Timestamp unavailable' }
}

export function AskView({ convo, apiBase, onUpdate, onBusyChange, toast, openLibrary, active=true, catalogueRevision }: AskViewProps) {
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [waking, setWaking] = useState(false)
  const [validation, setValidation] = useState('')
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(null)
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null)
  const [revealToken, setRevealToken] = useState(0)
  const [company,setCompany] = useState(convo.company || '')
  const [companies,setCompanies] = useState<string[]>([])
  const [publicReference,setPublicReference] = useState(false)
  const current = useRef(convo)
  const running = useRef(false)
  const mounted = useRef(true)
  const controller = useRef<AbortController | null>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const composer = useRef<HTMLTextAreaElement>(null)
  const slowTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  current.current = convo

  useEffect(() => {
    setDraft(''); setValidation(''); setSelectedMessageId(null); setSelectedIndex(null); setRevealToken(0); setCompany(convo.company || '')
  }, [convo.id])
  useEffect(()=>{
    if(!active)return
    const requestController = new AbortController()
    setCompanies([]);setPublicReference(false)
    void fetchDocumentList(apiBase,{signal:requestController.signal}).then(result=>{
      if(requestController.signal.aborted)return
      setCompanies(result.companies || [])
      setPublicReference(Boolean(result.catalogue?.some(source=>source.status==='indexed' && source.corpus_type==='public_company_reference' && source.company?.toLowerCase().includes('toyota'))))
    }).catch(()=>{/* Optional catalogue support does not prevent chat. */})
    return()=>requestController.abort()
  },[apiBase,active,catalogueRevision])
  useEffect(()=>{setCompany('')},[apiBase])
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; controller.current?.abort(); if (slowTimer.current) clearTimeout(slowTimer.current) }
  }, [])
  useEffect(() => {
    const element = scroll.current
    if (element) element.scrollTop = element.scrollHeight
  }, [convo.messages.length, busy])

  const publish = (conversation: Convo) => { current.current = conversation; onUpdate(conversation) }
  const request = async (question: string, retryId?: string) => {
    if (running.current) return
    const clean = question.trim()
    if (clean.length < 3 || clean.length > 2000) { setValidation('Ask a question between 3 and 2,000 characters.'); composer.current?.focus(); return }
    const previous = current.current
    const differentApi = Boolean(previous.apiBase && previous.apiBase !== apiBase)
    const differentScope = previous.messages.length > 0 && (previous.company || '') !== company
    const original = differentApi || differentScope ? { id: uid(), title: 'New conversation', created: Date.now(), updated: Date.now(), messages: [], apiBase, company:company||null } : previous
    if (differentApi || differentScope) { retryId = undefined; toast(differentApi ? 'Starting a separate conversation for the currently saved API.' : 'Starting a new conversation for the selected company scope.') }
    const retryIndex = retryId ? original.messages.findIndex(message => message.id === retryId && message.error) : -1
    if (retryId && retryIndex < 0) return
    running.current = true; setBusy(true); onBusyChange(true); setWaking(false); setValidation('')
    const start = performance.now()
    const requestController = new AbortController(); controller.current = requestController
    slowTimer.current = setTimeout(() => { if (mounted.current) setWaking(true) }, 12_000)
    const sentAt = Date.now()
    const conversation: Convo = {
      ...original,
      apiBase: original.apiBase ?? apiBase,
      company:company||null,
      title: original.messages.length ? original.title : clean.slice(0, 80),
      updated: sentAt,
      messages: retryId ? original.messages.filter(message => message.id !== retryId) : [...original.messages, { id: uid(), role: 'user', text: clean, ts: sentAt }],
    }
    publish(conversation)
    if (!retryId) setDraft('')
    try {
      const result = await askQuestion(clean, null, 5, apiBase, { signal: requestController.signal }, company || null)
      if (!mounted.current) return
      const answer: Msg = { id: retryId ?? uid(), role: 'assistant', text: result.answer, ts: Date.now(), grounded: result.grounded, refusal: result.refusal_reason, sources: result.sources, ms: Math.round(performance.now() - start), ...(result.suggested_questions ? {suggestedQuestions:result.suggested_questions} : {}), ...('scope' in result ? {scope:result.scope} : {}) }
      const latest = current.current
      const messages = [...latest.messages]
      if (retryIndex >= 0) messages.splice(retryIndex, 0, answer)
      else messages.push(answer)
      publish({ ...latest, messages, updated: Date.now() })
      setSelectedMessageId(answer.id); setSelectedIndex(null); setRevealToken(0)
    } catch (error) {
      if (!mounted.current) return
      const failure: Msg = { id: retryId ?? uid(), role: 'assistant', text: error instanceof ApiError ? error.message : 'The request could not complete. Please retry or test the connection in Settings.', ts: Date.now(), error: true, errorKind: error instanceof ApiError ? error.kind : 'network' }
      const latest = current.current
      const messages = [...latest.messages]
      if (retryIndex >= 0) messages.splice(retryIndex, 0, failure)
      else messages.push(failure)
      publish({ ...latest, messages, updated: Date.now() })
      setSelectedMessageId(failure.id); setSelectedIndex(null); setRevealToken(0)
    } finally {
      if (slowTimer.current) clearTimeout(slowTimer.current)
      controller.current = null; running.current = false
      if (mounted.current) { setBusy(false); setWaking(false); onBusyChange(false) }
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
  const selectSources = (messageId: string, index: number | null) => { setSelectedMessageId(messageId); setSelectedIndex(index); setRevealToken(value => value + 1) }
  const latestAssistant = [...convo.messages].reverse().find(message => message.role === 'assistant')
  const shownMessage = convo.messages.find(message => message.id === selectedMessageId) ?? latestAssistant
  const backendSuggestions = latestAssistant?.suggestedQuestions || []
  const followups = !latestAssistant?.error && backendSuggestions.length ? backendSuggestions : latestAssistant?.grounded === true && !latestAssistant.error ? [...new Set([...new Set((latestAssistant.sources ?? []).map(source => source.title || source.document).filter(name => name && name !== 'Document not reported'))].slice(0, 2).map(name => `What does "${name}" say about this topic?`.slice(0, 2000)))] : []
  const shownPrompts = publicReference ? manufacturingPrompts : prompts
  const scopeControl = companies.length > 0 ? <div className="knowledge-scope"><label htmlFor="company-scope"><Icon name="department" size={16}/><span>Company scope</span></label><select id="company-scope" value={company} disabled={busy} onChange={event=>setCompany(event.target.value)}><option value="">All indexed sources</option>{companies.map(name=><option key={name} value={name}>{name}</option>)}</select>{publicReference&&<span className="scope-source-note">Toyota public reference collection</span>}</div> : null

  const composerForm = <form className={`composer${busy ? ' composer-busy' : ''}`} onSubmit={event => { event.preventDefault(); void request(draft) }}>
    <label className="sr-only" htmlFor="question-composer">Ask a question about company documents</label>
    <textarea id="question-composer" className="composer-textarea" ref={composer} value={draft} maxLength={2000} placeholder="Ask about a procedure, policy, or process…" rows={3} aria-describedby="composer-help composer-validation" onChange={event => { setDraft(event.target.value); setValidation('') }} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) { event.preventDefault(); void request(draft) } }} />
    <div className="composer-bottom"><span className="composer-hint" id="composer-help"><kbd>Enter</kbd> to send <span>·</span> <kbd>Shift + Enter</kbd> for a new line</span><span className="composer-count">{draft.length}/2000</span><button className="button composer-send" type="submit" disabled={busy || draft.trim().length < 3} aria-label={busy ? 'Waiting for the API answer' : 'Send question to the live API'}><span>{busy ? 'Asking…' : 'Ask AI'}</span><Icon name="send" size={17} /></button></div>
    {validation && <p className="field-error" id="composer-validation" role="alert">{validation}</p>}
  </form>

  return <div className={`ask-layout${convo.messages.length === 0 ? ' ask-layout-empty' : ''}`}>
    <div className="ask-main">
      {!convo.messages.length && <section className="ask-welcome">
        <div className="ask-intro"><span className="ask-intro-label"><Logo size={21} />EKA · Enterprise Knowledge Assistant</span></div>
        <p className="welcome-eyebrow">THE KNOWLEDGE WORKSPACE</p>
        <h2>Your next answer<br /><span>starts here.</span></h2>
        <p className="welcome-description">Find the facts, understand the context, and follow every answer back to its source.</p>
        {scopeControl}
        {publicReference&&<p className="public-reference-note"><Icon name="globe" size={14}/>This collection contains Toyota’s public manufacturing references. Add your company’s approved documents for internal procedures.</p>}
        {composerForm}
        <section className="prompt-section" aria-label="Suggested questions">
          <div className="prompt-section-heading"><h3>{publicReference?'Explore the reference collection':'Start with a question'}</h3><span>{publicReference?'Toyota manufacturing':'Suggested topics'}</span></div>
          <div className="prompt-grid">{shownPrompts.map((prompt, index) => <button className="prompt-card" key={prompt.title} onClick={() => void request(prompt.text)} disabled={busy}>
            <span className="prompt-index" aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
            <span className="prompt-icon"><Icon name={prompt.icon} size={22} /></span>
            <span className="prompt-content"><strong>{prompt.title}</strong><span>{prompt.text}</span></span>
            <Icon name="arrow-up-right" size={17} />
          </button>)}</div>
        </section>
      </section>}
      {convo.apiBase && convo.apiBase !== apiBase && <div className="note" style={{marginBottom:16}}><Icon name="info" size={16}/><p>This conversation used a different API. A new question or retry starts a separate conversation for the currently saved API.</p></div>}
      {convo.messages.length > 0 && scopeControl}
      {convo.messages.length > 0 && <div className="thread-scroll" ref={scroll}><div className="conversation-thread" role="log" aria-live="polite" aria-relevant="additions">{convo.messages.map((message, index) => {
        const time = dateInfo(message.ts)
        const assistant = message.role === 'assistant'
        return <article className={`chat-message ${assistant ? 'message-assistant' : 'message-user'}${message.error ? ' message-error' : ''}`} key={`${message.id}-${index}`}><div className="message-heading"><span className={`message-avatar${assistant ? ' assistant-avatar' : ''}`}>{assistant ? <Logo size={31}/> : <Icon name="ask" size={17} />}</span><span className="message-author">{assistant ? 'EKA' : 'You'}{assistant&&<span className="assistant-label">Enterprise Knowledge Assistant</span>}</span><time className="message-time" dateTime={time.iso} title={time.full}>{time.text}</time>{typeof message.ms === 'number' && <span className="message-duration">{(message.ms / 1000).toFixed(1)} s</span>}</div>
          {assistant && !message.error && <div className={`answer-status evidence-status ${message.grounded===false?'evidence-incomplete':''}`}><span className="evidence-status-icon"><Icon name={message.grounded === true ? 'check-circle' : 'info'} size={15} /></span><span>{answerStatus(message.grounded,message.refusal)}</span>{message.scope&&<span className="evidence-scope">{message.scope}</span>}</div>}
          {message.error && <div className="answer-status"><Badge tone="danger"><Icon name="alert" size={14} />Request failed</Badge></div>}
          <div className="message-body" role={message.error ? 'alert' : undefined}>{assistant && !message.error ? <AnswerText text={message.text} sources={message.sources} onCitation={index=>selectSources(message.id,index)}/> : <span>{message.text}</span>}</div>
          {assistant && !message.error && message.grounded===false && <div className="answer-next-step"><p>{answerGuidance(message.refusal,message.sources?.length)}</p><div>{Boolean(message.sources?.length)&&<button className="text-button" onClick={()=>selectSources(message.id,null)}>Inspect related passages<Icon name="arrow-right" size={13}/></button>}{openLibrary&&<button className="text-button" onClick={openLibrary}>Explore source library<Icon name="arrow-right" size={13}/></button>}<button className="text-button" onClick={()=>composer.current?.focus()}>Refine your question<Icon name="arrow-right" size={13}/></button></div></div>}
          {assistant && !message.error && <details className="answer-technical"><summary>Answer details</summary><dl><div><dt>Backend grounding</dt><dd>{message.grounded===true?'true':message.grounded===false?'false':'Not recorded'}</dd></div>{message.refusal&&<div><dt>Reason</dt><dd><code>{message.refusal}</code></dd></div>}<div><dt>Retrieved passages</dt><dd>{message.sources?.length ?? 0}</dd></div></dl></details>}
          {assistant && <div className="answer-actions">{message.error ? <button className="text-button" disabled={busy} onClick={() => retry(message)}><Icon name="refresh" size={15} />Retry this question</button> : <><button className="text-button" onClick={() => void copy(message.text)}><Icon name="copy" size={15} />Copy answer</button><span className="action-divider" /><button className="text-button" aria-pressed={message.feedback === 'up'} aria-label="Mark answer helpful, stored in this browser" onClick={() => rate(message.id, 'up')}><Icon name="thumbs-up" size={15} />Helpful</button><button className="text-button" aria-pressed={message.feedback === 'down'} aria-label="Mark answer not helpful, stored in this browser" onClick={() => rate(message.id, 'down')}><Icon name="thumbs-down" size={15} />Not helpful</button>{Boolean(message.sources?.length) && <button className="text-button view-sources-button" onClick={() => selectSources(message.id, null)}><Icon name="book" size={15} />{message.sources?.length} sources</button>}</>}</div>}
        </article>
      })}{busy && <div className="request-loading" role="status" aria-live="polite"><span className="loading-orbit"><Icon name="sparkles" size={20} /></span><div className="loading-copy"><strong>{waking ? 'Server waking up? We’re still waiting.' : 'Searching the selected sources…'}</strong><p>{waking ? 'Render may need 30–60 seconds to wake. Keeping your request open for up to 120 seconds.' : 'Retrieving relevant passages and checking whether they support an answer.'}</p></div></div>}</div></div>}
      {followups.length > 0 && !busy && <div className="followup-section"><p>{backendSuggestions.length?'Questions suggested by the connected service':'Questions based on retrieved document titles'}</p><div className="followup-buttons">{followups.map(followup => <button className="followup-button" key={followup} onClick={() => void request(followup)}><Icon name="arrow-up-right" size={15} /><span>{followup}</span></button>)}</div></div>}
      {convo.messages.length > 0 && composerForm}
      <p className="ask-disclaimer"><Icon name="shield" size={13} />Answers are limited to indexed documents. Check critical safety instructions against the official procedure.</p>
    </div>
    <SourcePanel key={shownMessage?.id ?? 'empty'} sources={shownMessage?.sources ?? []} messageId={shownMessage?.id} grounded={shownMessage?.grounded} selectedIndex={selectedIndex} revealToken={revealToken} toast={toast} />
  </div>
}
