import { useEffect, useState } from 'react'
import { fetchDocumentList, type CatalogueDocument } from '../api'
import type { DepartmentState } from '../hooks/useDepartments'
import { Badge, EmptyState } from '../components/Ui'
import { Icon } from '../components/Icon'

export function DepartmentView({departments,apiBase,token,onSelect,openAccess}:{departments:DepartmentState;apiBase:string;token?:string;onSelect:(id:string)=>void;openAccess:()=>void}) {
  const [catalogue,setCatalogue]=useState<CatalogueDocument[]>([]),[error,setError]=useState('')
  useEffect(()=>{const controller=new AbortController();setCatalogue([]);setError('');void fetchDocumentList(apiBase,{token,signal:controller.signal}).then(result=>{if(!controller.signal.aborted)setCatalogue(result.catalogue||[])}).catch(problem=>{if(!controller.signal.aborted)setError(problem instanceof Error?problem.message:'The source catalogue could not be loaded.')});return()=>controller.abort()},[apiBase,token])
  const access=departments.data?.access
  return <div className="view-stack">
    <div className="section-heading"><div><p className="eyebrow">Knowledge organization</p><h2>Find knowledge by department</h2><p className="muted">Choose a department to ask about its sources. Private material follows your signed-in permissions.</p></div><Badge>{access?.role==='admin'?'Admin access':access?.role==='reader'?'Employee access':'Public references'}</Badge></div>
    {departments.state==='loading'&&<p className="muted" role="status">Loading departments…</p>}
    {(departments.error||error)&&<div className="note note-warning" role="status"><Icon name="alert"/><p>{departments.error||error}</p></div>}
    {!access?.authenticated&&<div className="note"><Icon name="shield"/><div><strong>Public sources are available to everyone</strong><p>Sign in for private documents assigned to your departments.</p><button className="text-button" onClick={openAccess}>Employee sign-in<Icon name="arrow-right" size={14}/></button></div></div>}
    <div className="department-grid">{departments.data?.departments.map(department=>{
      const sources=catalogue.filter(source=>source.department_ids?.includes(department.id)),available=sources.filter(source=>source.status==='indexed'||source.status==='searchable'),hasSearchable=available.some(source=>source.status==='searchable'),privateAllowed=access?.role==='admin'||Boolean(access?.department_ids.includes(department.id))
      return <section className="panel department-card" key={department.id}><div className="section-heading"><Icon name="department" size={24}/><Badge tone={privateAllowed?'success':'neutral'}>{privateAllowed?'Private access enabled':'Public sources'}</Badge></div><h3>{department.name}</h3><p className="muted">{available.length} {hasSearchable?'available':'indexed'} {available.length===1?'source':'sources'} available to you{sources.length>available.length?` · ${sources.length-available.length} pending`:''}</p><p className="department-source-preview">{available.slice(0,2).map(source=>source.title||source.document).join(' · ')||'Add or classify sources to build this collection.'}</p><button className="button button-secondary" onClick={()=>onSelect(department.id)}>Ask about {department.name}<Icon name="arrow-right" size={15}/></button></section>
    })}</div>
    {departments.state==='ready'&&!departments.data?.departments.length&&<section className="panel"><EmptyState icon="department" title="No departments configured"><p>Your administrator can configure the department registry on the service.</p></EmptyState></section>}
  </div>
}
