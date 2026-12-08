import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, environmentBase, fetchHealth, getBase, normalizeBase, resetBase, setBase } from './api'
import { loadHistory, remove, saveHistory, uid, upsert, type Convo } from './history'
import { useTheme } from './hooks/useTheme'
import { useAdminSession } from './hooks/useAdminSession'
import { useReaderSession } from './hooks/useReaderSession'
import { useDepartments } from './hooks/useDepartments'
import { Icon } from './components/Icon'
import { Sidebar, navigation } from './components/Sidebar'
import { ConfirmDialog } from './components/ConfirmDialog'
import { AskView } from './views/AskView'
import { KaizenView } from './views/KaizenView'
import { LibraryView } from './views/LibraryView'
import { DepartmentView } from './views/DepartmentView'
import { HistoryView } from './views/HistoryView'
import { AccessView } from './views/AccessView'
import { AnalyticsView } from './views/AnalyticsView'
import { SettingsView } from './views/SettingsView'
import type { HealthState, View } from './types'

const blank = (): Convo => ({id:uid(),title:'New conversation',created:Date.now(),updated:Date.now(),messages:[]})
const getView = (): View => {
  const hash = window.location.hash.slice(1)
  return navigation.some(n=>n.id===hash) ? hash as View : 'ask'
}

export default function App() {
  const {mode,setMode} = useTheme()
  const [view,setView] = useState<View>(getView)
  const [collapsed,setCollapsed] = useState(false)
  const [drawerOpen,setDrawerOpen] = useState(false)
  const drawer = useRef<HTMLDialogElement>(null)
  const menuButton = useRef<HTMLButtonElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const [history,setHistory] = useState<Convo[]>(loadHistory)
  const [convo,setConvo] = useState<Convo>(blank)
  const [busy,setBusy] = useState(false)
  const [apiBase,setApiBase] = useState(getBase)
  const admin = useAdminSession(apiBase)
  const reader=useReaderSession(apiBase)
  const token=admin.session?.access_token||reader.session?.access_token
  const accessSession=useRef({token,id:uid()})
  if(accessSession.current.token!==token)accessSession.current={token,id:uid()}
  const accessSessionId=accessSession.current.id
  const visibleHistory=history.filter(entry=>!entry.privateAccess||(Boolean(token)&&entry.privateSessionId===accessSessionId))
  const visibleConvo=convo.privateAccess&&(!token||convo.privateSessionId!==accessSessionId)?{...convo,title:'New conversation',messages:[],company:null,department:null}:convo
  const unauthorized=(usedToken:string)=>{admin.unauthorized(usedToken);reader.unauthorized(usedToken)}
  const departments=useDepartments(apiBase,token,unauthorized)
  const previousPrincipal=useRef(token)
  const [reading,setHealth] = useState<HealthState & { accessSessionId: string }>({state:'idle', accessSessionId})
  const health: HealthState = reading.accessSessionId === accessSessionId ? reading : {state:'idle'}
  const healthRequest = useRef<AbortController|null>(null)
  const healthGeneration = useRef(0)
  const historyRef = useRef(history)
  const busyRef = useRef(busy)
  const [toastMessage,setToastMessage] = useState('')
  const toastTimer = useRef<ReturnType<typeof setTimeout>>()
  const [confirm,setConfirm] = useState<{title:string;description:string;action:()=>void}|null>(null)
  const current = navigation.find(n=>n.id===view)!

  const toast = useCallback((message:string)=>{
    clearTimeout(toastTimer.current)
    setToastMessage(message)
    toastTimer.current = setTimeout(()=>setToastMessage(''),4500)
  },[])
  const check = useCallback(async(base:string)=>{
    const id = ++healthGeneration.current
    healthRequest.current?.abort()
    const controller = new AbortController()
    healthRequest.current = controller
    const setReading = (next: HealthState) => setHealth({ ...next, accessSessionId })
    setReading({state:'checking',base})
    const waking = setTimeout(()=>{if(id===healthGeneration.current)setHealth(h=>({...h,waking:true}))},12000)
    try {
      const data = await fetchHealth(base,{signal:controller.signal, token: base === apiBase ? token : undefined})
      if(id!==healthGeneration.current)return
      const reachable=['ok','index_pending'].includes(data.status)
      setReading({state:reachable?'ok':'error',data,at:Date.now(),base,error:reachable?undefined:`The API reports status “${data.status}”.`})
    } catch(error) {
      if(id!==healthGeneration.current || controller.signal.aborted)return
      setReading({state:'error',at:Date.now(),base,error:error instanceof ApiError?error.message:'The connection could not be checked. Please retry.'})
    } finally {clearTimeout(waking)}
  },[accessSessionId,apiBase,token])
  useEffect(()=>{void check(apiBase);return()=>{healthGeneration.current++;healthRequest.current?.abort()}},[apiBase,check])
  useEffect(()=>()=>{clearTimeout(toastTimer.current)},[])
  useEffect(()=>{const change=()=>setView(getView());window.addEventListener('hashchange',change);return()=>window.removeEventListener('hashchange',change)},[])
  useEffect(()=>{
    const dialog=drawer.current
    if(drawerOpen && dialog && !dialog.open)dialog.showModal()
    else if(!drawerOpen && dialog?.open){dialog.close();menuButton.current?.focus()}
  },[drawerOpen])
  useEffect(()=>{
    const media=window.matchMedia('(min-width: 901px)')
    const close=()=>{if(media.matches)setDrawerOpen(false)}
    media.addEventListener('change',close)
    return()=>media.removeEventListener('change',close)
  },[])

  const go = useCallback((next:View)=>{
    window.history.replaceState(null,'',`#${next}`)
    setView(next);setDrawerOpen(false)
    if(next!==view)requestAnimationFrame(()=>heading.current?.focus())
  },[view])
  const newChat = useCallback(()=>{
    if(busyRef.current){toast('Wait for the current answer before starting a new chat.');return}
    setConvo(blank());go('ask')
    requestAnimationFrame(()=>document.getElementById('question-composer')?.focus())
  },[go,toast])
  const openConversation = (conversation:Convo)=>{
    if(busyRef.current){toast('Wait for the current answer before opening another conversation.');return}
    setConvo(conversation);go('ask')
  }
  useEffect(()=>{
    const shortcut=(event:KeyboardEvent)=>{
      if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'&&!event.altKey){event.preventDefault();newChat()}
    }
    window.addEventListener('keydown',shortcut)
    return()=>window.removeEventListener('keydown',shortcut)
  },[newChat])
  const persist = useCallback((next:Convo)=>{
    const safeNext=next.privateAccess?{...next,privateSessionId:accessSession.current.id}:next
    setConvo(safeNext)
    const list=upsert(historyRef.current,safeNext)
    historyRef.current=list;setHistory(list)
    if(!saveHistory(list))toast('History could not be saved. Browser storage may be full or unavailable; this session remains in memory.')
  },[toast])
  const onBusyChange = useCallback((value:boolean)=>{busyRef.current=value;setBusy(value)},[])
  useEffect(()=>{if(previousPrincipal.current===token)return;previousPrincipal.current=token;const publicHistory=historyRef.current.filter(entry=>!entry.privateAccess);historyRef.current=publicHistory;setHistory(publicHistory);setConvo(blank());busyRef.current=false;setBusy(false)},[token])
  const saveList=(list:Convo[]):boolean=>{
    historyRef.current=list;setHistory(list)
    const saved=saveHistory(list)
    if(!saved)toast('The change is only in memory: browser history storage could not be updated. Saved records may return after reload.')
    return saved
  }
  const onDelete=(id:string)=>{
    if(busyRef.current && id===convo.id){toast('Wait for the current answer before deleting this conversation.');return}
    setConfirm({title:'Delete this conversation?',description:'This removes the conversation from this browser only. It does not delete any backend records.',action:()=>{const saved=saveList(remove(historyRef.current,id));if(convo.id===id)setConvo(blank());if(saved)toast('Conversation removed from this browser.')}})
  }
  const onClear=()=>{
    if(busyRef.current){toast('Wait for the current answer before clearing history.');return}
    setConfirm({title:'Clear all answer history?',description:'All saved conversations and their local metrics will be removed from this browser. Backend records are unaffected.',action:()=>{const saved=saveList([]);setConvo(blank());if(saved)toast('History cleared in this browser.')}})
  }
  const saveApi=(value?:string)=>{
    if(busyRef.current){toast('Wait for the current answer before changing the API URL.');return}
    try {
      const base=value === undefined ? environmentBase() : normalizeBase(value)
      const saved=value === undefined ? resetBase() : setBase(base)
      if(base===apiBase)void check(base)
      setApiBase(base)
      toast(saved ? (value === undefined ? 'Default API restored. Checking the connection…' : 'API URL saved. Checking the connection…') : 'API URL updated for this session. Browser storage is unavailable.')
    }catch(error){toast(error instanceof Error?error.message:'Could not save the API URL.')}
  }
  const connected=health.state==='ok'&&health.base===apiBase
  const checking=health.state==='checking'&&health.base===apiBase
  const availableSearch=health.data?.retrieval_mode==='lexical'&&(health.data.searchable_sections??0)>0
  const indexPending=connected&&health.data?.status==='index_pending'&&!availableSearch
  const statusLabel=connected?indexPending?'API reachable · index pending':'API connected':checking?health.waking?'Server waking up…':'Checking API…':health.state==='idle'?'API not checked':health.base!==apiBase?'Saved API not checked':'API unavailable'
  const sidebarProps={view,onNavigate:go,adminName:admin.session?.username,onNewChat:newChat,history:visibleHistory,activeConversation:visibleConvo.id,onOpenConversation:openConversation,busy}
  return <div className={`app-shell ${collapsed?'sidebar-collapsed':''} ${view==='ask'?'view-chat':'view-workspace'}`}>
    <a className="skip-link" href="#main-content" onClick={e=>{e.preventDefault();const main=document.getElementById('main-content');main?.focus();main?.scrollIntoView({block:'start'})}}>Skip to content</a>
    <aside className="desktop-sidebar"><Sidebar {...sidebarProps} collapsed={collapsed} onCollapse={()=>setCollapsed(v=>!v)}/></aside>
    <dialog ref={drawer} className="mobile-drawer" aria-label="Navigation" onCancel={e=>{e.preventDefault();setDrawerOpen(false)}} onClick={e=>{if(e.target===e.currentTarget){const r=e.currentTarget.getBoundingClientRect();if(e.clientX>r.right||e.clientY>r.bottom)setDrawerOpen(false)}}}><Sidebar {...sidebarProps} mobile collapsed={false} onCollapse={()=>setDrawerOpen(false)}/></dialog>
    <div className="workspace-main">
      <header className="app-header">
        <button ref={menuButton} className="icon-button mobile-menu" aria-label="Open navigation" aria-expanded={drawerOpen} onClick={()=>setDrawerOpen(true)}><Icon name="menu"/></button>
        {view==='ask'?<div className="chat-header-title"><h1 ref={heading} tabIndex={-1} title={visibleConvo.messages.length?visibleConvo.title:'EKA — Enterprise Knowledge Assistant'}>{visibleConvo.messages.length?visibleConvo.title:'EKA'}</h1>{!visibleConvo.messages.length&&<span className="chat-header-subtitle">Your knowledge, connected.</span>}</div>:<div className="breadcrumb"><span>Workspace</span><Icon name="chevron-right" size={14}/><strong>{current.label}</strong></div>}
        <div className="header-actions"><button className={`connection-pill ${connected?'connected':''}`} aria-label={`${statusLabel}; open connection settings`} onClick={()=>go('settings')} title={`${statusLabel}${health.at?` · Checked ${new Date(health.at).toLocaleString()}`:''}`}><span className={`status-dot ${checking?'checking':''}`}/><span>{connected?indexPending?'Index pending':'Connected':checking?health.waking?'Waking up…':'Connecting…':'Connection'}</span></button>
          <div className="theme-switcher" role="group" aria-label="Appearance">{([{id:'dark',icon:'moon',label:'Dark theme'},{id:'light',icon:'sun',label:'Light theme'},{id:'system',icon:'monitor',label:'Follow system theme'}] as const).map(t=><button key={t.id} className="theme-button" aria-label={t.label} aria-pressed={mode===t.id} title={t.label} onClick={()=>setMode(t.id)}><Icon name={t.icon} size={16}/></button>)}</div>
          <button className="icon-button header-new-chat" aria-label="Start a new chat" title="New chat" disabled={busy} onClick={newChat}><Icon name="plus" size={19}/></button>
        </div>
      </header>
      <main id="main-content" className={`main-content ${view==='ask'?'chat-main-content':''}`} tabIndex={-1}>
        {view!=='ask'&&<div className="page-heading"><div><h1 ref={heading} tabIndex={-1}>{current.label}</h1><p>{current.description}</p></div></div>}
        <div className="chat-view-wrap" hidden={view!=='ask'}><AskView key={accessSessionId} convo={visibleConvo} apiBase={apiBase} onUpdate={persist} onBusyChange={onBusyChange} toast={toast} openLibrary={()=>go('library')} active={view==='ask'} catalogueRevision={health.at} token={token} departments={departments} onUnauthorized={unauthorized}/></div>
        {view==='kaizen'&&<KaizenView key={accessSessionId} apiBase={apiBase} token={token} departments={departments} onUnauthorized={unauthorized}/>}
        {view==='library'&&<LibraryView key={accessSessionId} health={health.base===apiBase?health:{state:'idle'}} history={visibleHistory} apiBase={apiBase} refresh={()=>void check(apiBase)} admin={admin} openAccess={()=>go('access')} token={token} departments={departments} onUnauthorized={unauthorized}/>}
        {view==='department'&&<DepartmentView key={accessSessionId} departments={departments} apiBase={apiBase} token={token} openAccess={()=>go('access')} onSelect={id=>{if(busyRef.current){toast('Wait for the current answer before changing departments.');return}setConvo({...blank(),department:id});go('ask')}}/>}
        {view==='history'&&<HistoryView history={visibleHistory} onReopen={openConversation} onDelete={onDelete} onClear={onClear}/>}
        {view==='access'&&<AccessView admin={admin} reader={reader} departments={departments} openLibrary={()=>go('library')}/>}
        {view==='analytics'&&<AnalyticsView health={health} history={visibleHistory} refresh={()=>void check(apiBase)}/>}
        {view==='settings'&&<SettingsView apiBase={apiBase} health={health} onSave={saveApi} onReset={()=>saveApi()} onTest={base=>void check(base)} toast={toast}/>}
        {view!=='ask'&&<footer className="page-footer"><span><Icon name="shield" size={13}/>{view==='kaizen'?'Company evidence and cited public research.':'Answers are limited to accessible company documents.'}</span><span>Check critical safety guidance against the official procedure.</span></footer>}
      </main>
    </div>
    <div className={`toast ${toastMessage?'toast-visible':''}`} role="status" aria-live="polite">{toastMessage&&<><Icon name="info" size={18}/>{toastMessage}</>}</div>
    <ConfirmDialog open={Boolean(confirm)} title={confirm?.title??''} description={confirm?.description??''} onClose={()=>setConfirm(null)} onConfirm={()=>{confirm?.action();setConfirm(null)}}/>
  </div>
}
