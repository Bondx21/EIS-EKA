import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api'
import { fetchDepartments, type Departments } from '../access-api'
export interface DepartmentState {state:'loading'|'ready'|'error';data?:Departments;error?:string}
export function useDepartments(base:string,token?:string,onUnauthorized?:(token:string)=>void):DepartmentState {
  const [state,setState]=useState<DepartmentState>({state:'loading'})
  const revoke=useRef(onUnauthorized);revoke.current=onUnauthorized
  useEffect(()=>{const controller=new AbortController();setState({state:'loading'});void fetchDepartments(base,{token,signal:controller.signal}).then(data=>{if(!controller.signal.aborted)setState({state:'ready',data})}).catch(error=>{if(controller.signal.aborted)return;if(error instanceof ApiError&&error.status===401&&token)revoke.current?.(token);setState({state:'error',error:error instanceof ApiError&&[404,405].includes(error.status||0)?'Department access is not available on this API yet.':error instanceof Error?error.message:'Department access could not be loaded.'})});return()=>controller.abort()},[base,token])
  return state
}
