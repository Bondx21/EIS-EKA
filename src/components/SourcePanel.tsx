import { useEffect, useRef, useState } from 'react'
import type { Source } from '../api'
import type { Toast } from '../types'
import { Icon } from './Icon'
import { Badge } from './Ui'
import { corpusLabel, sourceDate } from '../knowledge'

interface SourcePanelProps {
  sources: Source[]
  messageId?: string
  selectedIndex: number | null
  revealToken: number
  toast: Toast
  grounded?: boolean
}

async function copyReference(reference: string, toast: Toast) {
  try {
    if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable')
    await navigator.clipboard.writeText(reference)
    toast('Source reference copied')
  } catch { toast('Copy unavailable. Select the source reference and copy it manually.') }
}

function SourceCard({ source, index, selected, cardRef, id, toast }: { source: Source; index: number; selected: boolean; cardRef: (element: HTMLDivElement | null) => void; id: string; toast: Toast }) {
  const [expanded, setExpanded] = useState(false)
  const excerpt = source.excerpt || ''
  const preview = excerpt.length > 220 && !expanded ? `${excerpt.slice(0, 220)}…` : excerpt
  const reference = `[S${index + 1}] ${source.title || source.document || 'Document not reported'}; company: ${source.company || 'Not recorded'}; page: ${source.page ?? 'Not reported'}; section: ${source.section || 'Not reported'}; version: ${source.version || 'Not reported'}${source.source_url ? `; URL: ${source.source_url}` : ''}`
  return <div className={`source-card${selected ? ' source-card-selected' : ''}`} id={id} ref={cardRef} tabIndex={-1} aria-label={`Source S${index + 1}: ${source.document || 'Document not reported'}`}>
    <div className="source-card-heading"><span className="source-number">S{index + 1}</span><div><h4>{source.title || source.document || 'Document not reported'}</h4><span className="source-page">{source.section?.startsWith('Paragraph') ? source.section : source.page === null ? source.section || 'Location not reported' : `Page ${source.page}`}</span></div><Icon name="file" size={18} /></div>
    {(source.company || source.corpus_type) && <div className="source-origin"><strong>{source.company}</strong><span>{corpusLabel(source.corpus_type)}</span></div>}
    <dl className="source-meta"><div><dt>Section</dt><dd>{source.section || 'Not reported'}</dd></div>{source.published_at ? <div><dt>Published / revised</dt><dd>{sourceDate(source.published_at)}</dd></div> : <div><dt>Version</dt><dd>{source.version || 'Not reported'}</dd></div>}<div><dt>Retrieval score</dt><dd>{typeof source.relevance === 'number' && Number.isFinite(source.relevance) ? source.relevance.toFixed(4) : 'Not reported'}</dd></div></dl>
    {source.source_url && <a className="source-origin-link" href={source.source_url} target="_blank" rel="noopener noreferrer">{source.corpus_type === 'public_company_reference' ? 'Open official source' : 'Open source'}<Icon name="arrow-up-right" size={13}/></a>}
    <div className="source-excerpt" id={`${id}-excerpt`}><span className="eyebrow">Retrieved passage</span><p>{preview || 'No excerpt was returned for this source.'}</p></div>
    <div className="source-card-actions">{excerpt.length > 220 && <button className="text-button" aria-expanded={expanded} aria-controls={`${id}-excerpt`} onClick={() => setExpanded(value => !value)}><Icon name={expanded ? 'chevron-up' : 'chevron-down'} size={15} />{expanded ? 'Collapse passage' : 'Expand passage'}</button>}<button className="text-button" onClick={() => void copyReference(reference, toast)}><Icon name="copy" size={15} />Copy reference</button></div>
  </div>
}

export function SourcePanel({ sources, messageId, selectedIndex, revealToken, toast, grounded }: SourcePanelProps) {
  const [open, setOpen] = useState(() => sources.length > 0 && (typeof matchMedia === 'function' ? matchMedia('(min-width: 1051px)').matches : true))
  const cards = useRef(new Map<number, HTMLDivElement>())
  const prefix = `eka-${(messageId || 'empty').replace(/[^a-zA-Z0-9_-]/g, '_')}`
  useEffect(() => {
    if (typeof matchMedia !== 'function') return
    const media = matchMedia('(min-width: 1051px)')
    const change = () => setOpen(media.matches && sources.length > 0)
    change()
    media.addEventListener('change', change)
    return () => media.removeEventListener('change', change)
  }, [sources.length])
  useEffect(() => {
    if (!revealToken) return
    setOpen(true)
    if (selectedIndex === null) return
    const frame = requestAnimationFrame(() => {
      const element = cards.current.get(selectedIndex)
      element?.focus({ preventScroll: true })
      element?.scrollIntoView({ block: 'nearest', behavior: 'auto' })
    })
    return () => cancelAnimationFrame(frame)
  }, [revealToken, selectedIndex])
  return <aside className="source-panel" aria-label="Retrieved sources">
    <details open={open} onToggle={event => setOpen(event.currentTarget.open)}>
      <summary className="source-panel-header"><span className="source-panel-title"><Icon name="book" size={19} />{grounded === false && sources.length ? 'Related passages' : 'Answer sources'} <Badge>{sources.length}</Badge></span><Icon name={open ? 'chevron-up' : 'chevron-down'} size={17} /></summary>
      <div className="source-panel-body">
        <p className="source-panel-note">{grounded === false && sources.length ? 'These retrieved passages were not sufficient to support an answer. You can inspect them or ask a more focused question.' : 'Trace each cited fact to its original passage. Retrieval scores indicate similarity, not answer confidence.'}</p>
        {sources.length ? sources.map((source, index) => <SourceCard key={`${messageId}-${index}`} source={source} index={index} selected={selectedIndex === index} id={`${prefix}-source-${index + 1}`} cardRef={element => { if (element) cards.current.set(index, element); else cards.current.delete(index) }} toast={toast} />) : <div className="source-empty">
          <svg className="source-empty-art" viewBox="0 0 240 190" fill="none" aria-hidden="true" focusable="false">
            <circle cx="120" cy="95" r="67" stroke="currentColor" strokeOpacity=".12" />
            <circle cx="120" cy="95" r="42" stroke="currentColor" strokeOpacity=".16" strokeDasharray="3 6" />
            <path d="M120 95 57 48M120 95l62-43M120 95l54 47M120 95l-64 41" stroke="currentColor" strokeOpacity=".34" strokeWidth="1.5" />
            <rect x="94" y="69" width="52" height="52" rx="15" fill="currentColor" fillOpacity=".12" stroke="currentColor" strokeOpacity=".5" />
            <path d="M111 91h18M111 99h18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            <rect x="42" y="34" width="30" height="30" rx="9" fill="currentColor" fillOpacity=".08" stroke="currentColor" strokeOpacity=".22" />
            <rect x="168" y="38" width="30" height="30" rx="9" fill="currentColor" fillOpacity=".08" stroke="currentColor" strokeOpacity=".22" />
            <rect x="159" y="129" width="30" height="30" rx="9" fill="currentColor" fillOpacity=".08" stroke="currentColor" strokeOpacity=".22" />
            <rect x="41" y="121" width="30" height="30" rx="9" fill="currentColor" fillOpacity=".08" stroke="currentColor" strokeOpacity=".22" />
            <circle cx="57" cy="49" r="3" fill="currentColor" fillOpacity=".65" />
            <circle cx="183" cy="53" r="3" fill="currentColor" fillOpacity=".65" />
            <circle cx="174" cy="144" r="3" fill="currentColor" fillOpacity=".65" />
            <circle cx="56" cy="136" r="3" fill="currentColor" fillOpacity=".65" />
          </svg>
          <h4>A clear trail,<br /><span>from answer to source.</span></h4>
          <p>{messageId ? 'No sources are available for this selected response.' : 'Retrieved company passages will appear here alongside your answer.'}</p>
        </div>}
      </div>
      <p className="source-panel-footer">Public company references are labelled separately from admin-added documents.</p>
    </details>
  </aside>
}
