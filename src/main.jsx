import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity, ArrowUpRight, CalendarDays, ChartNoAxesCombined, ChevronRight,
  CircleHelp, FlaskConical, LayoutDashboard, ListFilter, Menu, Radio, X, BookOpen, Building2, Sparkles,
} from 'lucide-react'
import { EventContext, EventDetail, EventFeed, Metrics, PaperTrace } from './Dashboard'
import { AlertPreview, Filing, Modal, Outcomes, Simulator } from './Workflows'
import { getJson } from './format'
import { EngineDashboard } from './Engine'
import { ThemeToggle } from './ThemeToggle'
import { ProjectGuide } from './ProjectGuide'
import { ResearchDashboard } from './Research'
import { MarketWorkspace } from './MarketWorkspace'
import './styles.css'
import './theme.css'
import './readability.css'
import './product.css'
import './intelligence.css'

const PAGES = [
  { route: 'news', label: 'Important news', icon: ListFilter, title: 'Beyond the headline.', subtitle: 'Follow real developments. Understand their financial consequences.' },
  { route: 'intelligence', label: 'Intelligence', icon: Sparkles, title: 'Understand what matters.', subtitle: 'Company exposure, economic mechanisms and conclusions the evidence can support.' },
  { route: 'memory', label: 'Historical memory', icon: BookOpen, title: 'Remember. Compare. Question.', subtitle: 'Source-backed events, financial context and observed consequences.' },
  { route: 'learning', label: 'Learning', icon: FlaskConical, title: 'Learn from what happened.', subtitle: 'Outcome tracking and experimental evidence, separate from validated predictions.' },
  { route: 'monitoring', label: 'Monitoring', icon: Activity, title: 'Follow what changes.', subtitle: 'Positions, developing catalysts and evidence that affects your thesis.' },
  { route: 'companies', label: 'Company directory', icon: Building2, title: 'Explore listed businesses', subtitle: 'A wider security directory, with knowledge that grows from sourced evidence.' },
  { route: 'research', label: 'Historical research', icon: FlaskConical, title: 'Historical financial intelligence', subtitle: 'Point-in-time financial evidence, experiments and independent verification.' },
  { route: 'engine', label: 'Engine diagnostics', icon: Activity, title: 'Engine diagnostics', subtitle: 'Source health, queues, models, operational controls and the original engine views.' },
  { route: 'imported', label: 'Imported filings', icon: ListFilter, title: 'Imported filings archive', subtitle: 'The original structured import workspace, separate from the live news ledger.' },
  { route: 'outcomes', label: 'Outcome tracker', icon: ChartNoAxesCombined, title: 'Outcome tracker', subtitle: 'Recorded market reactions across supported horizons.' },
  { route: 'simulator', label: 'Alert simulator', icon: FlaskConical, title: 'Alert simulator', subtitle: 'The original rule-based prototype, preserved for research.' },
  { route: 'project', label: 'Project guide', icon: BookOpen, title: 'Inside SignalDesk', subtitle: 'Implementation status, evidence and known limitations.' },
]
const PRIMARY = PAGES.slice(0, 5)
const SECONDARY = PAGES.filter(p => ['companies', 'research', 'engine', 'project'].includes(p.route))
const WORKSPACE_ROUTES = [...PRIMARY.map(p => p.route), 'companies']

function getRoute() {
  const raw = window.location.hash.slice(1).split('?')[0]
  const hash = ({ overview: 'news', market: 'news', screener: 'news', calendar: 'news', events: 'news' })[raw] || raw
  return PAGES.find((page) => page.route === hash)?.route ?? 'news'
}

function Brand() {
  return <a className="brand" href="#news" aria-label="SignalDesk important news">
    <span className="brand-mark"><span /><span /><span /></span>
    <strong>SignalDesk<span>.</span></strong>
  </a>
}

function Sidebar({ active, demo, open, close, onHelp }) {
  return <>
    {open && <button type="button" aria-label="Close navigation" className="mobile-scrim" onClick={close} />}
    <aside id="workspace-navigation" className={`sidebar ${open ? 'open' : ''}`}>
      <div className="sidebar-top"><Brand /><button type="button" className="button icon-button mobile-close" aria-label="Close navigation" onClick={close}><X size={18} /></button></div>
      <nav aria-label="Workspace" onClick={e => { if (e.target.closest('a')) close() }}>
        <span className="nav-caption">Workspace</span>
        {PRIMARY.map(({ route, label, icon: Icon }) => <a key={route} aria-current={active === route ? 'page' : undefined} href={`#${route}`}><Icon size={17} strokeWidth={1.8} /><span>{label}</span>{active === route && <span className="active-tick" />}</a>)}
        <details className="mp-mobile-advanced"><summary>Advanced research</summary>{SECONDARY.map(({route,label,icon:Icon}) => <a key={route} href={`#${route}`}><Icon size={17}/><span>{label}</span></a>)}</details>
      </nav>
      <div className="sidebar-bottom">
        <button type="button" className="side-help" onClick={() => { close(); onHelp() }}><CircleHelp size={17} />Methodology</button>
        <div className="workspace-status">
          <div className="workspace-icon"><Radio size={17} /></div>
          <div><strong>{demo ? 'Demo workspace' : 'Research workspace'}</strong><small>{demo ? 'Illustrative market data' : 'Imported market data'}</small></div>
          <span className="workspace-dot" />
        </div>
      </div>
    </aside>
  </>
}

function Methodology({ onClose }) {
  return <Modal title="Methodology" onClose={onClose}>
    <div className="modal-body methodology">
      <h3>Financial significance</h3><p>Assess the development in its business context: revenue, profitability, debt, cash flow, competitive exposure and uncertainty. Order size alone does not decide importance.</p>
      <h3>Historical memory</h3><p>Compare sourced earlier developments. Missing financial context and provisional market outcomes remain explicit. An observed reaction does not prove causality.</p>
      <h3>Research progress</h3><p>Bars show workflow stages, not confidence or percentage completion. Waiting, evidence gaps and failed reviews are separate from completed research.</p>
      <h3>Alerts and learning</h3><p>Supported informational hypotheses can qualify for selective Telegram delivery under your saved controls. Predictions, Level 3 alerts and trading remain disabled. Experimental results are not validated probabilities.</p>
    </div>
  </Modal>
}

function App() {
  const [active, setActive] = useState(getRoute)
  const [workspace, setWorkspace] = useState(null)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [dialog, setDialog] = useState(null)
  const [mobileNav, setMobileNav] = useState(false)
  const details = useRef(null)

  async function load() {
    setError('')
    try {
      const value = await getJson('/api/workspace')
      setWorkspace(value)


    } catch (error) {
      setError(error.message)
    }
  }

  useEffect(() => {
    load()
    function handleRoute() {
      setActive(getRoute())
      setMobileNav(false)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', handleRoute)
    return () => window.removeEventListener('hashchange', handleRoute)
  }, [])

  useEffect(() => {
    if (!mobileNav) return
    const trigger = document.activeElement
    const drawer = document.getElementById('workspace-navigation')
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    drawer.querySelector('.mobile-close')?.focus()
    function handleKey(event) {
      if (event.key === 'Escape') { setMobileNav(false); return }
      if (event.key !== 'Tab') return
      const controls = [...drawer.querySelectorAll('a[href], button:not(:disabled), summary')].filter(el => el.getClientRects().length)
      const first = controls[0], last = controls.at(-1)
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
    }
    const desktop = window.matchMedia('(min-width: 1101px)')
    const closeOnDesktop = (event) => { if (event.matches) setMobileNav(false) }
    document.addEventListener('keydown', handleKey)
    desktop.addEventListener('change', closeOnDesktop)
    return () => {
      document.body.style.overflow = previousOverflow
      document.removeEventListener('keydown', handleKey)
      desktop.removeEventListener('change', closeOnDesktop)
      if (trigger?.isConnected) trigger.focus()
    }
  }, [mobileNav])

  const page = PAGES.find((item) => item.route === active)
  const selected = workspace?.events.find((event) => event.id === selectedId) ?? workspace?.events[0]
  function selectEvent(id) {
    setSelectedId(id)
    if (window.matchMedia('(max-width: 1050px)').matches) {
      requestAnimationFrame(() => details.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }))
    }
  }

  return <div className="app-shell">
    <Sidebar active={active} demo={workspace?.demo ?? true} open={mobileNav} close={() => setMobileNav(false)} onHelp={() => setDialog('help')} />
    <div className="main-shell">
      <header className="topbar">
        <button type="button" className="button icon-button mobile-menu" aria-label="Open navigation" aria-controls="workspace-navigation" aria-expanded={mobileNav} onClick={() => setMobileNav(true)}><Menu size={19} /></button>
        <div className="topbar-brand"><Brand /></div>
        <nav className="top-nav" aria-label="Main navigation">{PRIMARY.map(({ route, label }) => <a key={route} href={`#${route}`} aria-current={active === route ? 'page' : undefined}>{label}</a>)}<details className="mp-advanced-menu"><summary>Advanced</summary><div>{SECONDARY.map(p => <a key={p.route} href={`#${p.route}`} onClick={e => e.currentTarget.closest('details').removeAttribute('open')}>{p.label}<ArrowUpRight size={13} /></a>)}</div></details></nav>
        <div className="breadcrumb"><span>Workspace</span><ChevronRight size={14} /><strong>{page.label}</strong></div>
        <div className="topbar-right">
          <span className="data-pill"><span />{workspace?.live_research ? 'Financial intelligence · Paper research' : workspace?.fixture ? 'Fictional paper fixture' : workspace?.demo === false ? 'Imported data · Paper mode' : 'Demo data'}</span>
          <span className="topbar-divider" />
          <ThemeToggle />
          <button className="button icon-button help-button" type="button" title="Methodology" aria-label="Read methodology" onClick={() => setDialog('help')}><CircleHelp size={18} /></button>
        </div>
      </header>
      <main className="main-content" key={active}>
        <div className="page-heading">
          <div><span className="eyebrow page-eyebrow">SignalDesk / Financial intelligence</span><h1>{page.title}</h1><p>{page.subtitle}</p></div>
          {workspace && <div className="heading-actions">
            <span className="date-chip"><CalendarDays size={15} />{new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' }).format(new Date(workspace.as_of))}</span>
            {active === 'market' && <a className="button primary" href="#news"><ListFilter size={16} />Explore news<ArrowUpRight size={15} /></a>}
          </div>}
        </div>

        {!workspace && !PRIMARY.some(p => p.route === active) && <div className="panel loading" role="status">
          <Activity size={22} />
          {error ? <><p>{error}</p><button type="button" className="button" onClick={load}>Try again</button></> : <p>Loading event data…</p>}
        </div>}
        {workspace && active === 'imported' && <>
          {active === 'imported' && <Metrics events={workspace.events} defaults={workspace.defaults} />}
          <div className="workspace-grid">
            <EventFeed workspace={workspace} selectedId={selected?.id} onSelect={selectEvent} explore={true} onExplore={() => { window.location.hash = 'imported' }} />
            <EventDetail event={selected} detailRef={details} onFiling={() => setDialog('filing')} />
          </div>
          {selected && <EventContext event={selected} onAlert={() => setDialog('alert')} />}
          {selected?.paper && <PaperTrace event={selected} />}
        </>}
        {WORKSPACE_ROUTES.includes(active) && <MarketWorkspace route={active} />}
        {workspace && active === 'outcomes' && <Outcomes workspace={workspace} onOpen={(id) => { setSelectedId(id); window.location.hash = 'imported' }} />}
        {workspace && active === 'simulator' && <Simulator defaults={workspace.defaults} />}
        {workspace && active === 'engine' && <EngineDashboard />}
        {workspace && active === 'project' && <ProjectGuide />}
        {workspace && active === 'research' && <ResearchDashboard />}
      </main>
    </div>
    {dialog === 'help' && <Methodology onClose={() => setDialog(null)} />}
    {dialog === 'filing' && selected && <Filing event={selected} demo={workspace.demo} onClose={() => setDialog(null)} />}
    {dialog === 'alert' && selected && <AlertPreview event={selected} demo={workspace.demo} onClose={() => setDialog(null)} />}
  </div>
}

createRoot(document.getElementById('root')).render(<App />)
