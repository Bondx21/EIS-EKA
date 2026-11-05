import type { Department } from '../access-api'
import type { SourceClassification } from '../admin-api'
export function ClassificationFields({value,onChange,departments,disabled=false,prefix='source'}:{value:SourceClassification;onChange:(value:SourceClassification)=>void;departments:Department[];disabled?:boolean;prefix?:string}) {
  return <div className="source-classification">
    <label className="field" htmlFor={`${prefix}-company`}><span>Company</span><input id={`${prefix}-company`} maxLength={120} value={value.company||''} disabled={disabled} onChange={event=>onChange({...value,company:event.target.value})} placeholder="Company or organization name"/></label>
    <fieldset disabled={disabled} className="department-checks"><legend>Departments</legend><div>{departments.map(department=><label key={department.id}><input type="checkbox" checked={value.department_ids.includes(department.id)} onChange={event=>onChange({...value,department_ids:event.target.checked?[...value.department_ids,department.id]:value.department_ids.filter(id=>id!==department.id)})}/><span>{department.name}</span></label>)}</div>{!departments.length&&<p className="muted">Load the department catalogue to classify this source.</p>}</fieldset>
    <label className="field" htmlFor={`${prefix}-visibility`}><span>Who can read this source?</span><select id={`${prefix}-visibility`} disabled={disabled} value={value.visibility} onChange={event=>onChange({...value,visibility:event.target.value as SourceClassification['visibility']})}><option value="private">Assigned employees and administrators</option><option value="public">Everyone, including visitors</option></select></label>
    <p className="field-help muted">{value.visibility==='private'?'Private sources require sign-in and a matching department permission.':'This source will be public. Publish only material approved for everyone to read.'}</p>
  </div>
}
