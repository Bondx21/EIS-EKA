import { useEffect, useMemo, useRef, useState } from 'react'
import type { AdminAccess } from '../hooks/useAdminSession'
import { SourceEntry } from '../components/SourceEntry'
import { SourceMetadataEditor } from '../components/SourceMetadataEditor'
import type { DepartmentState } from '../hooks/useDepartments'
import type { Convo } from '../history'
import { ApiError, fetchDocumentList, type Source, type CatalogueDocument, type DocumentList } from '../api'
import { corpusLabel, sourceDate } from '../knowledge'
import type { HealthState } from '../types'
import { Icon } from '../components/Icon'
import { Badge, EmptyState, Metric } from '../components/Ui'

type SeenDocument = { name: string; pages: Set<number>; hits: number; excerpts: Set<string>; versions: Set<string> }

export function LibraryView({ health, history, refresh, apiBase, admin, openAccess,token,departments,onUnauthorized }: { health: HealthState; history: Convo[]; refresh: () => void; apiBase: string; admin: AdminAccess; openAccess: () => void;token?:string;departments:DepartmentState;onUnauthorized:(token:string)=>void }) {
  const [search, setSearch] = useState('')
  const [catalogueSearch,setCatalogueSearch] = useState('')
  const [listing, setListing] = useState<{state:'checking'|'available'|'unavailable'|'error';names:string[];reason?:string;catalogue?:CatalogueDocument[];database?:DocumentList['database']}>({state:'checking',names:[]})
  const [revision,setRevision] = useState(0)
  const listGeneration = useRef(0)
  const checkCatalogue = async (): Promise<boolean> => {
    const id=++listGeneration.current
    setListing({state:'checking',names:[]})
    try {
      const result=await fetchDocumentList(apiBase,{token})
      if(id!==listGeneration.current)return false
      setListing({state:result.available?'available':'unavailable',names:result.documents,reason:result.reason,catalogue:result.catalogue,database:result.database})
      return result.available
    } catch(error){if(error instanceof ApiError&&error.status===401&&token)onUnauthorized(token);if(id===listGeneration.current)setListing({state:'error',names:[],reason:error instanceof Error?error.message:'The catalogue could not be refreshed.'});return false}
  }
  useEffect(() => {
    const controller=new AbortController()
    const id=++listGeneration.current
    setListing({state:'checking',names:[]})
    void fetchDocumentList(apiBase,{signal:controller.signal,token}).then(result=>{
      if(!controller.signal.aborted&&id===listGeneration.current)setListing({state:result.available?'available':'unavailable',names:result.documents,reason:result.reason,catalogue:result.catalogue,database:result.database})
    }).catch(error=>{if(!controller.signal.aborted&&error instanceof ApiError&&error.status===401&&token)onUnauthorized(token);if(!controller.signal.aborted&&id===listGeneration.current)setListing({state:'error',names:[],reason:error instanceof Error?error.message:'The document-list capability could not be checked.'})})
    return()=>{listGeneration.current++;controller.abort()}
  },[apiBase,revision,token])
  const documents = useMemo(() => {
    const seen = new Map<string, SeenDocument>()
    history.forEach(conversation => conversation.messages.forEach(message => {
      if (message.role !== 'assistant' || message.error) return
      message.sources?.forEach((source: Source) => {
        if (!source.document || source.document === 'Document not reported') return
        const name = source.document || 'Unknown document'
        const entry = seen.get(name) ?? { name, pages: new Set<number>(), hits: 0, excerpts: new Set<string>(), versions: new Set<string>() }
        if (typeof source.page === 'number' && Number.isFinite(source.page)) entry.pages.add(source.page)
        if (source.excerpt) entry.excerpts.add(source.excerpt)
        if (source.version) entry.versions.add(source.version)
        entry.hits += 1
        seen.set(name, entry)
      })
    }))
    return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name))
  }, [history])
  const filtered = documents.filter(document => document.name.toLowerCase().includes(search.trim().toLowerCase()))
  const catalogue = listing.catalogue?.filter(source => [source.title,source.document,source.company].some(value => value?.toLowerCase().includes(catalogueSearch.trim().toLowerCase())))
  const live = health.state === 'ok'
  const availableCounts = health.data?.retrieval_mode === 'lexical'
  const note = health.data ? `${live ? 'Live reading' : 'Previous reading · latest check'}${health.at ? ` · ${new Date(health.at).toLocaleString()}` : ''}` : 'Awaiting a successful health request'

  return <div className="view-stack">
    <div className="section-heading"><div><p className="eyebrow">Knowledge index</p><h2>The documents behind your answers</h2><p className="muted">{availableCounts?'Available document counts come directly from your connected API.':'Index counts come directly from your connected API.'}</p></div><button className="button button-secondary" onClick={()=>{refresh();setRevision(r=>r+1)}} disabled={health.state === 'checking'}><Icon name="refresh" />{health.state === 'checking' ? 'Refreshing…' : availableCounts?'Refresh availability':'Refresh index'}</button></div>
    <SourceEntry admin={admin} apiBase={apiBase} openAccess={openAccess} departments={departments.data?.departments} checkCatalogue={checkCatalogue} onIndexed={()=>{refresh();setRevision(r=>r+1)}}/>
    <div className="metric-grid">
      <Metric label={availableCounts?'Available documents':'Indexed documents'} value={(availableCounts?health.data?.searchable_documents:health.data?.documents) ?? '—'} note={note} />
      <Metric label={availableCounts?'Available sections':'Indexed sections'} value={(availableCounts?health.data?.searchable_sections:health.data?.indexed_sections) ?? '—'} note={note} />
      <Metric label={listing.database?'Source database':'Library browsing'} value={listing.database?.engine === 'sqlite' ? 'SQLite' : listing.state==='available'?'Available':listing.state==='checking'?'Checking…':'Unavailable'} note={listing.database ? `${listing.database.sources} saved sources · ${listing.database.chunks} stored sections` : 'Catalogue availability checked with the connected API'} />
    </div>
    {health.state === 'error' && <div className="note note-warning" role="status"><Icon name="alert" /><div><strong>Index status could not be refreshed.</strong><p>{health.error} {health.data ? 'Displayed counts are from the last successful request and may be stale.' : 'Live counts are unavailable.'}</p></div></div>}
    {listing.state==='available' ? <section className="panel"><div className="section-heading"><div><h3>Your source catalogue</h3><p className="muted">Original documents, provenance and indexing status from the connected service.</p></div><Badge>Live</Badge></div>{listing.catalogue ? <>
      <label className="search-field catalogue-search"><Icon name="search"/><input type="search" aria-label="Search source catalogue" placeholder="Search titles, company or filenames…" value={catalogueSearch} onChange={event=>setCatalogueSearch(event.target.value)}/></label>
      {catalogue?.length ? <ul className="catalogue-grid">{catalogue.map(source=><li className="catalogue-card" key={source.document}><div className="catalogue-card-top"><span className="catalogue-file-icon"><Icon name="file" size={22}/></span><Badge tone={source.status==='indexed'||source.status==='searchable'?'success':'neutral'}>{source.status==='indexed'?'Indexed':source.status==='searchable'?'Available':source.status==='pending'?'Indexing pending':'Status not reported'}</Badge></div><h4>{source.title || source.document}</h4>{source.company && <p className="catalogue-company">{source.company}</p>}<p className="catalogue-origin">{corpusLabel(source.corpus_type)}{sourceDate(source.published_at) ? ` · ${sourceDate(source.published_at)}` : ''}</p><div className="catalogue-card-bottom">{source.sections !== undefined && <span>{source.sections} {source.status==='indexed'?'indexed sections':source.status==='searchable'?'available sections':'stored sections'}</span>}{source.source_url && <a href={source.source_url} target="_blank" rel="noopener noreferrer">Original source<Icon name="arrow-up-right" size={13}/></a>}</div><details className="catalogue-file-detail"><summary>Document details</summary><p>{source.document}</p>{source.corpus_type==='public_company_reference' && <p>Public reference material. This is not an internal procedure for your company.</p>}{source.status==='searchable'&&<p>Available to Ask AI.</p>}{source.status==='pending'&&<p>Saved in the source database. It will become available to Ask AI after indexing completes.</p>}</details></li>)}</ul> : <p className="muted">{listing.catalogue.length?'No sources match this search.':'No sources have been added to this database yet.'}</p>}
    </> : listing.names.length ? <ul className="live-document-list">{listing.names.map(name=><li key={name}><Icon name="file" size={18}/><span>{name}</span></li>)}</ul> : <p className="muted">The catalogue returned an empty list.</p>}</section> : <div className="panel library-explanation"><Badge>API capability</Badge><h3>{listing.state==='checking'?'Checking the source catalogue…':'The full library is not available for browsing yet'}</h3><p className="muted">{listing.state==='checking'?'Requesting the source catalogue from your API.':listing.reason} Deploy the updated backend and proxy to enable the catalogue and admin source entry.</p></div>}
    <SourceMetadataEditor catalogue={listing.catalogue||[]} departments={departments.data?.departments||[]} admin={admin} base={apiBase} onSaved={()=>{refresh();setRevision(r=>r+1)}}/>
    <section className="panel">
      <div className="section-heading"><div><h3>Documents encountered in answers</h3><p className="muted">This browser only, not the full library. Derived from public browser history and the current private session, across configured API connections.</p></div><Badge>{documents.length} encountered</Badge></div>
      <div className="toolbar"><label className="search-field"><Icon name="search" /><input type="search" aria-label="Search encountered documents" placeholder="Search document names…" value={search} onChange={event => setSearch(event.target.value)} /></label></div>
      {filtered.length === 0 ? <EmptyState icon="library" title={documents.length ? 'No matching documents' : 'Your source trail starts here'}><p>{documents.length ? 'Try a different document name.' : 'Ask a question to see the documents returned by the backend. Only real retrieved documents appear here.'}</p></EmptyState> : <div className="table-wrap"><table className="data-table"><thead><tr><th scope="col">Document</th><th scope="col">Pages seen</th><th scope="col">Retrievals</th><th scope="col">Source details</th></tr></thead><tbody>{filtered.map(document => <tr key={document.name}><td><div className="document-cell"><Icon name="file" /><span>{document.name}</span></div></td><td>{[...document.pages].sort((a, b) => a - b).join(', ') || 'Not provided'}</td><td>{document.hits}</td><td><details><summary>View passages</summary><div className="source-detail-content"><p><strong>Versions seen:</strong> {[...document.versions].join('; ') || 'Not provided'}</p>{document.excerpts.size ? [...document.excerpts].map((excerpt, index) => <p className="excerpt" key={index}>{excerpt}</p>) : <p className="muted">No excerpts returned.</p>}</div></details></td></tr>)}</tbody></table></div>}
    </section>
  </div>
}

