import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, Bell, Check, Copy, EyeOff, FileText, FlaskConical, Info, Send, X } from 'lucide-react'
import { EventBadge } from './Dashboard'
import { getJson, money, percent, shortDay, signed, statusLabel, time } from './format'

function NumberField({ label, name, inputs, update, min = 0, max, step = 'any', unit }) {
  return <label className="number-field">
    <span>{label}</span>
    <span className="number-box"><input type="number" aria-label={label} name={name} value={inputs[name]} min={min} max={max} step={step} onChange={(event) => update(name, event.target.value)} />{unit && <span>{unit}</span>}</span>
  </label>
}

export function Simulator({ defaults }) {
  const [inputs, setInputs] = useState(() => ({
    order_value_cr: 250,
    annual_revenue_cr: 500,
    comparable_count: 85,
    successes: 68,
    verified: true,
    extraction_verified: true,
    priced_in: false,
    actionable: true,
    ...defaults,
  }))
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const update = (name, value) => setInputs((current) => ({ ...current, [name]: value }))
  const rate = inputs.comparable_count > 0 && inputs.successes <= inputs.comparable_count ? percent(100 * inputs.successes / inputs.comparable_count) : '—'
  const latest = result?.inputs === inputs ? result.value : null

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    const fields = Object.fromEntries(Object.entries(inputs).map(([key, value]) => [key, typeof value === 'string' ? Number(value) : value]))
    const invalid = Object.values(inputs).includes('') || !Number.isFinite(fields.order_value_cr / fields.annual_revenue_cr * 100) ||
      fields.order_value_cr < 0 || fields.annual_revenue_cr <= 0 ||
      !Number.isInteger(fields.successes) || !Number.isInteger(fields.comparable_count) ||
      fields.successes < 0 || fields.comparable_count < fields.successes || fields.comparable_count > 1_000_000 ||
      fields.minimum_materiality < 0 || fields.minimum_materiality > 1000 ||
      fields.minimum_success < 0 || fields.minimum_success > 100 ||
      !Number.isInteger(fields.minimum_comparables) || fields.minimum_comparables < 1 || fields.minimum_comparables > 1_000_000
    if (invalid) {
      setError('Enter valid amounts, counts, and thresholds. Successes must be at most the comparable count.')
      return
    }
    const timer = setTimeout(() => {
      getJson('/api/simulate', {
        method: 'POST',
        signal: controller.signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(fields),
      }).then((value) => setResult({ inputs, value })).catch((error) => {
        if (error.name !== 'AbortError') setError(error.message)
      })
    }, 220)
    return () => { clearTimeout(timer); controller.abort() }
  }, [inputs])

  return <div className="simulator-grid">
    <section className="panel">
      <div className="card-header"><h2>Scenario inputs</h2><FlaskConical size={17} className="muted" /></div>
      <div className="sim-fields">
        <div className="form-grid">
          <NumberField label="Order value" name="order_value_cr" inputs={inputs} update={update} unit="₹ Cr" />
          <NumberField label="Company annual revenue" name="annual_revenue_cr" inputs={inputs} update={update} min={0.01} unit="₹ Cr" />
          <NumberField label="Comparable historical events" name="comparable_count" inputs={inputs} update={update} max={1_000_000} step={1} />
          <NumberField label="Directional 1D reactions" name="successes" inputs={inputs} update={update} max={inputs.comparable_count} step={1} unit={rate} />
        </div>
        <h3>Alert thresholds</h3>
        <div className="form-grid thresholds">
          <NumberField label="Minimum revenue share" name="minimum_materiality" inputs={inputs} update={update} unit="%" max={1000} />
          <NumberField label="Minimum comparables" name="minimum_comparables" inputs={inputs} update={update} min={1} max={1_000_000} step={1} />
          <NumberField label="Minimum Wilson lower bound" name="minimum_success" inputs={inputs} update={update} unit="%" max={100} />
        </div>
        <div className="switches">
          {[['verified', 'Verified official announcement'], ['extraction_verified', 'Financial details verified'], ['actionable', 'Confirmed order or cancellation'], ['priced_in', 'News appears already priced in']].map(([key, label]) =>
            <label className="switch-row" key={key}><span>{label}</span><input type="checkbox" role="switch" checked={inputs[key]} onChange={(event) => update(key, event.target.checked)} /><span className="switch-track" /></label>,
          )}
        </div>
      </div>
    </section>
    <section className="panel sim-result" aria-live="polite">
      <div className="card-header"><h2>Alert decision</h2></div>
      {error ? <p className="inner-note negative">{error}</p> : latest ? <div className="sim-result-content">
        <div className={`sim-status ${latest.eligible ? 'eligible' : ''}`}>
          {latest.eligible ? <Bell size={22} /> : <EyeOff size={22} />}
          <h3>{latest.eligible ? 'Eligible for alert' : 'Suppress alert'}</h3>
          {latest.eligible ? <p>The scenario passed all configured checks.</p> : <ul>{latest.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}
        </div>
        <dl className="sim-stats">
          <div><dt>Order / annual revenue</dt><dd>{percent(latest.materiality_pct)}</dd></div>
          <div><dt>Historical reaction rate</dt><dd>{rate}</dd></div>
          <div><dt>95% Wilson lower bound</dt><dd>{latest.lower_bound_pct == null ? '—' : percent(latest.lower_bound_pct)}</dd></div>
        </dl>
        <p className="method-note"><Info size={15} />The Wilson interval assumes independent comparable events. Correlated events can make the historical evidence appear stronger.</p>
      </div> : <p className="inner-note">Evaluating scenario…</p>}
    </section>
  </div>
}

export function Outcomes({ workspace, onOpen }) {
  const [filter, setFilter] = useState('all')
  const events = workspace.events.filter((event) => filter === 'all' || (filter === 'pending' ? !event.outcomes['1D'] : Boolean(event.outcomes['1D'])))
  return <section className="panel outcomes-panel">
    <div className="card-header">
      <div><h2>Recorded excess returns</h2><p>Stock return minus the equal-weight market and sector benchmark</p></div>
      <select aria-label="Outcome status" value={filter} onChange={(event) => setFilter(event.target.value)}><option value="all">All outcomes</option><option value="pending">1D pending</option><option value="recorded">1D recorded</option></select>
    </div>
    <div className="outcome-scroll">
      <table className="outcomes-table">
        <thead><tr><th scope="col">Company</th><th scope="col">Announcement</th>{workspace.horizons.map((horizon) => <th scope="col" key={horizon}>{horizon}</th>)}</tr></thead>
        <tbody>{events.map((event) => <tr key={event.id}>
          <th scope="row"><button type="button" className="text-button" onClick={() => onOpen(event.id)}>{event.company}<ArrowUpRight size={13} /></button><small>{event.ticker} · {event.exchange}</small></th>
          <td>{shortDay(event.published_at)} · {time(event.published_at)} IST</td>
          {workspace.horizons.map((horizon) => {
            const outcome = event.outcomes[horizon]
            const value = outcome?.excess_return_pct
            return <td key={horizon} className={`mono ${value > 0 ? 'accent' : value < 0 ? 'negative' : 'muted'}`} title={outcome ? `Stock ${signed(outcome.stock_return_pct)}, market ${signed(outcome.market_return_pct)}, sector ${signed(outcome.sector_return_pct)}` : 'Pending'}>{signed(value)}</td>
          })}
        </tr>)}</tbody>
      </table>
    </div>
    {!events.length && <p className="inner-note">No outcomes match this filter.</p>}
    <p className="inner-note">A dash marks a pending measurement. The tracker includes events with suppressed alerts.</p>
  </section>
}

export function Modal({ title, onClose, children }) {
  const dialog = useRef(null)
  useEffect(() => {
    const element = dialog.current
    element.showModal()
    return () => element.close()
  }, [])
  return <dialog ref={dialog} className="panel modal" aria-label={title} onCancel={(event) => { event.preventDefault(); onClose() }} onClick={(event) => { if (event.target === dialog.current) onClose() }}>
    <div className="modal-content">
      <div className="card-header"><h2>{title}</h2><button type="button" className="button icon-button" aria-label="Close dialog" onClick={onClose}><X size={17} /></button></div>
      {children}
    </div>
  </dialog>
}

export function Filing({ event, demo, onClose }) {
  return <Modal title="Filing details" onClose={onClose}>
    <div className="modal-body">
      <EventBadge event={event} />
      <h3>{event.company}</h3>
      <dl className="filing-fields">
        <div><dt>Filing reference</dt><dd>{event.source_id}</dd></div>
        <div><dt>Exchange</dt><dd>{event.exchange}</dd></div>
        <div><dt>Published</dt><dd>{shortDay(event.published_at)} · {time(event.published_at)} IST</dd></div>
        <div><dt>Contract status</dt><dd>{statusLabel(event.contract_status)}</dd></div>
      </dl>
      {event.notes && <p>{event.notes}</p>}
      {demo || event.paper?.audit.mode === 'fixture' ? <p className="method-note"><FileText size={15} />Fictional sample filing.</p> : event.source_url && <a className="button small" target="_blank" rel="noreferrer" href={event.source_url}>Open filing <ArrowUpRight size={14} /></a>}
    </div>
  </Modal>
}

export function AlertPreview({ event, demo, onClose }) {
  const [copied, setCopied] = useState(false)
  const preview = useRef(null)
  const history = event.history.next_day
  const reaction = event.kind === 'win' ? 'positive' : 'negative'
  const text = [
    demo ? 'SignalDesk · Demo alert' : 'SignalDesk · Alert preview',
    event.decision.eligible ? 'ELIGIBLE FOR ALERT' : 'SUPPRESSED',
    `${event.company} (${event.ticker}) · ${event.exchange}`,
    `${event.kind === 'win' ? 'Order win' : 'Order cancellation'} · ${event.verified ? 'Exchange filing verified' : 'Source verification pending'}`,
    '',
    `${event.kind === 'win' ? 'Order value' : 'Cancelled value'} · ${money(event.order_value_cr)}`,
    `Annual revenue · ${money(event.annual_revenue_cr)}`,
    `Share of revenue · ${percent(event.decision.materiality_pct)}`,
    event.duration_months && `Execution period · ${event.duration_months} months`,
    '',
    `Comparable events · ${history.count}`,
    history.count > 0 && `Directional 1D reactions · ${history.successes}/${history.count} ${reaction} (${percent(100 * history.successes / history.count)})`,
    `Median 1D excess return · ${signed(history.median)}`,
    'Calibrated prediction · Unavailable',
    ...event.decision.reasons,
    event.notes && `Filing context · ${event.notes}`,
    (demo || event.paper?.audit.mode === 'fixture') && 'Fictional sample data.',
  ].filter((line) => line !== false && line != null).join('\n')

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
    } catch {
      preview.current.focus()
      preview.current.select()
    }
  }

  return <Modal title="Telegram alert preview" onClose={onClose}>
    <div className="modal-body">
      <textarea aria-label="Telegram alert text" className="alert-message" ref={preview} value={text} readOnly rows={15} />
      <button type="button" className="button primary" onClick={copy}>{copied ? <Check size={16} /> : <Copy size={16} />}{copied ? 'Copied' : 'Copy alert text'}</button>
      <p className="method-note"><Send size={14} />Telegram delivery is disconnected in this workspace.</p>
    </div>
  </Modal>
}
