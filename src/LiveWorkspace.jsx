import { useEffect, useRef, useState } from 'react'
import { Activity, ArrowDown, ArrowUpRight, Bell, Check, ChevronLeft, ChevronRight, Clock3, FileText, Layers3, Search, ShieldCheck, SlidersHorizontal, X } from 'lucide-react'
import { getJson, number } from './format'

const label = value => (value || 'pending').replaceAll('_', ' ')
const date = value => value && !Number.isNaN(new Date(value).getTime()) ? new Date(value).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' }) : 'Unknown'
const tone = value => /failed|error|unknown/.test(value) ? 'rose' : /quarantined|pending|deferred|retry/.test(value) ? 'amber' : /completed|ready|sent|acquired/.test(value) ? 'mint' : /running|investigate/.test(value) ? 'blue' : 'neutral'
const stages = { fast: 'Official document checks', deep: 'Economic investigations', historical_document: 'Historical documents' }

function NaturalGasStorage({ data }) {
  const report = data?.latest_release
  const next = data?.next_release
  if (!data) return null
  const signed = value => (value > 0 ? '+' : '') + number(value)
  return <section className="panel sd-section">
    <div className="sd-section-title"><div><h2>US natural gas storage</h2>
      {report && <p>Week ending {report.week_ending} · Released {date(report.released_at)} IST</p>}
    </div><Activity size={21} aria-hidden="true" /></div>
    {data.source_status === 'unavailable' && <p role="status">EIA refresh failed. The last retained report is shown below.</p>}
    {report ? <div className="sd-source-grid">
      <div><strong>Weekly change</strong><p>{signed(report.net_change_bcf)} Bcf · {number(report.working_gas_bcf)} Bcf in storage</p></div>
      <div><strong>Seasonal context</strong><p>{signed(report.surplus_to_five_year_average_bcf)} Bcf versus the five-year average</p></div>
      <div><strong>Storage surprise</strong><p>{report.surprise.surprise_bcf != null
        ? `${signed(report.surprise.surprise_bcf)} Bcf · ${label(report.surprise.inventory_signal)}`
        : 'Pre-release market consensus unavailable'}</p></div>
      <div><strong>Next EIA release</strong><p>{next?.scheduled_at ? `${date(next.scheduled_at)} IST` : next?.date_eastern ? `${next.date_eastern} · time pending` : 'Schedule pending'}</p></div>
    </div> : <p>Awaiting the first official EIA report.</p>}
    {report && <p><a href={report.source_url} target="_blank" rel="noreferrer">Official EIA data</a>{next?.source_url && <> · <a href={next.source_url} target="_blank" rel="noreferrer">Release schedule</a></>}</p>}
  </section>
}

function CommodityContext({ context, market, reviews }) {
  if (!context || !Object.keys(context).length) return null
  const signed = value => `${value > 0 ? '+' : ''}${number(value)}`
  const oil = context.crude_oil
  const forecast = context.upcoming_gas_forecast
  const weather = Object.values(context.weather).filter(Boolean)
  const macro = Object.entries(context.macro)
  const positioning = Object.entries(context.positioning)
  const outcomes = Object.values(market || {}).flat()
  return <section className="panel sd-section" id="commodity-intelligence">
    <div className="sd-section-title"><div><h2>Commodity intelligence</h2><p>Inventory, weather, macro and positioning evidence</p></div></div>
    <div className="sd-source-grid">
      {oil && <div><strong>US crude inventories</strong>
        <p>{signed(oil.net_change_million_bbl)} million barrels · {number(oil.stock_million_bbl)} million held</p>
        <small>Week ending {oil.week_ending}</small>
      </div>}
      {weather.map(run => <div key={run.model}><strong>{run.model === 'gfs_global' ? 'NOAA GFS' : 'ECMWF IFS'} forecast revision</strong>
        <p>Heating {signed(run.hdd.change)} HDD · Cooling {signed(run.cdd.change)} CDD</p>
        <small>{run.common_dates[0]} to {run.common_dates.at(-1)} UTC · <a href={run.latest_source} target="_blank" rel="noreferrer">Open-Meteo run</a></small>
      </div>)}
      {forecast && <div><strong>Pre-release natural gas forecast</strong>
        <p>{signed(forecast.expected_net_change_bcf)} Bcf · {forecast.forecast_provider} individual estimate</p>
        <small>Week ending {forecast.week_ending}</small>
      </div>}
      {Object.values(context.gas_flows || {}).filter(Boolean).map(x => <div key={x.name}><strong>{x.name}</strong>
        <p>{number(x.value)} {x.unit} · {x.period}</p><small><a href={x.source_url} target="_blank" rel="noreferrer">EIA monthly data</a></small>
      </div>)}
      {macro.map(([key, item]) => <div key={key}><strong>{item.name}</strong>
        <p>{number(item.value)} {item.unit} · {item.period}</p>
        <small>{item.change != null && `${signed(item.change)} over five observations · `}<a href={item.source_url} target="_blank" rel="noreferrer">FRED</a></small>
      </div>)}
    </div>
    {context.calendar.length > 0 && <details className="sd-diagnostics"><summary>Upcoming releases</summary>
      <ul>{context.calendar.map(item => <li key={item.label + item.date_eastern}>
        {item.label} · {item.scheduled_at ? `${date(item.scheduled_at)} IST` : `${item.date_eastern} · time pending`}
      </li>)}</ul>
    </details>}
    {positioning.length > 0 && <details className="sd-diagnostics"><summary>CFTC futures positioning</summary>
      <ul>{positioning.map(([asset, item]) => <li key={asset}>{label(asset)} · {signed(item.net_contracts)} managed-money net contracts as of {item.positions_as_of}</li>)}</ul>
    </details>}
    {outcomes.length > 0 && <details className="sd-diagnostics"><summary>Observed MCX reactions</summary>
      <ul>{outcomes.map(item => <li key={item.contract.symbol + item.release_at}>{item.contract.symbol} · {date(item.release_at)} IST · {signed(item.return_pct)}% over 30 minutes</li>)}</ul>
    </details>}
    <details className="sd-diagnostics"><summary>Telegram importance and source status</summary>
      <ul>{(reviews || []).map(item => <li key={item.asset + item.key}>
        <strong>{item.title}</strong> · {label(item.importance)}{!item.fresh && ' · historical'}
        <p>{item.facts} {item.explanation}</p>
      </li>)}</ul>
      {Object.entries(context.sources).filter(([, source]) => source.error).map(([name, source]) =>
        <p key={name}>{label(name)} · {source.error}</p>)}
    </details>
  </section>
}

function TelegramPreview({ html }) {
  const render = (node, key) => {
    if (node.nodeType === 3) return node.textContent
    const children = [...node.childNodes].map((child, i) => render(child, `${key}-${i}`))
    if (node.tagName === 'B') return <strong key={key}>{children}</strong>
    if (node.tagName === 'I') return <em key={key}>{children}</em>
    if (node.tagName === 'A' && node.getAttribute('href')?.startsWith('https://')) return <a key={key} href={node.getAttribute('href')} target="_blank" rel="noreferrer">{children}</a>
    return <span key={key}>{children}</span>
  }
  const doc = new DOMParser().parseFromString(html || '', 'text/html')
  return <div className="sd-message-text" style={{ whiteSpace: 'pre-wrap' }}>{[...doc.body.childNodes].map((node, i) => render(node, i))}</div>
}
const groups = [
  { name: 'Source facts extracted', states: ['official_news_ready'], color: '#279b83' },
  { name: 'Awaiting document checks', states: ['investigate'], color: '#5689e6' },
  { name: 'Retained for research', states: ['retained_no_fast_alert', 'retained_historical_not_live'], color: '#9473dc' },
  { name: 'Needs relevance review', states: ['deferred_relevance_uncertain'], color: '#c08b30' },
  { name: 'Administrative', states: ['filtered_administrative'], color: '#8795a8' },
  { name: 'Publication quarantined', states: ['quarantined_publication'], color: '#d87899' },
]

function scrollTo(id) {
  document.getElementById(id)?.scrollIntoView({ block: 'start', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
}

function Count({ value }) {
  const [display, setDisplay] = useState(value)
  const previous = useRef(value)
  useEffect(() => {
    const start = previous.current
    previous.current = value
    if (start === value || window.matchMedia('(prefers-reduced-motion: reduce)').matches) { setDisplay(value); return }
    let frame, began
    const update = now => {
      began ??= now
      const progress = Math.min(1, (now - began) / 650)
      setDisplay(Math.round(start + (value - start) * (1 - (1 - progress) ** 3)))
      if (progress < 1) frame = requestAnimationFrame(update)
    }
    frame = requestAnimationFrame(update)
    return () => cancelAnimationFrame(frame)
  }, [value])
  return <span aria-label={number(value)}><span aria-hidden="true">{number(display)}</span></span>
}

function Pill({ value, children }) {
  return <span className={`sd-pill sd-${tone(value)}`}>{children || label(value)}</span>
}

function NewsChart({ counts, onSelect, selected }) {
  const states = counts.news_states
  const rows = groups.map(g => ({ ...g, count: g.states.reduce((sum, key) => sum + (states[key] || 0), 0) }))
  const other = Object.entries(states).filter(([state]) => !groups.some(g => g.states.includes(state)))
  if (other.length) rows.push({ name: 'Other retained states', count: other.reduce((sum, [, n]) => sum + n, 0), states: other.map(([state]) => state), color: '#718b91' })
  const total = rows.reduce((sum, row) => sum + row.count, 0)
  let offset = 0
  return <section className="sd-chart-card sd-reveal" aria-labelledby="news-chart-title">
    <div className="sd-section-title"><div><span className="sd-eyebrow">Collection → disposition</span><h3 id="news-chart-title">Where the news stands</h3></div><FileText size={20} aria-hidden="true" /></div>
    <div className="sd-news-chart">
      <div className="sd-donut"><svg viewBox="0 0 180 180" role="img" aria-label={total ? rows.map(r => `${r.name}: ${r.count}`).join('. ') : 'No news collected yet'}>
        <circle cx="90" cy="90" r="68" fill="none" stroke="var(--line)" strokeWidth="18" />
        {total > 0 && rows.filter(r => r.count).map(row => {
          const share = row.count / total * 100, current = offset
          offset += share
          return <circle key={row.name} cx="90" cy="90" r="68" fill="none" stroke={row.color} strokeWidth="18" pathLength="100" strokeDasharray={`${share} ${100 - share}`} strokeDashoffset={-current} transform="rotate(-90 90 90)" />
        })}</svg><div className="sd-donut-label"><strong><Count value={total} /></strong><span>source links</span></div></div>
      <div className="sd-chart-legend">{rows.map(row => <button key={row.name} type="button" aria-pressed={selected === row.name} onClick={() => onSelect(row)}><span className="sd-color-dot" style={{ background: row.color }} /><span>{row.name}</span><strong>{number(row.count)}</strong><ChevronRight size={15} aria-hidden="true" /></button>)}</div>
    </div><p className="sd-chart-note">Complete ledger counts. Select a category to filter recent news. Retained links are not verified economic events.</p>
  </section>
}

function QueueChart({ jobs, onSelect }) {
  const rows = Object.entries(jobs.reduce((acc, row) => { acc[row.stage] ??= {}; acc[row.stage][row.state] = (acc[row.stage][row.state] || 0) + row.n; return acc }, {}))
  const colors = { completed: '#279b83', pending: '#c08b30', running: '#5689e6', failed: '#d87899' }
  return <section className="sd-chart-card sd-reveal" aria-labelledby="queue-chart-title">
    <div className="sd-section-title"><div><span className="sd-eyebrow">Persistent work queue</span><h3 id="queue-chart-title">Research queues</h3></div><Layers3 size={20} aria-hidden="true" /></div>
    <div className="sd-queue-chart">{rows.map(([stage, states]) => {
      const total = Object.values(states).reduce((sum, n) => sum + n, 0)
      return <button className="sd-queue-row" type="button" key={stage} onClick={() => onSelect(stage)} aria-label={`${stages[stage] || label(stage)}. ${Object.entries(states).map(([k, n]) => `${n} ${k}`).join(', ')}. View tasks`}>
        <span className="sd-queue-caption"><span>{stages[stage] || label(stage)}</span><strong>{number(total)}</strong></span>
        <span className="sd-stack">{Object.entries(states).map(([state, n]) => <span key={state} title={`${label(state)}: ${n}`} style={{ width: `${n / total * 100}%`, background: colors[state] || '#8795a8' }} />)}</span>
        <span className="sd-queue-detail">{Object.entries(states).map(([state, n]) => `${n} ${label(state)}`).join(' · ')}</span>
      </button>
    })}{!rows.length && <p className="sd-empty">No work queued yet.</p>}</div>
    <div className="sd-inline-legend">{Object.entries(colors).map(([name, color]) => <span key={name}><i style={{ background: color }} />{label(name)}</span>)}</div>
    <p className="sd-chart-note">Actual job states, not prediction accuracy. Deferred investigations remain queued when model capacity is unavailable.</p>
  </section>
}

export function LivePaper({ onEnabled }) {
  const [data, setData] = useState(null), [loadError, setLoadError] = useState(''), [error, setError] = useState('')
  const [token, setToken] = useState(''), [busy, setBusy] = useState(false)
  const [source, setSource] = useState('all'), [page, setPage] = useState(0), [query, setQuery] = useState('')
  const [newsGroup, setNewsGroup] = useState(null), [jobStage, setJobStage] = useState('all')
  const root = useRef(null)
  useEffect(() => {
    const controller = new AbortController()
    let timer
    const load = async () => {
      try { const v = await getJson('/api/live/status', { signal: controller.signal }); setData(v); onEnabled?.(v.enabled); setLoadError('') }
      catch (e) { if (e.name !== 'AbortError') setLoadError(e.message) }
      if (!controller.signal.aborted) timer = setTimeout(load, 10000)
    }
    load()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [onEnabled])
  useEffect(() => {
    const element = root.current
    if (!element || !window.IntersectionObserver || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const observer = new IntersectionObserver(entries => entries.forEach(entry => {
      if (entry.isIntersecting) { entry.target.classList.add('sd-visible'); observer.unobserve(entry.target) }
    }), { threshold: 0.06, rootMargin: '0px 0px -20px 0px' })
    element.dataset.reveal = 'true'
    element.querySelectorAll('.sd-reveal').forEach(panel => observer.observe(panel))
    return () => { observer.disconnect(); delete element.dataset.reveal }
  }, [Boolean(data?.enabled)])
  const change = async updates => {
    setBusy(true); setError('')
    try {
      const response = await fetch('/api/live/control', { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }, body: JSON.stringify(updates) })
      if (!response.ok) throw new Error(response.status === 401 ? 'Enter the local control token to change settings.' : `Control change failed (${response.status}).`)
      const settings = await response.json()
      setData(v => ({ ...v, controls: settings }))
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  if (!data) return <section className="panel sd-live-loading" role="status"><Activity size={22} /><p>{loadError || 'Connecting to live research…'}</p></section>
  if (!data.enabled) return null
  const completed = data.counts.jobs.filter(j => j.stage === 'deep' && j.state === 'completed').reduce((sum, j) => sum + j.n, 0)
  const deferred = data.counts.jobs.filter(j => j.stage === 'deep' && j.state === 'pending').reduce((sum, j) => sum + j.n, 0)
  const news = data.news.filter(e => (source === 'all' || e.provider === source) && (!newsGroup || newsGroup.states.includes(e.status || e.screen_status)) && `${e.title} ${e.description || ''}`.toLowerCase().includes(query.toLowerCase())).sort((a, b) => (b.published_at || '').localeCompare(a.published_at || ''))
  const currentPage = Math.min(page, Math.max(0, Math.ceil(news.length / 15) - 1)), visible = news.slice(currentPage * 15, (currentPage + 1) * 15)
  const jobs = data.jobs.filter(j => jobStage === 'all' || j.stage === jobStage)
  const stats = [
    ['Incoming source links', data.counts.news, 'Complete retained ledger', 'blue', FileText],
    ['Source facts extracted', data.counts.news_states.official_news_ready || 0, 'Separate importance gate before delivery', 'mint', Check],
    ['Completed investigations', completed, `${number(deferred)} waiting in the queue`, 'violet', Layers3],
    ['Telegram delivered', data.counts.alerts.sent || 0, 'Includes the connectivity test', 'rose', Bell],
  ]
  const filtered = Boolean(query || source !== 'all' || newsGroup)
  return <div className="sd-live" ref={root}>
    <section className="panel sd-summary sd-reveal" id="live-overview">
      <div className="sd-heading"><div><span className="sd-eyebrow"><span className="sd-live-dot" />Live paper research</span><h2>Live news & research</h2><p>Official developments, sourced evidence and research in progress.</p></div><span className="sd-update"><Clock3 size={15} aria-hidden="true" />Updated {date(data.as_of)} IST</span></div>
      {(loadError || error) && <p role="alert" className="sd-error">{loadError ? `${loadError} Retaining the last successful snapshot.` : error}</p>}
      <div className="sd-stats">{stats.map(([title, value, note, color, Icon]) => <article className={`sd-stat sd-${color}`} key={title}><div><span>{title}</span><Icon size={19} aria-hidden="true" /></div><strong><Count value={value} /></strong><small>{note}</small></article>)}</div>
      <div className="sd-research-strip"><ShieldCheck size={19} aria-hidden="true" /><span><strong>{number(data.historical_learner?.expanded_complete_cohort_n || 0)}</strong> complete historical records</span><span><strong>{number(data.historical_learner?.independently_verified_labels || 0)}</strong> independently verified labels</span><span>Predictions & trading disabled</span></div>
    </section>
    <nav className="sd-section-nav" aria-label="Live research sections">{[['live-overview', 'Overview'], ['live-news', 'Official news'], ['live-tasks', 'Investigations'], ['live-delivery', 'Delivery'], ['live-controls', 'Controls']].map(([id, name]) => <button key={id} type="button" onClick={() => scrollTo(id)}>{name}<ArrowDown size={13} aria-hidden="true" /></button>)}</nav>
    <div className="sd-charts"><NewsChart counts={data.counts} selected={newsGroup?.name} onSelect={group => { setNewsGroup(group); setPage(0); scrollTo('live-news') }} /><QueueChart jobs={data.counts.jobs} onSelect={stage => { setJobStage(stage); scrollTo('live-tasks') }} /></div>
    <section className="panel sd-section sd-reveal" id="live-news">
      <div className="sd-section-title"><div><span className="sd-eyebrow">The official feed</span><h2>Incoming developments</h2><p>Read the disclosure first. Financial effects remain unknown until supported by evidence.</p></div><span className="sd-subtle">Latest {data.news.length} retained links</span></div>
      <div className="sd-toolbar"><label className="sd-search"><Search size={18} aria-hidden="true" /><input aria-label="Search recent official news" placeholder="Search company or development…" value={query} onChange={e => { setQuery(e.target.value); setPage(0) }} /></label><select aria-label="Live news source" value={source} onChange={e => { setSource(e.target.value); setPage(0) }}>{['all', 'nse', 'rbi', 'pib'].map(s => <option key={s} value={s}>{s === 'all' ? 'All sources' : s.toUpperCase()}</option>)}</select>{newsGroup && <button className="sd-filter-chip" type="button" onClick={() => { setNewsGroup(null); setPage(0) }}>{newsGroup.name}<X size={14} /></button>}</div>
      <div className="sd-table-scroll" role="region" aria-label="Recent official news, scroll to read more" tabIndex={0}><table className="sd-news-table"><thead><tr><th>Official development</th><th>Published / acquired · IST</th><th>Processing state</th><th>Evidence & materiality</th></tr></thead><tbody>{visible.map(event => <tr key={event.id}>
        <td><span className="sd-source-tag">{event.provider.toUpperCase()}</span><a className="sd-news-link" href={event.url} target="_blank" rel="noreferrer">{event.title}<ArrowUpRight size={15} aria-hidden="true" /></a><p className="sd-description">{event.description}</p></td><td><time>{date(event.published_at)}</time><small>Acquired {date(event.acquired_at)}</small></td><td><Pill value={event.status || event.screen_status} /></td>
        <td>{event.importance && <><Pill value={event.importance.decision} /><p>{event.importance.reason}</p><small>{event.importance.issuer?.ticker || 'Listed identity unresolved'} · {event.importance.financial_materiality.replaceAll('_', ' ')}</small></>}{event.fast_fact ? <><strong>{event.fast_fact.category}</strong>{event.fast_fact.order_value_cr != null && <p>Order: ₹{number(event.fast_fact.order_value_cr)} Cr</p>}<small>Fundamental effect & materiality: undetermined</small><details><summary>Read official evidence</summary><blockquote>{event.fast_fact.source_quote}</blockquote><p>{event.fast_fact.verification}</p></details></> : <span className="sd-subtle">No financial claim inferred</span>}{event.corrected_preview_html && <details><summary>Corrected preview · withheld unless eligible</summary><TelegramPreview html={event.corrected_preview_html} /></details>}</td>
      </tr>)}</tbody></table>{!visible.length && <div className="sd-empty"><Search size={24} /><h3>No matching developments</h3><p>Try another company, source or processing category.</p>{filtered && <button type="button" className="button" onClick={() => { setQuery(''); setSource('all'); setNewsGroup(null); setPage(0) }}>Clear filters</button>}</div>}</div>
      <div className="sd-pagination"><p>{news.length ? `${currentPage * 15 + 1}–${Math.min((currentPage + 1) * 15, news.length)} of ${news.length} recent matches` : '0 matches'}<small>Charts cover the full ledger; this list shows the most recent {data.news.length} links.</small></p><div><button type="button" className="button" aria-label="Previous news page" disabled={!currentPage} onClick={() => setPage(currentPage - 1)}><ChevronLeft size={17} />Previous</button><button type="button" className="button" aria-label="Next news page" disabled={(currentPage + 1) * 15 >= news.length} onClick={() => setPage(currentPage + 1)}>Next<ChevronRight size={17} /></button></div></div>
    </section>
    <div className="sd-detail-grid">
      <section className="panel sd-section sd-reveal" id="live-tasks"><div className="sd-section-title"><div><span className="sd-eyebrow">Research tasks</span><h2>Investigations</h2><p>Deferred work stays in the queue across restarts.</p></div><select aria-label="Research task type" value={jobStage} onChange={e => setJobStage(e.target.value)}><option value="all">All task types</option>{[...new Set(data.jobs.map(j => j.stage))].map(stage => <option key={stage} value={stage}>{stages[stage] || label(stage)}</option>)}</select></div><div className="sd-task-scroll" role="region" aria-label="Research tasks, scroll to read more" tabIndex={0}>{jobs.map(job => <details className="sd-task" key={job.id}><summary><span className="sd-task-icon"><Layers3 size={18} aria-hidden="true" /></span><span className="sd-task-copy"><strong>{stages[job.stage] || label(job.stage)}</strong><span>{job.reason || 'Waiting to be processed'}</span></span><Pill value={job.state} /></summary><div className="sd-task-body"><p>Attempts {job.attempts} · Next eligible {date(job.due * 1000)} IST</p>{job.payload.title && <h3>{job.payload.title}</h3>}<pre>{JSON.stringify(job.payload, null, 2)}</pre></div></details>)}{!jobs.length && <p className="sd-empty">No tasks in this category.</p>}</div><details className="sd-diagnostics"><summary>Historical eligibility & future observations</summary><p>Downloaded documents are not complete training records. Unobserved market outcomes remain pending.</p><pre>{JSON.stringify({ historical: data.historical_refresh, learner: data.historical_learner, outcomes: data.outcomes, eligibility_refresh: data.experimental_learning_status }, null, 2)}</pre></details></section>
      <section className="panel sd-section sd-reveal" id="live-delivery"><div className="sd-section-title"><div><span className="sd-eyebrow">The paper-research outbox</span><h2>Telegram delivery</h2><p>Only importance-qualified developments reach Telegram. Suppressed and deferred sources remain available for research.</p></div><Bell size={21} aria-hidden="true" /></div><div className="sd-task-scroll" role="region" aria-label="Telegram messages, scroll to read more" tabIndex={0}>{data.alerts.map(alert => <details className="sd-task sd-message" key={alert.id}><summary><span className="sd-task-icon"><Bell size={18} aria-hidden="true" /></span><span className="sd-task-copy"><strong>{alert.level === 0 ? 'Connectivity test' : `Level ${alert.level} · ${alert.level === 1 ? 'Official news' : 'Fundamental intelligence'}`}</strong><span>{alert.payload.text.split('\n')[1] || 'Research message'}</span></span><Pill value={alert.state} /></summary><div className="sd-task-body"><TelegramPreview html={alert.payload.parse_mode === 'HTML' ? alert.payload.text : alert.payload.text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')} /><small>{alert.attempts} delivery attempt{alert.attempts === 1 ? '' : 's'}</small></div></details>)}{!data.alerts.length && <p className="sd-empty">No messages prepared yet.</p>}</div><details className="sd-diagnostics"><summary>Importance decisions & delivery receipts</summary><p>{Object.entries(data.counts.importance_decisions || {}).map(([state, n]) => `${label(state)}: ${n}`).join(' | ')}</p><p>Unknown receipts are held for inspection to avoid automatic duplicate sends.</p><pre>{JSON.stringify(data.delivery_log, null, 2)}</pre></details></section>
    </div>
    <NaturalGasStorage data={data.natural_gas_storage} />
    <CommodityContext context={data.commodity_context} market={data.commodity_market} reviews={data.commodity_importance} />
    <section className="panel sd-section sd-reveal" id="live-controls"><div className="sd-section-title"><div><span className="sd-eyebrow">Operational settings</span><h2>Operations & controls</h2><p>Pause each pipeline independently. An in-flight request may finish.</p></div><SlidersHorizontal size={22} aria-hidden="true" /></div><div className="sd-controls-layout"><div><label className="sd-token">Local control token<input type="password" autoComplete="off" placeholder="Enter token to change controls" value={token} onChange={e => setToken(e.target.value)} /></label><div className="sd-pipeline-controls">{['collectors', 'research', 'historical', 'telegram'].map(key => <button type="button" className="sd-control" disabled={busy} key={key} onClick={() => change({ [key]: !data.controls[key] })}><span><span className={`sd-color-dot ${data.controls[key] ? 'sd-control-on' : ''}`} /><strong>{label(key)}</strong></span><span>{data.controls[key] ? 'Pause' : 'Resume'}</span></button>)}</div></div><div className="sd-alert-levels"><h3>Alert preferences</h3><label>Notification selectivity<select aria-label="Notification selectivity" value={data.controls.alert_preference || 'highly_selective'} disabled={busy} onChange={e => change({ alert_preference: e.target.value })}><option value="highly_selective">Highly selective</option><option value="balanced">Balanced</option><option value="broad_research">Broad research</option></select></label><p>Unknown importance never qualifies automatically. Zero alerts is acceptable.</p><h3>Alert levels</h3>{['level1', 'level2'].map((key, i) => <label key={key}><input type="checkbox" checked={data.controls[key]} disabled={busy} onChange={e => change({ [key]: e.target.checked })} /><span><strong>Level {i + 1}</strong><span>{i === 0 ? 'Material official developments' : 'Provisional fundamental intelligence'}</span></span></label>)}<div className="sd-predictive-lock"><ShieldCheck size={18} /><span>Level 3 predictions & trading remain disabled.</span></div></div></div>{error && <p role="alert" className="sd-error">{error}</p>}<details className="sd-diagnostics"><summary>Source connections & worker heartbeats</summary><div className="sd-source-grid">{Object.entries(data.sources).map(([name, state]) => <div key={name}><strong>{name.toUpperCase()}</strong><Pill value={state.status} /><p>{state.items} latest feed items · next {date(state.next_attempt_epoch * 1000)} IST</p>{state.reason && <p>{state.reason}</p>}</div>)}</div>{Object.entries(data.workers).map(([name, state]) => <p key={name}>{label(name)}: {state.status} · {date(state.heartbeat_at)} IST {state.error}</p>)}</details><details className="sd-diagnostics"><summary>Model availability & local capacity</summary><p>Estimates are local, not a remaining shared-project balance. Only task-qualified models receive work; pending candidates receive bounded quality retests. Local safety limits are separate from provider-reported quota exhaustion. Failed submitted requests count conservatively; locally skipped calls do not.</p><div className="sd-table-scroll"><table className="sd-news-table sd-model-table"><thead><tr><th>Model</th><th>Qualified roles</th><th>Local budget</th><th>Provider quota / availability</th></tr></thead><tbody>{Object.entries(data.model_availability).map(([name, state]) => <tr key={name}><td>{name}</td><td>{state.qualified_tasks.join(', ') || 'Unqualified'}</td><td>{state.local_daily_limit == null ? 'Managed by provider' : `${state.estimated_local_remaining_requests} remaining / ${state.local_daily_limit} local limit`}<br /><small>{state.local_reserved_requests_today} reserved · {state.local_failed_requests_today} failed · {state.local_unresolved_reservations} unresolved</small></td><td>{state.provider_quota_exhausted ? 'Provider quota response / cooldown' : state.provider_rate_limit_observation?.remaining_requests != null ? `${state.provider_rate_limit_observation.remaining_requests} daily requests left at last response` : 'Provider balance unknown'}<br /><small>{state.reasons.join(', ') || 'Subject to provider response'}</small></td></tr>)}</tbody></table></div></details></section>
  </div>
}
