import {useCallback,useEffect,useRef,useState} from 'react'
import {ArrowRight, LoaderCircle, ShieldCheck, Sparkles, X} from 'lucide-react'
import {HttpError, mutate, request} from './api'

export type Item={id:string,kind:string,title:string,rev:number,updated:string,data:Record<string,any>}
export type PageProps={
  page:string,items:Item[],input:string,
  api:<T=any>(operation:string,data?:Record<string,any>)=>Promise<T>,
  refresh:()=>Promise<void>,go:(page:string,input?:string)=>void,
  notify:(message:string)=>void,enabled:(page:string)=>boolean,
}
export type Builtin={page:string,title:string,description:string,group:string,accepts:string[],produces:string[]}
const builtin=(group:string,page:string,title:string,description:string,accepts:string[],produces:string[]):Builtin=>({group,page,title,description,accepts,produces})
const prose=['text','document','evidence.text','evidence.log']
export const BUILTINS:Builtin[]=[
  builtin('Detection','hypothesis','Hypothesis to rule','Map observations to telemetry and draft a detection.',[...prose,'report','attack-flow','rule.sigma'],['abstraction-map','rule-package','gap-report']),
  builtin('Detection','review','Rule review','Inspect a rule against its target schema and evidence.',['rule.sigma','rule.kql','rule-package','text','document'],['gap-report','report']),
  builtin('Detection','knowledge','Log knowledge','Record field mappings, sources and collection coverage.',prose,['telemetry']),
  builtin('Detection','targets','Rule targets','Prepare Sentinel, Defender and LogRhythm handoffs.',['rule-package','rule.sigma','rule.kql'],['document']),
  builtin('Intelligence','reports','Threat reports','Extract observations and link them to their sources.',[...prose,'report'],['evidence.text']),
  builtin('Intelligence','scenario','Scenario designer','Trace reported behaviour and mark coverage gaps.',[...prose,'attack-flow','report'],['attack-flow']),
  builtin('Intelligence','campaign','Campaign tracker','Compare dated sightings and source coverage.',[...prose,'report','campaign.timeline'],['campaign.timeline']),
  builtin('Intelligence','strategy','Threat modelling','Prioritize telemetry and detection work from your architecture.',[...prose,'attack-flow','gap-report','campaign.timeline'],['strategy.plan']),
  builtin('Tools','regex','Regex validator','Inspect matches, capture groups and performance.',prose,['text']),
  builtin('Tools','anonymizer','Anonymizer','Inspect locally masked values before sharing.',prose,['text']),
  builtin('Tools','demo','Run lab','Exercise approvals and recovery with the bundled handoff.',[],[]),
]
export function useItems(items:Item[],kind:string){return items.filter(i=>i.kind===kind)}
export function download(filename:string,content:string,mime='text/plain;charset=utf-8'){
  const href=URL.createObjectURL(new Blob([content],{type:mime}))
  const a=document.createElement('a')
  a.href=href
  a.download=filename.replace(/[^a-z0-9_. -]/gi,'_').replace(/^\.+/,'') || 'artifact.txt'
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(()=>URL.revokeObjectURL(href),10000)
}

const currentPage=()=>location.hash.slice(1).replace(/^\//,'')||'home'
export function useWorkspace(csrf:string,lock:(message:string)=>void) {
  const [loaded,setLoaded]=useState(false)
  const [items,setItems]=useState<Item[]>([])
  const [notice,notify]=useState('')
  const [page,setPage]=useState(currentPage)
  const [input,setInput]=useState('')
  const seen=useRef(0)
  const clearNotice=useCallback(()=>notify(''),[])
  const handle=useCallback((err:unknown)=>{
    if(err instanceof HttpError && err.status===401) lock('Session expired. Use the latest launch code.')
    else notify(err instanceof HttpError?err.message:'Unable to reach the workspace. Refresh before repeating an action.')
  },[lock])
  const refresh=useCallback(async()=>{
    const version=++seen.current
    try{
      const data=await request<{items:Item[]}>('workspace')
      if(version===seen.current) setItems(data.items)
    }catch(e){handle(e)}
    finally {setLoaded(true)}
  },[handle])
  useEffect(()=>{ void refresh() },[refresh])
  useEffect(()=>{
    function route(){
      setPage(currentPage());setInput('');clearNotice()
    }
    window.addEventListener('hashchange',route)
    return ()=>window.removeEventListener('hashchange',route)
  },[clearNotice])
  const go=useCallback((target:string,text='')=>{
    if(!/^[a-z][a-z0-9-]*(\/[a-z0-9-]+)?$/i.test(target))return
    if(target==='demo'||target.startsWith('run/')){
      location.hash=target
      return
    }
    if(target!==currentPage())history.pushState(null,'','#'+target)
    clearNotice();setPage(target);setInput(text)
    document.querySelector('.df-content')?.scrollTo(0,0)
    window.scrollTo(0,0)
  },[clearNotice])
  const api=useCallback(async <T=any,>(operation:string,data:Record<string,any>={}):Promise<T>=>{
    try{
      const response=await fetch('/api/workspace',{
        method:'POST',cache:'no-store',redirect:'error',mode:'same-origin',
        headers:{'X-CSRF-Token':csrf,'Idempotency-Key':crypto.randomUUID(),'Content-Type':'application/json'},
        body:JSON.stringify({operation,data}),signal:AbortSignal.timeout(160000)
      })
      const result=await response.json().catch(()=>null)
      if(!response.ok) throw new HttpError(response.status,result?.detail||'Request failed.')
      if(result===null) throw new Error('No response')
      if(!/\.(history|preview|prepare|inspect|status|mask|regex|anonymizer|mcp_preview|feed|search)$/.test(operation))await refresh()
      return result as T
    }catch(e){
      handle(e)
      if(e instanceof HttpError && [409,412].includes(e.status))void refresh()
      throw e
    }
  },[csrf,refresh,handle])
  const enabled=useCallback((key:string)=>{
    if(key.startsWith('module/')||key.startsWith('flow/')){
      const [type,id]=key.split('/')
      const m=items.find(i=>i.kind==='module'&&i.id===id)
      return m?.data.enabled===true && m.data.engine===(type==='flow'?'flow':'skill')
    }
    return !items.some(i=>i.kind==='switch'&&i.data.page===key&&i.data.enabled===false)
  },[items])
  const logout=useCallback(async()=>{
    try{await mutate(csrf,'','logout');lock('Signed out. Use the new code from your terminal.')}
    catch(e){handle(e)}
  },[csrf,lock,handle])
  return {page,items,api,refresh,go,input,notify,enabled,loaded,notice,logout,clearNotice}
}

export type NoteRef=Pick<Item,'id'|'rev'>
export function NotePicker({ctx,page,chosen,change,disabled}:{
  ctx:PageProps,page:string,chosen:NoteRef[],change:(notes:NoteRef[])=>void,disabled:boolean
}){
  const options=ctx.items.filter(i=>i.kind==='workspace.memory'&&(!i.data.module||i.data.module===page))
  if(!options.length&&!chosen.length)return null
  const stale=chosen.some(n=>!options.some(i=>i.id===n.id&&i.rev===n.rev))
  return <details>
    <summary>Attach approved notes{chosen.length?' · '+chosen.length+' selected':''}</summary>
    {stale&&<div className="df-alert">A selected note changed. <button type="button" className="df-btn" onClick={()=>change([])}>Clear selection</button></div>}
    {options.map(({id,rev,title,data})=>{
      const selected=chosen.some(n=>n.id===id&&n.rev===rev)
      return <label key={id} className="df-row">
        <input type="checkbox" checked={selected} disabled={disabled||(!selected&&chosen.length>=8)}
          onChange={()=>change([...chosen.filter(n=>n.id!==id),...selected?[]:[{id,rev}]])}/>
        {title} <small>{data.scope} · v{rev}</small>
      </label>
    })}
  </details>
}

type Preview={ticket:string,masked:string,endpoint:string,provider:string,model:string,cost:number}
type AskProps={
  ctx:PageProps,system:string,prompt:string,onResult:(text:string)=>void|Promise<void>,
  label?:string,history?:boolean,module?:string,provider?:string,disabled?:boolean,
}
export function AskAI({ctx,system,prompt,onResult,label='Ask an agent',history=false,module,provider,disabled}:AskProps){
  const profiles=ctx.items.filter(i=>i.kind==='connections.provider'&&i.data.enabled)
  const [choice,setChoice]=useState('')
  const [preview,setPreview]=useState<Preview>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const id=provider || profiles.find(i=>i.id===choice)?.id || profiles[0]?.id || ''
  const page=module||ctx.page
  const [memory,setMemory]=useState<NoteRef[]>([])
  const key=JSON.stringify([id,page,prompt,system,history,memory])
  const last=useRef(key)
  last.current=key
  useEffect(()=>{setPreview(undefined);setError('')},[key])
  async function prepare(){
    setBusy(true);setError('')
    try{
      const result=await ctx.api<Preview>('connections.preview',{module:page,provider:id,system,prompt,history,memory})
      if(last.current===key)setPreview(result)
    } catch(e){setError(e instanceof Error?e.message:'Preview failed.')}
    finally{setBusy(false)}
  }
  async function send(){
    if(!preview||last.current!==key)return
    setBusy(true);setPreview(undefined);setError('')
    try{
      const result=await ctx.api<{text:string,cost:number}>('connections.send',{ticket:preview.ticket,approved:true})
      await onResult(result.text)
    } catch(e){setError(e instanceof Error?e.message:'Could not finish this request.')}
    finally{setBusy(false)}
  }
  if(!profiles.length)return <div className="df-row"><span className="df-muted"><Sparkles size={14}/> {label}</span>
    <button className="df-btn" type="button" onClick={()=>ctx.go('connections')}>Configure a provider <ArrowRight size={14}/></button></div>
  return <div className="df-stack">
    {page!=='chat'&&page!=='connections'&&<NotePicker ctx={ctx} page={page} chosen={memory} change={setMemory} disabled={busy}/>}
    <div className="df-row">
      {!provider&&<select className="df-input" style={{width:'auto',maxWidth:'100%'}} aria-label="Model provider" disabled={busy} value={id} onChange={e=>setChoice(e.target.value)}>
        {profiles.map(p=><option key={p.id} value={p.id}>{p.title} · {p.data.model}</option>)}
      </select>}
      <button type="button" className="df-btn" onClick={prepare} disabled={!prompt.trim()||busy||disabled}>{busy?<LoaderCircle size={15}/>:<Sparkles size={15}/>} {busy?'Working…':label}</button>
    </div>
    {error&&<div className="df-alert" role="alert">{error}</div>}
    {preview&&<div className="df-panel df-stack">
      <div className="df-row"><ShieldCheck size={18}/><strong>Review outgoing data</strong><button type="button" className="df-btn" onClick={()=>setPreview(undefined)}><X size={14}/> Discard</button></div>
      <div className="df-muted">Check the destination and all fields, including conversation history. Local masking can miss sensitive values. Maximum reservation ${(preview.cost/1e6).toFixed(6)}.</div>
      <pre className="df-code" style={{maxHeight:350,overflow:'auto',whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{preview.masked}</pre>
      <button type="button" className="df-btn primary" disabled={busy||disabled} onClick={send}>Approve and send to {preview.provider}</button>
    </div>}
  </div>
}
