import { useMemo, useState } from 'react'
import { isConversationalReply, searchHistory, type Convo } from '../history'
import { Icon } from '../components/Icon'
import { Badge, EmptyState } from '../components/Ui'

const historyTime = (timestamp: number) => {
  const date = new Date(timestamp)
  return timestamp > 0 && Number.isFinite(date.getTime()) ? { iso: date.toISOString(), text: date.toLocaleString() } : { iso: undefined, text: 'Timestamp unavailable' }
}

export function HistoryView({ history, onReopen, onDelete, onClear }: { history: Convo[]; onReopen: (conversation: Convo) => void; onDelete: (id: string) => void; onClear: () => void }) {
  const [search, setSearch] = useState('')
  const results = useMemo(() => {
    return searchHistory(history, search)
  }, [history, search])
  return <div className="view-stack">
    <div className="section-heading"><div><p className="eyebrow">Your knowledge trail</p><h2>Pick up where you left off</h2><p className="muted">Public conversations are saved in this browser. Signed-in chats stay in the current page session.</p></div><button className="button button-secondary button-danger" disabled={!history.length} onClick={onClear}><Icon name="trash" />Clear history</button></div>
    <div className="note"><Icon name="history" /><p>Public history is browser-local. Private-session chats and their feedback clear when you sign out or change access. Deleting history does not delete server records.</p></div>
    <div className="toolbar"><label className="search-field"><Icon name="search" /><input type="search" aria-label="Search answer history" placeholder="Search questions and answers…" value={search} onChange={event => setSearch(event.target.value)} /></label><span className="muted">{results.length} of {history.length} conversations</span></div>
    {results.length === 0 ? <section className="panel"><EmptyState icon="history" title={history.length ? 'No conversations match your search' : 'Good questions deserve a second look'}><p>{history.length ? 'Try a different word from your question or answer.' : 'Your conversations will appear here after you ask a question. Reopen them at any time in this browser.'}</p></EmptyState></section> : <div className="history-list">{results.map(conversation => {
      const answers = conversation.messages.filter(message => message.role === 'assistant' && !message.error)
      const factual = answers.filter(message => !isConversationalReply(message))
      const grounded = factual.filter(message => message.grounded === true).length
      const ungrounded = factual.filter(message => message.grounded === false).length
      const preview = [...answers].reverse().find(message => message.text)?.text || conversation.messages.find(message => message.role === 'user')?.text || 'No completed answer yet.'
      const updated = historyTime(conversation.updated)
      return <article className="panel history-card" key={conversation.id}>
        <div className="history-card-top"><div className="history-icon"><Icon name="history" /></div><div className="history-title"><h3>{conversation.title || 'Untitled conversation'}</h3><div className="history-meta"><time dateTime={updated.iso}>{updated.text}</time><span>{answers.length} {answers.length === 1 ? 'answer' : 'answers'}</span></div></div><div className="history-badges">{grounded > 0 && <Badge tone="success">{grounded} grounded</Badge>}{ungrounded > 0 && <Badge tone="warning">{ungrounded} not grounded</Badge>}{answers.length === 0 && <Badge>No completed answer</Badge>}</div></div>
        {conversation.privateAccess&&<p className="history-private-note">Private session · clears when access changes</p>}<p className="history-preview">{preview}</p>
        <div className="history-card-bottom"><span className="muted history-origin">{conversation.apiBase ? `API: ${conversation.apiBase}` : 'API connection not recorded by the previous frontend'}</span><div className="button-row"><button className="button button-secondary button-danger" aria-label={`Delete conversation: ${conversation.title}`} onClick={() => onDelete(conversation.id)}><Icon name="trash" />Delete</button><button className="button button-secondary" onClick={() => onReopen(conversation)}><Icon name="arrow-right" />Reopen conversation</button></div></div>
      </article>
    })}</div>}
  </div>
}
