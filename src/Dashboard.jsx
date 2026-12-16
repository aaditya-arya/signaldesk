import { useEffect, useRef, useState } from 'react'
import {
  ArrowDownRight, ArrowRight, ArrowUpRight, BadgeCheck, Bell, Check, ChevronDown,
  ChevronRight, Clock3, FileText, Files, Filter, Search, Target, X,
} from 'lucide-react'
import { ReactionChart } from './ReactionChart'
import { day, eventType, money, number, percent, shortDay, signed, statusLabel, time } from './format'

export function Metrics({ events, defaults }) {
  const metrics = [
    { label: 'Events tracked', value: events.length, Icon: Files, note: 'NSE and BSE announcements', color: 'grey' },
    { label: 'Material events', value: events.filter((e) => e.decision.materiality_pct >= defaults.minimum_materiality).length, Icon: Target, note: `≥ ${defaults.minimum_materiality}% of annual revenue`, color: 'lime' },
    { label: 'Alert eligible', value: events.filter((e) => e.decision.eligible).length, Icon: Bell, note: 'Passed all confidence checks', color: 'lime' },
    { label: 'Outcomes pending', value: events.filter((e) => !e.outcomes['1D']).length, Icon: Clock3, note: 'Awaiting 1D return data', color: 'amber' },
  ]
  return <section className="metrics" aria-label="Workspace metrics">
    {metrics.map(({ label, value, Icon, note, color }) => <div className="metric panel" key={label}>
      <div className="metric-top"><span>{label}</span><span className={`metric-icon ${color}`}><Icon size={16} /></span></div>
      <strong>{number(value)}</strong>
      <p>{note}</p>
    </div>)}
  </section>
}

export function EventBadge({ event }) {
  const positive = event.kind === 'win'
  const Icon = positive ? ArrowUpRight : ArrowDownRight
  return <span className={`event-badge ${positive ? 'win' : 'loss'}`}><Icon size={13} />{eventType(event)}</span>
}

const KINDS = [['all', 'All events'], ['win', 'Order wins'], ['cancellation', 'Cancellations']]

export function EventFeed({ workspace, selectedId, onSelect, explore, onExplore }) {
  const [kind, setKind] = useState('all')
  const [query, setQuery] = useState('')
  const [exchange, setExchange] = useState('all')
  const [decision, setDecision] = useState('all')
  const [filterOpen, setFilterOpen] = useState(false)
  const filter = useRef(null)
  const matches = workspace.events.filter((event) =>
    (kind === 'all' || event.kind === kind) &&
    (exchange === 'all' || event.exchange === exchange) &&
    (decision === 'all' || event.decision.eligible === (decision === 'eligible')) &&
    `${event.company} ${event.ticker} ${event.sector}`.toLowerCase().includes(query.trim().toLowerCase()))
  const displayed = explore ? matches : matches.slice(0, 6)
  const filterCount = Number(exchange !== 'all') + Number(decision !== 'all')

  useEffect(() => {
    if (!filterOpen) return
    const closeOutside = (event) => { if (!filter.current?.contains(event.target)) setFilterOpen(false) }
    const escape = (event) => { if (event.key === 'Escape') setFilterOpen(false) }
    document.addEventListener('pointerdown', closeOutside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', closeOutside)
      document.removeEventListener('keydown', escape)
    }
  }, [filterOpen])

  return <section className="panel feed">
    <div className="card-header feed-header">
      <div><h2>Event feed</h2><p>Corporate announcements from NSE and BSE</p></div>
      <div className="filter-anchor" ref={filter}>
        <button type="button" className={`button small ${filterCount ? 'filter-active' : ''}`} aria-expanded={filterOpen} onClick={() => setFilterOpen(!filterOpen)}>
          <Filter size={14} /> Filters{filterCount ? ` (${filterCount})` : ''}<ChevronDown size={13} className="filter-caret" />
        </button>
        {filterOpen && <div className="filter-popover">
          <label>Exchange<select aria-label="Exchange" value={exchange} onChange={(event) => setExchange(event.target.value)}>
            <option value="all">All exchanges</option><option>NSE</option><option>BSE</option>
          </select></label>
          <label>Alert decision<select aria-label="Alert decision" value={decision} onChange={(event) => setDecision(event.target.value)}>
            <option value="all">All decisions</option><option value="eligible">Eligible</option><option value="suppressed">Suppressed</option>
          </select></label>
          <button className="button small" type="button" onClick={() => { setExchange('all'); setDecision('all'); setFilterOpen(false) }}>Reset filters</button>
        </div>}
      </div>
    </div>
    <div className="feed-tools">
      <div className="segmented" aria-label="Event type">
        {KINDS.map(([value, label]) => <button key={value} type="button" aria-pressed={kind === value} onClick={() => setKind(value)}>{label}</button>)}
      </div>
      <label className="search"><Search size={15} /><span className="sr-only">Search events</span><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search events" /></label>
    </div>
    <div className="feed-labels feed-grid" aria-hidden="true"><span>Company</span><span>Event type</span><span>Order value</span><span>Time (IST)</span><span /></div>
    <div className="feed-items">
      {displayed.map((event) => <button className={`feed-row feed-grid ${selectedId === event.id ? 'selected' : ''}`} type="button" key={event.id} aria-pressed={selectedId === event.id} onClick={() => onSelect(event.id)}>
        <span className="company-cell">
          <strong>{event.company}</strong>
          <small>{event.ticker}<span className="meta-dot" />{event.exchange}</small>
        </span>
        <EventBadge event={event} />
        <strong className="table-value mono">{money(event.order_value_cr)}</strong>
        <span className="table-time mono">{time(event.published_at)}<small>{day(event.published_at) === workspace.as_of ? 'Today' : shortDay(event.published_at)}</small></span>
        <ChevronRight className="row-caret" size={15} />
      </button>)}
      {!displayed.length && <div className="empty-feed">
        <Search size={22} /><strong>{workspace.events.length ? 'No matching events' : 'No filings imported yet'}</strong>
        {workspace.events.length > 0 && <button type="button" className="button small" onClick={() => { setKind('all'); setQuery(''); setExchange('all'); setDecision('all') }}>Clear filters</button>}
      </div>}
    </div>
    <div className="feed-footer">
      <span>Showing {displayed.length} of {matches.length} events</span>
      {!explore && onExplore && <button className="text-button" type="button" onClick={onExplore}>View event explorer <ArrowRight size={15} /></button>}
    </div>
  </section>
}

export function EventDetail({ event, onFiling, detailRef }) {
  if (!event) return <section className="panel detail empty-detail"><FileText size={22} /><h2>Event intelligence</h2><p>Select a filing to view its analysis.</p></section>
  const history = event.history.next_day
  const directionalRate = history.count ? percent(100 * history.successes / history.count) : '—'
  const ratio = event.decision.materiality_pct
  return <section className="panel detail" ref={detailRef} aria-label="Selected event intelligence">
    <div className="card-header detail-header">
      <h2>Event intelligence</h2>
      <span className={`verified ${event.verified ? '' : 'unverified'}`}><BadgeCheck size={14} />{event.verified ? 'Exchange verified' : 'Unverified filing'}</span>
    </div>
    <div className="detail-body">
      <div className="company-heading">
        <div className={`company-mark ${event.kind === 'cancellation' ? 'loss' : ''}`}>{event.ticker.slice(0, 2)}</div>
        <div>
          <h3>{event.company}</h3>
          <p>{event.ticker}<span className="meta-dot" />{event.sector}<span className="meta-dot" />{event.exchange}</p>
        </div>
        <button type="button" className="button icon-button filing-button" aria-label="View filing details" title="View filing details" onClick={onFiling}><ArrowUpRight size={18} /></button>
      </div>
      <div className="detail-facts">
        <div><span>{event.kind === 'win' ? 'Order value' : 'Cancelled value'}</span><strong>{money(event.order_value_cr)}</strong></div>
        <div><span>Annual revenue</span><strong>{money(event.annual_revenue_cr)}</strong></div>
        <div><span>Execution period</span><strong>{event.duration_months ? `${event.duration_months} months` : '—'}</strong></div>
      </div>
      <div className="ratio-box">
        <div><span>Order / annual revenue</span><strong>{percent(ratio)}</strong></div>
        <div className="ratio-track" role="meter" aria-label="Order as a share of annual revenue" aria-valuemin={0} aria-valuemax={Math.max(100, ratio)} aria-valuenow={ratio}><span style={{ width: `${Math.min(100, ratio)}%` }} /></div>
      </div>
      <ReactionChart key={event.id} series={event.history.series} negative={event.kind === 'cancellation'} />
      <div className="history-stats">
        <div><span>Comparable events</span><strong>{number(history.count)}</strong></div>
        <div><span>{event.kind === 'win' ? 'Positive' : 'Negative'} 1D reactions</span><strong>{directionalRate}</strong></div>
        <div><span>95% Wilson lower bound</span><strong>{event.decision.lower_bound_pct == null ? '—' : percent(event.decision.lower_bound_pct)}</strong></div>
      </div>
    </div>
    <div className="detail-footer">
      <span className={`decision ${event.decision.eligible ? 'eligible' : ''}`}>{event.decision.eligible ? <Check size={14} /> : <X size={14} />}{event.decision.eligible ? 'Eligible for alert' : 'Alert suppressed'}</span>
      <span>{statusLabel(event.contract_status)} {event.kind === 'win' ? 'order' : 'contract'}</span>
    </div>
  </section>
}

export function EventContext({ event, onAlert }) {
  const maxPeer = Math.max(event.order_value_cr, ...event.peers.map(({ value_cr }) => value_cr))
  const average = event.peers.length ? event.peers.reduce((sum, peer) => sum + peer.value_cr, 0) / event.peers.length : null
  const rows = [{ company: event.company, value_cr: event.order_value_cr, annual_revenue_cr: event.annual_revenue_cr, duration_months: event.duration_months }, ...event.peers]
  return <section className="workspace-grid context-grid">
    <div className="panel">
      <div className="card-header"><div><h2>Peer comparison</h2><p>{event.sector} contracts · order value and revenue share</p></div></div>
      {event.peers.length ? <div className="peer-list">
        {rows.map((peer, index) => <div className={`peer-row ${index === 0 ? 'focus-company' : ''}`} key={`${peer.company}-${index}`}>
          <span>{peer.company}</span>
          <div className="peer-track"><span style={{ width: `${maxPeer ? peer.value_cr * 100 / maxPeer : 0}%` }} /></div>
          <strong className="mono">{money(peer.value_cr)}</strong>
          <span className="mono">{percent(100 * peer.value_cr / peer.annual_revenue_cr)}</span>
          <span className="peer-duration">{peer.duration_months ? `${peer.duration_months} mo` : '—'}</span>
        </div>)}
        {average > 0 && <p className="footnote">Peer average {money(average)} · Selected order is {(event.order_value_cr / average).toFixed(2)}× the average.</p>}
      </div> : <p className="inner-note">No peer order data for this filing.</p>}
    </div>
    <div className="panel">
      <div className="card-header"><div><h2>Alert assessment</h2><p>Verification, materiality, and market context</p></div><button type="button" className="button small" onClick={onAlert}>Preview alert <ArrowUpRight size={14} /></button></div>
      <dl className="assessment">
        <div><dt>Official source</dt><dd>{event.verified ? 'Verified' : 'Unverified'}</dd></div>
        <div><dt>Extracted facts</dt><dd>{event.extraction_verified ? 'Verified' : 'Review needed'}</dd></div>
        <div><dt>Pre-filing return</dt><dd className="mono">{signed(event.pre_event_return_pct)}</dd></div>
        <div><dt>Market expectations</dt><dd>{event.priced_in == null ? 'Unknown' : event.priced_in ? 'Likely priced in' : 'No pricing-in flag'}</dd></div>
        <div><dt>Calibrated prediction</dt><dd>Unavailable</dd></div>
      </dl>
      {event.decision.reasons.length > 0 && <ul className="assessment-notes">{event.decision.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}
      {event.notes && <p className="inner-note">{event.notes}</p>}
    </div>
  </section>
}

export function PaperTrace({ event }) {
  const { audit, jobs } = event.paper
  const fixture = audit.mode === 'fixture'
  const stamp = (value) => value ? `${shortDay(value)} ${time(value)} IST` : 'Awaiting calendar'
  return <section className="panel paper-trace" aria-label="Filing evidence and paper measurements">
    <div className="card-header"><div><h2>Filing to outcome</h2><p>{fixture ? 'Fictional evidence, calendar and prices · Paper validation' : 'Reviewed source evidence · Paper measurements'}</p></div><span className="date-chip">Paper mode</span></div>
    <div className="evidence-grid">
      {[['Order evidence', audit.filing, audit.filing_text_sha256], ['Annual revenue evidence', audit.revenue, audit.revenue_text_sha256]].map(([label, document, hash]) => <div key={label}>
        <h3>{label}</h3><blockquote>{document.excerpt}</blockquote>
        <p className="muted">Published {stamp(document.published_at)}<br />Retrieved {stamp(document.retrieved_at)}</p>
        {fixture ? <p className="muted">Illustrative source reference: {document.reference}</p> : <a className="text-button" target="_blank" rel="noreferrer" href={document.url}>Open official source <ArrowUpRight size={14} /></a>}
        <details><summary>Saved text fingerprint</summary><code>{hash}</code></details>
      </div>)}
    </div>
    <p className="inner-note">Reviewed by {audit.reviewer} at {stamp(audit.reviewed_at)}. Saved in SignalDesk {stamp(audit.ingested_at)}. Revenue basis: {audit.revenue_basis}. Entry uses the first full five-minute bar after review and a {audit.execution_delay_seconds}s execution delay.</p>
    <div className="outcomes-scroll"><table className="paper-table">
      <caption className="sr-only">Scheduled horizons, measurement status and aligned prices</caption>
      <thead><tr><th>Horizon</th><th>Entry (IST)</th><th>Target (IST)</th><th>Measurement</th><th>Excess return</th></tr></thead>
      <tbody>{Object.values(jobs).map((job) => <tr key={job.horizon}>
        <th>{job.horizon}</th><td>{stamp(job.entry_at)}</td><td>{stamp(job.target_at)}</td><td>{job.status === 'measured' ? 'Measured' : job.reason}</td><td className="mono">{signed(job.outcome?.excess_return_pct)}</td>
      </tr>)}</tbody>
    </table></div>
    {Object.values(jobs).filter((job) => job.status === 'measured').map((job) => <details className="price-evidence" key={job.horizon} open={job.horizon === '5m'}>
      <summary>{job.horizon} price evidence · {fixture ? 'Synthetic' : 'SmartAPI'}</summary>
      <div className="outcomes-scroll"><table className="paper-table"><thead><tr><th>Instrument</th><th>Entry open</th><th>Exit close</th><th>Aligned bars</th><th>Adjustment review</th></tr></thead>
        <tbody>{Object.entries(job.outcome.prices).map(([role, price]) => <tr key={role}><th>{role} · {price.symbol}</th><td className="mono">{price.entry_open}</td><td className="mono">{price.exit_close}</td><td>{price.bars}</td><td>{price.adjustment.replaceAll('_', ' ')}</td></tr>)}</tbody>
      </table></div>
      <p className="inner-note">Stock return {signed(job.outcome.stock_return_pct)} − average of market {signed(job.outcome.market_return_pct)} and sector {signed(job.outcome.sector_return_pct)} = {signed(job.outcome.excess_return_pct)}. After {job.outcome.round_trip_cost_bps} bps estimated costs: {signed(job.outcome.net_excess_return_pct)}.</p>
      <p className="inner-note">Measurement ended {stamp(job.outcome.observed_at)}. Available in SignalDesk {stamp(job.outcome.available_at)}.</p>
    </details>)}
    <p className="inner-note">All seven horizons are tracked, including suppressed filings. Daily horizons end at the close of the Nth session after entry day. Missing data stays pending. Telegram delivery is disconnected.</p>
  </section>
}
