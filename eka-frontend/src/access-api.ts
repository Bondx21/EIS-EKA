import { ApiError, isRecord, publicRequest, type RequestOptions } from './api'

export interface Department { id:string; name:string }
export interface KnowledgeAccess { reader_login_enabled:boolean; authenticated:boolean; role:'public'|'reader'|'admin'; department_ids:string[] }
export interface Departments { departments:Department[]; access:KnowledgeAccess }
export interface ReaderIdentity { username:string; expires_at:string; department_ids:string[]; role:'reader' }
export interface ReaderSession extends ReaderIdentity { access_token:string; token_type:'bearer' }
const ids = (value:unknown):string[] => Array.isArray(value) ? value.filter((id):id is string=>typeof id==='string'&&/^[a-z][a-z0-9_-]{0,39}$/.test(id)) : []

export async function fetchDepartments(base:string, options?:RequestOptions):Promise<Departments> {
  const value=await publicRequest('/api/departments',{method:'GET'},base,options)
  if(!isRecord(value)||!Array.isArray(value.departments)||!isRecord(value.access))throw new ApiError('invalid','The service returned an invalid department catalogue.')
  const departments=value.departments.map(entry=>{
    if(!isRecord(entry)||typeof entry.id!=='string'||!ids([entry.id]).length||typeof entry.name!=='string'||!entry.name.trim())throw new ApiError('invalid','The service returned an invalid department.')
    return {id:entry.id,name:entry.name}
  })
  const access=value.access
  if(typeof access.reader_login_enabled!=='boolean'||typeof access.authenticated!=='boolean'||!['public','reader','admin'].includes(String(access.role)))throw new ApiError('invalid','The service returned invalid knowledge access information.')
  return {departments,access:{reader_login_enabled:access.reader_login_enabled,authenticated:access.authenticated,role:access.role as KnowledgeAccess['role'],department_ids:ids(access.department_ids)}}
}
function reader(value:unknown):ReaderIdentity {
  if(!isRecord(value)||typeof value.username!=='string'||!value.username.trim()||typeof value.expires_at!=='string'||!Number.isFinite(Date.parse(value.expires_at))||Date.parse(value.expires_at)<=Date.now()||value.role!=='reader')throw new ApiError('invalid','The service returned an invalid or expired employee session.')
  return {username:value.username,expires_at:value.expires_at,department_ids:ids(value.department_ids),role:'reader'}
}
export async function loginReader(base:string,username:string,password:string):Promise<ReaderSession> {
  const url=new URL(base)
  if(url.protocol!=='https:'&&!['localhost','127.0.0.1','[::1]'].includes(url.hostname))throw new ApiError('url','Employee sign-in requires HTTPS.')
  const value=await publicRequest('/api/access/login',{method:'POST',body:JSON.stringify({username:username.trim(),password})},base)
  const identity=reader(value)
  if(!isRecord(value)||typeof value.access_token!=='string'||!value.access_token.trim()||value.token_type!=='bearer')throw new ApiError('invalid','The service returned an invalid employee token.')
  return {...identity,access_token:value.access_token,token_type:'bearer'}
}
export async function verifyReader(base:string,token:string):Promise<ReaderIdentity> {return reader(await publicRequest('/api/access/session',{method:'GET'},base,{token}))}
export async function logoutReader(base:string,token:string):Promise<void> {await publicRequest('/api/access/logout',{method:'POST'},base,{token})}
