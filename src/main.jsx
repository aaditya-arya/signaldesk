import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity, ArrowUpRight, BarChart3, BookOpen, Building2, ChevronDown, Flame, FlaskConical,
  ListFilter, Radio, RefreshCw, Sparkles,
} from 'lucide-react'
import { EventContext, EventDetail, EventFeed, Metrics, PaperTrace } from './Dashboard'
import { AlertPreview, Filing, Modal, Outcomes, Simulator } from './Workflows'
import { getJson } from './format'
import { EngineDashboard } from './Engine'
import { ThemeToggle } from './ThemeToggle'
import { ProjectGuide } from './ProjectGuide'
import { ResearchDashboard } from './Research'
import { MarketWorkspace } from './MarketWorkspace'
import { useSnapshot } from './CoreViews'
import './styles.css'
import './theme.css'
import './readability.css'
import './product.css'
import './intelligence.css'
import './studio3d.css'

const PRIMARY = [
  { route: 'live', label: 'Live', icon: Radio },
  { route: 'news', label: 'News', icon: ListFilter },
  { route: 'driftwatch', label: 'DriftWatch 2.0', icon: BarChart3 },
  { route: 'commodities', label: 'Commodities', icon: Flame },
  { route: 'monitoring', label: 'Monitoring', icon: Activity },
]

const SECONDARY = [
  { route: 'memory', label: 'Historical Memory & Learning', icon: BookOpen },
  { route: 'companies', label: 'Companies', icon: Building2 },
  { route: 'engine', label: 'Engine & Controls', icon: Sparkles },
  { route: 'research', label: 'Historical Research', icon: FlaskConical },
  { route: 'project', label: 'Project Guide', icon: BookOpen },
]

const ALL_ROUTES = new Set([
  ...PRIMARY.map(p => p.route),
  ...SECONDARY.map(p => p.route),
  'intelligence', 'learning', 'imported', 'outcomes', 'simulator',
])

const WORKSPACE_ROUTES = new Set(['live', 'news', 'driftwatch', 'commodities', 'monitoring', 'memory', 'learning', 'intelligence', 'companies'])
const LEGACY_WORKSPACE_ROUTES = new Set(['imported', 'outcomes', 'simulator'])

function getRoute() {
  const raw = window.location.hash.slice(1).split('?')[0]
  if (!raw || raw === 'overview' || raw === 'market') return 'live'
  const mapped = ({ screener: 'news', calendar: 'news', events: 'news' })[raw] || raw
  return ALL_ROUTES.has(mapped) ? mapped : 'live'
}

function StatusPill({ runtime }) {
  const [open, setOpen] = useState(false)
  const wrapRef = useRef(null)
  const controls = runtime?.controls
  const workers = runtime?.worker_supervision?.alive || {}
  const total = Object.keys(workers).length
  const alive = Object.values(workers).filter(Boolean).length
  const services = [
    ['collectors', 'News Collection'],
    ['research', 'Deep Research'],
    ['historical', 'Historical Archive'],
    ['telegram', 'Telegram Alerts'],
  ]
  const allPaused = controls && services.every(([id]) => !controls[id])

  useEffect(() => {
    if (!open) return
    const close = e => { if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false) }
    const esc = e => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [open])

  return (
    <div className="s3d-status-wrap" ref={wrapRef}>
      <button
        type="button"
        className="s3d-status-pill"
        aria-expanded={open}
        onClick={() => setOpen(v => !v)}
        title="System worker status"
      >
        <span className={`s3d-pulse ${allPaused ? 'paused' : ''}`} />
        <span>{!controls ? 'Connecting…' : allPaused ? 'Paused' : `Live · ${alive}/${total || 22}`}</span>
      </button>
      {open && (
        <div className="s3d-status-popover" role="dialog" aria-label="Operating status">
          <h4>Live Services</h4>
          {services.map(([id, label]) => {
            const on = Boolean(controls?.[id]) && !(id === 'telegram' && runtime?.delivery_hold)
            return (
              <div key={id} className="s3d-svc-row">
                <span>{label}</span>
                <span className={`s3d-svc-badge ${on ? '' : 'off'}`}>
                  {!controls ? '—' : id === 'telegram' && runtime?.delivery_hold ? 'Held' : on ? 'Active' : 'Paused'}
                </span>
              </div>
            )
          })}
          <a href="#engine" className="s3d-pop-link" onClick={() => setOpen(false)}>
            <span>Manage engine controls</span>
            <ArrowUpRight size={14} />
          </a>
        </div>
      )}
    </div>
  )
}

function App() {
  const [active, setActive] = useState(getRoute)
  const [workspace, setWorkspace] = useState(null)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [dialog, setDialog] = useState(null)
  const [refreshTick, setRefreshTick] = useState(0)
  const [spinning, setSpinning] = useState(false)
  const details = useRef(null)

  const { data: runtime } = useSnapshot(`/api/live/status?compact=1${refreshTick ? `&t=${refreshTick}` : ''}`, 20000)

  async function loadWorkspace() {
    setError('')
    try { setWorkspace(await getJson('/api/workspace')) }
    catch (err) { setError(err.message) }
  }

  useEffect(() => {
    if (LEGACY_WORKSPACE_ROUTES.has(active) && !workspace) loadWorkspace()
  }, [active, workspace])

  useEffect(() => {
    const handleRoute = () => {
      setActive(getRoute())
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
    window.addEventListener('hashchange', handleRoute)
    return () => window.removeEventListener('hashchange', handleRoute)
  }, [])

  const triggerRefresh = () => {
    setSpinning(true)
    setRefreshTick(n => n + 1)
    setTimeout(() => setSpinning(false), 750)
  }

  const selected = workspace?.events.find(e => e.id === selectedId) ?? workspace?.events[0]
  const selectEvent = id => {
    setSelectedId(id)
    if (window.matchMedia('(max-width: 1050px)').matches) {
      requestAnimationFrame(() => details.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }))
    }
  }

  return (
    <div className="s3d-shell">
      <header className="s3d-header">
        <a className="s3d-brand" href="#live" aria-label="SignalDesk Live">
          <span className="s3d-brand-cube"><Activity size={16} strokeWidth={2.4} /></span>
          <span>SignalDesk<em>.</em></span>
        </a>

        <nav className="s3d-nav" aria-label="Main navigation">
          {PRIMARY.map(({ route, label, icon: Icon }) => (
            <a
              key={route}
              href={`#${route}`}
              className="s3d-nav-link"
              aria-current={active === route ? 'page' : undefined}
            >
              <Icon size={15} strokeWidth={2.1} />
              <span>{label}</span>
            </a>
          ))}
          <details className="s3d-more-menu">
            <summary>More <ChevronDown size={14} /></summary>
            <div className="s3d-more-pop">
              {SECONDARY.map(({ route, label }) => (
                <a
                  key={route}
                  href={`#${route}`}
                  onClick={e => e.currentTarget.closest('details')?.removeAttribute('open')}
                >
                  <span>{label}</span>
                  <ArrowUpRight size={13} />
                </a>
              ))}
            </div>
          </details>
        </nav>

        <div className="s3d-header-right">
          <StatusPill runtime={runtime} />
          <button
            type="button"
            className={`s3d-icon-btn ${spinning ? 'spinning' : ''}`}
            onClick={triggerRefresh}
            aria-label="Refresh live metrics"
            title="Refresh live metrics"
          >
            <RefreshCw size={15} />
          </button>
          <ThemeToggle />
        </div>
      </header>

      <main className="s3d-main" key={active}>
        {WORKSPACE_ROUTES.has(active) && (
          <MarketWorkspace route={active} runtime={runtime} refreshTick={refreshTick} />
        )}
        {!WORKSPACE_ROUTES.has(active) && !workspace && (
          <div className="s3d-card s3d-empty" role="status">
            <Activity size={24} />
            <p>{error || 'Loading workspace…'}</p>
          </div>
        )}
        {workspace && active === 'imported' && (
          <>
            <Metrics events={workspace.events} defaults={workspace.defaults} />
            <div className="workspace-grid">
              <EventFeed workspace={workspace} selectedId={selected?.id} onSelect={selectEvent} explore onExplore={() => { window.location.hash = 'imported' }} />
              <EventDetail event={selected} detailRef={details} onFiling={() => setDialog('filing')} />
            </div>
            {selected && <EventContext event={selected} onAlert={() => setDialog('alert')} />}
            {selected?.paper && <PaperTrace event={selected} />}
          </>
        )}
        {workspace && active === 'outcomes' && <Outcomes workspace={workspace} onOpen={id => { setSelectedId(id); window.location.hash = 'imported' }} />}
        {workspace && active === 'simulator' && <Simulator defaults={workspace.defaults} />}
        {workspace && active === 'engine' && <EngineDashboard />}
        {workspace && active === 'project' && <ProjectGuide />}
        {workspace && active === 'research' && <ResearchDashboard />}
      </main>

      {dialog === 'filing' && selected && <Filing event={selected} demo={workspace.demo} onClose={() => setDialog(null)} />}
      {dialog === 'alert' && selected && <AlertPreview event={selected} demo={workspace.demo} onClose={() => setDialog(null)} />}
    </div>
  )
}

createRoot(document.getElementById('root')).render(<App />)
