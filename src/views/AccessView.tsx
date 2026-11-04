import { useState } from 'react'
import type { AdminAccess } from '../hooks/useAdminSession'
import { Badge } from '../components/Ui'
import { Icon } from '../components/Icon'

export function AccessView({ admin, openLibrary }: { admin: AdminAccess; openLibrary: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  return <div className="view-stack">
    <div className="section-heading"><div><p className="eyebrow">Identity & permissions</p><h2>Manage who adds knowledge</h2><p className="muted">Anyone can ask questions. Only a signed-in administrator can add sources.</p></div><Badge tone={admin.session ? 'success' : 'neutral'}>{admin.session ? 'Admin signed in' : 'Source entry locked'}</Badge></div>
    <div className="admin-access-grid">
      <section className="panel admin-login-panel">
        <div className="admin-symbol"><Icon name="shield" size={28}/></div>
        {admin.session ? <>
          <h3>You're signed in as admin</h3><p className="muted">Your account can upload PDFs and add source text to the knowledge library.</p>
          <dl className="definition-list"><div><dt>Admin ID</dt><dd>{admin.session.username}</dd></div><div><dt>Session expires</dt><dd><time dateTime={admin.session.expires_at}>{new Date(admin.session.expires_at).toLocaleString()}</time></dd></div></dl>
          <div className="button-row"><button className="button" onClick={openLibrary}><Icon name="plus" size={16}/>Add a source</button><button className="button button-secondary" disabled={admin.busy} onClick={()=>void admin.signOut()}>Sign out</button><button className="text-button" disabled={admin.busy} onClick={()=>void admin.verify()}>{admin.busy ? 'Checking…' : 'Verify session'}</button></div>
        </> : <>
          <h3>Admin sign-in</h3><p className="muted">Use the admin ID and password configured on your server.</p>
          <form className="admin-login-form" onSubmit={event=>{event.preventDefault();const submitted=password;setPassword('');void admin.signIn(username,submitted)}}>
            <label className="field" htmlFor="admin-id"><span>Admin ID</span><input id="admin-id" autoComplete="username" required maxLength={80} value={username} disabled={admin.busy} onChange={event=>setUsername(event.target.value)} placeholder="Enter your admin ID"/></label>
            <label className="field" htmlFor="admin-password"><span>Password</span><input id="admin-password" type="password" autoComplete="current-password" required maxLength={256} value={password} disabled={admin.busy} onChange={event=>setPassword(event.target.value)} placeholder="Enter your password"/></label>
            <button className="button" type="submit" disabled={admin.busy || !username.trim() || !password}>{admin.busy ? 'Signing in…' : 'Sign in as admin'}<Icon name="arrow-right" size={17}/></button>
          </form>
        </>}
        {admin.notice && <p className="admin-notice" role="status">{admin.notice}</p>}
      </section>
      <aside className="panel admin-permissions"><p className="eyebrow">Source permissions</p><h3>A simple, controlled library</h3><ol className="requirement-list"><li><span className="requirement-number">01</span><div><strong>Visitors can ask and browse</strong><p>Chat and the source catalogue stay available without an admin account.</p></div></li><li><span className="requirement-number">02</span><div><strong>Admins can add sources</strong><p>Upload a PDF or paste official text. The server checks your admin session before accepting data.</p></div></li><li><span className="requirement-number">03</span><div><strong>Sign out when finished</strong><p>Admin sign-in lasts for this page session and expires automatically. Reloading the page locks source entry again.</p></div></li></ol></aside>
    </div>
    <div className="note"><Icon name="server"/><div><strong>First-time setup</strong><p>If sign-in reports unavailable, deploy the updated backend, configure its admin ID and password hash, and enable the admin routes on your API proxy. Create your credentials on the server using the included setup script.</p></div></div>
  </div>
}
