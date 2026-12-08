import { useEffect, useState } from 'react'
import { environmentBase, normalizeBase } from '../api'
import type { HealthState, Toast } from '../types'
import { lexicalSearchNote } from '../knowledge'
import { Icon } from '../components/Icon'
import { Badge } from '../components/Ui'

export function SettingsView({ apiBase, health, onSave, onReset, onTest, toast }: { apiBase: string; health: HealthState; onSave: (base: string) => void; onReset: () => void; onTest: (base: string) => void; toast: Toast }) {
  const [draft, setDraft] = useState(apiBase)
  const [validation, setValidation] = useState('')
  useEffect(() => { setDraft(apiBase); setValidation('') }, [apiBase])
  const valid = (action: (base: string) => void) => {
    try { const normalized = normalizeBase(draft); setDraft(normalized); setValidation(''); action(normalized) }
    catch (error) { const message = error instanceof Error ? error.message : 'Enter a valid HTTP or HTTPS API base URL.'; setValidation(message); toast(message) }
  }
  const checked = health.state === 'ok' && Boolean(health.at) && Boolean(health.data)
  const checking = health.state === 'checking'
  const availableCounts = health.data?.retrieval_mode === 'lexical'
  const defaultBase = environmentBase()
  const serviceNote = lexicalSearchNote(health.data) ?? `The API reports status “${health.data?.status}”.`
  return <div className="view-stack">
    <div className="section-heading"><div><p className="eyebrow">Connection preferences</p><h2>Your connection, your preferences</h2><p className="muted">Connect to the service that searches your company documents and answers your questions.</p></div></div>
    <div className="settings-grid">
      <section className="panel settings-main"><div className="section-heading"><div><h3>API connection</h3><p className="muted">Your connection is remembered in this browser.</p></div><Icon name="globe" /></div><form onSubmit={event => { event.preventDefault(); valid(onSave) }}>
        <label className="field" htmlFor="api-base"><span>API base URL</span><input id="api-base" type="url" autoComplete="off" spellCheck={false} value={draft} aria-invalid={Boolean(validation)} aria-describedby="api-help api-validation" onChange={event => { setDraft(event.target.value); setValidation('') }} placeholder={defaultBase} /></label>
        <p className="field-help muted" id="api-help">Use an HTTP or HTTPS base URL without credentials, query parameters, or a fragment.</p><p className="field-error" id="api-validation" role={validation ? 'alert' : undefined}>{validation}</p>
        <div className="button-row"><button className="button" type="submit">Save API URL</button><button className="button button-secondary" type="button" onClick={() => valid(onTest)} disabled={checking}><Icon name="refresh" />{checking ? 'Testing connection…' : 'Test connection'}</button></div>
        <button className="text-button restore-default" type="button" onClick={() => { setDraft(defaultBase); setValidation(''); onReset() }}>Restore default API</button>
      </form><div className="saved-api"><span className="muted">Saved API</span><code>{apiBase}</code></div></section>
      <aside className="panel settings-aside"><p className="eyebrow">Real connection status</p><div className={`status-detail ${checked ? 'status-success' : health.state === 'error' ? 'status-error' : ''}`}><Icon name={checked ? 'check' : health.state === 'error' ? 'alert' : 'clock'} /><h3>{checking ? health.waking ? 'Server waking up' : 'Checking the API…' : checked ? 'Connection successful' : health.state === 'error' ? 'Connection failed' : 'Not checked yet'}</h3></div>
        <p className="muted">{checking ? health.waking ? 'The Render free tier can need 30–60 seconds to wake. Waiting for a real response; timeout is 120 seconds.' : 'Requesting /api/health. This status updates only from the actual response.' : checked ? serviceNote : health.state === 'error' ? health.error : 'Test the API to check its health and index.'}</p>
        {health.at && <p className="muted">Checked <time dateTime={new Date(health.at).toISOString()}>{new Date(health.at).toLocaleString()}</time></p>}
        {health.base && <div className="tested-api"><span className="muted">Tested URL</span><code>{health.base}</code>{health.base !== apiBase && <Badge>Different from saved URL</Badge>}</div>}
        {checked && <dl className="definition-list"><div><dt>{availableCounts?'Available documents':'Indexed documents'}</dt><dd>{(availableCounts?health.data?.searchable_documents:health.data?.documents)??'—'}</dd></div><div><dt>{availableCounts?'Available sections':'Indexed sections'}</dt><dd>{(availableCounts?health.data?.searchable_sections:health.data?.indexed_sections)??'—'}</dd></div></dl>}
        {health.state === 'error' && <button className="button button-secondary" onClick={() => onTest(health.base ?? apiBase)}><Icon name="refresh" />Retry connection</button>}
      </aside>
    </div>
    <div className="note"><Icon name="settings" /><div><strong>Connection troubleshooting</strong><p>For a network or CORS error, confirm the URL is reachable and the backend allows this dashboard's exact origin. Browsers cannot distinguish CORS failures from every network failure. Invalid JSON can indicate a proxy or server response problem. HTTP failures and timeouts show their own errors above.</p></div></div>
  </div>
}
