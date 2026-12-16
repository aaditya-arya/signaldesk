import { useEffect, useState } from 'react'
import { Activity, ArrowUpRight, FileText, Radio, ShieldCheck } from 'lucide-react'
import { getJson, number, shortDay, signed, time } from './format'
import { EngineOverview } from './EngineOverview'
import { LivePaper } from './LivePaper'

const when = (value) => value ? `${shortDay(value)} ${time(value)} IST` : 'Pending'
const human = (value) => (value || 'pending').replaceAll('_', ' ')

function PriceHistory({ symbol }) {
  const [data, setData] = useState(null)
  useEffect(() => {
    const controller = new AbortController()
    setData(null)
    getJson(`/api/engine/candles?symbol=${encodeURIComponent(symbol)}&interval=ONE_DAY&limit=120`, { signal: controller.signal })
      .then(setData).catch(() => {})
    return () => controller.abort()
  }, [symbol])
  const rows = data?.candles || []
  if (!rows.length) return <p className="inner-note">Collecting daily history for {symbol}.</p>
  const values = rows.map((row) => row.close)
  const low = Math.min(...values), high = Math.max(...values), spread = high - low || 1
  const points = values.map((value, i) => `${15 + i / Math.max(1, values.length - 1) * 770},${150 - (value - low) / spread * 125}`).join(' ')
  const lastY = 150 - (values.at(-1) - low) / spread * 125
  const last = rows.at(-1)
  return <div className="engine-chart">
    <div><strong>{symbol} · {number(last.close)}</strong><span className="muted">{rows.length} daily candles · through {shortDay(last.timestamp)}</span></div>
    <svg viewBox="0 0 800 175" role="img" aria-label={`${symbol} actual SmartAPI daily closing prices`}>
      <defs><linearGradient id="price-fill" x1="0" y1="0" x2="0" y2="1"><stop stopColor="var(--chart-positive)" stopOpacity=".18" /><stop offset="1" stopColor="var(--chart-positive)" stopOpacity="0" /></linearGradient></defs>
      {[25, 65, 105, 150].map(y => <line className="price-grid" key={y} x1="15" x2="785" y1={y} y2={y} />)}
      <polygon className="price-area" points={`15,165 ${points} 785,165`} />
      <polyline className="price-line" pathLength="1" points={points} fill="none" strokeWidth="2.3" />
      <circle className="price-point" cx="785" cy={lastY} r="4.5" />
    </svg>
    <p className="muted">Actual SmartAPI prices. Corporate-action adjustments are unverified.</p>
  </div>
}

export function EngineDashboard() {
  const [liveEnabled,setLiveEnabled]=useState(false)
  const [status, setStatus] = useState(null)
  const [feed, setFeed] = useState({ filings: [], documents: [] })
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(null)
  const [symbol, setSymbol] = useState('RVNL-EQ')
  const [sourceFilter, setSourceFilter] = useState('all')
  useEffect(() => {
    const controller = new AbortController()
    const load = async () => {
      try {
        const [next, leads] = await Promise.all([getJson('/api/engine/status', { signal: controller.signal }), getJson('/api/engine/filings', { signal: controller.signal })])
        setStatus(next)
        setFeed(leads)
        setError('')
      } catch (error) { if (error.name !== 'AbortError') setError(error.message) }
    }
    load()
    const timer = setInterval(load, 8000)
    return () => { controller.abort(); clearInterval(timer) }
  }, [])
  if (!status) return <section className="panel loading"><Activity /><p>{error || 'Reading engine status…'}</p></section>
  if (!status.enabled && !status.counts) return <section className="panel loading"><Radio /><p>{status.reason}</p></section>
  const visible = feed.filings.filter((item) => sourceFilter === 'all' || item.source === sourceFilter)
  const active = visible.find((item) => item.id === selected) || visible.find((item) => item.document_sha256) || visible[0]
  return <div className="engine-dashboard">
    <LivePaper onEnabled={setLiveEnabled} />
    <details className="sd-legacy-workspace" open={!liveEnabled}>
    <summary>{liveEnabled ? 'Earlier market data & acquisition records' : 'Market data & acquisition records'}</summary>
    <div className="engine-dashboard sd-legacy-content">
    {liveEnabled && <section className="panel card-header"><h2>Earlier market-data workspace</h2><p>Retained data below comes from the separate acquisition engine. Its collector is stopped; live research status is shown above.</p></section>}
    {error && <p role="alert" className="inner-note negative">{error} · Retaining last successful status.</p>}
    {!liveEnabled && <section className="panel engine-running"><Activity size={20} /><div><strong>{human(status.collector.status)} · {status.collector.phase}</strong><p>Heartbeat {when(status.collector.heartbeat_at)} · Next cycle {when(status.collector.next_cycle_at)}</p></div><span className="date-chip">Paper mode</span></section>}
    <EngineOverview status={status} />
    <div className="workspace-grid engine-top-grid">
      <section className="panel"><div className="card-header"><h2>Data connections</h2><Radio size={17} /></div>
        <dl className="assessment">{Object.entries(status.sources).map(([name, source]) => <div key={name}><dt>{name === 'smartapi' ? 'Angel One SmartAPI' : name === 'nse_rss' ? 'NSE announcement RSS' : 'Google News RSS'}</dt><dd className={source.status === 'ok' ? 'accent' : 'muted'}>{human(source.status)}</dd></div>)}
          <div><dt>Telegram connection</dt><dd>{human(status.telegram.status)}</dd></div><div><dt>External delivery</dt><dd>Paper mode</dd></div></dl>
        {Object.entries(status.sources).filter(([, s]) => s.reason).map(([name, source]) => <p className="inner-note" key={name}>{human(name)}: {source.reason}. Next attempt {when(source.next_attempt)}.</p>)}
      </section>
      <section className="panel"><div className="card-header"><h2>Learning readiness</h2><ShieldCheck size={17} /></div><div className="engine-learning"><strong>{human(status.learner.status)}</strong><p>{status.learner.eligible_labels || 0} / {status.learner.minimum_labels || 120} verified 1D labels</p><p className="muted">{status.learner.reason || 'Waiting for verified real outcomes.'}</p><p className="muted">Raw media reactions and fictional samples are excluded. Predictions remain unavailable until independent validation passes.</p></div></section>
    </div>
    <section className="panel market-history-panel" id="market-history"><div className="card-header"><div><h2>Market history</h2><p>Small infrastructure universe · Market and sector benchmarks</p></div><select aria-label="Chart instrument" value={symbol} onChange={(event) => setSymbol(event.target.value)}>{status.instruments.map((item) => <option key={item.symbol}>{item.symbol}</option>)}</select></div>
      <PriceHistory key={`${symbol}-${status.counts.candles}`} symbol={symbol} />
      <div className="outcome-scroll"><table className="paper-table"><thead><tr><th>Instrument</th><th>Role</th><th>5m candles</th><th>Daily candles</th><th>Latest 5m bar</th></tr></thead><tbody>{status.instruments.map((item) => <tr key={item.symbol}><th>{item.symbol}</th><td>{item.role}</td><td className="mono">{number(item.five_minute_rows)}</td><td className="mono">{number(item.daily_rows)}</td><td>{when(item.latest_bar)}</td></tr>)}</tbody></table></div>
    </section>
    <div className="workspace-grid engine-lead-grid">
      <section className="panel"><div className="card-header"><div><h2>Order announcement leads</h2><p>Automatic triage · Facts require verification</p></div><select aria-label="Announcement source" value={sourceFilter} onChange={(event) => setSourceFilter(event.target.value)}><option value="all">All sources</option><option value="nse_rss">Official NSE RSS</option><option value="media_rss">Media leads</option></select></div><div className="engine-leads">{visible.map((item) => <button type="button" className={`engine-lead ${active?.id === item.id ? 'selected' : ''}`} key={item.id} onClick={() => setSelected(item.id)}><span><strong>{item.ticker}</strong><small>{human(item.extraction.kind)} · {when(item.published_at)}</small></span><p>{item.title}</p><small>{item.publisher} · {item.publication_basis === 'exchange_feed' ? 'Exchange RSS record · Review needed' : 'Media headline · Unverified'}</small></button>)}</div>{!visible.length && <p className="inner-note">No matching announcements collected for this source yet.</p>}</section>
      <section className="panel"><div className="card-header"><h2>Evidence and reaction</h2><FileText size={17} /></div>{active ? <div className="engine-evidence"><h3>{active.title}</h3><a className="text-button" href={active.url} target="_blank" rel="noreferrer">Open source <ArrowUpRight size={14} /></a><p className="muted">Source published {when(active.published_at)} · First collected {when(active.first_seen)}</p><p>Contract candidate: {human(active.extraction.contract_status)} · Company role: {human(active.entity_role)}</p>
        <h3>Extracted amount candidates</h3>{active.extraction.amount_candidates.length ? active.extraction.amount_candidates.map((candidate, i) => <blockquote key={i}>{candidate.excerpt}<small>{candidate.value_cr == null ? `${candidate.currency} · Currency conversion requires review` : `Candidate ${number(candidate.value_cr)} Cr`} · Needs source/tax/JV review</small></blockquote>) : <p className="muted">No explicit amount extracted from the feed. Obtain the official filing.</p>}
        <p className="muted">Annual revenue, margins, execution capacity, peer context and pricing-in assessment are pending. No materiality ratio or prediction is inferred.</p>
        <h3>Raw retrospective reactions</h3><p className="muted">These diagnostics use the source timestamp and unadjusted cached prices. They are separate from verified outcomes and are excluded from training and alerts.</p>
        <dl className="assessment">{Object.entries(active.reactions).map(([horizon, reaction]) => <div key={horizon}><dt>{horizon}</dt><dd>{reaction.status === 'raw_unadjusted' ? `${signed(reaction.excess_return_pct)} excess · Unverified` : 'Pending'}</dd></div>)}</dl>
        <details><summary>Review tasks and price provenance</summary><ul>{active.extraction.needs_review.map((task) => <li key={task}>{task}</li>)}</ul>{Object.entries(active.reactions).filter(([, r]) => r.prices).map(([h, r]) => <div key={h}><strong>{h}: {when(r.entry_at)} → {when(r.observed_at)}</strong>{Object.entries(r.prices).map(([role, prices]) => <p key={role}>{role}: {number(prices.entry_open)} → {number(prices.exit_close)} ({prices.bars} bars)</p>)}</div>)}</details>
      </div> : <p className="inner-note">Select an announcement to inspect extraction and market evidence.</p>}</section>
    </div>
    <section className="panel"><div className="card-header"><h2>Saved filing documents</h2><FileText size={17} /></div><p className="inner-note">Place permitted official filing PDFs or text files in <code>runtime/inbox</code>. The engine retains originals, text fingerprints, page evidence and extraction candidates for review. Scanned PDFs require OCR and are not auto-verified.</p>{feed.documents.map((document) => <details className="price-evidence" key={document.sha256}><summary>{document.name} · {document.extraction.page_count} pages · {document.extraction.ocr_required ? 'OCR and visual review required' : 'Review needed'}</summary><div className="engine-evidence"><a className="text-button" href={`/api/engine/documents/${document.sha256}`} target="_blank" rel="noreferrer">Open saved original <ArrowUpRight size={14} /></a>{document.extraction.evidence_pages.map((page) => <details key={page.page}><summary>Page {page.page} evidence</summary><pre>{page.text}</pre></details>)}</div></details>)}</section>
    </div>
    </details>
  </div>
}
