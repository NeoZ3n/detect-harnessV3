import { useState } from 'react'
import {
  Activity, ArrowRight, CircleAlert, Check, ChevronDown, ChevronRight,
  FileText, FileCheck2, Fingerprint, ListChecks, LoaderCircle, PencilLine, Play,
  ScanText, ShieldCheck, SlidersHorizontal, UserRoundCheck, X,
} from 'lucide-react'
import { scenarios, statusLabel, type Detail, type Mutate, type Sample, type Scenario } from './api'
import { Modal } from './Shell'

const steps = {
  extract: ['Extract', ScanText, 'Reader'],
  compose: ['Compose', PencilLine, 'Writer'],
  validate: ['Validate', ShieldCheck, 'Code gate'],
  review: ['Review', UserRoundCheck, 'You'],
} as const

function money(micro: number) {
  return '$' + (micro / 1_000_000).toLocaleString('en-US', { minimumFractionDigits: 3, maximumFractionDigits: 6 })
}

export function Progress({ run }: { run?: Detail }) {
  const ordered = run?.steps ?? (Object.keys(steps) as (keyof typeof steps)[]).map(id => ({ id, status: 'pending' }))
  return <ol aria-label="Workflow" className="progress">
    {ordered.map(({ id, status }, i) => {
      const [label, Icon, role] = steps[id]
      const statusText = status === 'completed' ? 'Complete' : status === 'waiting' ? (id === 'review' ? 'Your turn' : 'Paused') :
        status === 'running' ? 'Running' : status === 'failed' ? 'Stopped' : role
      return <li key={id} className={'step ' + status} aria-current={['running', 'waiting'].includes(status) ? 'step' : undefined}>
        {i > 0 && <span className="connector"><ChevronRight size={15}/></span>}
        <div className="step-icon"><Icon size={19}/></div>
        <div className="step-label"><strong>{label}</strong><span>
          {status === 'completed' && <Check size={12} strokeWidth={3}/>}{statusText}</span>
        </div>
      </li>
    })}
  </ol>
}

export function Source({ sample, run }: { sample: Sample; run?: Detail }) {
  const [masked, setMasked] = useState(true)
  if (run && !run.masked) return <section className="panel input">
    <h2><FileText size={19}/> Source note</h2>
    <p className="hint">The original sample version is unavailable.</p>
  </section>
  const text = masked ? (run?.masked ?? sample.masked) : sample.source
  return <section className="panel input">
    <div className="panel-heading">
      <h2><FileText size={19}/>Source note</h2>
      <div className="switch" role="group" aria-label="Source view">
        <button aria-pressed={!masked} onClick={() => setMasked(false)}>Original</button>
        <button aria-pressed={masked} onClick={() => setMasked(true)}>Masked</button>
      </div>
    </div>
    <div className="note">{text.split(/(\[[A-Z]+_\d+\])/g).map((part,i) =>
      part.startsWith('[') ? <mark key={i}>{part}</mark> : part)}</div>
    <div className="source-meta"><Fingerprint size={16}/>{masked
      ? 'Only the masked note reaches the reader.'
      : 'This synthetic input stays on your device.'}</div>
  </section>
}

type WorkflowProps = { sample: Sample; act: Mutate; busy: boolean }

export function Setup({ sample, act, busy }: WorkflowProps) {
  const [scenario, setScenario] = useState<Scenario>('normal')
  const [budget, setBudget] = useState(sample.max_cost_microusd)
  const cap = scenario === 'budget' ? 1399 : budget
  return <form className="panel setup" onSubmit={e => {
    e.preventDefault()
    act('start', { workflow: sample.workflow, fixture: sample.fixture, scenario, max_cost_microusd: cap })
  }}>
    <div className="panel-heading"><h2><SlidersHorizontal size={19}/>Run settings</h2></div>
    <label htmlFor="scenario">Scenario</label>
    <div className="select">
      <select id="scenario" value={scenario} onChange={e => setScenario(e.target.value as Scenario)}>
        {Object.entries(scenarios).map(([key,[label]]) => <option value={key} key={key}>{label}</option>)}
      </select>
      <ChevronDown size={16}/>
    </div>
    <p className="hint">{scenarios[scenario][1]}</p>
    <label htmlFor="budget">Simulated budget</label>
    <div className="select">
      <select id="budget" value={cap} disabled={scenario === 'budget'} onChange={e => setBudget(Number(e.target.value))}>
        {[sample.max_cost_microusd, 3000, 1400, 1399, 1000, 0].map(value =>
          <option value={value} key={value}>{money(value)}{value === sample.max_cost_microusd ? ' · Default' : ''}</option>)}
      </select>
      <ChevronDown size={16}/>
    </div>
    <div className="actions">
      <small>Two scripted agents · No real spend</small>
      <button type="submit" className="button primary" disabled={busy}><Play size={15} fill="currentColor"/> Start run</button>
    </div>
  </form>
}

type RunProps = { run: Detail; act: Mutate; busy: boolean }

const messages = {
  queued: 'The worker will pick up this run shortly.',
  running: 'Waiting for the draft to pass validation.',
  needs_reconciliation: 'A call was interrupted. Its reservation is held to avoid repeating a possible charge.',
  budget_exhausted: 'The next call would exceed the run limit. Start a new run with a higher budget.',
  refused: 'The scripted provider declined the request. The run stopped here.',
  failed: 'The workflow stopped before approval.',
  expired: 'The stored draft has reached the end of its retention period.',
  cancelled: 'This run was cancelled. No further calls will be made.',
  rejected: 'The draft was rejected.',
  completed: 'The review is complete.',
  awaiting_review: 'Retrieving the review.',
}

export function Review({ run, sample, act, busy }: WorkflowProps & { run: Detail }) {
  const [editMode, setEditing] = useState(false)
  const pending = run.status === 'awaiting_review' ? run.review : null
  const editing = !!pending && editMode
  const draft = run.brief
  const original = draft?.summary === sample.original.summary
  const alternate = original ? sample.edit : sample.original
  const shown = editing ? alternate : draft
  const running = ['queued','running'].includes(run.status)
  function decide(decision: 'approve' | 'reject') {
    if (!pending) return
    const { review_id, revision, sha256, etag } = pending
    act('decisions', { review_id, revision, sha256, decision }, etag)
  }
  return <section className={'panel brief ' + run.status}>
    <div className="panel-heading">
      <h2><FileCheck2 size={20}/>{editing ? 'Edit draft' : 'Handoff brief'}</h2>
      {run.revision !== null && <span className="revision">Revision {run.revision}</span>}
    </div>
    {shown ? <>
      <div className="draft">
        <span className="eyebrow">Summary</span>
        {editing && <del>{draft?.summary}</del>}
        <p className={editing ? 'added' : ''}>{shown.summary}</p>
        <span className="eyebrow">Actions</span>
        <ol>
          {shown.actions.map((action,i) => <li key={action}>
            <span className="number">{i+1}</span>
            <span className={editing && !draft?.actions.includes(action) ? 'added' : ''}>{action}</span>
          </li>)}
          {editing && draft?.actions.filter(x => !shown.actions.includes(x)).map(text => <li key={text}><del>{text}</del></li>)}
        </ol>
      </div>
      {pending ? editing ? <>
        <p className="hint">This sample offers a preset revision. Changes are checked locally.</p>
        <div className="actions">
          <button className="button" disabled={busy} onClick={() => setEditing(false)}>Cancel</button>
          <button className="button primary" disabled={busy} onClick={() =>
            act('edits', { choice: original ? 'edit' : 'compose' }, pending.etag)}>Save revision <ArrowRight size={16}/></button>
        </div>
      </> : <div className="actions">
        <button className="button subtle" disabled={busy} onClick={() => setEditing(true)}><PencilLine size={15}/> Edit draft</button>
        <button className="button reject" disabled={busy} onClick={() => decide('reject')}><X size={16}/> Reject</button>
        <button className="button primary" disabled={busy} onClick={() => decide('approve')}><Check size={17}/> Approve</button>
      </div> : <div className="result-note"><ListChecks size={17}/>{messages[run.status]}</div>}
    </> : <div className="empty">
      {running ? <LoaderCircle size={25} className="spinner"/> : <CircleAlert size={24}/>}
      <h3>{statusLabel[run.status]}</h3><p>{messages[run.status]}</p>
      {run.reason && <small>{run.reason}</small>}
    </div>}
  </section>
}

export function Controls({ run, act, busy }: RunProps) {
  const [confirm, setConfirm] = useState(false)
  const mode = run.status === 'needs_reconciliation' ? 'reconcile' :
    ['running','queued','awaiting_review'].includes(run.status) ? 'cancel' : 'delete'
  const [label, message] = {
    cancel: ['Cancel run', 'This stops future work and preserves the run history.'],
    delete: ['Delete run', 'This permanently deletes the run, revisions and activity. Unresolved reservations stay in the ledger.'],
    reconcile: ['Resolve charge', 'Record the full simulated reservation of ' + money(run.budget.reserved) + ' and close this run as failed. The provider will not be called again.'],
  }[mode]
  return <>
    <button className={'button mini ' + (mode === 'reconcile' ? 'primary' : '')} disabled={busy} onClick={() => setConfirm(true)}>{label}</button>
    {confirm && <Modal name={label} close={() => setConfirm(false)}>
      <div className="confirm">
        <h2>{label}?</h2>
        <p>{message}</p>
        <div className="actions">
          <button className="button" onClick={() => setConfirm(false)}>Go back</button>
          <button className="button danger" onClick={() => {
            setConfirm(false)
            act(mode, mode === 'reconcile' ? { action: 'settle' } : {})
          }}>{label}</button>
        </div>
      </div>
    </Modal>}
  </>
}

export function ActivityPanel({ run }: { run: Detail }) {
  const { budget } = run
  const [show, setShow] = useState(false)
  return <section className="panel log">
    <div className="log-summary">
      <button className="expand" aria-expanded={show} aria-controls="events" onClick={() => setShow(!show)}>
        <Activity size={18}/>Run activity<span>{run.events.length}</span><ChevronDown size={17}/>
      </button>
      <div className="metrics">
        <span><b>{budget.calls}</b> {budget.calls === 1 ? 'call' : 'calls'}</span>
        <span><b>{budget.tokens.toLocaleString('en-US')}</b> tokens</span>
        {budget.reserved > 0 && <span><b>{money(budget.reserved)}</b> held</span>}
        <span><b>{money(budget.settled)}</b> / {money(budget.cap)} simulated</span>
      </div>
    </div>
    <ol id="events" hidden={!show}>
      {run.events.map(event => <li key={event.seq}>
        <time dateTime={event.at}>{new Date(event.at).toLocaleTimeString('en-GB')}</time>
        <span>{event.kind.replaceAll('_',' ').replaceAll('.',' ')}</span>
        <span>{event.step}</span>
        <span>{event.cost != null ? money(event.cost) : ''}</span>
      </li>)}
    </ol>
  </section>
}
