import { Icon, Logo } from './Icon'
import type { View } from '../types'

export const navigation: { id: View; label: string; icon: string; description: string }[] = [
  { id: 'ask', label: 'Ask AI', icon: 'ask', description: 'Answers with context. Sources you can inspect.' },
  { id: 'library', label: 'Source Library', icon: 'library', description: 'Explore the documents behind your answers.' },
  { id: 'department', label: 'Department Knowledge', icon: 'department', description: 'The current scope of department knowledge.' },
  { id: 'history', label: 'Answer History', icon: 'history', description: 'Pick up where you left off, in this browser.' },
  { id: 'access', label: 'Access Control', icon: 'access', description: 'Admin sign-in and source permissions.' },
  { id: 'analytics', label: 'Admin Analytics', icon: 'analytics', description: 'Live service data and your local usage.' },
  { id: 'settings', label: 'Settings', icon: 'settings', description: 'Manage your API connection and preferences.' },
]

export function Sidebar({view,collapsed,onNavigate,onCollapse,mobile=false,adminName}: {view:View;collapsed:boolean;onNavigate:(v:View)=>void;onCollapse:()=>void;mobile?:boolean;adminName?:string}) {
  return <div className={`sidebar-content ${collapsed ? 'is-collapsed' : ''}`}>
    <a className="brand" href="#ask" onClick={e=>{e.preventDefault();onNavigate('ask')}} aria-label="EKA home">
      <Logo size={42}/><span className="sidebar-label"><strong>EKA</strong><span>Enterprise Knowledge<br/>Assistant</span></span>
    </a>
    <div className="workspace-card"><span className="workspace-mark"><Icon name="layers" size={19}/></span><div className="sidebar-label"><strong>Knowledge workspace</strong><span>Manufacturing knowledge</span></div></div>
    <nav aria-label={mobile ? 'Mobile navigation' : 'Main navigation'}>
      <p className="nav-label sidebar-label">WORKSPACE</p>
      {navigation.slice(0,4).map(n=><button key={n.id} className={`nav-item ${view===n.id?'active':''}`} aria-current={view===n.id?'page':undefined} aria-label={n.label} title={collapsed?n.label:undefined} onClick={()=>onNavigate(n.id)}><Icon name={n.icon}/><span className="sidebar-label">{n.label}</span>{n.id==='ask'&&<span className="nav-ai sidebar-label">AI</span>}</button>)}
      <p className="nav-label sidebar-label admin-label">ADMINISTRATION</p>
      {navigation.slice(4).map(n=><button key={n.id} className={`nav-item ${view===n.id?'active':''}`} aria-current={view===n.id?'page':undefined} aria-label={n.label} title={collapsed?n.label:undefined} onClick={()=>onNavigate(n.id)}><Icon name={n.icon}/><span className="sidebar-label">{n.label}</span></button>)}
    </nav>
    <div className="sidebar-bottom">
      <div className="scope-note sidebar-label"><Icon name="book" size={17}/><p>Built on your documents.<br/><span>Answers stay within indexed knowledge.</span></p></div>
      <button className="identity-note identity-link" onClick={()=>onNavigate('access')} title={adminName?`Signed in as ${adminName}`:'Open admin sign-in'}><span className="identity-icon"><Icon name="shield" size={18}/></span><div className="sidebar-label"><strong>{adminName || 'Visitor access'}</strong><span>{adminName ? 'Admin · source entry enabled' : 'Admin sign-in to add sources'}</span></div></button>
      <button className="collapse-button" aria-label={mobile?'Close navigation':collapsed?'Expand sidebar':'Collapse sidebar'} onClick={onCollapse}><Icon name={mobile?'close':collapsed?'chevron-right':'chevron-left'} size={17}/><span className="sidebar-label">{mobile?'Close navigation':'Collapse sidebar'}</span></button>
    </div>
  </div>
}
