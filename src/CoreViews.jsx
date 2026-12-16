import { useEffect, useState } from 'react'
import { ArrowRight, BookOpen, Clock3, ExternalLink, FileText, Pause, Radio, Search, ShieldCheck, Sparkles } from 'lucide-react'
import { getJson } from './format'

const number = n => n == null ? '—' : Number(n).toLocaleString('en-IN')
const human = s => (s || 'Not recorded').replaceAll('_', ' ')
const date = s => s ? new Date(s).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + ' IST' : 'Not recorded'
export function useSnapshot(url, interval = 30000) {
  const [state, setState] = useState({ data: null, error: '', received: null })
  useEffect(() => {
    if (!url) return
    const controller = new AbortController(); let timer
    const load = async () => {
      try { const data = await getJson(url, { signal: controller.signal }); setState({ data, error: '', received: new Date() }) }
      catch (e) { if (!controller.signal.aborted) setState(s => ({ ...s, error: e.message })) }
      if (!controller.signal.aborted) timer = setTimeout(load, interval)
    }
    load(); return () => { controller.abort(); clearTimeout(timer) }
  }, [url, interval])
  return state
}

export function OperatingStatus({ runtime, error, received }) {
  const controls = runtime?.controls
  const services = [['collectors', 'News collection'], ['research', 'Research'], ['historical', 'Historical work'], ['telegram', 'Telegram']]
  const allPaused = controls && services.every(([id]) => !controls[id])
  return <section className={`core-operating ${allPaused ? 'is-paused' : ''}`} aria-label="Operating status">
    <div className="core-operating-title">{allPaused ? <Pause size={19} /> : <Radio size={19} />}<strong>{error ? 'Connection interrupted' : !controls ? 'Checking operating state' : allPaused ? 'Workers paused' : 'Paper research workspace'}</strong><span>{error ? 'Retained snapshot shown' : !controls ? 'Reading saved controls' : received ? `Updated ${date(received)}` : 'Reading saved controls'}</span></div>
    <div className="core-service-list">{services.map(([id, label]) => <span key={id}><i className={!error && controls?.[id] && !(id === 'telegram' && runtime.delivery_hold) ? 'on' : ''} />{label}<b>{!controls ? 'Checking' : id === 'telegram' && runtime.delivery_hold ? 'Held' : controls[id] ? 'Enabled' : 'Paused'}</b></span>)}</div>
    {allPaused && <p>Retained news remains available. No new collection, investigations or deliveries will run until resumed from <a href="#engine">operating controls <ArrowRight size={13} /></a>.</p>}
  </section>
}

export function CoreSummary({ pipeline, onSelect, counter: Counter }) {
  const stats = [
    ['all', 'Retained news', pipeline.collected, 'Source links in the live ledger', FileText, 'aqua'],
    ['investigating', 'Queued investigations', pipeline.pending, 'Waiting for a research step', Clock3, 'violet'],
    ['hypotheses', 'Reviewed hypotheses', pipeline.useful_hypotheses, 'Provisional, not verified predictions', Sparkles, 'pink'],
    ['eligible', 'Alert eligible', pipeline.selected_alerts, 'Eligibility is separate from delivery', ShieldCheck, 'mint'],
  ]
  return <div className="core-summary">{stats.map(([filter, label, count, note, Icon, tone]) => <button key={filter} type="button" className={`core-stat ${tone}`} onClick={() => onSelect(filter)}><span><Icon size={20} />{label}<ArrowRight size={17} /></span><strong>{Counter ? <Counter value={count} /> : number(count)}</strong><small>{note}</small><span className="core-stat-link">{filter === 'eligible' ? 'Inspect decisions' : 'Explore records'} <ArrowRight size={14} /></span></button>)}</div>
}

function SnapshotNotice({ at, error }) {
  return <p className="core-snapshot">{error ? <span role="alert">Refresh failed: {error}. </span> : null}Historical report built {date(at)}. These archived counts are separate from the current live news ledger.</p>
}

export function MemoryView() {
  const { data, error } = useSnapshot('/api/research/workbench', 60000)
  const [company, setCompany] = useState(''), [query, setQuery] = useState(''), [offset, setOffset] = useState(0)
  const params = new URLSearchParams({ limit: '500', ...(company ? { company } : {}) })
  const { data: events, error: eventsError } = useSnapshot(`/api/research/workbench/events?${params}`, 300000)
  const report = data?.report
  if (!report) return <section className="mp-card"><h2>Reading historical memory</h2><p role="status">{error || 'Loading retained events and their source evidence…'}</p></section>
  const coverage = report.coverage || [], max = Math.max(1, ...coverage.map(c => c.provisional_events || 0))
  const filtered = (events?.events || []).filter(r => `${r.event.company} ${r.event.title}`.toLowerCase().includes(query.toLowerCase()))
  const rows = filtered.slice(offset, offset + 12)
  return <>
    <div className="core-two-col"><section className="core-feature violet"><BookOpen size={25} /><span className="mp-eyebrow">Memory with provenance</span><h2>What happened before?</h2><p>Explore earlier developments, the financial facts available at the time and the gaps that limit comparison.</p><div className="core-feature-number"><strong>{number(report.counts.unique_corporate_events_provisional)}</strong><span>provisional events<br />in this archived cohort</span></div><p className="core-caption">{report.counts.earliest_event_date} → {report.counts.latest_event_date}</p></section>
      <section className="mp-card"><div className="mp-section-head"><div><span className="mp-eyebrow">Dataset balance</span><h2>Which businesses are represented?</h2></div></div><div className="core-coverage">{coverage.filter(c => c.provisional_events > 0).map(c => <button type="button" key={c.id} aria-pressed={company === c.id} onClick={() => { setCompany(company === c.id ? '' : c.id); setOffset(0) }}><span>{c.name}<b>{number(c.provisional_events)}</b></span><span className="core-bar"><i style={{ width: `${c.provisional_events / max * 100}%` }} /></span></button>)}</div><p className="core-caption">Bar length shows event counts relative to the largest company cohort. Select a company to inspect its records.</p></section></div>
    <section className="mp-card"><div className="mp-section-head"><div><span className="mp-eyebrow">Open the evidence</span><h2>Historical event library</h2></div><a href="#research" className="mp-text-link">Full research record <ArrowRight size={16} /></a></div>
      <div className="mp-toolbar"><label className="core-select">Company<select value={company} onChange={e => { setCompany(e.target.value); setOffset(0) }}><option value="">All companies</option>{coverage.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label><label className="mp-search"><Search size={18} /><input value={query} onChange={e => { setQuery(e.target.value); setOffset(0) }} placeholder="Search historical events" aria-label="Search historical events" /></label></div>
      {eventsError && <p role="alert">{eventsError}</p>}{!events && <p role="status">Loading source records…</p>}{events && !rows.length && <p>No records match this selection.</p>}
      {rows.map(row => <details key={row.id} className="core-memory-record"><summary><span className="core-record-icon"><FileText size={20} /></span><span><strong>{row.event.company}</strong><span>{row.event.title}</span><small>{row.event.pdf_date || row.event.public_at?.slice(0, 10)} · {human(row.eligibility)}</small></span><span className="core-open-label">Inspect evidence +</span></summary><div className="core-memory-body"><p>{row.event.economic_development}</p><div className="core-record-facts"><span>Disclosed order <b>{row.event.order_value_cr == null ? 'Unknown' : `₹${number(row.event.order_value_cr)} Cr`}</b></span><span>Execution period <b>{row.event.duration_months ? `${row.event.duration_months} months` : 'Not established'}</b></span><span>Earlier cross-company comparables <b>{number(row.comparables?.length || 0)}</b></span></div><p><strong>Timing:</strong> {human(row.event.publication_precision)}. Date-only publication bounds are not exact exchange timestamps.</p><a className="mp-text-link" href={row.event.source_url} target="_blank" rel="noreferrer">Original announcement <ExternalLink size={15} /></a>
        {row.comparables?.map(c => <div className="core-comparable" key={c.id}><strong>{c.company} · {c.date}</strong><p>{c.title}</p><p>{c.financial_dimensions_compared}/4 financial dimensions · penalized distance {c.distance == null ? 'Unknown' : Number(c.distance).toFixed(3)}. {c.explanation?.join(' ')}</p><p>Missing dimensions: {c.missing_dimensions?.join(', ') || 'None reported'}. Outcome evidence remains provisional.</p>{c.source_url && <a href={c.source_url} target="_blank" rel="noreferrer">Comparable source <ExternalLink size={14} /></a>}</div>)}
        {!row.comparables?.length && <p>No eligible earlier cross-company comparable in this stored coverage.</p>}
        <p className="core-caption">Training exclusions: {row.training_exclusions?.join('; ') || 'See full research record'}. A retained event is not a verified training label.</p></div></details>)}
      <div className="mp-pagination"><span>{number(filtered.length)} matching records{events?.total > 500 ? ` · First 500 of ${number(events.total)} records loaded` : ''}</span><button type="button" className="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 12))}>Previous</button><button type="button" className="button" disabled={!events || offset + 12 >= filtered.length} onClick={() => setOffset(offset + 12)}>Next</button></div><SnapshotNotice at={report.built_at} error={error} />
    </section>
  </>
}

export function LearningView({ runtime }) {
  const { data, error } = useSnapshot('/api/research/workbench', 60000)
  const report = data?.report, exp = report?.experimental_learning, fold = exp?.chronological
  const [metric, setMetric] = useState('brier')
  const models = Object.entries(fold?.models || {}), scale = Math.max(0.01, ...models.map(([, m]) => m.metrics?.[metric] || 0))
  const live = runtime?.experimental_learning_status, observed = runtime?.outcomes?.observed
  return <>
    <div className="core-summary core-learning-summary">{[['Experimental records', live?.eligible_records, 'Latest retained live learning check'], ['Prospective outcomes', observed, 'Actually observed, not queued tasks'], ['Verified labels', report?.counts.completed_verified_training_labels, 'Archived independent verification count']].map(([title, value, note]) => <div key={title} className="core-stat violet"><span>{title}</span><strong>{number(value)}</strong><small>{note}</small></div>)}</div>
    <section className="mp-card"><div className="mp-section-head"><div><span className="mp-eyebrow">From assessment to evidence</span><h2>The learning loop</h2><p>Each stage needs its own evidence. Queuing an observation does not complete an outcome.</p></div><span className="mp-badge mp-amber">Predictions disabled</span></div><div className="core-learning-loop">{[['Freeze assessment', 'Timestamped financial reasoning before the outcome'], ['Observe outcome', runtime?.outcomes ? `${number(runtime.outcomes.tasks_checked)} tasks checked · ${number(observed)} observed` : 'Outcome status unavailable'], ['Check eligibility', 'Experimental and verified evidence stay separate'], ['Evaluate changes', 'Chronological tests before any model promotion']].map(([title, note], i) => <div key={title}><span className="core-loop-number">0{i + 1}</span><h3>{title}</h3><p>{note}</p></div>)}</div><p className="core-caption">Outcome check: {date(runtime?.outcomes?.checked_at)} · Learning eligibility check: {date(live?.checked_at)}. Automatic model promotion is disabled.</p></section>
    <section className="mp-card"><div className="mp-section-head"><div><span className="mp-eyebrow">Preserved experiment · exploratory only</span><h2>Did financial features improve predictions?</h2><p>A small historical experiment, not a live prediction or proof of a trading advantage.</p></div></div>
      {!report && <p role="status">{error || 'Reading the original experiment…'}</p>}
      {fold && <><div className="core-experiment-meta"><span><b>{number(fold.train_ids.length)}</b> training events</span><span><b>{number(fold.test_ids.length)}</b> test events</span><span><b>{number(exp.cohort.n)}</b> total cohort</span><span><b>{number(Object.keys(exp.cohort.company_counts).length)}</b> companies</span></div><div className="mp-tabs" aria-label="Experimental metric"><button type="button" aria-pressed={metric === 'brier'} onClick={() => setMetric('brier')}>Brier error · lower is better</button><button type="button" aria-pressed={metric === 'accuracy'} onClick={() => setMetric('accuracy')}>Directional accuracy</button></div><div className="core-model-chart">{models.map(([name, model]) => <div key={name}><span>{human(name)}</span><span className="core-bar"><i style={{ width: `${(model.metrics?.[metric] || 0) / scale * 100}%` }} /></span><b>{model.metrics?.[metric] == null ? 'Not evaluated' : metric === 'accuracy' ? `${(model.metrics.accuracy * 100).toFixed(1)}%` : model.metrics.brier.toFixed(4)}</b></div>)}</div><p className="core-caption">Lengths are scaled to the largest displayed value. These stored results use provisional labels. No fitted calibration or independently verified evaluation set. Directional accuracy alone does not establish profitability.</p><a href="#research" className="mp-text-link">Inspect costs, exclusions and original experiments <ArrowRight size={16} /></a><SnapshotNotice at={report.built_at} error={error} /></>}
    </section>
  </>
}
