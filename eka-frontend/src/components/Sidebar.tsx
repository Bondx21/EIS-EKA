import { useEffect, useState } from 'react'
import { Icon, Logo } from './Icon'
import type { Convo } from '../history'
import type { View } from '../types'

export const navigation: { id: View; label: string; icon: string; description: string }[] = [
  { id: 'ask', label: 'Ask AI', icon: 'ask', description: 'Answers with context. Sources you can inspect.' },
  { id: 'kaizen', label: 'Kaizen', icon: 'sparkles', description: 'Explore improvements with company evidence and documented external cases.' },
  { id: 'library', label: 'Source Library', icon: 'library', description: 'Explore the documents behind your answers.' },
  { id: 'department', label: 'Department Knowledge', icon: 'department', description: 'The current scope of department knowledge.' },
  { id: 'history', label: 'Answer History', icon: 'history', description: 'Pick up where you left off, in this browser.' },
  { id: 'access', label: 'Access Control', icon: 'access', description: 'Admin sign-in and source permissions.' },
  { id: 'analytics', label: 'Admin Analytics', icon: 'analytics', description: 'Live service data and your local usage.' },
  { id: 'settings', label: 'Settings', icon: 'settings', description: 'Manage your API connection and preferences.' },
]

interface SidebarProps {
  view: View
  collapsed: boolean
  onNavigate: (view: View) => void
  onCollapse: () => void
  mobile?: boolean
  adminName?: string
  onNewChat?: () => void
  history?: Convo[]
  activeConversation?: string
  onOpenConversation?: (conversation: Convo) => void
  busy?: boolean
}

export function Sidebar({view,collapsed,onNavigate,onCollapse,mobile=false,adminName,onNewChat,history=[],activeConversation,onOpenConversation,busy=false}: SidebarProps) {
  const secondary = navigation.filter(item=>['department','history','analytics'].includes(item.id))
  const [workspaceOpen,setWorkspaceOpen] = useState(()=>secondary.some(item=>item.id===view))
  useEffect(()=>{if(secondary.some(item=>item.id===view))setWorkspaceOpen(true)},[view])
  const recent = [...history].sort((a,b)=>b.updated-a.updated).slice(0,7)
  const shortcutHint = typeof navigator!=='undefined'&&/Mac|iPhone|iPad/.test(navigator.platform)?'⌘ K':'Ctrl K'
  const item = (id:View,label?:string) => {
    const entry=navigation.find(item=>item.id===id)!
    return <button key={entry.id} className={`nav-item ${view===entry.id?'active':''}`} aria-current={view===entry.id?'page':undefined} aria-label={entry.label} title={collapsed?entry.label:undefined} onClick={()=>onNavigate(entry.id)}><Icon name={entry.icon}/><span className="sidebar-label">{label??entry.label}</span></button>
  }
  return <div className={`sidebar-content ${collapsed ? 'is-collapsed' : ''}`}>
    <div className="sidebar-brand-row"><a className="brand" href="#ask" onClick={e=>{e.preventDefault();onNavigate('ask')}} aria-label="EKA home">
      <Logo size={34}/><span className="sidebar-label"><strong>EKA</strong><span>Enterprise Knowledge Assistant</span></span>
    </a><button className="sidebar-toggle icon-button" aria-label={mobile?'Close navigation':collapsed?'Expand sidebar':'Collapse sidebar'} title={mobile?'Close navigation':collapsed?'Expand sidebar':'Collapse sidebar'} onClick={onCollapse}><Icon name={mobile?'close':collapsed?'chevron-right':'chevron-left'} size={17}/></button></div>
    <button className="new-chat-button" aria-label="New conversation" title={`New chat (${shortcutHint})`} disabled={busy} onClick={()=>onNewChat?onNewChat():onNavigate('ask')}><Icon name="plus" size={19}/><span className="sidebar-label">New chat</span><kbd className="sidebar-label" aria-hidden="true">{shortcutHint}</kbd></button>
    <nav aria-label={mobile ? 'Mobile navigation' : 'Main navigation'}>
      {item('ask','Chat')}
      {item('kaizen')}
      {item('library','Sources')}
      {collapsed?<div className="collapsed-workspace-links">{secondary.map(entry=>item(entry.id))}</div>:<details className="workspace-disclosure" open={workspaceOpen} onToggle={event=>setWorkspaceOpen(event.currentTarget.open)}><summary><Icon name="layers" size={18}/><span>Workspace</span><Icon name="chevron-down" size={14}/></summary><div className="workspace-links">{secondary.map(entry=>item(entry.id,entry.id==='department'?'Departments':entry.id==='history'?'All conversations':'Usage & analytics'))}</div></details>}
    </nav>
    {!collapsed&&<section className="sidebar-recents" aria-label="Recent conversations"><div className="recent-heading"><span>Recent chats</span>{history.length>7&&<button onClick={()=>onNavigate('history')}>View all</button>}</div>{recent.length?<div className="recent-chat-list">{recent.map(conversation=><button key={conversation.id} className={`recent-chat ${view==='ask'&&activeConversation===conversation.id?'recent-chat-active':''}`} title={conversation.title} aria-label={`Open conversation: ${conversation.title}`} aria-current={view==='ask'&&activeConversation===conversation.id?'true':undefined} disabled={busy} onClick={()=>onOpenConversation?onOpenConversation(conversation):onNavigate('history')}><span>{conversation.title}</span></button>)}</div>:<p className="recent-empty">Your conversations will appear here.</p>}</section>}
    <div className="sidebar-bottom">
      {item('settings')}
      <button className={`identity-note identity-link ${view==='access'?'identity-active':''}`} aria-label="Access Control" onClick={()=>onNavigate('access')} title={adminName?`Signed in as ${adminName}`:'Admin sign-in'}><span className="identity-icon"><Icon name="shield" size={18}/></span><span className="sidebar-label"><strong>{adminName || 'Admin sign-in'}</strong><span>{adminName ? 'Source entry enabled' : 'Manage company knowledge'}</span></span>{adminName&&<span className="admin-status-dot sidebar-label" aria-label="Signed in"/>}</button>
      <p className="sidebar-footnote sidebar-label">Answers from your documents.</p>
    </div>
  </div>
}
