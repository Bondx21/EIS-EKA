import { useMemo } from 'react'
import { isConversationalReply, type Convo } from '../history'
import type { HealthState } from '../types'
import { lexicalSearchNote } from '../knowledge'
import { Icon } from '../components/Icon'
import { Badge, EmptyState, Metric } from '../components/Ui'

const duration = (milliseconds: number) => milliseconds < 1000 ? `${Math.round(milliseconds)} ms` : `${(milliseconds / 1000).toFixed(1)} s`

export function AnalyticsView({ health, history, refresh }: { health: HealthState; history: Convo[]; refresh: () => void }) {
  const metrics = useMemo(() => {
    const answers = history.flatMap(conversation => conversation.messages.filter(message => message.role === 'assistant' && !message.error && !isConversationalReply(message)))
    const grounded = answers.filter(message => message.grounded === true).length
    const ungrounded = answers.filter(message => message.grounded === false).length
    const timed = answers.filter(message => typeof message.ms === 'number' && Number.isFinite(message.ms) && message.ms >= 0)
    const average = timed.length ? timed.reduce((total, message) => total + (message.ms ?? 0), 0) / timed.length : null
    const errors = history.reduce((total, conversation) => total + conversation.messages.filter(message => message.error).length, 0)
    return { answers: answers.length, grounded, ungrounded, timed: timed.length, average, errors }
  }, [history])
  const measured = metrics.grounded + metrics.ungrounded
  const indexNote = health.data?.retrieval_mode ? 'From the semantic index' : 'From the API index'
  const statusNote = lexicalSearchNote(health.data) ?? 'Status reported by the backend'
  const availableMetrics = health.data?.retrieval_mode==='lexical' ? <><Metric label="Available documents" value={health.data.searchable_documents ?? '—'} note="From current document search" /><Metric label="Available sections" value={health.data.searchable_sections ?? '—'} note="From current document search" /></> : null
  const liveNote = health.data ? `${health.state === 'ok' ? 'Last checked' : 'Previous reading · latest check'}${health.at ? ` · ${new Date(health.at).toLocaleString()}` : ''}` : 'No successful health reading yet'
  return <div className="view-stack">
    {health.base && <p className="health-origin muted">Live health request URL: <code>{health.base}</code></p>}
    <div className="section-heading"><div><p className="eyebrow">Service & usage</p><h2>A transparent view of your assistant</h2><p className="muted">Live service facts and measurements from public history and the current private session.</p></div><button className="button button-secondary" onClick={refresh} disabled={health.state === 'checking'}><Icon name="refresh" />{health.state === 'checking' ? 'Refreshing…' : 'Refresh health'}</button></div>
    <section><div className="section-heading"><div><h3>Backend health</h3><p className="muted">{liveNote}</p></div><Badge>Live · /api/health</Badge></div><div className="metric-grid"><Metric label="API status" value={health.data?.status ?? '—'} note={health.state === 'checking' ? 'Checking now…' : health.state === 'error' ? 'Latest check failed; previous reading may be stale' : statusNote} /><Metric label="Indexed documents" value={health.data?.documents ?? '—'} note={indexNote} /><Metric label="Indexed sections" value={health.data?.indexed_sections ?? '—'} note={indexNote} />{availableMetrics}</div><div className="panel model-panel"><div><span className="muted">Embedding model</span><strong>{health.data?.embedding_model || 'Not provided'}</strong></div><div><span className="muted">Generation model</span><strong>{health.data?.generation_model || 'Not provided'}</strong></div></div>{health.state === 'error' && <div className="note note-warning" role="status"><Icon name="alert" /><p>{health.error}</p></div>}</section>
    <section><div className="section-heading"><div><h3>This browser's usage</h3><p className="muted">Calculated from public browser history and the current signed-in session. Signing out clears private measurements.</p></div><Badge>Local · this browser</Badge></div><div className="metric-grid local-metrics"><Metric label="Conversations" value={history.length} note="Public history and current private session" /><Metric label="Completed answers" value={metrics.answers} note={`${metrics.errors} failed requests in saved history`} /><Metric label="Grounded / not grounded" value={`${metrics.grounded} / ${metrics.ungrounded}`} note="Backend flags, not inferred from citations" /><Metric label="Average response time" value={metrics.average === null ? '—' : duration(metrics.average)} note={metrics.timed ? `${metrics.timed} measured answers · includes server wake-up` : 'No response times recorded yet'} /></div>
      {measured > 0 ? <div className="panel grounding-panel"><div className="section-heading"><div><h3>Answer grounding</h3><p className="muted">The API's real <code>grounded</code> flags for {measured} saved answers.</p></div><Badge>Local</Badge></div><div className="grounding-bar" role="img" aria-label={`${metrics.grounded} grounded answers and ${metrics.ungrounded} not grounded answers`}><span className="grounding-segment grounded" style={{ width: `${metrics.grounded / measured * 100}%` }} /><span className="grounding-segment ungrounded" style={{ width: `${metrics.ungrounded / measured * 100}%` }} /></div><div className="grounding-legend"><span><i className="legend-dot grounded" />Grounded <strong>{metrics.grounded}</strong></span><span><i className="legend-dot ungrounded" />Not grounded <strong>{metrics.ungrounded}</strong></span></div></div> : <div className="panel"><EmptyState icon="chart" title="Your measurements will appear here"><p>Ask a question to start collecting real response times and backend grounding results in this browser.</p></EmptyState></div>}
    </section>
    <section className="panel"><div className="section-heading"><h3>Organization-wide analytics</h3><Badge>Unavailable</Badge></div><p className="muted">There is no analytics endpoint for company-wide usage, active users, department adoption, or historical trends. These require authenticated server-side event logging, retention rules, and an analytics API.</p></section>
  </div>
}
