import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowRight, Eye, EyeOff, KeyRound, LogOut, Plus, ShieldCheck, X } from 'lucide-react'
import mark from './mark.svg'
import plates from './plates.svg'
import { HttpError, request, scenarios, statusLabel, type Summary } from './api'

export const formatDate = (time: string) => new Date(time).toLocaleString('en-US', {
  day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false,
})
export const shortId = (id: string) => id.slice(0, 8).toUpperCase()

function Brand() {
  return <div className="brand"><img src={mark} alt="" width="29" />deforge</div>
}

export function Login({ onOpen, notice }: { onOpen: (csrf: string) => void; notice: string }) {
  const [busy, setBusy] = useState(false)
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const token = String(new FormData(form).get('token')).trim()
    if (!token || busy) return
    setBusy(true)
    setError('')
    try {
      const session = await request<{ csrf: string }>('session', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }),
      })
      onOpen(session.csrf)
    } catch (reason) {
      setError(reason instanceof HttpError
        ? 'Check the latest launch code in your terminal and try again.'
        : 'Cannot reach the local server. Check that deforge is running.')
      setBusy(false)
      form.reset()
      form.querySelector('input')?.focus()
    }
  }
  return <main className="access">
    <div className="access-card">
      <div className="art">
        <Brand />
        <img className="plates" src={plates} alt=""/>
        <div className="offline"><span className="dot" />Offline workspace</div>
      </div>
      <form className="login" onSubmit={submit} autoComplete="off">
        <div className="login-icon"><KeyRound size={23}/></div>
        <h1>Open workspace</h1>
        <p>Enter the one-time code printed in the terminal where you started deforge.</p>
        <label htmlFor="launch">Launch code</label>
        <div className="credential">
          <input name="token" type={visible ? 'text' : 'password'} required id="launch" autoFocus
            spellCheck={false} autoComplete="off" placeholder="Paste your code" />
          <button type="button" className="icon" onClick={() => setVisible(!visible)}
            aria-label={visible ? 'Hide code' : 'Show code'}>
            {visible ? <EyeOff size={18}/> : <Eye size={18}/>}
          </button>
        </div>
        {(error || notice) && <small className={error ? 'error' : ''} role="alert">{error || notice}</small>}
        <button type="submit" className="button primary" disabled={busy}>
          {busy ? 'Opening…' : 'Continue'} <ArrowRight size={17}/>
        </button>
        <small className="local-note"><ShieldCheck size={16}/> Local access only</small>
      </form>
    </div>
  </main>
}

export function Modal({ children, close, name }: { children: ReactNode; close: () => void; name: string }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} aria-label={name} onCancel={close}>
    <button aria-label="Close" className="icon close" onClick={close}><X size={18}/></button>
    {children}
  </dialog>
}

export function Sidebar({ runs, id, open, logout, busy }: {
  runs: Summary[]; id: string; open: (id: string) => void; logout: () => void; busy: boolean
}) {
  return <nav className="sidebar" aria-label="Workspace">
    <Brand/>
    <button disabled={busy} className="button new" onClick={() => open('')}><Plus size={16}/> New run</button>
    <div className="history-label"><span>Run history</span><span>{runs.length}</span></div>
    <div className="history">
      {!runs.length && <p>Your runs will appear here.</p>}
      {runs.map(run => <button key={run.id} className="history-item"
        aria-current={run.id === id ? 'page' : undefined} disabled={busy} onClick={() => open(run.id)}>
        <span className={'dot ' + run.status} title={statusLabel[run.status]} />
        <span><strong>{scenarios[run.scenario][0]}</strong>
          <span className="history-meta">{formatDate(run.created_at)}<span>{shortId(run.id).slice(0,4)}</span></span>
          <span className="sr-only">{statusLabel[run.status]}</span></span>
      </button>)}
    </div>
    <button className="logout" onClick={logout} disabled={busy}><LogOut size={16}/> Sign out</button>
  </nav>
}
