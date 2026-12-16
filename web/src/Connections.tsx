import {useEffect, useState, type FormEvent} from 'react'
import {Cable, KeyRound, LockKeyhole, Plus, ShieldCheck, Trash2} from 'lucide-react'
import {AskAI, BUILTINS, type Item, type PageProps} from './platform'
import './connections.css'

const adapters = {
  openai: ['OpenAI', 'https://api.openai.com/v1/chat/completions'],
  anthropic: ['Anthropic', 'https://api.anthropic.com/v1/messages'],
  azure: ['Azure OpenAI', 'https://your-resource.openai.azure.com/openai/v1/chat/completions'],
  ollama: ['Ollama', 'http://127.0.0.1:11434/v1/chat/completions'],
  vllm: ['vLLM / compatible', 'http://127.0.0.1:8000/v1/chat/completions'],
  mcp: ['MCP · Streamable HTTP', 'http://127.0.0.1:9000/mcp'],
}
type Adapter = keyof typeof adapters
type Grant = {module:string, tool:string|null, fingerprint:string, version:string}
type Tool = {name:string, description:string, schema:unknown, fingerprint:string}
type Ticket = {ticket:string, masked:string, cost:number}
type Profile = {
  name:string, kind:Adapter, endpoint:string, model:string, credential:string, enabled:boolean,
  input_limit:number, output_limit:number, input_rate:number, output_rate:number,
  call_limit:number, daily_limit:number,
}
const empty = (kind:Adapter='openai'):Profile => ({
  kind, endpoint:adapters[kind][1], name:'', model:'', credential:'', enabled:true,
  input_limit:8192, output_limit:1024, input_rate:0, output_rate:0, call_limit:100000, daily_limit:1000000,
})
const version = (item:Item) => ({id:item.id, rev:item.rev})
const usd = (value:number) => '$'+(value/1000000).toFixed(6)
const fields = [
  ['input_limit','Input limit · tokens',1024,131072,1],
  ['output_limit','Output limit · tokens',1,16384,1],
  ['input_rate','Input · USD / million tokens',0,10000,0.000001],
  ['output_rate','Output · USD / million tokens',0,10000,0.000001],
  ['call_limit','Maximum per call · USD',0,100,0.000001],
  ['daily_limit','Daily cap · USD (UTC)',0,1000,0.000001],
] as const

function Editor({ctx,item,done}:{ctx:PageProps,item?:Item,done:(id:string)=>void}) {
  const [busy,setBusy]=useState(false)
  const [profile,setProfile]=useState<Profile>(()=>{
    if(!item)return empty()
    const {grants,tools,...data}=item.data
    return data as Profile
  })
  const update=(data:Partial<Profile>)=>setProfile(old=>({...old,...data}))
  const mcp=profile.kind==='mcp'
  async function save(event:FormEvent){
    event.preventDefault()
    setBusy(true)
    try {
      const saved=await ctx.api<Item>('connections.save',{profile,current:item?version(item):null})
      done(saved.id)
      ctx.notify('Saved locally. Choose a module and approve its access.')
    } catch { /* Workspace reports validation errors. */ }
    finally {setBusy(false)}
  }
  return <form onSubmit={save} className="df-panel df-stack">
    <h2>{item?'Edit connection':'Add a connection'}</h2>
    <div className="df-grid">
      <label>Adapter<select className="df-input" value={profile.kind} disabled={!!item}
        onChange={e=>setProfile(empty(e.target.value as Adapter))}>
        {Object.entries(adapters).map(([id,[name]])=><option key={id} value={id}>{name}</option>)}
      </select></label>
      <label>Display name<input className="df-input" required value={profile.name} maxLength={80}
        onChange={e=>update({name:e.target.value})} placeholder="Workspace model"/></label>
    </div>
    <label>Full POST endpoint<input className="df-input" type="url" required value={profile.endpoint}
      onChange={e=>update({endpoint:e.target.value})} maxLength={400}/></label>
    <span className="df-muted">Use public HTTPS on port 443 or a numeric loopback address with a port. Include the complete request path. Azure accepts an optional api-version query.</span>
    {!mcp&&<label>Model or deployment ID<input className="df-input" value={profile.model} maxLength={128}
      required onChange={e=>update({model:e.target.value})}/></label>}
    <label>Credential reference · optional<input className="df-input" autoComplete="off"
      value={profile.credential} onChange={e=>update({credential:e.target.value})}
      placeholder="DEFORGE_KEY_WORK" pattern="(win:)?DEFORGE_KEY_[A-Z0-9_]{1,64}"/></label>
    <div className="df-muted"><KeyRound size={14}/> Enter an environment variable name, or use <code>win:DEFORGE_KEY_WORK</code> for the Windows generic credential <code>deforge/DEFORGE_KEY_WORK</code>. Keep the key itself out of this form. Each approved request sends the credential to the selected endpoint.</div>
    {!mcp&&<>
      <h2>Usage limits</h2>
      <div className="df-grid">{fields.map(([key,label,min,max,step])=>{
        const scale=key.endsWith('_limit')&&['daily_limit','call_limit'].includes(key)?1e6:1
        return <label key={profile.kind+key}>{label}<input className="df-input" type="number" min={min} max={max} step={step}
          required defaultValue={profile[key]/scale}
          onChange={e=>update({[key]:scale===1?Number(e.target.value):Math.round(Number(e.target.value)*scale)})}/></label>
      })}</div>
      <div className="df-muted">Use current published prices. Remote models require positive prices. The gateway reserves both token limits before sending and counts input bytes conservatively. The provider’s invoice can differ.</div>
    </>}
    <label className="cn-check"><input type="checkbox" checked={profile.enabled} onChange={e=>update({enabled:e.target.checked})}/> Enable this connection</label>
    {item&&<div className="df-alert">Saving any change clears this profile’s permissions. Review and grant access again before using it.</div>}
    <div className="df-row">
      <button type="submit" className="df-btn primary" disabled={busy}>Save locally</button>
      <button type="button" className="df-btn" disabled={busy} onClick={()=>done(item?.id||'')}>Cancel</button>
    </div>
  </form>
}

function Controls({ctx,item,online}:{ctx:PageProps,item:Item,online:boolean}) {
  const server=item.kind==='connections.server'
  const grants:Grant[]=item.data.grants
  const tools:Tool[]=item.data.tools
  const modules=[
    {page:'connections',title:'Connections console'}, {page:'chat',title:'Chat'},
    ...(!server?[{page:'agent',title:'Agent'}]:[]), {page:'modules',title:'Module registry'}, {page:'import',title:'Skill import'},
    {page:'builder',title:'Workflow builder'},
    ...BUILTINS.filter(m=>m.page!=='demo').map(({page,title})=>({page,title})),
    ...ctx.items.filter(i=>i.kind==='module'&&(i.data.engine==='flow'||(!server&&i.data.blueprint?.permissions?.model==='masked-only'))).map(i=>({
      page:(i.data.engine==='flow'?'flow/':'module/')+i.id,title:i.title,
    })),
  ]
  const [module,setModule]=useState('connections')
  const [toolName,setTool]=useState('')
  const [args,setArgs]=useState('{}')
  const [busy,setBusy]=useState(false)
  const [ticket,setTicket]=useState<Ticket>()
  const [result,setResult]=useState('')
  const [prompt,setPrompt]=useState(ctx.input)
  const [history,setHistory]=useState(false)
  const target=tools.find(t=>t.name===toolName)||tools[0]
  const granted=grants.some(g=>g.module===module && g.tool===(target?.name??null))
  const consoleAllowed=grants.some(g=>g.module==='connections'&&g.tool===null)
  useEffect(()=>{setTicket(undefined)},[module,target?.name,args,item.rev])

  async function run(task:()=>Promise<void>){
    if(busy)return
    setBusy(true)
    try {await task()}
    catch {await ctx.refresh()}
    finally {setBusy(false)}
  }

  function grant(revoke?:Grant){
    void run(async()=>{
      await ctx.api('connections.grant',{...version(item),approved:!revoke,
        module:revoke?.module||module,tool:revoke?revoke.tool:target?.name??null,
        fingerprint:revoke?.fingerprint||target?.fingerprint||''})
      ctx.notify(revoke?'Access revoked.':'Access granted for this module version.')
    })
  }
  function preview(discover:boolean){
    void run(async()=>{
      setResult('');setTicket(undefined)
      let parsed
      if(!discover){
        try {parsed=JSON.parse(args)}
        catch {ctx.notify('Enter a valid JSON object for tool arguments.');return}
      }
      setTicket(await ctx.api<Ticket>('connections.mcp_preview',{
        ...version(item),...(discover?{}:{module,tool:target.name,arguments:parsed}),
      }))
    })
  }
  function send(){
    if(!ticket)return
    void run(async()=>{
      setTicket(undefined)
      const response=await ctx.api<{text:string}>('connections.mcp_send',{ticket:ticket.ticket,approved:true})
      setResult(response.text)
    })
  }
  return <>
    {server&&<section className="df-panel df-stack">
      <div className="df-row"><h2>Server tools</h2>
        <button className="df-btn" disabled={busy||!item.data.enabled} onClick={()=>preview(true)}>Preview discovery</button>
      </div>
      <p className="df-muted">The server must support Streamable HTTP with a single page of up to 200 tools. Discovery stores compatible input schemas and descriptions. Changes invalidate affected grants.</p>
      {target&&<>
        <label>Tool<select className="df-input" disabled={busy} value={target.name} onChange={e=>{setTool(e.target.value);setArgs('{}')}}>
          {tools.map(t=><option key={t.name}>{t.name}</option>)}
        </select></label>
        <div className="df-muted">Server-provided description · untrusted</div>
        <p className="cn-wrap">{target.description||'No description supplied.'}</p>
        <pre className="df-code">{JSON.stringify(target.schema,null,2)}</pre>
        <small className="cn-wrap">Pinned definition SHA-256 · {target.fingerprint}</small>
      </>}
    </section>}
    <section className="df-panel df-stack">
      <h2><ShieldCheck size={18}/> Module access</h2>
      <label>Module<select className="df-input" disabled={busy} value={module} onChange={e=>setModule(e.target.value)}>
        {modules.map(m=><option key={m.page} value={m.page} disabled={!ctx.enabled(m.page)}>{m.title}</option>)}
      </select></label>
      <div className="df-row">
        <button className="df-btn" disabled={busy||!item.data.enabled||!ctx.enabled(module)||(server&&!target)}
          onClick={()=>grant()}>{granted?'Reapprove current version':'Grant access'}{server&&target?' · '+target.name:''}</button>
        <span className="df-muted">Each outgoing request still needs your approval.</span>
      </div>
      {!!grants.length&&<ul>{grants.map(g=><li key={g.module+':'+g.tool}>
        <span>{modules.find(m=>m.page===g.module)?.title||g.module}{g.tool?' · '+g.tool:''}</span>
        <button className="df-btn" disabled={busy} onClick={()=>grant(g)}>Revoke</button>
      </li>)}</ul>}
      <small>After editing or re-enabling a module, approve its current version again.</small>
    </section>
    {server&&target&&<section className="df-panel df-stack">
      <h2>Invoke as selected module</h2>
      <label>Arguments · JSON object<textarea className="df-input" rows={5} disabled={busy} value={args}
        onChange={e=>setArgs(e.target.value)} spellCheck={false}/></label>
      <div className="df-row"><button className="df-btn" disabled={busy||!granted||!item.data.enabled}
        onClick={()=>preview(false)}>Preview tool request</button></div>
    </section>}
    {server&&ticket&&<section className="df-panel df-stack">
      <h2>Review all outgoing requests</h2>
      <p className="df-alert">Check every field and the server’s identity. A tool may have side effects or incur fees. MCP charges are outside model budgets.</p>
      <pre className="df-code">{ticket.masked}</pre>
      <div className="df-row"><button className="df-btn primary" disabled={!online||busy} onClick={send}>Approve and send</button>
        <button className="df-btn" disabled={busy} onClick={()=>setTicket(undefined)}>Discard</button></div>
    </section>}
    {!server&&item.data.enabled&&<section className="df-panel df-stack">
      <h2>Provider console</h2>
      {consoleAllowed?<>
        <label>Message<textarea className="df-input" rows={5} value={prompt} onChange={e=>setPrompt(e.target.value)}/></label>
        <label className="cn-check"><input type="checkbox" checked={history} onChange={e=>setHistory(e.target.checked)}/>
          Include prior turns from this console session</label>
        <div className="df-row">
          <button className="df-btn" disabled={busy} onClick={()=>run(async()=>{
            await ctx.api('connections.reset',{provider:item.id,module:'connections'})
            setResult('');ctx.notify('Conversation cleared.')
          })}>Clear context</button>
          <small>Up to 12 turns in memory, with a 30-minute idle limit.</small>
        </div>
        <AskAI ctx={ctx} provider={item.id} history={history} system="" prompt={prompt}
          label="Preview request" onResult={text=>{setResult(text);setPrompt('')}}/>
      </>:<p className="df-muted">Grant access to the Connections console to send a message here.</p>}
    </section>}
    {busy&&<p role="status" className="df-muted">Processing request…</p>}
    {result&&<section className="df-panel df-stack">
      <h2>Result · untrusted text</h2>
      <pre className="df-code">{result}</pre>
      <div className="df-row">
        {module!=='connections'&&server&&<button className="df-btn" onClick={()=>ctx.go(module,result)}>Open in selected module</button>}
        <button className="df-btn" onClick={()=>setResult('')}>Clear result</button>
      </div>
    </section>}
  </>
}

export default function Connections(ctx:PageProps){
  const saved=ctx.items.filter(i=>['connections.provider','connections.server'].includes(i.kind))
  const [selected,setSelected]=useState('')
  const [editing,setEditing]=useState<'create'|'edit'|''>('')
  const [remove,setRemove]=useState('')
  const [online,setOnline]=useState(false)
  const item=saved.find(i=>i.id===selected)||saved[0]
  const traces=ctx.items.filter(i=>i.kind==='connections.trace'&&i.data.profile===item?.id)
  const today=new Date().toISOString().slice(0,10)
  const spent=traces.filter(i=>i.data.date===today||i.data.state==='held').reduce((sum,i)=>sum+i.data.cost,0)
  useEffect(()=>{
    void ctx.api<{enabled:boolean}>('connections.status').then(status=>setOnline(status.enabled)).catch(()=>{})
  },[ctx.api])
  function choose(id:string){setSelected(id);setEditing('');setRemove('')}
  async function discard(){
    try{await ctx.api('connections.delete',version(item));choose('');ctx.notify('Removed connection. Usage records retained.')}
    catch { /* Error is shown by the shell. */ }
  }
  return <div className="df-stack cn-root">
    <div className="df-row">
      <span className="df-badge">{online?<Cable size={14}/>:<LockKeyhole size={14}/>}{online?'Approval required':'Offline'}</span>
      <span className="df-muted">Models and MCP servers use separate permissions.</span>
    </div>
    {!online&&<div className="df-alert">Profiles and previews work offline. To allow approved requests, restart with <code>python -m core --allow-connections</code>.</div>}
    <div className="cn-layout">
      <div className="df-panel df-stack cn-list">
        <button className="df-btn primary" onClick={()=>setEditing('create')}><Plus size={16}/> Add connection</button>
        {saved.map(row=><button key={row.id} className="cn-choice" aria-pressed={row.id===item?.id&&editing!=='create'}
          onClick={()=>choose(row.id)}><strong>{row.title}</strong>
          <small>{row.data.enabled?'':'Disabled · '}{adapters[row.data.kind as Adapter][0]}</small></button>)}
        {!saved.length&&<p className="df-muted">Save a profile, grant access to one module, then preview what it will send.</p>}
      </div>
      <div className="df-stack cn-detail">
        {editing||!item?<Editor key={editing==='edit'?item.id:'create'} ctx={ctx}
          item={editing==='edit'?item:undefined} done={choose}/>:<>
          <section className="df-panel df-stack">
            <div className="df-row"><h2>{item.title}</h2><span className="df-badge">{item.data.enabled?'Enabled':'Disabled'}</span></div>
            <code className="cn-wrap">{item.data.endpoint}</code>
            {item.kind==='connections.provider'&&<div className="df-muted">{item.data.model} · {usd(spent)} used or held against {usd(item.data.daily_limit)} today</div>}
            <div className="df-row"><button className="df-btn" onClick={()=>setEditing('edit')}>Edit profile</button>
              {remove===item.id?<><button className="df-btn danger" onClick={discard}>Confirm removal</button>
                <button className="df-btn" onClick={()=>setRemove('')}>Cancel</button></>:
                <button className="df-btn" onClick={()=>setRemove(item.id)}><Trash2 size={14}/> Remove</button>}
            </div>
          </section>
          <Controls key={item.id} ctx={ctx} item={item} online={online}/>
          {traces.length>0&&<section className="df-panel df-stack">
            <h2>Recent calls</h2>
            <ul>{traces.slice(0,20).map(t=><li key={t.id}>
              <div><strong>{t.data.tool||t.data.action} · {t.data.state}</strong>
                <small>{new Date(t.updated).toLocaleString()} · {t.data.module}</small></div>
              {t.data.action==='chat'&&<span>{usd(t.data.cost)}<small>{t.data.measured?t.data.input_tokens+' in · '+t.data.output_tokens+' out':'Conservative reservation'}</small></span>}
            </li>)}</ul>
            <small>Usage is estimated from supplied rates. Calls never switch providers or retry automatically.</small>
          </section>}
        </>}
      </div>
    </div>
  </div>
}
