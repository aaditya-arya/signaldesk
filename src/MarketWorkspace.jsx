import { VolumeShockers } from './VolumeShockers'
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Building2, CalendarDays, Check, ChevronLeft, ChevronRight, Clock3, ExternalLink, FileText, Globe2, Layers3, Search, ShieldCheck, Sparkles, TrendingUp, X } from 'lucide-react'
import { getJson } from './format'
import { CoreSummary, LearningView, MemoryView, OperatingStatus, useSnapshot } from './CoreViews'
import { MonitoringLink, MonitoringView } from './Monitoring'
import { LiveCommandCenter, TiltCard } from './LiveCommandCenter'
import { CommoditiesView } from './CommoditiesView'
import { DriftWatchView } from './DriftWatchView'

const OperatingContext = createContext(null)

const fmt = (v, digits = 0) => v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: digits })
const human = v => (v || 'Unknown').replaceAll('_', ' ')
const when = v => v && !Number.isNaN(new Date(v).getTime()) ? new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + ' IST' : 'Time not established'
const signed = v => v == null ? '—' : `${v > 0 ? '+' : ''}${Number(v).toFixed(2)}%`
const companyLink = key => `#companies?company=${encodeURIComponent(key)}`
const color = status => /positive|material|hypothesis/.test(status) ? 'mint' : /negative|failed|flagged/.test(status) ? 'rose' : /investigat|pending|unknown|uncertain/.test(status) ? 'amber' : 'blue'

function useLive(url, interval = 10000) {
  const [data, setData] = useState(null), [error, setError] = useState(''), [received, setReceived] = useState(null)
  useEffect(() => {
    if (!url) return
    const controller = new AbortController(); let timer
    const load = async () => {
      try { const v = await getJson(url, { signal: controller.signal }); setData(v); setError(''); setReceived(new Date()) }
      catch (e) { if (e.name !== 'AbortError') setError(e.message) }
      if (!controller.signal.aborted && interval) timer = setTimeout(load, interval)
    }
    load(); return () => { controller.abort(); clearTimeout(timer) }
  }, [url, interval])
  return { data, error, received }
}

function Count({ value }) {
  const [shown, setShown] = useState(value || 0); const previous = useRef(value || 0)
  useEffect(() => {
    const from = previous.current; previous.current = value || 0
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) { setShown(value || 0); return }
    let frame, started
    const step = at => { started ??= at; const t = Math.min(1, (at - started) / 650); setShown(Math.round(from + ((value || 0) - from) * (1 - (1 - t) ** 3))); if (t < 1) frame = requestAnimationFrame(step) }
    frame = requestAnimationFrame(step); return () => cancelAnimationFrame(frame)
  }, [value])
  return <span>{fmt(shown)}</span>
}

function Badge({ value, children }) { return <span className={`mp-badge mp-${color(value || '')}`} title={value === 'critique_flagged' ? 'Automatic review found unsupported claims or financial assumptions. This is an evidence problem, not a negative stock prediction.' : undefined}>{children || human(value)}</span> }
function Empty({ title, children }) { return <div className="mp-empty"><Layers3 size={28} /><h3>{title}</h3><p>{children}</p></div> }
function Head({ eyebrow, title, children, action }) { return <div className="mp-section-head"><div><span className="mp-eyebrow">{eyebrow}</span><h2>{title}</h2>{children && <p>{children}</p>}</div>{action}</div> }

function Pipeline({ value, compact = false }) {
  if (!value?.stages) return null
  const total = Math.max(1, value.collected)
  return <section className={`mp-pipeline ${compact ? 'mp-pipeline-compact' : ''}`}>
    <Head eyebrow="From source to significance" title="Inside the research process">Actual processing counts, not a nested conversion funnel. Each bar is relative to retained source links, not percentage completion.</Head>
    <div className="mp-stage-grid">{value.stages.map((stage, i) => <a href={i < 3 ? '#news' : '#intelligence'} key={stage.key} className={`mp-stage mp-stage-${i}`}><span className="mp-stage-number">0{i + 1}<ArrowUpRight size={16} /></span><strong><Count value={stage.count} /></strong><span>{stage.label}</span><div className="mp-stage-track"><i style={{ width: `${stage.count / total * 100}%` }} /></div></a>)}</div>
    <div className="mp-pipeline-note"><span><ShieldCheck size={15} />{fmt(value.abstentions)} investigations abstained · {fmt(value.critique_flagged)} critique-flagged · {fmt(value.pending_critique)} awaiting critique. Hypotheses remain provisional.</span><span>{fmt(value.pending)} queued · {fmt(value.completed_last_hour)} completed in the last hour</span></div>
  </section>
}

function MiniLine({ points, label }) {
  if (points.length < 2) return <div className="mp-chart-wait"><Activity size={25} /><span>Waiting for a second timestamped observation</span></div>
  const values = points.map(p => p.value), lo = Math.min(...values), span = Math.max(1, Math.max(...values) - lo)
  const d = points.map((p, i) => `${i ? 'L' : 'M'} ${i / (points.length - 1) * 600} ${130 - (p.value - lo) / span * 110}`).join(' ')
  return <svg viewBox="0 0 600 150" className="mp-line" role="img" aria-label={label}><defs><linearGradient id="mp-area" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#68ddcb" stopOpacity=".4" /><stop offset="1" stopColor="#68ddcb" stopOpacity="0" /></linearGradient></defs><path d={`${d} L 600 150 L 0 150 Z`} fill="url(#mp-area)" /><path d={d} fill="none" stroke="#72decf" strokeWidth="3" vectorEffect="non-scaling-stroke" /></svg>
}

function duration(seconds) { if (seconds == null) return ''; return seconds < 60 ? `${Math.ceil(seconds)} sec` : seconds < 3600 ? `${Math.ceil(seconds / 60)} min` : `${(seconds / 3600).toFixed(1)} hr` }

function ResearchProgress({ item, expanded = false }) {
  const p = item.progress
  const runtime = useContext(OperatingContext)
  if (!p) return null
  const finished = ['routine', 'abstained', 'hypothesis', 'material', 'retained_uncertain'].includes(item.research_status)
  const paused = !finished && runtime?.controls?.research === false
  const blocked = p.state === 'failed' || /flagged|blocked|invalid/i.test(p.label)
  const routine = item.research_status === 'routine'
  const active = !finished && !paused && !blocked && p.state === 'running'
  const steps = p.steps || [], current = Math.max(0, Math.min(steps.length - 1, p.step || 0))
  return <span className={`mp-item-progress ${paused ? 'is-paused' : ''} ${blocked ? 'is-blocked' : ''} ${finished ? 'is-finished' : ''} ${active ? 'is-active' : ''}`} aria-busy={active}>
    <span className="mp-item-progress-title"><strong><i />{paused ? `Paused · ${p.label === 'Research paused' ? (p.detail || 'Research waiting') : p.label}` : p.label}</strong><span>{finished ? 'Decision recorded' : `Stage ${current + 1} of ${steps.length}`}</span></span>
    <span className="core-progress-steps" role="group" aria-label={`Research stage: ${p.label}. Workflow position, not percentage complete.`}>{steps.map((label, index) => <span key={label} className={routine && index > 0 && index < steps.length - 1 ? 'skipped' : index < current ? 'passed' : index === current ? 'current' : ''}><span className="core-step-track" /><span className="core-step-name">{label}</span></span>)}</span>
    {routine && <span className="mp-item-timing">Routine disclosure retained. Deeper research stages were not required.</span>}
    {!finished && <span className="mp-item-timing">{paused ? 'Workers are paused. No completion estimate while research is stopped.' : p.estimate ? `Estimated remaining ${duration(p.estimate.low_seconds)}–${duration(p.estimate.high_seconds)} · ${p.estimate.measured_n} measured jobs; waits may extend this` : `${p.elapsed_seconds != null ? `${duration(p.elapsed_seconds)} since research began · ` : ''}Completion time unavailable${p.retry_after_seconds > 1 ? ` · retry eligible in ${duration(p.retry_after_seconds)}` : ''}`}</span>}
    {(expanded || blocked) && <span className="core-progress-reason">{(p.blockers || []).join(' · ') || p.detail}</span>}
    {expanded && <>{p.detail && <span>{p.detail}</span>}{!finished && <small>{p.timing_note}</small>}<small>Stage bars describe processing, not financial confidence. A passed stage does not independently verify every fact.</small></>}
  </span>
}

function NewsCard({ item, onOpen, compact = false }) {
  return <button type="button" className={`mp-news-card ${compact ? 'mp-news-compact' : ''}`} onClick={() => onOpen(item)}>
    <span className={`mp-company-avatar mp-avatar-${(item.company_name || '').length % 4}`}>{(item.ticker || item.company_name || 'SD').slice(0, 2).toUpperCase()}</span>
    <span className="mp-news-copy"><span className="mp-news-top"><strong>{item.company_name}</strong><time>{when(item.published_at)}</time></span><span className="mp-news-headline">{item.headline}</span><span className="mp-news-bottom"><span>{human(item.category)}{item.ticker ? ` · ${item.ticker}` : ''}</span><Badge value={item.research_status} /></span><ResearchProgress item={item} /></span><ArrowUpRight size={17} className="mp-news-arrow" />
  </button>
}

function NewsDetail({ item: initialItem, onClose }) {
  const ref = useRef(null)
  const { data: latest, error: refreshError } = useLive(`/api/product/news?filter=all&q=${encodeURIComponent(initialItem.company_name || initialItem.headline || '')}&limit=200`)
  const item = latest?.items.find(row => row.id === initialItem.id) || initialItem
  useEffect(() => {
    const trigger = document.activeElement; ref.current?.focus({ preventScroll: true })
    const listener = e => { if (e.key === 'Escape') onClose(); if (e.key === 'Tab') { const controls = [...ref.current.querySelectorAll('a[href],button,summary')].filter(el => el.getClientRects().length); const first = controls[0], last = controls.at(-1); if (e.shiftKey && (document.activeElement === first || document.activeElement === ref.current)) { e.preventDefault(); last?.focus() } else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus() } } }
    document.addEventListener('keydown', listener); const old = document.body.style.overflow; document.body.style.overflow = 'hidden'
    return () => { document.removeEventListener('keydown', listener); document.body.style.overflow = old; trigger?.focus({ preventScroll: true }) }
  }, [onClose])
  const analysis = item.analysis, hypotheses = analysis?.reasoning?.hypotheses || [], comparisons = analysis?.historical_memory_candidates?.length ? analysis.historical_memory_candidates : (analysis?.historical_market_comparables || [])
  return createPortal(<div className="mp-detail-overlay" onClick={onClose}><aside className="mp-detail" role="dialog" aria-modal="true" aria-labelledby="news-detail-title" tabIndex={-1} ref={ref} onClick={e => e.stopPropagation()}>
    <div className="mp-detail-top"><Badge value={item.research_status} /><button type="button" className="button icon-button" onClick={onClose} aria-label="Close announcement"><X size={20} /></button></div>
    <span className="mp-eyebrow">{item.provider.toUpperCase()} · {when(item.published_at)}</span><h2 id="news-detail-title">{item.company_name}</h2><h3>{item.headline}</h3>
    <ResearchProgress item={item} expanded />
    {refreshError && <p role="status" className="core-caption">Update unavailable. Showing the retained assessment.</p>}
    {item.research_status === 'critique_flagged' && <p className="mp-critique-explanation"><strong>What “critique flagged” means:</strong> automatic review found a conclusion that the sources do not support. It is held for one bounded evidence/correction pass. If the gap remains, the narrower facts are retained and an alert is withheld. This is not a negative stock prediction.</p>}
    <div className="mp-detail-callout"><span>Fundamental significance</span><strong>{human(item.significance)}</strong><p>{item.why_it_matters || item.importance?.reason || 'The source has been retained. Financial significance has not yet been established.'}</p></div>
    <h3>What changed</h3><p>{analysis?.development?.economic_development || item.importance?.what_happened || 'The publisher disclosed the development described above. Incremental economics require review.'}</p>
    {Object.keys(item.financial_facts || {}).length > 0 && <div className="mp-financial-grid">{Object.entries(item.financial_facts || {}).map(([key, value]) => <div key={key}><span>{human(key)}</span><strong>{fmt(value, 2)} {key.endsWith('_cr') ? 'Cr' : '%'}</strong></div>)}</div>}
    {hypotheses.map((h, i) => <div className="mp-hypothesis" key={i}><Badge value={h.direction} /><h3>{h.company_name || (/^DISCOVERED_/.test(h.company_id || '') ? 'Issuer identity requires review' : h.company_id)}</h3><p>{h.mechanism}</p><h4>Counterarguments</h4><ul>{(h.counterarguments || []).map((r, j) => <li key={j}>{r}</li>)}</ul></div>)}
    {analysis?.financial_review && <div className="mp-detail-callout"><h3>Financial critique</h3><p>Automatic model review; not independent verification.</p><ul>{(analysis.financial_review.unsupported_or_overstated_claims || []).map((r,i) => <li key={i}>{r}</li>)}</ul><h4>Missing financial inputs</h4><ul>{(analysis.financial_review.missing_inputs || []).map((r,i) => <li key={i}>{r}</li>)}</ul></div>}
    {(item.risks || []).length > 0 && <><h3>Key risks</h3><ul>{(item.risks || []).map((r, i) => <li key={i}>{r}</li>)}</ul></>}
    <h3>Historical intelligence</h3>{comparisons.length ? <ul className="mp-history-list">{comparisons.map((c, i) => {
      const title = c.development?.title || c.event_id || 'Prior comparable'
      const date = c.public_at ? when(c.public_at) : ''
      const out = (c.outcomes || []).find(o => o.excess_return_pp != null && o.comparable_event_id === c.event_id && c.companies?.includes(o.company_id))
      return <li key={c.event_id || i}><strong>{title}</strong>{date ? ` · ${date}` : ''}{c.mechanism_bucket ? ` · ${human(c.mechanism_bucket)}` : ''}{c.matched_dimensions?.length ? ` · ${c.matched_dimensions.map(human).join(', ')}` : ''}{out ? ` · ${out.company_id} ${out.holding_sessions}-session ${out.excess_return_pp.toFixed(2)} pp vs ${out.benchmark} (provisional)` : ' · Return unavailable'}{c.source_url && <> · <a href={c.source_url} target="_blank" rel="noreferrer">Source</a></>}</li>
    })}</ul> : <p>{Array.isArray(analysis?.historical_memory_candidates) ? 'No sufficiently similar event in the sources searched.' : 'Historical research pending.'}</p>}
    <details className="mp-evidence"><summary><FileText size={16} />Source evidence & processing notes</summary><p>{item.description}</p>{item.fast_fact?.source_quote && <blockquote>{item.fast_fact.source_quote}</blockquote>}<p>{item.investigation_reason || item.importance?.reason}</p><p>Source collected {when(item.acquired_at)}. Listed identity: {item.security_identity?.status || 'not resolved'}.</p></details>
    <div className="mp-detail-actions"><a className="button primary" href={item.url} target="_blank" rel="noreferrer">Official source <ExternalLink size={15} /></a>{item.company_key && <a className="button" href={companyLink(item.company_key)} onClick={onClose}>Company profile <ArrowRight size={15} /></a>}<MonitoringLink company={item.company_key} catalyst={item.catalyst?.id} /></div><p className="mp-footnote">Paper research. Financial hypotheses do not establish a stock-market opportunity. Price predictions and trading are disabled.</p>
  </aside></div>, document.body)
}

function Market({ data, onOpen }) {
  const [selectedIndex, setSelectedIndex] = useState(null), [mover, setMover] = useState('gainers')
  const index = data.indices.find(q => q.id === selectedIndex) || data.indices[0]
  return <>
    <div className="mp-market-top"><section className="mp-hero">
      <span className="mp-eyebrow">Your market, with context</span><h2>Beyond the headline.<br /><span>Understand the business.</span></h2><p>Official developments, company exposure and measured consequences. One connected research workspace.</p>
      <div className="mp-hero-stats"><div><strong><Count value={data.pipeline.collected} /></strong><span>news links retained</span></div><div><strong><Count value={data.pipeline.useful_hypotheses} /></strong><span>reviewed hypotheses</span></div><a href="#news">Explore the news <ArrowRight size={17} /></a></div><div className="mp-orbit" aria-hidden="true"><i /><i /><i /><span><Activity size={32} /></span></div>
    </section><section className="mp-coverage-card"><Globe2 size={25} /><span className="mp-eyebrow">A wider field of view</span><strong><Count value={data.coverage.directory_isin_groups} /></strong><h3>supported security identities</h3><p>Directory coverage is separate from financial knowledge and the historical training cohort.</p><a href="#companies" className="mp-text-link">Find any supported company <ArrowUpRight size={16} /></a></section></div>
    <div className="mp-index-grid">{data.indices.map(q => <button type="button" key={q.id} className={`mp-index-card ${index?.id === q.id ? 'selected' : ''}`} onClick={() => setSelectedIndex(q.id)}><span>{q.ticker}<TrendingUp size={17} /></span><strong>{fmt(q.ltp, 2)}</strong><b className={q.percent_change >= 0 ? 'mp-up' : 'mp-down'}>{signed(q.percent_change)}</b><small>{when(q.quoted_at)} · {human(q.freshness)}</small></button>)}{!data.indices.length && <Empty title="Market quotes unavailable">{data.market_status.reason || 'No successful supported index quote has been acquired.'}</Empty>}</div>
    <div className="mp-market-mid"><section className="mp-card mp-market-chart"><Head eyebrow="Timestamped provider observations" title={index ? index.ticker : 'Market observations'} action={<Badge value="blue">SmartAPI</Badge>} />
      <div className="mp-chart-value"><strong>{fmt(index?.ltp, 2)}</strong><span className={index?.percent_change >= 0 ? 'mp-up' : 'mp-down'}>{signed(index?.percent_change)} vs previous close</span></div><MiniLine points={data.quote_samples[index?.id] || []} label={`${index?.ticker || 'Index'} actual quote observations`} /><p className="mp-footnote">Only acquired, timestamped points are plotted. {when(index?.quoted_at)} · provider quote, not a claim of live exchange latency.</p></section>
      <section className="mp-card mp-sector-card"><Head eyebrow="Sector lenses" title="How sectors compare" /><div className="mp-sector-list">{data.sectors.map(q => <div key={q.id}><span>{q.ticker.replace('Nifty ', '')}</span><div className="mp-sector-track"><i className={q.percent_change >= 0 ? 'positive' : 'negative'} style={{ width: `${Math.min(100, Math.abs(q.percent_change || 0) / Math.max(1, ...data.sectors.map(s => Math.abs(s.percent_change || 0))) * 100)}%` }} /></div><strong className={q.percent_change >= 0 ? 'mp-up' : 'mp-down'}>{signed(q.percent_change)}</strong></div>)}</div><p className="mp-footnote">Supported sector-index quotes. Each observation retains its own provider timestamp.</p></section></div>
    <Pipeline value={data.pipeline} compact />
    <div className="mp-market-bottom"><section className="mp-card"><Head eyebrow="Developments worth investigating" title="Stocks in the news" action={<a className="mp-text-link" href="#news">All news <ArrowRight size={15} /></a>} /><div className="mp-news-list">{data.news.map(item => <NewsCard key={item.id} item={item} onOpen={onOpen} compact />)}{!data.news.length && <Empty title="No reviewed developments yet">Collected sources and routine filings remain searchable in Stocks in News.</Empty>}</div></section>
      <section className="mp-card"><Head eyebrow="Price movement ≠ explanation" title="Monitored movers" /><div className="mp-tabs">{[['gainers', 'Gainers'], ['losers', 'Losers'], ['volume_shockers', 'Volume']].map(([id, label]) => <button key={id} type="button" aria-pressed={mover === id} onClick={() => setMover(id)}>{label}</button>)}</div><div className="mp-movers">{data[mover].map(q => <a key={q.id} href={q.company_key ? companyLink(q.company_key) : '#screener'}><span><strong>{q.ticker}</strong><small>{when(q.quoted_at)}</small></span><span className={q.percent_change >= 0 ? 'mp-up' : 'mp-down'}>{signed(q.percent_change)}<strong>{fmt(q.ltp, 2)}</strong></span></a>)}{!data[mover].length && <Empty title="No supported observations">{mover === 'volume_shockers' ? 'A valid historical volume baseline is required. Raw traded volume is not an unusual-volume signal.' : 'No successful quotes for this subset yet.'}</Empty>}</div><p className="mp-footnote">{fmt(data.coverage.quoted_equities)} quoted equities in a rotating subset. These are not full-market rankings or attributed news effects.</p></section></div>
  </>
}

function News({ onOpen, initial = 'important' }) {
  const [filter, setFilter] = useState(initial), [query, setQuery] = useState(''), [offset, setOffset] = useState(0)
  const { data, error } = useLive(`/api/product/news?filter=${filter}&q=${encodeURIComponent(query)}&limit=24&offset=${offset}`)
  return <section className="mp-card core-news-panel" id="news-ledger"><Head eyebrow="Developments → evidence → financial significance" title="Your news & research feed"><span>Open a development to inspect financial reasoning, sources and the next research step.</span></Head>
    <div className="mp-toolbar"><div className="mp-tabs">{[['important', 'Priority news'], ['investigating', 'Investigating'], ['hypotheses', 'Reviewed'], ['positive', 'Positive'], ['negative', 'Negative'], ['policy', 'Policy'], ['all', 'All news'], ['routine', 'Routine']].map(([id, name]) => <button key={id} type="button" aria-pressed={filter === id} onClick={() => { setFilter(id); setOffset(0) }}>{name}</button>)}</div><label className="mp-search"><Search size={18} /><input aria-label="Search retained news" placeholder="Search company, ticker or development" value={query} onChange={e => { setQuery(e.target.value); setOffset(0) }} /></label></div>
    <p className="core-caption">Viewing: {human(filter)} · stage bars show processing, not prediction confidence.</p>
    {!data && !error && <p role="status">Loading developments…</p>}
    {error && <p role="alert" className="mp-error">{error}</p>}<div className="mp-news-list">{data?.items.map(item => <NewsCard item={item} key={item.id} onOpen={onOpen} />)}</div>{data && !data.items.length && <Empty title="No developments match">Try All news or another company. Missing evidence is kept separate from a negative conclusion.</Empty>}<div className="mp-pagination"><span>{fmt(data?.total || 0)} matching source links</span><button type="button" className="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 24))}><ChevronLeft size={16} />Previous</button><button type="button" className="button" disabled={!data || offset + 24 >= data.total} onClick={() => setOffset(offset + 24)}>Next<ChevronRight size={16} /></button></div>
  </section>
}

function CorporateCalendar() {
  const [day, setDay] = useState(''), [query, setQuery] = useState(''), [kind, setKind] = useState('all')
  const { data } = useLive('/api/product/calendar'+(day ? `?start=${day}&end=${day}` : ''))
  const items = (data?.items || []).filter(e => (kind === 'all' || e.kind.includes(kind)) && `${e.name} ${e.ticker}`.toLowerCase().includes(query.toLowerCase()))
  return <section className="mp-card"><Head eyebrow="Official schedules, without an LLM" title="Corporate calendar">Meeting dates, ex-dates, record dates and payment dates have different meanings. A proposed dividend is not a declared dividend.</Head><div className="mp-toolbar"><div className="mp-tabs">{['all', 'dividend', 'results', 'bonus', 'rights', 'split'].map(k => <button type="button" key={k} aria-pressed={kind === k} onClick={() => setKind(k)}>{k === 'all' ? 'All events' : human(k)}</button>)}</div><div className="mp-calendar-filters"><input type="date" aria-label="Calendar date" value={day} onChange={e => setDay(e.target.value)} /><label className="mp-search"><Search size={17} /><input aria-label="Filter calendar companies" placeholder="Filter company" value={query} onChange={e => setQuery(e.target.value)} /></label>{day && <button className="button" type="button" onClick={() => setDay('')}>All upcoming</button>}</div></div><div className="mp-calendar-list">{items.map(e => <article key={e.id} className="mp-calendar-event"><div className="mp-date-tile"><strong>{e.event_date.slice(8)}</strong><span>{new Date(e.event_date+'T12:00:00').toLocaleString('en-IN', { month: 'short' })}</span></div><div><a href={companyLink(e.company_key)}><h3>{e.name}</h3></a><p>{e.purpose}</p><small>{e.date_type.replaceAll('_', ' ')}{e.record_date ? ` · Record date ${e.record_date}` : ''}{e.payment_date ? ` · Payment ${e.payment_date}` : ''}</small></div><Badge value="blue">{human(e.kind)}</Badge><a href={e.source_url} target="_blank" rel="noreferrer" className="button icon-button" aria-label={`Official source for ${e.name}`}><ExternalLink size={17} /></a></article>)}</div>{!items.length && <Empty title="No acquired event in this selection">Coverage depends on successful official-source acquisition. This calendar does not invent missing dividends, IPOs or results dates.</Empty>}<p className="mp-footnote">Dates are publisher assertions. IPOs, payment-date coverage and complete BSE calendars are not yet connected.</p></section>
}

function CompanyProfile({ id, onOpen }) {
  const { data, error } = useLive(`/api/product/companies/${encodeURIComponent(id)}`, 15000), [tab, setTab] = useState('overview')
  if (!data) return <Empty title={error || 'Opening company profile'}>Reading retained identity, news and source-backed research.</Empty>
  const c = data.company, facts = data.financials.slice(0, 8)
  return <><section className="mp-company-hero"><div className="mp-company-avatar">{c.ticker.slice(0, 2)}</div><div><span className="mp-eyebrow">Supported equity · {c.exchange}</span><h2>{c.name}</h2><p>{data.listings.map(r => `${r.exchange}: ${r.ticker}`).join(' · ')} · ISIN {c.isin}</p></div><a className="button" href="#companies">All companies <ArrowRight size={16} /></a></section><div className="mp-tabs mp-profile-tabs">{['overview', 'news', 'financials', 'events'].map(t => <button key={t} type="button" aria-pressed={tab === t} onClick={() => setTab(t)}>{human(t)}</button>)}</div>
    {(tab === 'overview' || tab === 'financials') && <div className="mp-profile-grid"><section className="mp-card"><Head eyebrow="Sourced business context" title="Business & financials" /><p>{data.business_description || 'A detailed business profile has not yet been acquired. The security identity and its news can still be explored.'}</p><div className="mp-financial-grid">{facts.map(f => <div key={f.id}><span>{human(f.metric)}</span><strong>{fmt(f.value, 2)} <small>{f.unit === 'INR_crore' ? 'Cr' : f.unit}</small></strong><small>{f.period_end} · {f.basis || 'Scope unknown'}</small><a href={f.source_url} target="_blank" rel="noreferrer">Source <ExternalLink size={12} /></a></div>)}</div>{!facts.length && <p className="mp-footnote">Revenue, margins, debt and cash flow remain unavailable.</p>}<p className="mp-footnote">{data.financial_status}</p></section><section className="mp-card"><Head eyebrow="Knowledge grows with evidence" title="Company intelligence" /><dl className="mp-profile-counts"><div><dt>Recent source links</dt><dd>{data.news.length}</dd></div><div><dt>Retained business claims</dt><dd>{data.business_claims.length}</dd></div><div><dt>Upcoming schedule entries</dt><dd>{data.events.length}</dd></div><div><dt>Sourced competitor claims</dt><dd>{data.competitors.length}</dd></div></dl><p className="mp-footnote">A directory entry does not establish complete financial knowledge or verified market-reaction history.</p><details className="mp-evidence"><summary>Security identity & coverage</summary>{data.listings.map(r => <p key={r.id}>{r.exchange}: {r.ticker} · Token {r.token || 'unmapped'} · {human(r.listing_status)}<br /><a href={r.source_url} target="_blank" rel="noreferrer">Official identity source</a></p>)}</details></section></div>}
    {(tab === 'overview' || tab === 'news') && <section className="mp-card"><Head eyebrow="The company in context" title="Recent developments" action={<MonitoringLink company={c.isin} />} />{data.news.map(e => <NewsCard key={e.id} item={e} onOpen={onOpen} />)}{!data.news.length && <Empty title="No retained news matched yet">Discovery is independent of whether this company belongs to the historical learning cohort.</Empty>}</section>}
    {tab === 'events' && <section className="mp-card"><Head eyebrow="Scheduled developments" title="Upcoming company events" />{data.events.map(e => <article className="mp-calendar-event" key={e.id}><CalendarDays /><div><h3>{e.event_date} · {human(e.kind)}</h3><p>{e.purpose}</p></div><a href={e.source_url} target="_blank" rel="noreferrer">Source</a></article>)}{!data.events.length && <Empty title="No acquired upcoming events">This is a coverage gap, not proof that the company has no scheduled events.</Empty>}</section>}
  </>
}

function Companies({ onOpen }) {
  const [query, setQuery] = useState(''), [offset, setOffset] = useState(0), [id, setId] = useState(() => new URLSearchParams(location.hash.split('?')[1]).get('company'))
  useEffect(() => { const update = () => setId(new URLSearchParams(location.hash.split('?')[1]).get('company')); window.addEventListener('hashchange', update); return () => window.removeEventListener('hashchange', update) }, [])
  const { data } = useLive(`/api/product/companies?q=${encodeURIComponent(query)}&offset=${offset}`, 30000)
  if (id) return <CompanyProfile key={id} id={id} onOpen={onOpen} />
  return <section className="mp-card"><Head eyebrow="Beyond the original research universe" title="Find your company">Search official company names, symbols or ISINs. Dual listings are grouped by current ISIN; historical renames and demergers require separate evidence.</Head><label className="mp-search mp-company-search"><Search size={22} /><input autoComplete="off" aria-label="Search company directory" placeholder="Try Tata Motors, Swiggy, MIDHANI, Reliance…" value={query} onChange={e => { setQuery(e.target.value); setOffset(0) }} /><span>{fmt(data?.total || 0)} matches</span></label><div className="mp-company-grid">{data?.items.map(c => <a className="mp-company-tile" key={c.isin} href={companyLink(c.isin)}><div className="mp-company-avatar">{c.ticker.slice(0, 2)}</div><div><strong>{c.name}</strong><span>{c.listings.map(r => `${r.exchange}: ${r.ticker}`).join(' · ')}</span><small>{c.segment === 'SME' ? 'SME equity' : 'Official equity identity'} · {c.isin}</small></div><ArrowUpRight size={18} /></a>)}</div>{data && !data.items.length && <Empty title="No supported security matched">Try the current company name or ISIN. Unsupported aliases, untraded BSE securities and historical identities may be absent.</Empty>}<div className="mp-pagination"><span>Identity coverage does not imply complete financial coverage.</span><button className="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 30))}>Previous</button><button className="button" disabled={!data || offset + 30 >= data.total} onClick={() => setOffset(offset + 30)}>Next</button></div></section>
}

function Intelligence({ data, onOpen }) {
  const [view, setView] = useState('hypotheses')
  const { data: research } = useLive(`/api/product/news?filter=${({hypotheses:'hypotheses',abstentions:'abstentions',critique:'critique',queued:'investigating'})[view]}&limit=100`)
  const rows = (research?.items || []).filter(e => view === 'hypotheses' ? e.useful_hypothesis : view === 'abstentions' ? e.abstained : view === 'critique' ? ['pending_critique','critique_flagged'].includes(e.research_status) : e.research_status === 'investigating')
  return <><Pipeline value={data.pipeline} /><div className="mp-intelligence-grid"><div className="mp-latency-card"><Clock3 /><span>Observed investigation latency</span><strong>{data.pipeline.latency.deep.median_seconds == null ? 'Unmeasured' : `${fmt(data.pipeline.latency.deep.median_seconds)} sec`}</strong><p>Median · {data.pipeline.latency.deep.measured_n} completed jobs. P95 {fmt(data.pipeline.latency.deep.p95_seconds)} sec.</p></div><div className="mp-latency-card mp-lavender"><Layers3 /><span>Waiting for the next step</span><strong><Count value={data.pipeline.pending} /></strong><p>Oldest queued item: {fmt(data.pipeline.oldest_queue_seconds / 3600, 1)} hours. Provider limits and missing evidence remain blockers.</p></div><div className="mp-latency-card mp-peach"><ShieldCheck /><span>Historical learner</span><strong>Not validated</strong><p>Original 35/40-event studies retained. Hypotheses, abstentions and verified learning labels remain distinct.</p><a href="#research">Open advanced research <ArrowUpRight size={15} /></a></div></div>
    <section className="mp-card"><Head eyebrow="Understanding, with counterarguments" title="Economic intelligence" /><div className="mp-tabs">{[['hypotheses', 'Provisional hypotheses'], ['abstentions', 'Abstained'], ['critique', 'Critique / missing inputs'], ['queued', 'Investigating']].map(([id, title]) => <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>{title}</button>)}</div>{rows.map(e => <NewsCard key={e.id} item={e} onOpen={onOpen} />)}{!rows.length && <Empty title="No completed result in this view">A completed document check is not a completed financial conclusion. Unsupported cases stay visible without invented confidence.</Empty>}</section></>
}

function Screener({ data, onOpen }) {
  const [screen, setScreen] = useState('orders')
  const options = [['orders', 'Major orders', FileText], ['positive', 'Positive catalysts', TrendingUp], ['negative', 'Negative catalysts', ArrowDownRight], ['policy', 'Policy exposure', Globe2], ['activity', 'Price activity', Activity], ['volume', 'Unusual volume', Layers3]]
  const { data: matches } = useLive(`/api/product/news?filter=${['activity', 'volume'].includes(screen) ? 'all' : screen}&limit=100`)
  return <><div className="mp-screen-grid">{options.map(([id, name, Icon]) => <button key={id} type="button" aria-pressed={screen === id} className="mp-screen-card" onClick={() => setScreen(id)}><Icon size={24} /><strong>{name}</strong><span>{id === 'volume' ? 'Requires a valid baseline' : 'Explore available evidence'}<ArrowRight size={15} /></span></button>)}</div><section className="mp-card"><Head eyebrow="Research discovery, not trade signals" title={options.find(o => o[0] === screen)[1]} />{screen === 'activity' ? <><div className="mp-movers">{[...data.gainers, ...data.losers].filter((q, i, rows) => rows.findIndex(r => r.id === q.id) === i).map(q => <a key={q.id} href={companyLink(q.company_key)}><span><strong>{q.ticker}</strong><small>{when(q.quoted_at)} · News relationship unverified</small></span><strong className={q.percent_change >= 0 ? 'mp-up' : 'mp-down'}>{signed(q.percent_change)}</strong></a>)}</div><p className="mp-footnote">Price activity is an investigation lead. Nearby news is not proof of causality. No candlestick-pattern prediction is used.</p></> : screen === 'volume' ? <Empty title="Volume baseline coverage pending">Current traded volume alone cannot establish an abnormal increase. Comparable prior-session volume and corporate-action checks are needed before ranking.</Empty> : <>{matches?.items.map(e => <NewsCard item={e} key={e.id} onOpen={onOpen} />)}{matches && !matches.items.length && <Empty title="No acquired match yet">Unknown significance does not become positive or negative sentiment automatically.</Empty>}</>}</section></>
}

function CleanNewsFeed({ onOpen, initial = 'important' }) {
  const mapInit = ({ priority: 'important', reviewed: 'hypotheses', investigating: 'investigating', all: 'all' })[initial] || initial
  const [filter, setFilter] = useState(mapInit), [query, setQuery] = useState(''), [offset, setOffset] = useState(0)
  const { data, error } = useLive(`/api/product/news?filter=${filter}&q=${encodeURIComponent(query)}&limit=24&offset=${offset}`, 15000)
  const tabs = [
    ['important', 'Priority'],
    ['hypotheses', 'Reviewed'],
    ['investigating', 'Investigating'],
    ['all', 'All news'],
  ]
  return (
    <section className="s3d-news-page" id="news-ledger">
      <div className="s3d-toolbar">
        <div className="s3d-pills" role="group" aria-label="News filter">
          {tabs.map(([id, name]) => (
            <button key={id} type="button" aria-pressed={filter === id} onClick={() => { setFilter(id); setOffset(0) }}>{name}</button>
          ))}
        </div>
        <label className="s3d-search-box">
          <Search size={16} />
          <input aria-label="Search retained news" placeholder="Search company or ticker…" value={query} onChange={e => { setQuery(e.target.value); setOffset(0) }} />
        </label>
      </div>
      {!data && !error && <div className="s3d-empty"><Activity size={22} /><p>Loading developments…</p></div>}
      {error && <p role="alert" className="mp-error">{error}</p>}
      <div key={`${filter}-${offset}`} className="s3d-clean-list s3d-route-stage" data-dir="pop">
        {data?.items.map(item => (
          <TiltCard key={item.id} className="s3d-clean-row" onClick={() => onOpen(item)}>
            <span className="s3d-avatar">{(item.ticker || item.company_name || 'SD').slice(0, 2).toUpperCase()}</span>
            <div className="s3d-clean-row-body">
              <div className="s3d-clean-row-top">
                <strong>{item.company_name}</strong>
                {item.ticker && <span className="s3d-pill-muted">{item.ticker}</span>}
                <time>{when(item.published_at)}</time>
              </div>
              <p>{item.headline}</p>
            </div>
            <span className={`s3d-status st-${/positive|material|hypothesis/.test(item.research_status) ? 'good' : /flagged|failed|negative/.test(item.research_status) ? 'warn' : 'info'}`}>
              {human(item.research_status)}
            </span>
            <ArrowUpRight size={16} className="s3d-arrow" />
          </TiltCard>
        ))}
      </div>
      {data && !data.items.length && <div className="s3d-empty"><Layers3 size={24} /><p>No developments match this view.</p></div>}
      <div className="mp-pagination">
        <span>{fmt(data?.total || 0)} matching developments</span>
        <button type="button" className="s3d-ghost-btn" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 24))}><ChevronLeft size={15} />Previous</button>
        <button type="button" className="s3d-ghost-btn" disabled={!data || offset + 24 >= data.total} onClick={() => setOffset(offset + 24)}>Next<ChevronRight size={15} /></button>
      </div>
    </section>
  )
}

function CombinedMemory({ runtime }) {
  const [tab, setTab] = useState('memory')
  return (
    <div>
      <div className="s3d-pills s3d-sub-switch" role="group" aria-label="Memory and learning">
        <button type="button" aria-pressed={tab === 'memory'} onClick={() => setTab('memory')}>Historical memory</button>
        <button type="button" aria-pressed={tab === 'learning'} onClick={() => setTab('learning')}>Learning loop</button>
      </div>
      {tab === 'memory' ? <MemoryView /> : <LearningView runtime={runtime} />}
    </div>
  )
}

export function MarketWorkspace({ route, runtime = null, refreshTick = 0 }) {
  const needsPipeline = route === 'live' || route === 'intelligence'
  const { data, error } = useLive(needsPipeline ? `/api/product/pipeline${refreshTick ? `?t=${refreshTick}` : ''}` : '', 20000)
  const { data: topNews } = useLive(route === 'live' ? `/api/product/news?filter=important&limit=6${refreshTick ? `&t=${refreshTick}` : ''}` : '', 25000)
  const { data: stocksInFocus } = useLive(route === 'live' ? `/api/product/stocks-in-focus${refreshTick ? `?t=${refreshTick}` : ''}` : '', 20000)
  const [selected, setSelected] = useState(null)
  const [newsFilter, setNewsFilter] = useState('important')
  useEffect(() => { setSelected(null) }, [route])
  const close = useCallback(() => setSelected(null), [])

  const goNews = useCallback(filterKey => {
    const mapped = ({ priority: 'important', reviewed: 'hypotheses', investigating: 'investigating', all: 'all' })[filterKey] || 'important'
    setNewsFilter(mapped)
    window.location.hash = 'news'
  }, [])

  if (!data && needsPipeline) {
    return (
      <section className="s3d-card s3d-empty">
        <Activity size={28} />
        <h2>{error ? 'SignalDesk is not connected' : 'Connecting live telemetry…'}</h2>
        <p>{error ? 'Ensure the SignalDesk backend is running on port 3000.' : 'Loading live pipeline metrics and news ledger.'}</p>
      </section>
    )
  }

  return (
    <OperatingContext.Provider value={runtime}>
      <div className="mp-workspace">
        {route === 'live' && (
          <LiveCommandCenter
            pipeline={data?.pipeline}
            runtime={runtime}
            recentNews={topNews?.items || []}
            stocksInFocus={stocksInFocus}
            onOpenNews={setSelected}
            onGoNews={goNews}
          />
        )}
        {route === 'news' && <CleanNewsFeed key={newsFilter} initial={newsFilter} onOpen={setSelected} />}
        {route === 'volume-shockers' && <VolumeShockers />}
        {route === 'driftwatch' && <DriftWatchView refreshTick={refreshTick} />}
        {route === 'commodities' && <CommoditiesView refreshTick={refreshTick} />}
        {route === 'companies' && <Companies onOpen={setSelected} />}
        {route === 'intelligence' && data && <Intelligence data={data} onOpen={setSelected} />}
        {route === 'memory' && <CombinedMemory runtime={runtime} />}
        {route === 'learning' && <LearningView runtime={runtime} />}
        {route === 'monitoring' && <MonitoringView query={new URLSearchParams(window.location.hash.split('?')[1] || '')} />}
        {selected && <NewsDetail item={selected} onClose={close} />}
      </div>
    </OperatingContext.Provider>
  )
}
