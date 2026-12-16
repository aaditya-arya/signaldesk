import React, { useEffect, useState } from 'react'

const states = { watching: 'Watching', long: 'Active long', short: 'Active short', exited: 'Exited', archived: 'Archived' }
const label = value => (value || '').replaceAll('_', ' ')
const link = (url, text = 'Official source') => /^https:\/\//i.test(url || '') && <a href={url} target="_blank" rel="noreferrer">{text}</a>
const when = at => at ? new Date(at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) + ' IST' : ''

export function MonitoringLink({ company, catalyst }) {
  if (!company) return null
  const query = new URLSearchParams({ company, ...(catalyst ? { catalyst } : {}) })
  return <a className="button" href={`#monitoring?${query}`}>Monitor {catalyst ? 'catalyst' : 'company'}</a>
}

export function MonitoringView({ query }) {
  const company = query.get('company'), target = query.get('catalyst')
  const [token, setToken] = useState(''), [data, setData] = useState(null), [error, setError] = useState(''), [result, setResult] = useState('')
  const [symbol, setSymbol] = useState(company || ''), [status, setStatus] = useState('watching'), [thesis, setThesis] = useState(''), [priority, setPriority] = useState('normal')
  const [details, setDetails] = useState({}), [busy, setBusy] = useState(false)
  useEffect(() => { setSymbol(company || '') }, [company])

  async function call(path, method = 'GET', body) {
    const response = await fetch(path, { method, headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: body == null ? undefined : JSON.stringify(body) })
    const value = await response.json()
    if (!response.ok) throw new Error(value.detail || `Request failed (${response.status})`)
    return value
  }
  async function load() {
    const value = await call(`/api/monitoring${company ? `?company=${encodeURIComponent(company)}` : ''}`)
    setData(value)
    return value
  }
  function edit(position) {
    setSymbol(position.company_key); setStatus(position.status); setThesis(position.thesis || ''); setPriority(position.priority || 'normal')
    setDetails(Object.fromEntries(['entry_price','quantity','position_size','entry_date','holding_period','invalidation'].map(key => [key, position[key] ?? ''])))
  }
  async function run(action) {
    setBusy(true); setError(''); setResult('')
    try { await action() } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  const loadInitial = () => run(async () => { const value = await load(); if (company && value.positions[0]) edit(value.positions[0]) })
  async function save(e) {
    e.preventDefault()
    await run(async () => {
      const fields = Object.fromEntries(Object.entries(details).map(([key, value]) => [key, ['entry_price','quantity','position_size'].includes(key) ? (value === '' ? null : Number(value)) : key === 'entry_date' && !value ? null : value]))
      const raw = symbol.trim()
      const isMcx = /^MCX:/i.test(raw) || /^(?:NATURALGAS|NATGASMINI|CRUDEOILM?|GOLD(?:M|GUINEA|PETAL|TEN)?|SILVER(?:M|MIC)?)\d{2}[A-Z]{3}\d{2}FUT$/i.test(raw)
      const targetPath = isMcx
        ? `/api/monitoring/commodity-positions/${encodeURIComponent(raw.replace(/^MCX:/i, ''))}`
        : `/api/monitoring/positions/${encodeURIComponent(raw)}`
      await call(targetPath, 'PUT', { status, thesis, priority, ...fields })
      await load(); setResult('Position monitoring saved.')
    })
  }
  async function track(catalyst, tracked, newPriority = catalyst.priority) {
    await run(async () => { await call(`/api/monitoring/catalysts/${catalyst.id}`, 'PUT', { tracked, priority: newPriority || 'normal' }); await load() })
  }
  async function analyse() {
    await run(async () => { await call(`/api/monitoring/analysis/${encodeURIComponent(symbol.trim())}`, 'POST'); setResult('Dossier refresh queued. Refresh this view to check for new evidence.') })
  }

  return <div className="mp-workspace monitor-workspace">
    <section className="mp-card"><h2>Personal monitoring</h2><p>Track positions, thesis evidence and developing company events.</p>
      <div className="monitor-grid"><label>Local control token<input type="password" autoComplete="off" value={token} onChange={e => { setToken(e.target.value); setData(null) }} /></label>
        <button type="button" className="button" onClick={loadInitial} disabled={!token || busy}>{data ? 'Refresh monitoring' : 'Open monitoring'}</button>{company && <a className="button" href="#monitoring">All monitored companies</a>}</div>
      {error && <p role="alert">{error}</p>}{result && <p role="status">{result}</p>}
    </section>
    {data && <>
      <section className="mp-card"><h3>Position and thesis</h3><form onSubmit={save}>
        <div className="monitor-grid"><label>Official ticker or ISIN<input value={symbol} onChange={e => setSymbol(e.target.value)} required /></label>
          <label>Monitoring status<select value={status} onChange={e => setStatus(e.target.value)}>{Object.entries(states).map(([key,name]) => <option key={key} value={key}>{name}</option>)}</select></label>
          <label>Priority<select value={priority} onChange={e => setPriority(e.target.value)}>{['high','normal','low'].map(value => <option key={value}>{value}</option>)}</select></label></div>
        <label>Investment thesis<textarea rows={3} maxLength={4000} value={thesis} onChange={e => setThesis(e.target.value)} /></label>
        <details><summary>Optional position details</summary><div className="monitor-grid">{[['entry_price','Entry price','number'],['quantity','Quantity','number'],['position_size','Position size','number'],['entry_date','Entry date','date'],['holding_period','Holding period','text'],['invalidation','What would invalidate the thesis?','text']].map(([id,title,type]) => <label key={id}>{title}<input type={type} step={type === 'number' ? 'any' : undefined} value={details[id] ?? ''} onChange={e => setDetails({ ...details,[id]:e.target.value })} /></label>)}</div></details>
        <div className="monitor-grid"><button className="button primary" disabled={busy || !symbol.trim()}>Save monitoring</button><button type="button" className="button" disabled={busy || !symbol.trim()} onClick={analyse}>Refresh company dossier</button></div>
      </form>
      {data.positions.map(p => <p key={p.company_key}><button type="button" className="button" onClick={() => edit(p)}>{p.ticker} · {states[p.status]}</button> {p.name}</p>)}</section>
      <section className="mp-card"><h3>Developing catalysts</h3>{data.catalysts.filter(c => company || c.tracked || data.positions.some(p => p.company_key === c.company_key && ['long','short','watching'].includes(p.status))).sort((a,b) => Number(b.id === target)-Number(a.id === target)).map(c => <article className="monitor-record" key={c.id}>
        <strong>{c.ticker} · {label(c.stage)} · {c.status}</strong><p>{c.evidence.quote}</p><p>{when(c.published_at)} · Importance {c.importance.score.toFixed(2)} · {link(c.evidence.source_url)}</p>
        <p>{c.economic_mechanism}. Next: {c.expected_next}.</p><p>{c.importance.rationale}</p><div className="monitor-grid"><button type="button" className="button" disabled={busy} onClick={() => track(c,!c.tracked)}>{c.tracked ? 'Stop tracking' : 'Track updates'}</button><label>Monitoring priority<select value={c.priority || 'normal'} disabled={busy} onChange={e => track(c,c.tracked,e.target.value)}>{['high','normal','low'].map(value => <option key={value}>{value}</option>)}</select></label></div>
        <details><summary>Source timeline</summary>{(c.history || []).map(h => <p key={h.source_event_id}>{when(h.published_at)} · {label(h.stage)} · {link(h.evidence.source_url)}{h.advanced ? '' : ' · Stage unchanged'}</p>)}</details>
      </article>)}{!data.catalysts.some(c => company || c.tracked || data.positions.some(p => p.company_key === c.company_key && ['long','short','watching'].includes(p.status))) && <p>No matching tracked catalysts yet. Open a company or a catalyst from Important news.</p>}</section>
      <section className="mp-card"><h3>Upcoming events</h3>{data.upcoming.map(e => <p key={e.id}>{e.event_date} IST · {e.ticker} · {e.purpose || label(e.kind)} · {link(e.source_url)}</p>)}{!data.upcoming.length && <p>No confirmed upcoming dates in the retained exchange schedule.</p>}</section>
      <section className="mp-card"><h3>Thesis evidence and dossiers</h3>{data.thesis_updates.map(u => <article className="monitor-record" key={u.event_id}><strong>{u.ticker} · {label(u.direction)}</strong><p>{u.mechanism}</p><p>Compare against the saved thesis · {when(u.published_at)} · {link(u.source_url)}</p></article>)}
        {data.dossiers.map(d => <details key={d.company.company_key} className="monitor-record"><summary>{d.company.ticker} · Dossier refreshed {when(d.as_of)}</summary>
          <p>{d.conclusion}</p>{d.financial_trends.map((trend,i) => <p key={i}><strong>{label(trend[0].metric)}</strong> · {trend.map(f => <React.Fragment key={f.id}>{f.period_end}: {f.value} {f.unit} {link(f.source_url,'Source')} · </React.Fragment>)}</p>)}
          <p>Evidence gaps: {d.missing_metrics.map(label).join(', ') || 'None in the requested fields'}</p>
          {(d.historical_precedents || []).map(c => <p key={c.event_id}>{c.development?.title || label(c.mechanism_bucket)} · {when(c.public_at)} · {link(c.source_url,'Historical source')}</p>)}
        </details>)}{!data.dossiers.length && !data.thesis_updates.length && <p>No dossier or new thesis evidence yet.</p>}</section>
    </>}
  </div>
}
