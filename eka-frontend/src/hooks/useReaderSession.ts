import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api'
import { loginReader, logoutReader, verifyReader, type ReaderSession } from '../access-api'
export interface ReaderAccess {session:ReaderSession|null;busy:boolean;notice:string;signIn:(username:string,password:string)=>Promise<boolean>;signOut:()=>Promise<void>;verify:()=>Promise<void>;unauthorized:(token:string)=>void}

/** Private access stays in this page's memory, and is tied to one API. */
export function useReaderSession(apiBase:string):ReaderAccess {
  const [stored,setStored]=useState<{base:string;session:ReaderSession}|null>(null)
  const [busy,setBusy]=useState(false),[notice,setNotice]=useState('')
  const current=useRef({base:apiBase,stored}),generation=useRef(0)
  current.current={base:apiBase,stored}
  const session=stored?.base===apiBase?stored.session:null
  useEffect(()=>{generation.current++;setStored(null);setBusy(false);setNotice('')},[apiBase])
  useEffect(()=>()=>{generation.current++},[])
  useEffect(()=>{if(!session)return;const timer=setTimeout(()=>{generation.current++;setStored(null);setBusy(false);setNotice('Your employee session expired. Sign in again for private sources.')},Math.max(0,Date.parse(session.expires_at)-Date.now()));return()=>clearTimeout(timer)},[session])
  const unauthorized=(token:string)=>{if(current.current.stored?.session.access_token!==token)return;generation.current++;setStored(null);setBusy(false);setNotice('Your employee session expired or was revoked. Sign in again.')}
  const signIn=async(username:string,password:string)=>{
    const id=++generation.current,base=apiBase;setBusy(true);setNotice('')
    try{const next=await loginReader(base,username,password);if(id!==generation.current||current.current.base!==base)return false;setStored({base,session:next});return true}
    catch(error){if(id===generation.current)setNotice(error instanceof ApiError&&error.status===401?'The employee ID or password was not accepted.':error instanceof Error?error.message:'Employee sign-in failed.');return false}
    finally{if(id===generation.current)setBusy(false)}
  }
  const signOut=async()=>{const previous=session,id=++generation.current,base=apiBase;setStored(null);setBusy(true);setNotice('');try{if(previous)await logoutReader(base,previous.access_token);if(id===generation.current)setNotice('Signed out of private knowledge.')}catch{if(id===generation.current)setNotice('Signed out in this browser. Server revocation is unconfirmed; the old session will expire automatically.')}finally{if(id===generation.current)setBusy(false)}}
  const verify=async()=>{if(!session)return;const previous=session,id=++generation.current,base=apiBase;setBusy(true);setNotice('');try{const identity=await verifyReader(base,previous.access_token);if(id===generation.current&&current.current.base===base){setStored({base,session:{...previous,...identity}});setNotice('The service confirmed your employee access.')}}catch(error){if(id===generation.current){if(error instanceof ApiError&&error.status===401)unauthorized(previous.access_token);else setNotice(error instanceof Error?error.message:'Employee access could not be checked.')}}finally{if(id===generation.current)setBusy(false)}}
  return {session,busy,notice,signIn,signOut,verify,unauthorized}
}
