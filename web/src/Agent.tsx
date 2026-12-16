import { useRef, useState, type FormEvent } from 'react'
import { ArrowRight, Bot, CircleStop, Clock3, FilePlus2, LockKeyhole, Plus, ShieldCheck, Wrench } from 'lucide-react'
import { type Item, type PageProps, useItems } from './platform'
import './agent.css'

const tools = {
  search: 'Search approved references, knowledge and project memory',
  read: 'Read approved artifacts',
  regex: 'Validate regular expressions locally',
  mask: 'Anonymize text locally',
}
type Tool = keyof typeof tools
type RunData = {
  provider: string; model: string; goal: string
  status: 'ready' | 'reserved' | 'tool' | 'done' | 'stopped'
  max_turns: number; turns: number; spent: number; budget: number; reserved: number
  tools: Tool[]; proposal: { tool: Tool; args: Record<string, unknown> } | null
  answer: string; log: { at: string; action: string; text: string }[]
}
type Preview = { ticket: string; cost: number; provider: string; masked: string }
const statusLabels = {
  ready: 'Ready for preview', reserved: 'Budget reserved', tool: 'Tool review', done: 'Complete', stopped: 'Stopped',
}
const price = (amount: number) => '$' + (amount / 1_000_000).toFixed(6)
const date = (value: string) => new Date(value).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' })
const granted = (item: Item) => item.data.grants?.some((g: { module: string }) => g.module === 'agent')

export default function Agent(ctx: PageProps) {
  const runs = useItems(ctx.items, 'agent.run')
  const providers = useItems(ctx.items, 'connections.provider').filter(item => item.data.enabled)
  const initial = runs.find(item => item.id === ctx.input)
  const [active, setActive] = useState(initial?.id ?? '')
  const [goal, setGoal] = useState(initial ? '' : ctx.input)
  const [choice, setChoice] = useState('')
  const [allowed, setAllowed] = useState<Tool[]>([])
  const [busy, setBusy] = useState(false)
  const [resolve, setResolve] = useState(false)
  const [published, setPublished] = useState<Record<string, string>>({})
  const tickets = useRef(new Map<string, Preview>())
  const provider = providers.find(item => item.id === choice) ?? providers.find(granted) ?? providers[0]
  const run = runs.find(item => item.id === active)
  const data = run?.data as RunData | undefined
  const profile = providers.find(item => item.id === data?.provider)
  const reference = run && { id: run.id, rev: run.rev }
  const version = run ? run.id + '/' + run.rev : ''
  const pending = tickets.current.get(version)

  async function perform(action: string, extra: Record<string, unknown> = {}) {
    if (busy) return
    setBusy(true)
    setResolve(false)
    try {
      if (action === 'start') {
        const result = await ctx.api<Item>('agent.start', extra)
        setActive(result.id)
        setGoal('')
        setAllowed([])
      } else if (action === 'preview') {
        const result = await ctx.api<{ run: Item; preview: Preview }>('agent.preview', reference)
        tickets.current.set(result.run.id + '/' + result.run.rev, result.preview)
        // This preview reserves budget, unlike the read-only previews skipped by the shared client.
        await ctx.refresh()
      } else {
        if (action === 'send' || action === 'discard') tickets.current.delete(version)
        const result = await ctx.api<Item>('agent.' + action, { ...reference, ...extra })
        tickets.current.delete(version)
        if (action === 'publish') {
          setPublished(old => ({ ...old, [active]: result.kind === 'artifact' ? result.id : 'saved' }))
          ctx.notify('Answer saved in Artifacts.')
        }
      }
    } catch {
      // The shared client displays failures. Reload the durable state without retrying the call.
      if (action === 'discard') tickets.current.delete(version)
      await ctx.refresh()
    } finally { setBusy(false) }
  }

  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    if (!provider || !granted(provider) || !goal.trim()) return
    void perform('start', {
      goal: goal.trim(), provider: provider.id, max_turns: Number(fields.get('turns')),
      budget: Math.round(Number(fields.get('budget')) * 1_000_000), tools: allowed,
    })
  }

  function select(id: string) {
    setResolve(false)
    setActive(id)
  }

  return <div className="agt-layout">
    <section className="df-stack">
      {!run || !data ? <form className="df-panel df-stack" onSubmit={start}>
        <h2><Bot size={19}/>New agent run</h2>
        <label className="df-label">Goal
          <textarea className="df-input" rows={5} maxLength={12000} required value={goal} disabled={busy}
            placeholder="Describe a question to investigate and what evidence the answer should cite."
            onChange={event => setGoal(event.target.value)}/>
        </label>
        <p className="df-muted">The goal and run history are saved locally. Leave out secrets. Each model turn and local tool request needs a separate decision.</p>
        {provider && <label className="df-label">Provider
          <select className="df-input" value={provider.id} disabled={busy} onChange={event => setChoice(event.target.value)}>
            {providers.map(item => <option value={item.id} key={item.id}>{item.title} · {item.data.model}</option>)}
          </select>
        </label>}
        {(!provider || !granted(provider)) && <div className="df-alert df-stack">
          <span>Enable a model provider and grant access to Agent in Integrations before starting.</span>
          <button type="button" className="df-btn" onClick={() => ctx.go('connections')}>Open integrations <ArrowRight size={15}/></button>
        </div>}
        <div className="df-grid">
          <label className="df-label">Turn limit
            <input className="df-input" type="number" name="turns" min="1" max="8" step="1" required defaultValue="4" disabled={busy}/>
          </label>
          <label className="df-label">Run budget in USD
            <input className="df-input" type="number" name="budget" min="0" max="100" step="0.000001" required defaultValue="0.10" disabled={busy}/>
          </label>
        </div>
        <fieldset className="agt-permissions" disabled={busy}>
          <legend>Allowed local tools</legend>
          {(Object.keys(tools) as Tool[]).map(tool => <label key={tool}>
            <input type="checkbox" checked={allowed.includes(tool)}
              onChange={event => setAllowed(event.target.checked ? [...allowed,tool] : allowed.filter(t => t !== tool))}/>
            {tools[tool]}
          </label>)}
        </fieldset>
        <button className="df-btn primary" disabled={busy || !goal.trim() || !provider || !granted(provider)}>Create run <ArrowRight size={15}/></button>
      </form> : <>
        <section className="df-panel df-stack">
          <div className="df-line-title"><h2><Bot size={18}/>{run.title}</h2><span role="status" className="df-badge">{statusLabels[data.status]}</span></div>
          <p className="agt-goal">{data.goal}</p>
          <div className="agt-metrics">
            <span>Turns<b>{data.turns} / {data.max_turns}</b></span>
            <span>Spent<b>{price(data.spent)}</b></span>
            <span>Reserved<b>{price(data.reserved)}</b></span>
            <span>Budget<b>{price(data.budget)}</b></span>
          </div>
          <p className="df-muted">{profile?.title || 'Unavailable provider'} · {data.model} · {data.tools.length ? data.tools.join(', ') : 'No tools'}</p>
          {data.status === 'ready' && <div className="df-row">
            <button className="df-btn primary" disabled={busy} onClick={() => perform('preview')}>
              <ShieldCheck size={16}/>Preview next turn
            </button>
            <span className="df-muted">Reserves the maximum cost before sending.</span>
          </div>}
          {data.status === 'reserved' && pending && <>
            <h3>Review the request for {pending.provider}</h3>
            <p className="df-muted">Check the destination, masked text and any tool results. Maximum charge {price(pending.cost)}.</p>
            <pre className="df-code">{pending.masked}</pre>
            <div className="df-row">
              <button className="df-btn primary" disabled={busy} onClick={() => perform('send', { ticket: pending.ticket, approved: true })}>Approve and send</button>
              <button className="df-btn" disabled={busy} onClick={() => perform('discard', { ticket: pending.ticket })}>Discard request</button>
            </div>
          </>}
          {data.status === 'reserved' && !pending && !busy && <div className="df-alert df-stack">
            <h3>Unresolved reservation</h3>
            <p>The request may have reached the provider. Check its status before continuing. Settlement counts {price(data.reserved)} against this budget without repeating the request.</p>
            <div className="df-row">{resolve ? <>
              <button className="df-btn danger" onClick={() => perform('resolve',{ approved: true })}>Count full reservation and continue</button>
              <button className="df-btn" onClick={() => setResolve(false)}>Cancel</button>
            </> : <>
              <button className="df-btn" onClick={() => setResolve(true)}>Resolve charge</button>
              <button className="df-btn" onClick={() => ctx.refresh()}>Refresh status</button>
            </>}</div>
          </div>}
          {data.status === 'tool' && data.proposal && <>
            <h3><Wrench size={16}/> Review local tool · {data.proposal.tool}</h3>
            <p className="df-muted">{tools[data.proposal.tool]}. Inspect these arguments before granting this one request.</p>
            <pre className="df-code">{JSON.stringify(data.proposal.args, null, 2)}</pre>
            <div className="df-row">
              <button className="df-btn primary" disabled={busy} onClick={() => perform('tool',{ approved: true })}>Approve local tool</button>
              <button className="df-btn" disabled={busy} onClick={() => perform('tool',{ approved: false })}>Decline tool</button>
            </div>
          </>}
          {data.status === 'done' && <>
            <h3>Agent answer</h3><pre className="df-code">{data.answer}</pre>
            {published[active] ?
              <button className="df-btn" onClick={() => ctx.go('artifacts',published[active])}>Open saved artifact <ArrowRight size={15}/></button> :
              <button className="df-btn primary" disabled={busy} onClick={() => perform('publish',{ approved: true })}><FilePlus2 size={16}/>Approve and save artifact</button>}
          </>}
          {(data.status === 'ready' || data.status === 'tool') &&
            <button className="df-btn danger" disabled={busy} onClick={() => perform('stop')}><CircleStop size={15}/>Stop run</button>}
          {busy && <span className="df-muted" role="status">Waiting for the current action to finish…</span>}
        </section>
        <section className="df-panel df-stack">
          <h2><Clock3 size={17}/>Run history</h2>
          {!data.log.length && <p className="df-muted">Model and tool events will appear here.</p>}
          {data.log.map((entry,index) => <details key={index}>
            <summary>{entry.action.replaceAll('_',' ')} · {date(entry.at)}</summary>
            <pre className="df-code">{entry.text}</pre>
          </details>)}
        </section>
      </>}
    </section>
    <section className="df-panel df-stack">
      <div className="df-line-title"><h2>Saved runs</h2>
        <button className="df-btn" disabled={busy || !run} onClick={() => select('')}><Plus size={15}/>New run</button>
      </div>
      {!runs.length && <p className="df-muted"><LockKeyhole size={15}/> Your saved runs will appear here for review.</p>}
      <div className="agt-runs">{runs.map(item => <button key={item.id} disabled={busy} aria-current={active===item.id} onClick={() => select(item.id)}>
        <strong>{item.title}</strong><small>{statusLabels[(item.data as RunData).status]} · {date(item.updated)}</small>
      </button>)}</div>
    </section>
  </div>
}
