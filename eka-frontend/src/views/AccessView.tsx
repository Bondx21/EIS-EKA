import { useState } from 'react'
import type { AdminAccess } from '../hooks/useAdminSession'
import type { ReaderAccess } from '../hooks/useReaderSession'
import type { DepartmentState } from '../hooks/useDepartments'
import { Badge } from '../components/Ui'
import { Icon } from '../components/Icon'

export function AccessView({ admin,reader,departments, openLibrary }: { admin: AdminAccess;reader:ReaderAccess;departments:DepartmentState; openLibrary: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [employee,setEmployee]=useState(''),[employeePassword,setEmployeePassword]=useState('')
  const readerDisabled=departments.data?.access.reader_login_enabled===false
  return <div className="view-stack">
    <div className="section-heading"><div><p className="eyebrow">Identity & permissions</p><h2>Your access to company knowledge</h2><p className="muted">Public references are open to everyone. Private sources require an employee or administrator session.</p></div><Badge tone={admin.session||reader.session ? 'success' : 'neutral'}>{admin.session ? 'Admin signed in' : reader.session?'Employee signed in':'Public access'}</Badge></div>
    <section className="panel employee-login-panel"><div className="section-heading"><div><p className="eyebrow">Private departmental knowledge</p><h3>Employee access</h3></div><Icon name="department" size={24}/></div>
      {reader.session?<><p>Signed in as <strong>{reader.session.username}</strong>.</p><p className="muted">Departments: {reader.session.department_ids.map(id=>departments.data?.departments.find(department=>department.id===id)?.name||id).join(', ')||'None assigned'}. Session expires {new Date(reader.session.expires_at).toLocaleString()}.</p><div className="button-row"><button className="button button-secondary" disabled={reader.busy} onClick={()=>void reader.signOut()}>Sign out of employee access</button><button className="text-button" disabled={reader.busy} onClick={()=>void reader.verify()}>Verify access</button></div></>:<><p className="muted">Use your server-configured employee account. Your account controls which private departments you can read.</p>{readerDisabled?<p className="note">Employee sign-in is not configured on this service yet. An administrator can still access and manage private sources.</p>:<form className="employee-login-form" onSubmit={event=>{event.preventDefault();const submitted=employeePassword;setEmployeePassword('');void reader.signIn(employee,submitted)}}><label className="field" htmlFor="employee-id"><span>Employee ID</span><input id="employee-id" required maxLength={80} autoComplete="username" value={employee} disabled={reader.busy} onChange={event=>setEmployee(event.target.value)}/></label><label className="field" htmlFor="employee-password"><span>Password</span><input id="employee-password" type="password" required maxLength={256} autoComplete="current-password" value={employeePassword} disabled={reader.busy} onChange={event=>setEmployeePassword(event.target.value)}/></label><button className="button" disabled={reader.busy||!employee.trim()||!employeePassword}>{reader.busy?'Signing in…':'Sign in for private knowledge'}</button></form>}</>}
      {reader.notice&&<p className="admin-notice" role="status">{reader.notice}</p>}<p className="field-help muted">Passwords and access tokens stay out of browser storage. Signed-in conversations are kept only for this page session and are cleared when access changes.</p>
    </section>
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
      <aside className="panel admin-permissions"><p className="eyebrow">Source permissions</p><h3>A controlled library</h3><ol className="requirement-list"><li><span className="requirement-number">01</span><div><strong>Visitors can ask about public sources</strong><p>Private documents are excluded from public chat and catalogue results.</p></div></li><li><span className="requirement-number">02</span><div><strong>Employees read assigned departments</strong><p>The service enforces department membership on catalogue, chat and improvement requests.</p></div></li><li><span className="requirement-number">03</span><div><strong>Administrators manage sources</strong><p>Upload, classify and explicitly publish approved documents. Sign out when finished.</p></div></li></ol></aside>
    </div>
    <div className="note"><Icon name="server"/><div><strong>First-time setup</strong><p>If sign-in reports unavailable, deploy the updated backend, configure its admin ID and password hash, and enable the admin routes on your API proxy. Create your credentials on the server using the included setup script.</p></div></div>
  </div>
}
