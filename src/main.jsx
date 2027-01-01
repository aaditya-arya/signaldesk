import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity, ArrowUpRight, BarChart3, BookOpen, Building2, ChevronDown, ChevronLeft, ChevronRight,
  Flame, FlaskConical, ListFilter, Radio, RefreshCw, Sparkles,
} from 'lucide-react'
import { EventContext, EventDetail, EventFeed, Metrics, PaperTrace } from './Dashboard'
import { AlertPreview, Filing, Modal, Outcomes, Simulator } from './Workflows'
import { getJson } from './format'
import { EngineDashboard } from './Engine'
import { ThemeToggle } from './ThemeToggle'
import { ProjectGuide } from './ProjectGuide'
import { ResearchDashboard } from './Research'
import { MarketWorkspace } from './MarketWorkspace'
import { HomeStatus } from './HomeStatus'
import { OperationsView } from './OperationsView'
import { useSnapshot } from './CoreViews'
import { installGlobalFluidClicks } from './motion'
import './styles.css'
import './theme.css'
import './readability.css'
import './product.css'
import './intelligence.css'
import './studio3d.css'
import './fluid.css'
import './orbit.css'

const PRIMARY = [
  { route: 'home', label: 'Home', icon: Activity },
  { route: 'commodities', label: 'Commodities', icon: Flame },
  { route: 'live', label: 'Equities', icon: Activity },
  { route: 'news', label: 'News', icon: Radio },
  { route: 'intelligence', label: 'Intelligence', icon: Sparkles },
  { route: 'memory', label: 'Memory', icon: BookOpen },
]

const SECONDARY = [
  { route: 'learning', label: 'Learning' },
  { route: 'companies', label: 'Companies' },
  { route: 'operations', label: 'Operations' },
]

const PRIMARY_ROUTES = PRIMARY.map(p => p.route)

const ALL_ROUTES = new Set([...PRIMARY, ...SECONDARY].map(p => p.route))

const WORKSPACE_ROUTES = new Set([...ALL_ROUTES].filter(route => route !== 'operations'))
const LEGACY_WORKSPACE_ROUTES = new Set(['imported', 'outcomes', 'simulator'])

function getRoute() {
  const raw = window.location.hash.slice(1).split('?')[0]
  if (!raw) return 'home'
  if (raw === 'overview' || raw === 'market' || raw === 'volume-shockers') return 'commodities'
  const mapped = ({ screener: 'news', calendar: 'news', events: 'news' })[raw] || raw
  return ALL_ROUTES.has(mapped) ? mapped : 'commodities'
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
        <span>{!controls ? 'Connecting…' : allPaused ? 'Paused' : `Live · ${alive}/${total || 28}`}</span>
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
  const [navDir, setNavDir] = useState('pop')
  const [swipeToast, setSwipeToast] = useState('')
  const [workspace, setWorkspace] = useState(null)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [dialog, setDialog] = useState(null)
  const [refreshTick, setRefreshTick] = useState(0)
  const [spinning, setSpinning] = useState(false)
  const details = useRef(null)
  const navRef = useRef(null)
  const linkRefs = useRef({})
  const prevRouteRef = useRef(active)
  const touchStartRef = useRef(null)
  const toastTimerRef = useRef(null)
  const [slider, setSlider] = useState({ left: 0, width: 0, visible: false })

  const { data: runtime } = useSnapshot(`/api/live/status?compact=1${refreshTick ? `&t=${refreshTick}` : ''}`, 20000)

  // Install global fluid click ripples, spring press feedback & card spotlight across the entire app
  useEffect(() => installGlobalFluidClicks(), [])

  const showSwipeToast = useCallback((label) => {
    setSwipeToast(label)
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current)
    toastTimerRef.current = setTimeout(() => setSwipeToast(''), 1100)
  }, [])

  const navigateStep = useCallback((delta) => {
    const idx = PRIMARY_ROUTES.indexOf(active)
    const cur = idx === -1 ? 0 : idx
    const nextIdx = (cur + delta + PRIMARY_ROUTES.length) % PRIMARY_ROUTES.length
    const nextRoute = PRIMARY_ROUTES[nextIdx]
    setNavDir(delta > 0 ? 'forward' : 'backward')
    window.location.hash = nextRoute
    const meta = PRIMARY.find(p => p.route === nextRoute)
    if (meta) showSwipeToast(`${delta > 0 ? '→' : '←'} ${meta.label}`)
  }, [active, showSwipeToast])

  // Measure active primary tab for morphing sliding pill indicator
  const syncSlider = useCallback(() => {
    const navEl = navRef.current
    if (active==='home' && navEl) navEl.scrollLeft=0
    const activeEl = linkRefs.current[active]
    if (!navEl || !activeEl) {
      setSlider(s => (s.visible ? { ...s, visible: false } : s))
      return
    }
    const navRect = navEl.getBoundingClientRect()
    const btnRect = activeEl.getBoundingClientRect()
    setSlider({
      left: btnRect.left - navRect.left + navEl.scrollLeft,
      width: btnRect.width,
      visible: true,
    })
  }, [active])

  useLayoutEffect(() => {
    syncSlider()
    const navEl = navRef.current
    if (!navEl || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(syncSlider)
    ro.observe(navEl)
    window.addEventListener('resize', syncSlider)
    return () => { ro.disconnect(); window.removeEventListener('resize', syncSlider) }
  }, [syncSlider])

  async function loadWorkspace() {
    setError('')
    try { setWorkspace(await getJson('/api/workspace')) }
    catch (err) { setError(err.message) }
  }

  useEffect(() => {
    if ((LEGACY_WORKSPACE_ROUTES.has(active) || active === 'engine' || active === 'project' || active === 'research') && !workspace) {
      loadWorkspace()
    }
  }, [active, workspace])

  useEffect(() => {
    const handleRoute = () => {
      const next = getRoute()
      const prev = prevRouteRef.current
      if (next !== prev) {
        const prevIdx = PRIMARY_ROUTES.indexOf(prev)
        const nextIdx = PRIMARY_ROUTES.indexOf(next)
        if (prevIdx !== -1 && nextIdx !== -1) {
          setNavDir(nextIdx > prevIdx ? 'forward' : 'backward')
        } else {
          setNavDir('pop')
        }
        prevRouteRef.current = next
      }
      setActive(next)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
    window.addEventListener('hashchange', handleRoute)
    return () => window.removeEventListener('hashchange', handleRoute)
  }, [])

  // Keyboard Alt + Left / Right quick swipe navigation
  useEffect(() => {
    const onKey = (e) => {
      if (!e.altKey || e.ctrlKey || e.metaKey) return
      if (e.key === 'ArrowRight') { e.preventDefault(); navigateStep(1) }
      if (e.key === 'ArrowLeft') { e.preventDefault(); navigateStep(-1) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [navigateStep])

  const onTouchStart = (e) => {
    if (e.touches.length !== 1) return
    touchStartRef.current = { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now() }
  }
  const onTouchEnd = (e) => {
    const start = touchStartRef.current
    touchStartRef.current = null
    if (!start || !e.changedTouches.length) return
    const dx = e.changedTouches[0].clientX - start.x
    const dy = e.changedTouches[0].clientY - start.y
    const dt = Date.now() - start.t
    if (dt < 550 && Math.abs(dx) > 72 && Math.abs(dx) > Math.abs(dy) * 1.8) {
      navigateStep(dx < 0 ? 1 : -1)
    }
  }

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
    <div className="s3d-shell" onTouchStart={onTouchStart} onTouchEnd={onTouchEnd}>
      <header className="s3d-header">
        <a className="s3d-brand" href="#live" aria-label="SignalDesk Live">
          <span className="s3d-brand-cube"><Activity size={16} strokeWidth={2.4} /></span>
          <span>SignalDesk<em>.</em></span>
        </a>

        <nav className="s3d-nav" aria-label="Main navigation" ref={navRef}>
          <span
            className="s3d-nav-slider"
            aria-hidden="true"
            style={{
              width: `${slider.width}px`,
              transform: `translate3d(${slider.left}px, 0, 0)`,
              opacity: slider.visible ? 1 : 0,
            }}
          />
          {PRIMARY.map(({ route, label, icon: Icon }) => (
            <a
              key={route}
              ref={el => { linkRefs.current[route] = el }}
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
          <div className="s3d-swipe-arrows" role="group" aria-label="Swipe between sections">
            <button type="button" onClick={() => navigateStep(-1)} title="Swipe to previous tab (Alt + Left)" aria-label="Previous tab">
              <ChevronLeft size={15} />
            </button>
            <button type="button" onClick={() => navigateStep(1)} title="Swipe to next tab (Alt + Right)" aria-label="Next tab">
              <ChevronRight size={15} />
            </button>
          </div>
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

      <main className="s3d-main">
        <div className="s3d-route-stage" key={active} data-dir={navDir}>
          {WORKSPACE_ROUTES.has(active) && (
            runtime?.operating_focus === 'stopped' ||
            (runtime?.operating_focus === 'equities_only' && active === 'commodities') ||
            (runtime?.operating_focus === 'commodities_only' && active !== 'commodities')
              ? <section className="s3d-card s3d-empty"><h2>{active} collection is disabled</h2><p>Operating mode: {runtime?.operating_focus}. Open Operations for the saved intent and worker state.</p></section>
              : <MarketWorkspace route={active} runtime={runtime} refreshTick={refreshTick} />
          )}
          {active === 'home' && <HomeStatus />}
          {active === 'operations' && <OperationsView runtime={runtime} refreshTick={refreshTick} />}
          {active === 'engine' && <EngineDashboard />}
          {active === 'project' && <ProjectGuide />}
          {active === 'research' && <ResearchDashboard />}
          {LEGACY_WORKSPACE_ROUTES.has(active) && !workspace && (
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
        </div>
      </main>

      {swipeToast && <div className="s3d-swipe-toast" role="status">{swipeToast}</div>}

      {dialog === 'filing' && selected && <Filing event={selected} demo={workspace.demo} onClose={() => setDialog(null)} />}
      {dialog === 'alert' && selected && <AlertPreview event={selected} demo={workspace.demo} onClose={() => setDialog(null)} />}
    </div>
  )
}

createRoot(document.getElementById('root')).render(<App />)
