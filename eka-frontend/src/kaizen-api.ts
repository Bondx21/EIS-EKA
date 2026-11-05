import { ApiError, isRecord, publicRequest, publicSourceUrl, type QuestionContext, type RequestOptions } from './api'
export interface KaizenEvidence {id:string;label:'company_reference'|'web_research';title:string;url:string|null;document:string|null;page:number|null;quote:string|null;supported_text:string|null;source_kind?:'wikimedia_article'|null;attribution?:string|null;license?:{title:string|null;url:string|null}|null;retrieved_at?:string|null;canonical_title?:string|null;revision?:number|null}
export interface KaizenChart {title:string;metric:string;unit:string;period:string;methodology:string;values:{company:string;value:number|null;evidence_ids:string[];missing?:boolean;reason?:string}[]}
export interface KaizenResponse {
  status:'ready'|'refused'|'error';grounded:boolean;question:string;executive_summary:string;refusal_reason:string|null;company:string|null;department_scope:string|null;research_status:'available'|'partial'|'unavailable'|'disabled';research_provider?:'wikimedia'|'google_search'|null
  company_profile:{company:string;source_count:number;public_reference_count:number;coverage:string[];known_facts:{text:string;evidence_ids:string[]}[]}
  competitors:{name:string;rationale:string;evidence_ids:string[]}[]
  comparison:{dimension:string;company_position:string;competitor_positions:{company:string;position:string;evidence_ids:string[]}[];evidence_ids:string[];limitations:string[]}[]
  improvements:{title:string;recommendation:string;rationale:string;priority:string;horizon:string;evidence_ids:string[];success_measure:string;baseline_status:'unavailable'|'provided'}[]
  case_studies:{organization:string;title:string;summary:string;application:string;evidence_ids:string[]}[]
  charts:KaizenChart[];unavailable_metrics:string[];limitations:string[];evidence:KaizenEvidence[]
}
const strings=(value:unknown)=>Array.isArray(value)?value.filter((entry):entry is string=>typeof entry==='string'):[]
const text=(value:unknown)=>typeof value==='string'?value:''
const nullable=(value:unknown)=>typeof value==='string'&&value.trim()?value:null
const records=(value:unknown)=>Array.isArray(value)?value.filter(isRecord):[]
const isoDate=(value:unknown)=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2}))?$/.test(value)&&Number.isFinite(Date.parse(value))?value:null
function parseEvidence(entry:Record<string,unknown>):KaizenEvidence {
  const wiki=entry.label==='web_research'&&entry.source_kind==='wikimedia_article',revision=entry.source_revision??entry.revision
  return {id:text(entry.id),label:entry.label as KaizenEvidence['label'],title:text(entry.title),url:publicSourceUrl(entry.url),document:nullable(entry.document),page:typeof entry.page==='number'&&Number.isSafeInteger(entry.page)&&entry.page>0?entry.page:null,quote:nullable(entry.quote),supported_text:wiki?null:nullable(entry.supported_text),...(wiki?{source_kind:'wikimedia_article' as const,attribution:nullable(entry.attribution),license:isRecord(entry.license)?{title:nullable(entry.license.title),url:publicSourceUrl(entry.license.url)}:null,retrieved_at:isoDate(entry.retrieved_at??entry.fetched_at),canonical_title:nullable(entry.canonical_title),revision:typeof revision==='number'&&Number.isSafeInteger(revision)&&revision>0?revision:null}:{})}
}
export function parseKaizen(value:unknown):KaizenResponse {
  if(!isRecord(value)||!['ready','refused','error'].includes(String(value.status))||typeof value.grounded!=='boolean'||typeof value.executive_summary!=='string'||!isRecord(value.company_profile)||!['available','partial','unavailable','disabled'].includes(String(value.research_status)))throw new ApiError('invalid','The service returned an invalid improvement analysis.')
  const evidence=records(value.evidence).filter(entry=>typeof entry.id==='string'&&typeof entry.title==='string'&&['company_reference','web_research'].includes(String(entry.label))).map(parseEvidence)
  if(value.grounded&&evidence.length===0)throw new ApiError('invalid','The service marked this analysis supported without returning evidence.')
  const available=new Set(evidence.map(entry=>entry.id)),ids=(entries:unknown)=>strings(entries).filter(id=>available.has(id))
  const profile=value.company_profile,count=(number:unknown)=>{if(typeof number!=='number'||!Number.isSafeInteger(number)||number<0)throw new ApiError('invalid','The service returned invalid company source counts.');return number}
  return {status:value.status as KaizenResponse['status'],grounded:value.grounded,question:text(value.question),executive_summary:value.executive_summary,refusal_reason:nullable(value.refusal_reason),company:nullable(value.company),department_scope:nullable(value.department_scope),research_status:value.research_status as KaizenResponse['research_status'],research_provider:value.research_provider==='wikimedia'||value.research_provider==='google_search'?value.research_provider:null,
    company_profile:{company:text(profile.company),source_count:count(profile.source_count),public_reference_count:count(profile.public_reference_count),coverage:strings(profile.coverage),known_facts:records(profile.known_facts).map(entry=>({text:text(entry.text),evidence_ids:ids(entry.evidence_ids)}))},
    competitors:records(value.competitors).map(entry=>({name:text(entry.name),rationale:text(entry.rationale),evidence_ids:ids(entry.evidence_ids)})),
    comparison:records(value.comparison).map(entry=>({dimension:text(entry.dimension),company_position:text(entry.company_position),competitor_positions:records(entry.competitor_positions).map(position=>({company:text(position.company),position:text(position.position),evidence_ids:ids(position.evidence_ids)})),evidence_ids:ids(entry.evidence_ids),limitations:typeof entry.limitations==='string'?[entry.limitations]:strings(entry.limitations)})),
    improvements:records(value.improvements).map(entry=>({title:text(entry.title),recommendation:text(entry.recommendation),rationale:text(entry.rationale),priority:text(entry.priority),horizon:text(entry.horizon),evidence_ids:ids(entry.evidence_ids),success_measure:text(entry.success_measure),baseline_status:entry.baseline_status==='provided'?'provided':'unavailable'})),
    case_studies:records(value.case_studies).map(entry=>({organization:text(entry.organization),title:text(entry.title),summary:text(entry.summary),application:text(entry.application),evidence_ids:ids(entry.evidence_ids)})),
    charts:records(value.charts).map(entry=>({title:text(entry.title),metric:text(entry.metric),unit:text(entry.unit),period:text(entry.period),methodology:text(entry.methodology),values:records(entry.values).map(point=>{const references=ids(point.evidence_ids),valid=typeof point.value==='number'&&Number.isFinite(point.value)&&references.length>0&&point.missing!==true;return{company:text(point.company),value:valid?point.value as number:null,evidence_ids:references,missing:!valid,reason:valid?undefined:nullable(point.reason)||'A comparable cited value was not available.'}})})),unavailable_metrics:strings(value.unavailable_metrics),limitations:strings(value.limitations),evidence}
}
export async function askKaizen(question:string,company:string,department:string|null,base:string,options?:RequestOptions,history:QuestionContext[]=[]):Promise<KaizenResponse> {
  const clean=question.trim()
  if(clean.length<3||clean.length>2000||!company.trim())throw new ApiError('invalid','Choose a company and ask a question between 3 and 2,000 characters.')
  const context=history.slice(-6).map(entry=>({question:entry.question.trim().slice(0,1000)}))
  return parseKaizen(await publicRequest('/api/kaizen',{method:'POST',body:JSON.stringify({question:clean,company:company.trim(),department,...(context.length?{history:context}:{})})},base,{...options,timeoutMs:120_000}))
}
