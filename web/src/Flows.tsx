import {createContext, useContext, useEffect, useRef, useState, type DragEvent} from 'react'
import {ReactFlow, Handle, Position, Background, Controls, MarkerType, type ReactFlowInstance, type Connection, type NodeProps} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import {AlignCenter, ArrowRight, Binary, Blocks, Bot, Braces, Check, ChevronDown, CircleAlert, Code2, Download, FileInput, FileOutput, GitBranch, GitFork, GitMerge, GripVertical, ListChecks, Network, Pause, Pencil, Play, Plus, Repeat2, Save, Settings2, ShieldCheck, Trash2, UserRoundCheck, X} from 'lucide-react'
import {stringify} from 'yaml'
import {BUILTINS, download, useItems, NotePicker, type NoteRef, type PageProps, type Item} from './platform'
import './flows.css'

const kinds = {
  input: ['Input', FileInput], tool: ['Transform', Settings2], module: ['Module', Blocks],
  agent: ['Agent', Bot], gate: ['Gate', ShieldCheck], approval: ['Approval', UserRoundCheck],
  branch: ['Condition', GitBranch], parallel: ['Parallel', GitFork], join: ['Join', GitMerge],
  orchestrator: ['Delegate', Network], map: ['For each', ListChecks], loop: ['Loop', Repeat2], output: ['Output', FileOutput],
} as const
type Kind = keyof typeof kinds
type Step = {id:string;label:string;kind:Kind;x:number;y:number;op:string;argument:string;limit:number;module:string;route:string}
type Link = {source:string;target:string;when:'always'|'yes'|'no'}
type Graph = {spec_version:'0.2';name:string;description:string;budget:number;steps:Step[];edges:Link[]}
type Result = {value?:string|string[];status:string;route?:string}
type Progress = {steps:Record<string,Result>;stale:string[];waiting:string;status:string}
type Visual = {graph:Graph;selected:string;progress?:Progress}
type Preview = {ticket:string;masked:string;model:string;provider:string;cost:number}
type EditorProps = {ctx:PageProps;original?:Item;undo:()=>void}
const transforms = {trim:'Trim whitespace',deduplicate:'Remove duplicate lines',prefix:'Add prefix',suffix:'Add suffix',replace:'Replace literal',contains:'Filter matching lines',uppercase:'Uppercase',number:'Number lines'}
const checks = {nonempty:'Is not empty',contains:'Contains text',min_lines:'Minimum line count',json:'Valid JSON'}
const options:Partial<Record<Kind,Record<string,string>>> = {
  tool:{...transforms,mask:'Mask sensitive values',split:'Split into a list',combine:'Combine list',regex:'Regex matches',json:'Format JSON'},
  gate:{...checks,excludes:'Excludes text'},branch:checks,map:transforms,loop:transforms,
}
const notes:Record<Kind,string> = {
  input:'Start with text or a saved artifact. Input is masked before checkpointing.',
  tool:'Transform the incoming value using a local operation.',
  module:'Pass masked text to a module. Imported skills support model previews. For manual handoffs, return with a saved artifact.',
  agent:'Write a role instruction. The operator can accept a manual result or preview a model call.',
  gate:'A failed check stops progress. Revise a previous result before retrying.',
  approval:'Wait for the operator to approve this exact value or reject the run.',
  branch:'Connect one Yes path and one No path. Reunite them with a Join.',
  parallel:'Connect two to six paths. Independent local transforms run together. Reviews wait for a person.',
  join:'Merge active inputs in connection order. Skipped branches are ignored.',
  orchestrator:'Connect two to six agents. The first matching route keyword wins. Leave one keyword blank as the fallback.',
  map:'Use Split before this step and Combine after it. The item limit blocks oversized lists.',
  loop:'Repeat a transform until its output stops changing or the iteration limit is reached.',
  output:'Review the final text and save it to the artifact library.',
}
const money=(n:number)=>'$'+(n/1000000).toFixed(6)
const typeName=(s:Step)=>s.kind==='map'?'List → List':s.op==='split'?'Text → List':s.op==='combine'?'List → Text':s.kind==='input'?'Text':s.kind==='output'?'Document':'Text → Text'
const describe=(s:Step)=>options[s.kind]?.[s.op]??kinds[s.kind][0]
const step=(id:string,kind:Kind,y:number,over:Partial<Step>={}):Step=>({id,kind,label:kinds[kind][0],x:0,y,op:Object.keys(options[kind]??{})[0]??'',module:'',argument:'',route:'',limit:5,...over})
const link=(source:string,target:string,when:Link['when']='always'):Link=>({source,target,when})
function template(index=0):Graph {
  const start=step('start','input',0,{label:'Source text'})
  const base:Graph={spec_version:'0.2',name:'Review a document',description:'Normalize a note, check the result and request approval.',budget:50000,steps:[],edges:[]}
  const end=step('out','output',408,{label:'Final document'})
  const review=step('review','approval',306,{label:'Review draft'})
  if(index===1)return {...base,name:'Compare perspectives',description:'Combine two parallel views of the input.',steps:[
    start,step('split','parallel',96,{label:'Two perspectives'}),step('numbered','tool',196,{x:-112,op:'number',label:'Number input'}),
    step('unique','tool',196,{x:112,op:'deduplicate',label:'Unique lines'}),step('merge','join',296,{label:'Collect results'}),end,
  ],edges:[link('start','split'),link('split','numbered'),link('split','unique'),link('numbered','merge'),link('unique','merge'),link('merge','out')]}
  if(index===2)return {...base,name:'Route a request',description:'Request a review for text marked urgent.',steps:[
    start,step('check','branch',100,{op:'contains',argument:'urgent',label:'Marked urgent?'}),{...review,x:-112,y:204},
    step('normal','tool',204,{x:112,label:'Clean up text'}),step('merge','join',306,{label:'Selected path'}),end,
  ],edges:[link('start','check'),link('check','review','yes'),link('check','normal','no'),link('review','merge'),link('normal','merge'),link('merge','out')]}
  if(index===3)return {...base,name:'Delegate a brief',description:'Choose an agent with a keyword or use the general reviewer.',steps:[
    start,step('route','orchestrator',100,{label:'Assign reviewer'}),
    step('specialist','agent',204,{x:-112,label:'Quality reviewer',route:'quality',argument:'Identify gaps in supporting evidence. Cite each supporting line.'}),
    step('general','agent',204,{x:112,label:'General reviewer',argument:'Summarize the main decisions, owners and next actions.'}),
    step('merge','join',306,{label:'Reviewer response'}),end,
  ],edges:[link('start','route'),link('route','specialist'),link('route','general'),link('specialist','merge'),link('general','merge'),link('merge','out')]}
  if(index===4)return {...base,name:'Annotate a list',description:'Process up to 20 lines at a time.',steps:[
    start,step('split','tool',102,{label:'Read lines',op:'split'}),step('each','map',204,{label:'Add a bullet',op:'prefix',argument:'• ',limit:20}),
    step('combine','tool',306,{label:'Combine items',op:'combine'}),end,
  ],edges:[link('start','split'),link('split','each'),link('each','combine'),link('combine','out')]}
  return {...base,steps:[start,step('clean','tool',102,{label:'Clean up text'}),step('check','gate',204,{label:'Require content'}),review,end],edges:[
    link('start','clean'),link('clean','check'),link('check','review'),link('review','out')]}
}

function layout(graph:Graph):Graph {
  const levels: Record<string,number>={}
  for(let round=0;round<graph.steps.length;round++){
    for(const s of graph.steps){
      const ins=graph.edges.filter(e=>e.target===s.id)
      if(ins.every(e=>levels[e.source]!=null)) levels[s.id]=Math.max(0,...ins.map(e=>levels[e.source]+1))
    }
  }
  const placed=graph.steps.map(s=>({...s,y:(levels[s.id]??0)*104}))
  return {...graph,steps:placed.map(s=>{
    const row=placed.filter(other=>other.y===s.y)
    return {...s,x:(row.indexOf(s)-(row.length-1)/2)*228}
  })}
}
const View=createContext<Visual>({graph:template(),selected:''})
function FlowNode({id}:NodeProps) {
  const {graph,selected,progress}=useContext(View)
  const s=graph.steps.find(n=>n.id===id)
  if(!s)return null
  const [name,Icon]=kinds[s.kind]
  const current = progress?.waiting===s.id
  const status=current ? progress?.status : progress?.steps[s.id]?.status??(progress?.stale.includes(s.id)?'stale':'')
  return <div className={'wf-node '+status+(selected===id?' focus':'')}>
    {s.kind!=='input'&&<Handle type="target" position={Position.Top}/>}
    <div className={'wf-symbol '+s.kind}><Icon size={17}/></div>
    <div><strong>{s.label||name}</strong><small>{status?status.replaceAll('_',' '):describe(s)}</small></div>
    {status==='done'&&<Check size={15}/>}
    {s.kind==='branch'?<><Handle type="source" id="yes" position={Position.Bottom} className="wf-yes"/><Handle type="source" id="no" position={Position.Bottom} className="wf-no"/></>:
      s.kind!=='output'&&<Handle type="source" position={Position.Bottom}/>}
  </div>
}
const nodeTypes={step:FlowNode}
type MapProps=Visual&{setSelected:(id:string)=>void;update?:(graph:Graph)=>void;add?:(kind:Kind,x:number,y:number)=>void}
function Diagram({graph,selected,progress,setSelected,update,add}:MapProps){
  const ref=useRef<ReactFlowInstance|null>(null)
  const nodes=graph.steps.map(s=>({type:'step',data:{},id:s.id,position:{x:s.x,y:s.y},ariaLabel:s.label}))
  const edges=graph.edges.map(e=>{
    const state=progress?.steps[e.target]?.status
    return {id:e.source+':'+e.target,source:e.source,target:e.target,
      sourceHandle:e.when==='always'?undefined:e.when,label:e.when==='always'?undefined:e.when,
      animated:progress?.waiting===e.target,style:{stroke:state==='done'?'#14987a':'#9facbf',strokeWidth:1.6},
      markerEnd:{type:MarkerType.ArrowClosed,color:state==='done'?'#14987a':'#9facbf'}}
  })
  function connect(c:Connection){
    if(c.source===c.target||graph.edges.some(e=>e.source===c.source&&e.target===c.target))return
    const when=c.sourceHandle==='yes'||c.sourceHandle==='no'?c.sourceHandle:'always'
    update?.({...graph,edges:[...graph.edges,link(c.source,c.target,when)]})
    setSelected(c.source)
  }
  function drop(e:DragEvent<HTMLDivElement>){
    e.preventDefault()
    const kind=e.dataTransfer.getData('application/x-deforge-step') as Kind
    if(!add||!ref.current||!Object.hasOwn(kinds,kind)||kind==='input'||kind==='output')return
    const pt=ref.current.screenToFlowPosition({x:e.clientX,y:e.clientY})
    add(kind,Math.round(pt.x-94),Math.round(pt.y-30))
  }
  return <View.Provider value={{graph,selected,progress}}><div className="wf-board" onDragOver={e=>e.preventDefault()} onDrop={drop}>
    <ReactFlow key={graph.steps.map(s=>s.id).join(':')} defaultNodes={nodes} edges={edges} nodeTypes={nodeTypes}
      fitView fitViewOptions={{padding:.12,maxZoom:1.1}} minZoom={.15} maxZoom={1.7}
      onInit={instance=>{ref.current=instance as ReactFlowInstance}}
      onNodeDragStop={(_,node)=>update?.({...graph,steps:graph.steps.map(s=>s.id===node.id?{...s,x:Math.round(node.position.x),y:Math.round(node.position.y)}:s)})}
      onConnect={connect} onNodeClick={(_,node)=>setSelected(node.id)} nodesDraggable={!!update} nodesConnectable={!!update}
      deleteKeyCode={null} edgesReconnectable={false} onPaneClick={()=>setSelected('')}>
      <Background gap={18} size={1.25} color="#cfd7e3"/>
      <Controls showInteractive={false}/>
    </ReactFlow>
    <span className="wf-counter">{graph.steps.length} steps · {graph.edges.length} links</span>
  </div></View.Provider>
}

function Inspector({ctx,step:s,graph,change,remove,original}:{
  ctx:PageProps;step:Step;graph:Graph;change:(g:Graph)=>void;remove:()=>void;original?:Item
}) {
  const [trial,setTrial]=useState(''), [result,setResult]=useState(''), [loading,setLoading]=useState(false)
  const ops=options[s.kind]
  function patch(fields:Partial<Step>){
    setResult('')
    change({...graph,steps:graph.steps.map(n=>n.id===s.id?{...n,...fields}:n)})
  }
  const modules=BUILTINS.map(b=>({page:b.page,title:b.title})).concat(ctx.items.filter(item=>item.kind==='module'&&item.id!==original?.id)
    .map(item=>({title:item.title,page:(item.data.engine==='flow'?'flow/':'module/')+item.id}))).filter(m=>ctx.enabled(m.page))
  const outs=graph.edges.filter(e=>e.source===s.id)
  const [target,setTarget]=useState(''), [path,setPath]=useState<Link['when']>('yes')
  const arg=s.kind==='agent'||s.kind==='join'||['prefix','suffix','contains','excludes','replace','regex','combine'].includes(s.op)
  async function tryStep(){
    setLoading(true)
    try{
      const r=await ctx.api('flows.trial',{graph:s,text:trial})
      setResult((r.route?'Route '+r.route+' · ':'')+(r.text||'Empty result'))
    }catch{setResult('')}finally{setLoading(false)}
  }
  return <div className="wf-settings">
    <div className="wf-spread"><h2>{kinds[s.kind][0]}</h2><span className="df-badge">{typeName(s)}</span></div>
    <p className="df-muted">{notes[s.kind]}</p>
    <label>Step name<input className="df-input" value={s.label} maxLength={72} onChange={e=>patch({label:e.target.value})}/></label>
    {ops&&<label>Operation<select className="df-input" value={s.op} onChange={e=>patch({op:e.target.value,argument:''})}>
      {Object.entries(ops).map(([key,label])=><option key={key} value={key}>{label}</option>)}
    </select></label>}
    {s.kind==='module'&&<label>Enabled module<select className="df-input" value={s.module} onChange={e=>patch({module:e.target.value})}>
      <option value="">Choose a module</option>{modules.map(m=><option key={m.page} value={m.page}>{m.title}</option>)}
    </select></label>}
    {s.kind==='agent'&&<label>Route keyword<input className="df-input" placeholder="Blank for default" value={s.route} onChange={e=>patch({route:e.target.value})}/></label>}
    {arg&&<label>{s.kind==='agent'?'Role instructions':s.kind==='join'||s.op==='combine'?'Separator (optional)':s.op==='replace'?'Replacement (old=>new)':s.op==='regex'?'Pattern':'Text'}
      <textarea className="df-input" rows={s.kind==='agent'?4:2} maxLength={3000} value={s.argument} onChange={e=>patch({argument:e.target.value})}/></label>}
    {(s.kind==='loop'||s.kind==='map'||s.op==='min_lines')&&<label>{s.op==='min_lines'?'Minimum lines':'Iteration limit'}
      <input className="df-input" type="number" min={1} max={s.kind==='loop'?10:100} value={s.limit} onChange={e=>patch({limit:Number(e.target.value)})}/></label>}
    {s.kind!=='output'&&<div className="wf-links">
      <strong>Connect to</strong>
      {outs.map(edge=><div className="wf-spread" key={edge.target}>
        <span>{edge.when!=='always'&&edge.when+' · '}{graph.steps.find(n=>n.id===edge.target)?.label}</span>
        <button className="wf-ghost" title="Remove link" onClick={()=>change({...graph,edges:graph.edges.filter(e=>e!==edge)})}><X size={15}/></button>
      </div>)}
      <div className="wf-inline">
        {s.kind==='branch'&&<select aria-label="Path" className="df-input" value={path} onChange={e=>setPath(e.target.value as Link['when'])}>
          <option value="yes">Yes</option><option value="no">No</option>
        </select>}
        <select className="df-input" aria-label="Target step" value={target} onChange={e=>setTarget(e.target.value)}>
          <option value="">Next step</option>
          {graph.steps.filter(n=>n.kind!=='input'&&n.id!==s.id&&!outs.some(e=>e.target===n.id)).map(n=><option value={n.id} key={n.id}>{n.label}</option>)}
        </select>
        <button className="df-btn" aria-label="Add connection" disabled={!target} onClick={()=>{
          change({...graph,edges:[...graph.edges,link(s.id,target,s.kind==='branch'?path:'always')]});setTarget('')
        }}><Plus size={15}/></button>
      </div>
    </div>}
    {ops&&<details><summary>Try this step</summary><div className="wf-settings">
      <textarea aria-label="Sample text" className="df-input" value={trial} placeholder="Paste a local example" onChange={e=>setTrial(e.target.value)}/>
      <button className="df-btn" disabled={loading} onClick={tryStep}><Play size={14}/> Run locally</button>
      {result&&<pre>{result}</pre>}
    </div></details>}
    {!['input','output'].includes(s.kind)&&<button className="wf-danger" onClick={remove}><Trash2 size={15}/> Remove step</button>}
  </div>
}

function Builder({ctx,original,undo}:EditorProps){
  const [graph,setGraph]=useState<Graph>(original?.data.graph??template())
  const [selected,select]=useState(''), [yaml,setYaml]=useState<string|null>(null)
  const [busy,setBusy]=useState(false),[validated,setValidated]=useState(false),[key,render]=useState(0)
  const [error,setError]=useState('')
  const active=graph.steps.find(n=>n.id===selected)
  function change(g:Graph,reset=false){
    setGraph(g);setValidated(false);setError('')
    if(reset)render(n=>n+1)
  }
  function insert(kind:Kind,x?:number,y?:number){
    const id='n_'+crypto.randomUUID().slice(0,8)
    const anchor=active&&active.kind!=='output'?active:graph.steps.find(s=>graph.edges.some(e=>e.source===s.id&&graph.steps.find(t=>t.id===e.target)?.kind==='output'))
    const outgoing=graph.edges.filter(e=>e.source===anchor?.id)
    const auto=x==null&&anchor&&outgoing.length===1
    const unit=step(id,kind,y??(anchor?.y??0)+100,{x:x??anchor?.x??0})
    const edges=auto?[...graph.edges.filter(e=>e!==outgoing[0]),link(anchor.id,id,outgoing[0].when),link(id,outgoing[0].target,kind==='branch'?'yes':'always')]:graph.edges
    const next={...graph,steps:[...graph.steps,unit],edges}
    change(auto?layout(next):next,true)
    select(id)
  }
  function remove(){
    const edges=graph.edges.filter(e=>e.source!==selected&&e.target!==selected)
    const ins=graph.edges.filter(e=>e.target===selected),outs=graph.edges.filter(e=>e.source===selected)
    if(ins.length===1&&outs.length===1&&!edges.some(e=>e.source===ins[0].source&&e.target===outs[0].target))
      edges.push(link(ins[0].source,outs[0].target,ins[0].when))
    change(layout({...graph,steps:graph.steps.filter(s=>s.id!==selected),edges}),true)
    select('')
  }
  async function process(install=false){
    setBusy(true);setError('')
    const editing=original?{id:original.id,rev:original.rev}:{}
    try{
      if(install){
        const saved=await ctx.api<Item>('flows.save',{graph,approved:true,...editing})
        ctx.notify('Workflow saved as version '+saved.data.version)
        if(original)undo()
        else ctx.go('flow/'+saved.id)
      }else{
        const response=await ctx.api('flows.validate',{...editing,...(yaml==null?{graph}:{yaml})})
        setGraph(response.graph);setValidated(true);setYaml(null);select('');render(n=>n+1)
      }
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  return <div className="wf-root">
    <div className="wf-bar">
      <div className="wf-inline">
        {original&&<button className="df-btn" onClick={undo}>Back to run</button>}
        <button className="df-btn" onClick={()=>{select('');setYaml(null)}}><Settings2 size={15}/> Settings</button>
        <button className="df-btn" onClick={()=>setYaml(yaml==null?stringify(graph,{lineWidth:0}):null)}><Code2 size={15}/>{yaml==null?'YAML':'Discard YAML edits'}</button>
        <button className="df-btn" title="Download workflow YAML" onClick={()=>download('workflow.yaml',yaml??stringify(graph,{lineWidth:0}),'application/yaml')}><Download size={15}/></button>
      </div>
      <div className="wf-inline">
        {yaml==null&&<button className="df-btn" onClick={()=>change(layout(graph),true)}><AlignCenter size={15}/> Arrange</button>}
        <button className="df-btn primary" disabled={busy} onClick={()=>process()}><ShieldCheck size={15}/>{yaml==null?'Validate':'Apply YAML'}</button>
      </div>
    </div>
    {error&&<div role="alert" className="df-alert">{error}</div>}
    {yaml==null&&<div className="wf-palette">
      {(Object.keys(kinds) as Kind[]).filter(k=>k!=='input'&&k!=='output').map(k=>{
        const [title,Icon]=kinds[k]
        return <button key={k} draggable className="wf-tool" title={'Click to insert or drag '+title+' to canvas'} disabled={graph.steps.length>=32}
          onDragStart={e=>e.dataTransfer.setData('application/x-deforge-step',k)} onClick={()=>insert(k)}>
          <Icon size={15}/>{title}</button>
      })}
    </div>}
    <div className="wf-split">
      {yaml!=null?<textarea className="df-input wf-source" aria-label="Workflow YAML" autoCapitalize="off" spellCheck={false} value={yaml} onChange={e=>{setValidated(false);setYaml(e.target.value)}}/>:
        <Diagram key={key} graph={graph} selected={selected} setSelected={select} update={change} add={insert}/>}
      <div className="df-panel wf-side">
        {yaml!=null?<div className="wf-settings">
          <h2><Braces size={17}/>Workflow YAML</h2><p>Paste a saved workflow or edit the current graph. Apply YAML to validate the graph and return to the canvas.</p>
          <small>No custom tags, anchors, aliases or executable code. Limit 64 KiB.</small>
        </div>:active?<Inspector key={active.id} ctx={ctx} original={original} graph={graph} step={active} change={change} remove={remove}/>:
          <div className="wf-settings">
            <h2>{original?'Update workflow':'Workflow settings'}</h2>
            {!original&&<label>Starting graph<select className="df-input" value="" onChange={e=>change(template(Number(e.target.value)),true)}>
              <option disabled value="">Replace with a template…</option>{[0,1,2,3,4].map(i=><option key={i} value={i}>{template(i).name}</option>)}
            </select></label>}
            <label>Module name<input className="df-input" value={graph.name} maxLength={72} onChange={e=>change({...graph,name:e.target.value})}/></label>
            <label>Description<textarea className="df-input" rows={2} value={graph.description} maxLength={320} onChange={e=>change({...graph,description:e.target.value})}/></label>
            <label>Model cap per run (micro-USD)<input className="df-input" type="number" min={0} max={100000000} value={graph.budget} onChange={e=>change({...graph,budget:Number(e.target.value)})}/></label>
            {validated?<div className="wf-approved">
              <strong><Check size={16}/> Graph valid</strong>
              <p>{graph.steps.length} steps · {money(graph.budget)} maximum. Each model request needs your approval. No scripts or direct network access.</p>
              <button className="df-btn primary" disabled={busy} onClick={()=>process(true)}><Save size={15}/>{original?'Approve new version':'Approve & install'}</button>
            </div>:<p className="df-muted">Choose a step to configure it. Click a tool to insert after the selection, or drag it onto the canvas and connect the dots. Validate to save as a module.</p>}
            <select className="df-input" value="" aria-label="Inspect step" onChange={e=>select(e.target.value)}>
              <option disabled value="">Inspect a step…</option>{graph.steps.map(s=><option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
          </div>}
      </div>
    </div>
    {!original&&<div className="df-row">{ctx.items.filter(i=>i.kind==='module'&&i.data.engine==='flow').map(i=>
      <button key={i.id} className="df-btn" onClick={()=>ctx.go(i.data.enabled?'flow/'+i.id:'modules')}>{i.title} · {i.data.enabled?i.data.version:'Disabled'}<ArrowRight size={14}/></button>)}</div>}
  </div>
}

function ArtifactSelect({ctx,pick}:{ctx:PageProps;pick:(text:string)=>void}){
  const artifacts=useItems(ctx.items,'artifact')
  if(!artifacts.length)return null
  return <select className="df-input" value="" onChange={e=>pick(artifacts.find(i=>i.id===e.target.value)?.data.text??'')} aria-label="Load saved artifact">
    <option disabled value="">Use a saved artifact…</option>
    {artifacts.map(i=><option key={i.id} value={i.id}>{i.title} · {i.data.type}</option>)}
  </select>
}

const labels:Record<string,string>={waiting:'Review needed',reserved:'Request reserved',running:'Running',paused:'Paused',completed:'Complete',rejected:'Rejected',failed:'Blocked',cancelled:'Cancelled'}
const contents=(value:string|string[]|undefined)=>Array.isArray(value)?value.join('\n'):value??''
function Runner({ctx,original,edit}:{ctx:PageProps;original:Item;edit:()=>void}){
  const sessions=useItems(ctx.items,'flows.run').filter(i=>i.data.module===original.id)
  const providers=useItems(ctx.items,'connections.provider').filter(i=>i.data.enabled)
  const resume=ctx.input.startsWith('resume:')&&sessions.find(i=>i.id===ctx.input.slice(7))
  const [current,setCurrent]=useState<Item|undefined>(resume||undefined)
  const [text,setText]=useState(resume?'':ctx.input)
  const [busy,setBusy]=useState(false)
  const [auto,setAuto]=useState(false)
  const [error,setError]=useState('')
  const [preview,setPreview]=useState<Preview>()
  const [provider,choose]=useState('')
  const [memory,setMemory]=useState<NoteRef[]>([])
  const [selected,select]=useState('')
  const [reply,setReply]=useState('')
  const [revision,setRevision]=useState<string|undefined>()
  const live=sessions.find(i=>i.id===current?.id)
  const run=live&&current&&live.rev>current.rev?live:current
  const state=run?.data
  const graph:Graph=state?.graph??original.data.graph
  const pending=graph.steps.find(s=>s.id===state?.waiting)
  useEffect(()=>setMemory([]),[run?.id,pending?.id])
  const status=state?.status??''
  const inspecting=graph.steps.find(s=>s.id===selected)
  const value:Result|undefined=state?.steps[selected]
  const locked=busy||status==='reserved'
  const canEdit=!!(inspecting&&value?.status==='done'&&!['gate','approval','parallel','branch','orchestrator','join','output'].includes(inspecting.kind)&&!['running','rejected','cancelled'].includes(status))
  const [published,setPublished]=useState('')
  function switchTo(item?:Item){
    setCurrent(item);setAuto(false);select('');setPreview(undefined);setError('');setRevision(undefined);setReply(item?.data.suggested||'')
  }
  async function command(op:string,data:Record<string,any>={}){
    if(busy)return
    setBusy(true);setError('')
    try{
      const key=op==='start'?original:run!
      const base={id:key.id,rev:key.rev,step:pending?.id??''}
      let result:Item
      if(op==='preview'){
        const r=await ctx.api<{run:Item;preview:Preview}>('flows.preview',{...base,provider,memory})
        result=r.run;setPreview(r.preview)
      }else if(op==='send'&&preview){
        setPreview(undefined)
        const sent=await ctx.api('connections.send',{ticket:preview.ticket,approved:true})
        result=await ctx.api<Item>('flows.receive',{...base,trace:sent.trace,text:sent.text.slice(0,16000)})
        if(sent.text.length>16000)ctx.notify('The reply was limited to 16,000 characters. Review before accepting.')
        setReply(result.data.suggested)
      }else{
        result=await ctx.api<Item>('flows.'+op,{...base,...data})
        if(op==='publish'){
          setPublished(key.id+'/'+key.rev);ctx.notify('Saved to artifacts');return
        }
        setPreview(undefined)
      }
      setCurrent(result);setAuto(result.data.status==='running');select('');setRevision(undefined)
      if(op!=='send')setReply('')
    }catch(e){setAuto(false);setError((e as Error).message);void ctx.refresh()}finally{setBusy(false)}
  }
  useEffect(()=>{
    if(!auto||status!=='running'||busy)return
    const handle=window.setTimeout(()=>void command('next'),540)
    return ()=>window.clearTimeout(handle)
  },[auto,run?.id,run?.rev,status,busy])
  const active=run&&state
  const charges=active?state.spent+state.reserved:0
  const moduleName=pending?.module?BUILTINS.find(b=>b.page===pending.module)?.title??ctx.items.find(i=>i.id===pending.module.split('/')[1])?.title:''
  const resultText=contents(value?.value)
  return <div className="wf-root">
    <div className="wf-bar">
      <div className="wf-inline">
        <span className="df-badge">v{state?.version??original.data.version}</span>
        {run?<><strong>{labels[status]}</strong><span className="df-muted">{Object.keys(state!.steps).length} of {graph.steps.length} steps</span></>:<span className="df-muted">{graph.description}</span>}
      </div>
      <div className="wf-inline">
        <select className="df-input" aria-label="Run history" value={run?.id??''} disabled={busy} onChange={e=>switchTo(sessions.find(i=>i.id===e.target.value))}>
          <option value="">New run</option>
          {sessions.map(i=><option key={i.id} value={i.id}>{new Date(i.updated).toLocaleString()} · {labels[i.data.status]} · {i.id.slice(0,4)}</option>)}
        </select>
        <button className="df-btn" disabled={busy} onClick={edit}><Pencil size={15}/> Edit workflow</button>
      </div>
    </div>
    {error&&<div className="df-alert" role="alert">{error}</div>}
    <div className="wf-split wf-running">
      <Diagram key={run?.id??'new'} graph={graph} progress={state as Progress|undefined} selected={selected} setSelected={id=>{select(id);setRevision(undefined)}}/>
      <div className="df-panel wf-side">
        {!run||!state?<div className="wf-settings">
          <h2><FileInput size={18}/> Run input</h2>
          <p className="df-muted">Values are masked locally before saving. Inspect the preview before approving any model request.</p>
          <ArtifactSelect ctx={ctx} pick={setText}/>
          <label>Text<textarea className="df-input" rows={8} value={text} maxLength={16000} onChange={e=>setText(e.target.value)} placeholder="Enter text for the first step"/></label>
          <small>{text.length.toLocaleString()} / 16,000 characters · {money(graph.budget)} model cap</small>
          <button className="df-btn primary" disabled={busy||!text.trim()||text.length>16000} onClick={()=>command('start',{text})}><Play size={15}/>Start workflow</button>
        </div>:<div className="wf-settings">
          <div className="wf-spread"><strong>{money(charges)} of {money(graph.budget)}</strong><small>{state.operations} / 200 operations</small></div>
          <progress max={Math.max(graph.budget,1)} value={charges} aria-label="Model budget used"/>
          {status==='running'&&<div className="wf-inline">
            {auto?<button className="df-btn" disabled={busy} onClick={()=>command('pause')}><Pause size={15}/>Pause</button>:
              <button className="df-btn primary" disabled={busy} onClick={()=>setAuto(true)}><Play size={15}/>Continue</button>}
            {!auto&&<button className="df-btn" disabled={busy} onClick={()=>command('pause')}>Hold</button>}
          </div>}
          {state.reason&&<div className="df-alert">{state.reason}</div>}
          {inspecting?<div className="wf-settings">
            <div className="wf-spread"><h2>{inspecting.label}</h2><button className="wf-ghost" onClick={()=>select('')}><X size={16}/> Back</button></div>
            <p className="df-muted">{describe(inspecting)} · {value?.status??(state.stale.includes(selected)?'stale':'pending')}</p>
            {value?.value!=null&&<pre>{resultText||'Empty output'}</pre>}
            {canEdit&&revision==null&&<button className="df-btn" disabled={locked} onClick={()=>setRevision(resultText)}><Pencil size={15}/> Revise result</button>}
            {revision!=null&&canEdit&&<>
              <textarea className="df-input" aria-label="New result" rows={6} maxLength={16000} value={revision} onChange={e=>setRevision(e.target.value)}/>
              <p className="df-muted">A new checkpoint will invalidate all dependent results and approvals. Saved artifacts retain the original revision.</p>
              <button className="df-btn primary" disabled={locked||revision===resultText} onClick={()=>command('revise',{step:selected,text:revision,approved:true})}>Save revision and pause</button>
            </>}
          </div>:<>
            {status==='paused'&&<>
              <p>{state.stale.length?state.stale.length+' dependent steps need to run again.':'Automatic progress is paused.'}</p>
              <button className="df-btn primary" disabled={busy} onClick={()=>command('resume')}><Play size={15}/>Resume</button>
            </>}
            {pending&&status==='waiting'&&<>
              <h2>{pending.label}</h2>
              {pending.kind==='agent'&&<p className="df-muted">{pending.argument}</p>}
              <pre>{state.pending||'Empty result'}</pre>
              {pending.kind==='module'&&<>
                <button className="df-btn" disabled={busy} onClick={()=>ctx.go(pending.module,state.pending)}>Open {moduleName}<ArrowRight size={14}/></button>
                <small>Save a result in that module. Reopen this workflow from run history and select the artifact below.</small>
              </>}
              {(pending.kind==='agent'||pending.module.startsWith('module/'))&&<>
                <NotePicker ctx={ctx} page={pending.kind==='module'?pending.module:ctx.page} chosen={memory} change={setMemory} disabled={busy}/>
                <div className="wf-inline">
                  <select className="df-input" value={provider} aria-label="Model provider" onChange={e=>choose(e.target.value)}>
                    <option value="">Select a provider</option>
                    {providers.map(p=><option key={p.id} value={p.id}>{p.title} · {p.data.model}</option>)}
                  </select>
                  <button className="df-btn" disabled={busy||!provider} onClick={()=>command('preview')}>Preview</button>
                </div>
                <small>Preview reserves the maximum call cost. Send only after reviewing the data. You can also enter a result manually.</small>
              </>}
              {pending.kind!=='approval'&&<>
                <ArtifactSelect ctx={ctx} pick={setReply}/>
                <label>Reviewed result<textarea className="df-input" rows={5} maxLength={16000} value={reply} onChange={e=>setReply(e.target.value)}/></label>
              </>}
              <div className="wf-inline">
                <button className="df-btn primary" disabled={busy||(pending.kind==='approval'?!state.pending.trim():!reply.trim()||reply.length>16000)}
                  onClick={()=>command('accept',{approved:true,text:pending.kind==='approval'?state.pending:reply})}><Check size={15}/>Approve & continue</button>
                <button className="df-btn" disabled={busy} onClick={()=>command('reject')}>Reject</button>
              </div>
            </>}
            {status==='reserved'&&<>
              <h2><ShieldCheck size={17}/> Review request</h2>
              <p className="df-muted">{money(state.reserved)} held. Review the destination and all fields. Masking can miss sensitive values.</p>
              {preview&&current?.rev===run.rev&&<>
                <pre>{preview.masked}</pre>
                <button className="df-btn primary" disabled={busy} onClick={()=>command('send')}>Approve and send to {preview.provider}</button>
              </>}
              <p className="df-muted">For a discarded, expired or uncertain request, record the full maximum against this workflow to continue. This action makes no external request.</p>
              <button className="df-btn" disabled={busy} onClick={()=>command('settle',{approved:true})}>Close and count full reservation</button>
            </>}
            {status==='completed'&&<>
              <h2>Output</h2>
              <pre>{state.output||'Empty document'}</pre>
              <button className="df-btn primary" disabled={busy||!state.output.trim()||published===run.id+'/'+run.rev} onClick={()=>command('publish',{approved:true})}>
                <Save size={15}/>{published===run.id+'/'+run.rev?'Saved':'Approve & save artifact'}
              </button>
            </>}
            {status==='failed'&&<p>Select a completed step to revise its output or start a new run.</p>}
            <select aria-label="Inspect a step" className="df-input" value="" onChange={e=>select(e.target.value)}>
              <option disabled value="">Inspect a step…</option>{graph.steps.map(s=><option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
          </>}
          {['running','waiting','paused','failed'].includes(status)&&<button className="wf-danger" disabled={busy} onClick={()=>command('cancel')}><X size={15}/> Cancel run</button>}
          {['completed','rejected','cancelled','failed'].includes(status)&&<button className="df-btn" disabled={busy} onClick={()=>{setText(state.steps[graph.steps.find(s=>s.kind==='input')!.id].value);switchTo()}}>Reuse masked input</button>}
        </div>}
      </div>
    </div>
    {state&&<details className="df-panel wf-history">
      <summary>Activity · {state.events.length} events</summary>
      {[...state.events].reverse().map((e,i)=><div key={i}><time>{new Date(e.at).toLocaleTimeString()}</time><span>{graph.steps.find(s=>s.id===e.step)?.label??'Workflow'}</span><strong>{e.action}</strong></div>)}
    </details>}
  </div>
}
function Surface({ctx}:{ctx:PageProps}){
  const [edit,setEdit]=useState(false)
  const original=ctx.items.find(i=>i.kind==='module'&&i.data.engine==='flow'&&ctx.page==='flow/'+i.id)
  if(ctx.page!=='builder'&&!original)return <div className="df-empty">Workflow unavailable.</div>
  return edit||!original?<Builder ctx={ctx} original={original} undo={()=>setEdit(false)}/>:<Runner ctx={ctx} original={original} edit={()=>setEdit(true)}/>
}
export default function Flows(ctx:PageProps){
  return <Surface key={ctx.page+'-'+ctx.input} ctx={ctx}/>
}
