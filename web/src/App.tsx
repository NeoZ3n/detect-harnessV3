import { useCallback, useEffect, useState } from 'react'
import { AlertCircle, ChevronRight, FlaskConical, Layers, LoaderCircle, Menu, Plus, RefreshCw } from 'lucide-react'
import {
  HttpError, mutate, request, scenarios, statusLabel, type Detail, type Directory, type Mutate,
} from './api'
import { Login, Modal, Sidebar, formatDate, shortId } from './Shell'
import Workspace from './Workspace'
import { ActivityPanel, Controls, Progress, Review, Setup, Source } from './Run'

const connectionError = 'Could not reach the local server. Check that deforge is running.'
const selectedId = () => /^#run\/([a-f0-9-]{36})$/i.exec(location.hash)?.[1] ?? ''

function Loading() {
  return <div className="loading" role="status"><LoaderCircle className="spinner" size={21}/> Loading workspace…</div>
}

function isDemo() {
  return location.hash === '#demo' || !!selectedId()
}

export function App() {
  const [demo, setDemo] = useState(isDemo)
  useEffect(() => {
    const route = () => setDemo(isDemo())
    window.addEventListener('hashchange', route)
    return () => window.removeEventListener('hashchange', route)
  }, [])
  const [csrf, setCsrf] = useState<string>()
  const [notice, setNotice] = useState('')
  useEffect(() => {
    request<{ csrf: string }>('session').then(session => setCsrf(session.csrf)).catch(error => {
      if (!(error instanceof HttpError && error.status === 401)) setNotice(connectionError)
      setCsrf('')
    })
  }, [])
  const lock = useCallback((message: string) => {
    setNotice(message)
    setCsrf('')
  }, [])
  if (csrf === undefined) return <Loading/>
  if (!csrf) return <Login onOpen={setCsrf} notice={notice}/>
  return demo ? <Demo csrf={csrf} lock={lock}/> : <Workspace csrf={csrf} lock={lock}/>
}

function Demo({ csrf, lock }: { csrf: string; lock: (message: string) => void }) {
  const [id, setId] = useState(selectedId)
  const [directory, setDirectory] = useState<Directory>()
  const [detail, setDetail] = useState<Detail>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [drawer, setDrawer] = useState(false)
  const [version, refresh] = useState(0)
  const run = id && detail?.id === id ? detail : undefined
  const sample = directory?.sample

  const handleError = useCallback((reason: unknown) => {
    if (reason instanceof HttpError) {
      if (reason.status === 401) return lock('Session expired. Use the latest code from the terminal.')
      if (reason.status === 412 || reason.status === 409) {
        setError('This run changed. Check its latest state before trying again.')
        refresh(n => n + 1)
        return
      }
      setError(reason.message)
    } else setError(connectionError)
  }, [lock])

  useEffect(() => {
    function onHash() {
      setId(selectedId())
      setError('')
      refresh(n => n + 1)
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    let disposed = false
    let timer: number
    async function load() {
      try {
        const result = await request<Directory>('runs')
        if (disposed) return
        setDirectory(result)
        if (!id) return
        const state = await request<Detail>('runs/' + id)
        if (disposed) return
        setDetail(state)
        if (state.status === 'queued' || state.status === 'running') {
          timer = window.setTimeout(load, 450)
        }
      } catch (reason) {
        if (!disposed) handleError(reason)
      }
    }
    void load()
    return () => {
      disposed = true
      window.clearTimeout(timer)
    }
  }, [id, version, handleError])

  function navigate(next: string) {
    setDrawer(false)
    setError('')
    if (next !== id) {
      history.pushState(null, '', next ? '#run/' + next : '#demo')
      setDetail(undefined)
      setId(next)
    }
    refresh(n => n + 1)
    document.querySelector<HTMLElement>('#main')?.focus()
    document.documentElement.scrollTop = 0
  }

  const act: Mutate = async (action, body, etag) => {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const result = await mutate(csrf, id, action, body, etag)
      if (action === 'logout') {
        lock('Signed out. A new code is available in the terminal.')
        return
      }
      if (action === 'start') navigate(result!.id)
      else if (action === 'delete') navigate('')
      else refresh(n => n + 1)
    } catch (reason) {
      handleError(reason)
    } finally {
      setBusy(false)
    }
  }
  const historyItems = (directory?.runs ?? []).map(entry => entry.id === run?.id ? run : entry)
  const sidebar = <Sidebar runs={historyItems} id={id} open={navigate} busy={busy} logout={() => act('logout')}/>
  return <div className="shell">
    <a href="#main" className="skip" onClick={event => {
      event.preventDefault()
      document.getElementById('main')?.focus()
    }}>Skip to workflow</a>
    <aside>{sidebar}</aside>
    {drawer && <Modal close={() => setDrawer(false)} name="Workspace navigation">{sidebar}</Modal>}
    <main id="main" tabIndex={-1}>
      <header>
        <button className="icon mobile" aria-label="Open navigation" onClick={() => setDrawer(true)}><Menu size={21}/></button>
        <Layers className="desktop" size={17}/>
        <a href="#home" className="df-return">Workspace</a><ChevronRight className="desktop" size={14}/>
        <strong>{id ? 'Lab run' : 'Workflow lab'}</strong>
        <div className="local"><span className="dot"/> Local only</div>
        {id && <button className="icon mobile" onClick={() => navigate('')} aria-label="New run"><Plus size={21}/></button>}
      </header>
      <div className="canvas">
        {error && <div role="alert" className="banner">
          <AlertCircle size={18}/>{error}
          <button className="button mini" onClick={() => {setError(''); refresh(n => n + 1)}}><RefreshCw size={14}/>Refresh</button>
        </div>}
        {sample && (!id || run) ? <>
          <div className="title">
            <div>
              <div className="title-top"><h1>{sample.title}</h1>
                {run && <span role="status" className={'status ' + run.status}>
                  <span className={'dot ' + run.status}/>{statusLabel[run.status]}</span>}
              </div>
              <div className="meta">
                <span><FlaskConical size={15}/> Synthetic data</span>
                {run ? <>
                  <span>{scenarios[run.scenario][0]}</span>
                  <span>{formatDate(run.created_at)}</span>
                  <span className="mono">#{shortId(run.id)}</span>
                </> : <span>Turn a shift note into a brief for approval.</span>}
              </div>
            </div>
            {run && <Controls key={run.status} run={run} act={act} busy={busy}/>}
          </div>
          <Progress run={run}/>
          <div className="panels">
            <Source key={id} sample={sample} run={run}/>
            {run ? <Review key={run.id + '-' + run.revision} sample={sample} run={run} act={act} busy={busy}/> :
              <Setup sample={sample} act={act} busy={busy}/>}
          </div>
          {run && <ActivityPanel key={run.id} run={run}/>}
        </> : !error && <Loading/>}
      </div>
    </main>
  </div>
}
