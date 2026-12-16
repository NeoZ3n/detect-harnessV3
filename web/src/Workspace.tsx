import {
  Component, Suspense, lazy, useEffect, useId, useRef, useState, type ReactNode,
} from 'react'
import {
  ArrowRight, ArrowUpRight, Boxes, Braces, Check, ChevronRight, ChevronsUpDown,
  CircleAlert, CirclePlus, Clock3, Database, Download, FileCode2, FilePlus2, FileSearch,
  Files, FileText, Fingerprint, FlaskConical, FolderOpen, GitBranch, History, Home,
  Import, Layers3, LoaderCircle, LogOut, Menu, MessageSquare, Network, NotebookPen,
  PanelLeftClose, PanelLeftOpen, Pencil, Plug, Plus, Radar, RefreshCw, Regex, Route,
  ScanEye, Search, Send, Settings2, ShieldCheck, Sparkles, Target, Trash2,
  Workflow, X, type LucideIcon,
} from 'lucide-react'
import { BUILTINS, download, useItems, useWorkspace, type Item, type PageProps } from './platform'
import mark from './mark.svg'
import './workspace.css'

const Detection = lazy(() => import('./Detection'))
const Intelligence = lazy(() => import('./Intelligence'))
const Modules = lazy(() => import('./Modules'))
const Connections = lazy(() => import('./Connections'))
const Flows = lazy(() => import('./Flows'))
const Agent = lazy(() => import('./Agent'))
const Studio = lazy(() => import('./Studio'))

type Entry = {
  page: string
  title: string
  description: string
  icon: LucideIcon
  group: string
  accepts: string[]
}

const icons: Record<string, LucideIcon> = {
  home: Home, chat: MessageSquare, agent: Sparkles, runs: History, artifacts: Files, demo: FlaskConical,
  hypothesis: Radar, review: FileSearch, knowledge: Database, targets: Target,
  reports: FileText, scenario: Network, campaign: Route, strategy: Layers3,
  regex: Regex, anonymizer: Fingerprint, modules: Boxes, import: Import,
  connections: Plug, builder: Workflow, settings: Settings2,
}

const workspacePages = [
  ['home', 'Overview', 'Open the project desk.'],
  ['artifacts', 'Artifacts', 'Browse saved outputs, compare revisions and send work to a module.'],
  ['chat', 'Chat', 'Work with a configured model or an installed module.'],
  ['agent', 'Agent', 'Run a supervised task with approved local tools and a budget.'],
  ['runs', 'Runs', 'Inspect activity and model usage.'],
]
const platformPages = [
  ['modules', 'Modules', 'Manage available skills, workflows and built-in tools.'],
  ['import', 'Import skill', 'Inspect a skill and review its permissions before installing it.'],
  ['builder', 'Workflow builder', 'Connect steps, review the graph and save reusable workflows.'],
  ['connections', 'Integrations', 'Manage model providers and tool connections.'],
  ['settings', 'Settings', 'Manage local workspace preferences.'],
  ['demo', 'Workflow lab', 'Try a synthetic handoff, including budget limits and crash recovery.'],
]

function directory(items: Item[]): Entry[] {
  const links = (rows: string[][], group: string) => rows.map(([page, title, description]) =>
    ({ page, title, description, icon: icons[page], group, accepts: [] as string[] }))
  const builtins = BUILTINS.map(item => ({ ...item, icon: icons[item.page] ?? Braces }))
  const customs = items.filter(item => item.kind === 'module').map(item => ({
    page: (item.data.engine === 'flow' ? 'flow/' : 'module/') + item.id, title: item.title,
    description: String(item.data.description || ''), icon: item.data.engine === 'flow' ? GitBranch : Sparkles,
    accepts: Array.isArray(item.data.accepts) ? item.data.accepts as string[] : [], group: 'Installed',
  }))
  const all = [...links(workspacePages, 'Workspace'), ...builtins, ...customs, ...links(platformPages, 'Platform')]
  return all.filter((item, i) => all.findIndex(x => x.page === item.page) === i)
}

function dateLabel(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Unknown date'
  return date.toLocaleString(undefined, {
    month: 'short', day: 'numeric', year: date.getFullYear() !== new Date().getFullYear() ? 'numeric' : undefined,
    hour: '2-digit', minute: '2-digit', hour12: false,
  })
}

function typeOf(item: Item) { return String(item.data.type || 'document') }
function artifactText(item: Item) { return String(item.data.text ?? '') }

function Sheet({ name, close, children, variant = '' }: {
  name: string; close: () => void; children: ReactNode; variant?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} className={'df-sheet ' + variant} aria-label={name}
    onCancel={event => { event.preventDefault(); close() }}>
    <button type="button" aria-label="Close dialog" className="df-icon df-close" onClick={close}><X size={18}/></button>
    {children}
  </dialog>
}

function Navigation({ entries, page, navigate, logout, count }: {
  entries: Entry[]; page: string; navigate: (page: string) => void; logout: () => void; count: number
}) {
  const sections = [...new Set(entries.map(entry => entry.group))]
  return <nav className="df-navigation" aria-label="Main navigation">
    <button className="df-brand" onClick={() => navigate('home')} aria-label="deforge home">
      <img src={mark} width={27} alt=""/><span>deforge</span>
    </button>
    <div className="df-links">
      {sections.map(section => <div className="df-link-group" key={section}>
        <span className="df-nav-caption">{section}</span>
        {entries.filter(entry => entry.group === section).map(({ page: id, title, icon: Icon }) =>
          <button className="df-nav-item" key={id} onClick={() => navigate(id)}
            title={title} aria-label={title} aria-current={page === id ? 'page' : undefined}>
            <Icon size={16}/><span>{title}</span>
            {id === 'artifacts' && count > 0 && <b>{count}</b>}
          </button>)}
      </div>)}
    </div>
    <button className="df-nav-item df-logout" title="Sign out" aria-label="Sign out" onClick={logout}>
      <LogOut size={16}/><span>Sign out</span>
    </button>
  </nav>
}

function Finder({ entries, artifacts, navigate, close }: {
  entries: Entry[]; artifacts: Item[]; navigate: PageProps['go']; close: () => void
}) {
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState(0)
  const search = query.trim().toLowerCase()
  const options = [
    ...entries.map(({ page, title, group, icon }) => ({ page, title, group, icon, id: '' })),
    ...artifacts.map(item => ({ page: 'artifacts', title: item.title, group: typeOf(item), icon: FileText, id: item.id })),
  ].filter(item => [item.title, item.group].join(' ').toLowerCase().includes(search)).slice(0, 50)
  const current = Math.min(index, options.length - 1)
  const field = useRef<HTMLInputElement>(null)
  const listId = useId()
  useEffect(() => { field.current?.focus() }, [])
  useEffect(() => {
    document.getElementById(listId + '-' + current)?.scrollIntoView({ block: 'nearest' })
  }, [listId, current])
  return <Sheet name="Find a module or artifact" variant="df-finder" close={close}>
    <div className="df-query"><Search size={19}/>
      <input ref={field} value={query} role="combobox" aria-label="Search pages and artifacts"
        aria-controls={listId} aria-expanded="true" autoComplete="off"
        aria-activedescendant={current >= 0 ? listId + '-' + current : undefined}
        onChange={event => { setQuery(event.target.value); setIndex(0) }}
        placeholder="Search pages and artifacts" onKeyDown={event => {
          if (!options.length || event.nativeEvent.isComposing) return
          if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault()
            setIndex((current + options.length + (event.key === 'ArrowDown' ? 1 : -1)) % options.length)
          } else if (event.key === 'Enter') {
            event.preventDefault()
            const choice = options[current]
            navigate(choice.page, choice.id)
          }
        }}/>
    </div>
    <div className="df-results" id={listId} role="listbox" aria-label="Pages and artifacts">
      {options.map(({ icon: Icon, id, page, title, group }, position) =>
        <button type="button" tabIndex={-1} key={id || page} id={listId + '-' + position}
          role="option" aria-selected={position === current} onClick={() => navigate(page, id)}>
          <Icon size={16}/><span>{title}</span><small>{group}</small>
        </button>)}
      {!options.length && <p className="df-empty">No matching pages or artifacts.</p>}
    </div>
    <div className="df-shortcuts"><span>↑ ↓ Move</span><span>Enter Open</span><span>Esc Close</span></div>
  </Sheet>
}

class PageBoundary extends Component<{children: ReactNode; go: PageProps['go']}, {failed: boolean}> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    return this.state.failed ? <div role="alert" className="df-panel df-stack">
      <h2><CircleAlert size={19}/>This view could not be displayed</h2>
      <p className="df-muted">Open another page or reload the workspace to try again.</p>
      <div className="df-row">
        <button className="df-btn" onClick={() => this.props.go('home')}>Overview</button>
        <button className="df-btn primary" onClick={() => location.reload()}>Reload</button>
      </div>
    </div> : this.props.children
  }
}

function Spinner() {
  return <div className="df-busy" role="status"><LoaderCircle className="spinner" size={21}/>Opening workspace…</div>
}

function RouteView({ ctx, entries, artifacts }: { ctx: PageProps; entries: Entry[]; artifacts: Item[] }) {
  const { page, go } = ctx
  if (!entries.some(entry => entry.page === page)) return <div className="df-panel df-stack">
    <p>This page is unavailable. Check whether the module is installed and enabled.</p>
    <div className="df-row">
      <button className="df-btn" onClick={() => go('home')}>Overview</button>
      <button className="df-btn primary" onClick={() => go('modules')}>Manage modules</button>
    </div>
  </div>
  if (page === 'home') return <HomePage ctx={ctx} entries={entries} artifacts={artifacts}/>
  if (page === 'artifacts') return <Library ctx={ctx} entries={entries} artifacts={artifacts}/>
  if (['hypothesis','review','knowledge','targets'].includes(page)) return <Detection {...ctx}/>
  if (['reports','scenario','campaign','strategy'].includes(page)) return <Intelligence {...ctx}/>
  if (page === 'builder' || page.startsWith('flow/')) return <Flows {...ctx}/>
  if (page === 'agent') return <Agent {...ctx}/>
  if (page === 'connections') return <Connections {...ctx}/>
  if (['chat','runs','settings'].includes(page)) return <Studio {...ctx}/>
  return <Modules {...ctx}/>
}

export default function Workspace({ csrf, lock }: { csrf: string; lock: (message: string) => void }) {
  const state = useWorkspace(csrf, lock)
  const { page, items, loaded, notice, clearNotice, logout } = state
  const [overlay, setOverlay] = useState<'menu' | 'search' | null>(null)
  const [compact, setCompact] = useState(false)
  const [reloading, setReloading] = useState(false)
  const artifacts = useItems(items, 'artifact')
  const entries = directory(items).filter(entry => state.enabled(entry.page))
  const active = entries.find(entry => entry.page === page)
  const wide = page === 'builder' || page.startsWith('flow/')
  const navigate: PageProps['go'] = (destination, input) => {
    setOverlay(null)
    if (destination === 'demo') { location.hash = 'demo'; return }
    state.go(destination, input)
  }

  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        if (document.querySelector('dialog[open]') && overlay !== 'search') return
        event.preventDefault()
        setOverlay(overlay === 'search' ? null : 'search')
      }
    }
    document.addEventListener('keydown', shortcut)
    return () => document.removeEventListener('keydown', shortcut)
  }, [overlay])
  useEffect(() => {
    setOverlay(null)
    document.documentElement.scrollTop = 0
    document.title = (active?.title ?? 'Workspace') + ' · deforge'
    document.getElementById('df-page')?.focus({ preventScroll: true })
  }, [page, active?.title])

  const navigation = <Navigation entries={entries} page={page} navigate={navigate} logout={logout} count={artifacts.length}/>
  const toggleLabel = compact ? 'Expand navigation' : 'Collapse navigation'
  return <div className={'df-app' + (compact ? ' df-compact' : '')}>
    <a className="skip" href="#df-page" onClick={event => {
      event.preventDefault()
      document.getElementById('df-page')?.focus()
    }}>Skip to main content</a>
    <div className="df-rail">{navigation}</div>
    {overlay === 'menu' && <Sheet name="Navigation" variant="df-mobile-menu" close={() => setOverlay(null)}>
      {navigation}
    </Sheet>}
    {overlay === 'search' && <Finder entries={entries} artifacts={artifacts} navigate={navigate} close={() => setOverlay(null)}/>}
    <div className="df-main">
      <div className="df-topbar">
        <button className="df-icon df-desktop" aria-label={toggleLabel} title={toggleLabel}
          onClick={() => setCompact(!compact)}>{compact ? <PanelLeftOpen size={18}/> : <PanelLeftClose size={18}/>}</button>
        <button className="df-icon df-mobile" aria-label="Open navigation" onClick={() => setOverlay('menu')}><Menu size={20}/></button>
        <div className="df-crumb">
          <button className="df-desktop" onClick={() => navigate('home')}>Local project</button>
          <ChevronRight className="df-desktop" size={14}/>
          <strong>{active?.title ?? 'Workspace'}</strong>
        </div>
        <button className="df-find" aria-label="Search pages and artifacts" onClick={() => setOverlay('search')}>
          <Search size={16}/><span>Search workspace</span><kbd>Ctrl K</kbd>
        </button>
        <button className="df-icon" aria-label="Refresh workspace" title="Refresh workspace" disabled={reloading} onClick={() => {
          setReloading(true)
          state.refresh().catch(() => {}).finally(() => setReloading(false))
        }}><RefreshCw size={16} className={reloading ? 'spinner' : ''}/></button>
        <button className="df-connection df-desktop" onClick={() => navigate('connections')} title="Manage integrations">
          <span/>Local session
        </button>
      </div>
      <main id="df-page" className={'df-content' + (wide ? ' df-wide' : '')} tabIndex={-1}>
        {notice && <div className="df-notice" role="status">
          <span>{notice}</span>
          <button className="df-icon" aria-label="Dismiss notice" onClick={clearNotice}><X size={16}/></button>
        </div>}
        {loaded ? <>
          {active && page !== 'home' && <div className="df-page-title">
            <h1>{active.title}</h1>
            {active.description && <p>{active.description}</p>}
          </div>}
          <PageBoundary key={page} go={navigate}>
            <Suspense fallback={<Spinner/>}>
              <RouteView ctx={{ ...state, go: navigate }} entries={entries} artifacts={artifacts}/>
            </Suspense>
          </PageBoundary>
        </> : <Spinner/>}
      </main>
    </div>
  </div>
}

function RadarArt() {
  return <svg aria-hidden="true" viewBox="0 0 460 270" className="df-radar" fill="none">
    <defs>
      <pattern id="df-grid" width="23" height="23" patternUnits="userSpaceOnUse">
        <path d="M0 23V0H23" stroke="#8cb6ff" opacity=".23"/>
      </pattern>
      <linearGradient id="df-sweep" x1="0" y1="1" x2=".72" y2="0">
        <stop stopColor="#72c9ff" stopOpacity="0"/>
        <stop offset="1" stopColor="#6bb4ff" stopOpacity=".55"/>
      </linearGradient>
    </defs>
    <rect x="0" width="460" height="270" fill="url(#df-grid)"/>
    <g stroke="#88b8ff" strokeWidth="1">
      {[35,67,98,135,177].map(r => <circle key={r} cx="253" cy="137" r={r} opacity={r===98 ? .5 : .28}/>)}
      <circle cx="253" cy="137" r="107" opacity=".65" strokeWidth="4" strokeDasharray="1 6"/>
      <path opacity=".27" d="M0 137h460M253 0v270M116 0l270 270M119 270 389 0" strokeDasharray="4 6"/>
    </g>
    <path d="M253 137 210 -14A157 157 0 0 1 390 60Z" fill="url(#df-sweep)"/>
    <path d="M253 137 390 60" stroke="#89eeff" strokeWidth="1.5"/>
    <g stroke="#a6caff" opacity=".8" strokeDasharray="3 4" strokeWidth="1.4">
      <path d="M65 196 155 184 201 120 253 137 306 108 363 182 429 146M253 137 234 204 155 184M201 120 147 62 306 108"/>
    </g>
    {[[65,196],[155,184],[201,120],[253,137],[234,204],[363,182],[429,146],[147,62]].map(([x,y]) =>
      <g key={x}><circle cx={x} cy={y} r="6" fill="#4b78d5" stroke="#89b4fb"/><circle cx={x} cy={y} r="2.6" fill="#e9f8ff"/></g>)}
    <circle cx="306" cy="108" r="17" fill="#66ebd1" opacity=".18"/>
    <circle cx="306" cy="108" r="9" stroke="#66ebd1" fill="#12354c"/>
    <circle cx="306" cy="108" r="5" fill="#82ffe0"/>
  </svg>
}

function HomePage({ ctx, entries, artifacts }: {ctx: PageProps; entries: Entry[]; artifacts: Item[]}) {
  const { go } = ctx
  const active = (id: string) => entries.some(entry => entry.page === id)
  const modules = entries.filter(entry => entry.group === 'Installed' || BUILTINS.some(x => x.page === entry.page))
  const types = new Set(artifacts.map(typeOf))
  const shortcuts = [
    ['reports', 'Read a threat report', 'Connect findings to source passages.'],
    ['knowledge', 'Check telemetry', 'Look up events, fields and collection needs.'],
    ['scenario', 'Map a scenario', 'Connect activity and detection coverage.'],
    ['anonymizer', 'Mask sensitive data', 'Inspect substitutions before sharing.'],
    ['builder', 'Build a workflow', 'Connect and review reusable steps.'],
    ['import', 'Import a skill', 'Inspect a method and its permissions.'],
  ].filter(([id]) => active(id)).slice(0,4)
  return <div className="df-desk">
    <div className="df-hero">
      <RadarArt/>
      <div className="df-hero-copy">
        <span className="df-kicker"><Radar size={16}/>Detection engineering</span>
        <h1>Analyst workspace</h1>
        <p>Start from evidence, check telemetry and review a rule before export.</p>
        <div className="df-row">
          {active('hypothesis') ? <button className="df-btn" onClick={() => go('hypothesis')}>
            <Plus size={17}/>New detection</button> :
            <button className="df-btn" onClick={() => go('modules')}><Boxes size={16}/>Manage modules</button>}
          {active('review') && <button className="df-btn df-hero-alt" onClick={() => go('review')}>
            Review a rule<ArrowRight size={16}/></button>}
        </div>
      </div>
    </div>
    <div className="df-desk-grid">
      <section className="df-panel df-recents">
        <div className="df-line-title"><h2>Recent artifacts</h2>
          <button className="df-link" onClick={() => go('artifacts')}>Open library<ArrowUpRight size={15}/></button>
        </div>
        {artifacts.length ? <div className="df-record-list">
          {artifacts.slice(0,5).map(item => <button key={item.id} onClick={() => go('artifacts',item.id)}>
            <div className="df-file-icon"><FileCode2 size={18}/></div>
            <span><strong>{item.title}</strong><small>{typeOf(item)} · v{item.rev}</small></span>
            <time dateTime={item.updated}>{dateLabel(item.updated)}</time>
          </button>)}
        </div> : <div className="df-first">
          <div className="df-inbox-icon"><FolderOpen size={25}/></div>
          <h3>Your library is empty</h3>
          <p>Save evidence, a draft rule or a report to share it between modules and track revisions.</p>
          <button className="df-btn" onClick={() => go('artifacts','new')}><FilePlus2 size={16}/>Add an artifact</button>
        </div>}
      </section>
      <section className="df-panel df-short">
        <div className="df-line-title"><h2>Quick actions</h2></div>
        <div className="df-record-list">
          {shortcuts.map(([id, title, detail]) => {
            const Icon = icons[id]
            return <button key={id} onClick={() => go(id)}>
              <div className="df-file-icon"><Icon size={17}/></div>
              <span><strong>{title}</strong><small>{detail}</small></span>
              <ChevronRight size={16}/>
            </button>
          })}
        </div>
      </section>
    </div>
    <div className="df-desk-stats">
      <button onClick={() => go('modules')}><Boxes size={17}/><span>{modules.length} enabled modules</span></button>
      <button onClick={() => go('artifacts')}><Files size={17}/><span>{artifacts.length} artifacts across {types.size} types</span></button>
      {active('demo') && <button onClick={() => go('demo')}><FlaskConical size={17}/>Try the workflow lab<ArrowUpRight size={14}/></button>}
    </div>
  </div>
}

const textTypes = ['evidence.text','evidence.log','rule.sigma','rule.kql','report','document']
const extensions: Record<string,string> = {
  'rule.sigma':'yml', 'rule.kql':'kql', 'evidence.log':'log', 'report':'md', 'document':'txt',
  'rule-package':'json', 'attack-flow':'json','abstraction-map':'json','campaign.timeline':'json',
}

function ArtifactForm({ ctx, current, close, saved }: {
  ctx: PageProps; current?: Item; close: () => void; saved: (id: string) => void
}) {
  const [title, setTitle] = useState(current?.title ?? '')
  const [type, setType] = useState(current ? typeOf(current) : textTypes[0])
  const [body, setBody] = useState(current ? artifactText(current) : '')
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')
  const label = current ? 'New revision' : 'Add an artifact'
  return <Sheet name={label} variant="df-editor" close={() => { if (!working) close() }}>
    <form className="df-stack" onSubmit={async event => {
      event.preventDefault()
      if (working || !body.trim() || !title.trim()) return
      setWorking(true)
      try {
        const record = await ctx.api<Item>('workspace.artifact', {
          title: title.trim(), type, text: body, source: 'manual',
          ...(current && { id: current.id, rev: current.rev }),
        })
        saved(record.id)
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : 'Save failed.')
      } finally { setWorking(false) }
    }}>
      <h2>{label}</h2>
      <label className="df-label">Title
        <input className="df-input" value={title} required maxLength={180} placeholder="Describe this artifact" onChange={event => setTitle(event.target.value)}/>
      </label>
      <label className="df-label">Artifact type
        <select className="df-input" value={type} disabled={!!current} onChange={event => setType(event.target.value)}>
          {[...new Set([...textTypes, type])].map(item => <option key={item}>{item}</option>)}
        </select>
      </label>
      <label className="df-label">Content
        <textarea className="df-input df-mono" spellCheck={false} required maxLength={1_800_000}
          rows={10} value={body} onChange={event => setBody(event.target.value)} placeholder="Paste reviewed, sanitized text"/>
      </label>
      <p className="df-muted">Saved in the local project until removed. Omit credentials and private identifiers.</p>
      {error && <p role="alert" className="df-alert">{error}</p>}
      <div className="df-row df-end">
        <button type="button" className="df-btn" disabled={working} onClick={close}>Cancel</button>
        <button className="df-btn primary" disabled={working || !title.trim() || !body.trim() ||
          (current && current.title === title.trim() && artifactText(current) === body)}>
          {current ? 'Save revision' : 'Save artifact'}
        </button>
      </div>
    </form>
  </Sheet>
}

function ArtifactView({ ctx, current, entries, saved, deleted }: {
  ctx: PageProps; current: Item; entries: Entry[]; saved: (id: string) => void; deleted: () => void
}) {
  const [versions, setVersions] = useState<Item[]>([])
  const [preview, setPreview] = useState<Item>()
  const [compare, setCompare] = useState(false)
  const [modal, setModal] = useState<'edit' | 'delete' | 'download' | 'send' | null>(null)
  const [working, setWorking] = useState(false)
  const selected = preview ?? current
  const type = typeOf(selected)
  const recipients = entries.filter(item => item.accepts.includes(type) || item.accepts.includes('*'))
  const restricted = selected.data.extra?.approved === false ||
    (type === 'rule-package' && selected.data.extra?.approved !== true)
  const manual = !preview && current.data.source === 'manual' && textTypes.includes(type)
  const extension = extensions[type] ?? 'txt'
  const filename = selected.title.replace(/[^\p{L}\p{N}._-]+/gu,'-').slice(0,100) + '-v' + selected.rev + '.' + extension

  async function history() {
    if (versions.length) {
      setVersions([])
      setPreview(undefined)
      setCompare(false)
      return
    }
    setWorking(true)
    try {
      const response = await ctx.api<{versions: Item[]}>('workspace.history', { id: current.id })
      setVersions(response.versions)
    } catch { /* workspace shows the request error */ }
    finally { setWorking(false) }
  }

  async function remove() {
    setWorking(true)
    try {
      await ctx.api('workspace.delete', { id: current.id, rev: current.rev })
      deleted()
      ctx.notify('Artifact and revisions deleted.')
    } catch { setModal(null) }
    finally { setWorking(false) }
  }

  return <section className="df-panel df-stack df-art-view">
    <div>
      <div className="df-line-title">
        <div className="df-row"><span className="df-badge">{type}</span><small>Revision {selected.rev}</small></div>
        <button className="df-icon" title="Delete all revisions" aria-label="Delete all revisions" onClick={() => setModal('delete')}><Trash2 size={16}/></button>
      </div>
      <h2>{selected.title}</h2>
      <p className="df-muted">{String(selected.data.source || 'Workspace')} · {dateLabel(selected.updated)}</p>
    </div>
    <div className="df-row">
      <button className="df-btn" disabled={working} aria-expanded={!!versions.length} onClick={history}><History size={15}/>History</button>
      {manual && <button className="df-btn" onClick={() => setModal('edit')}><Pencil size={15}/>Edit</button>}
      {!restricted && <button className="df-btn" onClick={() => setModal('download')}><Download size={15}/>Download</button>}
      <button className="df-btn primary" onClick={() => setModal('send')}><Send size={15}/>Send to</button>
    </div>
    {restricted && <p className="df-alert">This output needs approval in its source module before download.</p>}
    {!!versions.length && <div className="df-row">
      <select className="df-input" value={selected.rev} aria-label="Select revision" onChange={event => {
        const number = Number(event.target.value)
        setPreview(number === current.rev ? undefined : versions.find(item => item.rev === number))
        setCompare(false)
      }}>
        {versions.map(item => <option key={item.rev} value={item.rev}>v{item.rev} · {dateLabel(item.updated)}{item.rev === current.rev ? ' · latest' : ''}</option>)}
      </select>
      {preview && <button className="df-link" onClick={() => setCompare(!compare)}>
        {compare ? 'Hide current version' : 'Compare with current version'}
      </button>}
    </div>}
    <div className={compare ? 'df-grid' : 'df-stack'}>
      <div className="df-stack">
        {compare && <strong>Revision {selected.rev}</strong>}
        <pre className="df-code df-art-text">{artifactText(selected)}</pre>
      </div>
      {compare && <div className="df-stack">
        <strong>Current · {current.title}</strong>
        <pre className="df-code df-art-text">{artifactText(current)}</pre>
      </div>}
    </div>
    {modal === 'edit' && <ArtifactForm current={current} ctx={ctx} close={() => setModal(null)} saved={id => {
      setModal(null)
      saved(id)
    }}/>}
    {modal === 'delete' && <Sheet name="Delete artifact" close={() => { if (!working) setModal(null) }}>
      <div className="df-stack">
        <h2>Delete artifact?</h2>
        <p>This permanently removes “{current.title}” and all {current.rev} saved revisions from this workspace.</p>
        <div className="df-row df-end">
          <button className="df-btn" disabled={working} onClick={() => setModal(null)}>Cancel</button>
          <button className="df-btn danger" disabled={working} onClick={remove}>Delete all revisions</button>
        </div>
      </div>
    </Sheet>}
    {modal === 'download' && <Sheet name="Confirm download" close={() => setModal(null)}>
      <div className="df-stack">
        <h2>Download revision {selected.rev}?</h2>
        <p>Save the displayed content as <b>{filename}</b>. The local copy will be outside project encryption and retention.</p>
        <div className="df-row df-end">
          <button className="df-btn" onClick={() => setModal(null)}>Cancel</button>
          <button className="df-btn primary" onClick={() => {
            download(filename, artifactText(selected))
            setModal(null)
          }}>Download file</button>
        </div>
      </div>
    </Sheet>}
    {modal === 'send' && <Sheet name="Send to module" close={() => setModal(null)}>
      <div className="df-stack">
        <h2>Send to a module</h2>
        <p className="df-muted">Open revision {selected.rev} as input in a module that accepts {type}. Review the content there before running it.</p>
        {recipients.length > 0 ? <div className="df-record-list">
          {recipients.map(({ page, title, icon: Icon }) => <button key={page} onClick={() => ctx.go(page, artifactText(selected))}>
            <Icon size={17}/><span>{title}</span><ChevronRight size={16}/>
          </button>)}
        </div> : <p>No enabled module accepts this type.</p>}
        <button className="df-link" onClick={() => ctx.go('modules')}>Manage modules <ArrowRight size={14}/></button>
      </div>
    </Sheet>}
  </section>
}

function Library({ ctx, artifacts, entries }: {ctx: PageProps; artifacts: Item[]; entries: Entry[]}) {
  const [query, setQuery] = useState('')
  const [type, setType] = useState('')
  const [open, setOpen] = useState(ctx.input)
  const [creating, setCreating] = useState(ctx.input === 'new')
  const types = [...new Set(artifacts.map(typeOf))].sort()
  const needle = query.trim().toLowerCase()
  const visible = artifacts.filter(record =>
    (!type || typeOf(record) === type) && (!needle || [
      record.title, typeOf(record), String(record.data.source || ''), artifactText(record),
    ].some(value => value.toLowerCase().includes(needle))))
  const selected = visible.find(item => item.id === open) ?? visible[0]

  useEffect(() => {
    setOpen(ctx.input)
    setType('')
    setQuery('')
    setCreating(ctx.input === 'new')
  }, [ctx.input])

  function saved(id: string) {
    setCreating(false)
    setOpen(id)
    setQuery('')
    setType('')
    ctx.notify('Artifact saved.')
  }
  return <div className="df-stack">
    <div className="df-art-filters">
      <div className="df-query"><Search size={16}/>
        <input aria-label="Search artifacts" type="search" placeholder="Search titles, types and content"
          value={query} onChange={event => setQuery(event.target.value)}/>
      </div>
      <select className="df-input" aria-label="Filter artifact type" value={type} onChange={event => setType(event.target.value)}>
        <option value="">All types</option>
        {types.map(kind => <option key={kind}>{kind}</option>)}
      </select>
      <button className="df-btn primary" onClick={() => setCreating(true)}><Plus size={16}/>Add artifact</button>
    </div>
    {creating && <ArtifactForm ctx={ctx} close={() => setCreating(false)} saved={saved}/>}
    {selected ? <div className="df-library">
      <section className="df-panel df-art-list">
        <div className="df-line-title"><h2>Library</h2><small>{visible.length} of {artifacts.length}</small></div>
        <div className="df-record-list">{visible.map(item => <button key={item.id}
          aria-current={item.id === selected.id} onClick={() => setOpen(item.id)}>
          <FileText size={16}/>
          <span><strong>{item.title}</strong><small>{typeOf(item)} · v{item.rev}</small></span>
          <ChevronRight size={15}/>
        </button>)}</div>
      </section>
      <ArtifactView key={selected.id + '-' + selected.rev} ctx={ctx} current={selected} entries={entries}
        saved={saved} deleted={() => {setOpen(''); setType(''); setQuery('')}}/>
    </div> : <div className="df-panel df-first">
      <div className="df-inbox-icon"><Files size={22}/></div>
      <h3>{artifacts.length ? 'No matches' : 'No artifacts yet'}</h3>
      <p>{artifacts.length ? 'Try another keyword or filter.' : 'Add text here or save a result from a module.'}</p>
      {!!artifacts.length && <button className="df-btn" onClick={() => {setType(''); setQuery('')}}>Clear filters</button>}
    </div>}
  </div>
}
