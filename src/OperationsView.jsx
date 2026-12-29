import { useSnapshot } from './CoreViews'

import { useState } from 'react'

const human = value => String(value || 'unknown').replaceAll('_', ' ')
const when = value => {
  if (!value || Number.isNaN(new Date(value).getTime())) return 'No confirmed attempt'
  return new Date(value).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' }) + ' IST'
}

export function OperationsView({ runtime, refreshTick = 0 }) {
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState('')
  const [error, setError] = useState('')
  const [preview, setPreview] = useState(null)
  const { data: health } = useSnapshot(`/api/health${refreshTick ? `?t=${refreshTick}` : ''}`, 20000)
  const { data: commodity } = useSnapshot(`/api/commodities${refreshTick ? `?t=${refreshTick}` : ''}`, 30000)
  const { data: system } = useSnapshot('/api/system/status', 30000)
  const { data: product } = useSnapshot('/api/product/overview', 60000)
  const { data: broker } = useSnapshot('/api/smartapi/diagnostics', 90000)
  const { data: investigations } = useSnapshot('/api/operations/intelligence-summary', 30000)
  const workers = runtime?.worker_supervision?.alive || {}
  const sources = { ...(runtime?.sources || {}), ...(commodity?.context?.sources || {}) }
  const queue = runtime?.counts?.jobs || []
  const disk = runtime?.storage_housekeeping || {}
  const learning = runtime?.general_learning_feedback || {}
  const routes = runtime?.model_availability || {}
  const quotes = commodity?.context?.mcx_benchmarks?.quotes || {}
  const quoteTimes = Object.values(quotes).map(q => q?.feed_time).filter(Boolean).sort()
  const brokerHosts = broker?.connectivity?.hosts || {}
  const brokerReachable = Object.values(brokerHosts).some(row => row?.ipv4?.ok || row?.ipv6?.ok)
  const growth = disk.growth_forecast || {}
  const capacityDays = growth.bytes_per_day > 0 && disk.disk_free_bytes != null
    ? Math.floor(disk.disk_free_bytes / growth.bytes_per_day) : null
  const sourceFailures = Object.entries(sources).filter(([, row]) => row?.failure_category || row?.source_status === 'unavailable')
  const modelFailures = Object.entries(routes).filter(([, row]) => row?.local_failed_requests_today > 0 || row?.provider_quota_exhausted)
  const change = async (path, body) => {
    setBusy(true); setError(''); setResult('')
    try {
      if (!token) throw new Error('Enter your private administrator token first.')
      const response = await fetch(path, { method: 'POST', headers: {
        'Content-Type': 'application/json', Authorization: `Bearer ${token}`
      }, body: JSON.stringify(body) })
      if (!response.ok) throw new Error(`Administrative request failed (${response.status}).`)
      const payload = await response.json()
      setResult(payload.restart_required ? 'Mode saved and audited. The managed service is restarting; refresh in a few seconds.' : 'Control saved and audited. Refresh to see the new state.')
    } catch (failure) { setError(failure.message) } finally { setBusy(false) }
  }
  const previewCleanup = async () => {
    setBusy(true); setError('')
    try {
      if (!token) throw new Error('Enter your private administrator token first.')
      const response = await fetch('/api/operations/storage-preview', { headers: { Authorization: `Bearer ${token}` } })
      if (!response.ok) throw new Error(`Cleanup preview failed (${response.status}).`)
      setPreview(await response.json())
    } catch (failure) { setError(failure.message) } finally { setBusy(false) }
  }
  return <div className="mp-workspace">
    <section className="s3d-card"><h1>Operating status</h1>
      <p>Process: {human(health?.process)} · Collection: {human(health?.status)} · Mode: {human(runtime?.operating_focus || health?.mode)}</p>
      <p>Saved intent: {human(runtime?.operation?.intent?.mode)} · Telegram: {runtime?.delivery_hold ? 'Held' : runtime?.controls?.telegram ? 'Enabled' : 'Paused'}</p>
      <p>Equities: {['unified', 'equities_only'].includes(runtime?.operating_focus) ? 'Enabled' : 'Disabled'} · Commodities: {['unified', 'commodities_only'].includes(runtime?.operating_focus) ? 'Enabled' : 'Disabled'}</p>
      <p>Backend: {system?.version?.backend_loaded_id || 'unavailable'} · Loaded {when(system?.version?.backend_loaded_at)} · Frontend: {system?.version?.frontend_served?.id || 'unavailable'}</p>
      <p>Broker network: {brokerReachable ? 'At least one Angel host reachable; login unverified here' : 'No reachable host confirmed'} · Latest MCX feed: {when(quoteTimes.at(-1))}</p>
      <p>Stock identities: NSE {product?.coverage?.exchange_rows?.NSE ?? 'unknown'} · BSE traded-session {product?.coverage?.exchange_rows?.BSE ?? 'unknown'} · Market cap: {human(runtime?.market_cap_universe?.last_refresh_error ? 'refresh failed' : 'check dated source coverage')}</p>
      <p>Source failures: {sourceFailures.length} · Model routes reporting failures/quota: {modelFailures.length} · Critique flagged equity analyses: {investigations?.equity_analyses?.critique_flagged ?? 'unavailable'}</p>
      <p>Storage headroom: {capacityDays == null ? 'insufficient measured growth history' : `about ${capacityDays} days at observed growth`} · Commodity AI: {investigations?.commodity_ai_shadow ? 'shadow validation' : 'delivery eligible after review'}</p>
    </section>
    <section className="s3d-card"><h2>Independent discovery</h2>
      <p>Market monitoring: {human(investigations?.independent_market?.status)}. Coverage follows fresh collected quotes; missing prices remain evidence gaps.</p>
      <ul>{(investigations?.independent_market?.events || []).map((row, i) => <li key={i}>{human(row.asset)}: {human(row.state)} · {row.n} · oldest {when(row.oldest)}</li>)}</ul>
      <details><summary>Latest instrument checks and missing evidence</summary><ul>{(investigations?.independent_market?.checks || []).map(row => {
        let evidence = {}; try { evidence = JSON.parse(row.payload || '{}') } catch {}
        return <li key={row.instrument}><strong>{row.instrument}</strong> · {human(row.status)} · {when(row.at)} · {evidence.price ?? 'Price unavailable'} · {(evidence.missing_evidence || [evidence.reason]).filter(Boolean).join('; ')}</li>
      })}</ul></details>
      <details><summary>Recent internal market investigations</summary>
        <p>Price and volume movements initiate background research. Unexplained moves and processing states stay here.</p>
        {(investigations?.independent_market?.investigations || []).map(entry => <details key={entry.id}>
          <summary>{entry.instrument} · {human(entry.state)} · {when(entry.at)}</summary>
          <p>{entry.reason}</p>
          <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(entry.evidence, null, 2)}</pre>
        </details>)}
      </details>
      <p>Institutional research: {human(investigations?.institutional_research?.status)}. Targets stay attributed to their original institution.</p>
      <ul>{(investigations?.institutional_research?.institutions || []).map((row, i) => <li key={i}>{row.institution}: {human(row.status)} · {row.n}</li>)}</ul>
      <p>{investigations?.institutional_research?.reliability}</p>
    </section>
    <section className="s3d-card"><h2>Authenticated operating controls</h2>
      <p>Use the private administrator token from the server. It remains in this browser tab memory and is never placed in a URL.</p>
      <label>Administrator token <input type="password" autoComplete="off" value={token} onChange={event => setToken(event.target.value)} /></label>
      <div className="sd-pipeline-controls">
        <button type="button" disabled={busy} onClick={() => change('/api/live/control', { operating_intent: 'RUNNING', collectors: true })}>Start collection</button>
        <button type="button" disabled={busy} onClick={() => change('/api/live/control', { operating_intent: 'STOPPED' })}>Pause collection</button>
        {['equities_only', 'commodities_only', 'unified'].map(mode => <button type="button" key={mode} disabled={busy} onClick={() => change('/api/operations/mode', { mode })}>{human(mode)}</button>)}
      </div>
      <p>Changing mode restarts the managed service. A saved STOPPED intent remains paused after the restart. Trading stays disabled.</p>
      {result && <p role="status">{result}</p>}{error && <p role="alert">{error}</p>}
    </section>
    <section className="s3d-card"><h2>Workers and collection</h2>
      <p>{Object.values(workers).filter(Boolean).length}/{Object.keys(workers).length} workers alive</p>
      <p>MCX contracts: {Object.keys(quotes).length} observations · newest {when(Object.values(quotes).map(q => q?.acquired_at).filter(Boolean).sort().at(-1))}</p>
      <details><summary>All {Object.keys(sources).length} sources and last successful acquisitions</summary><ul>{Object.entries(sources).map(([name, state]) => <li key={name}><strong>{human(name)}</strong> · {human(state.status || state.source_status)} · Last attempt {when(state.last_attempt_at || state.last_attempt)} · Last success {when(state.last_success_at || state.acquired_at)} {state.skip_reason ? `· Skip: ${human(state.skip_reason)}` : ''} {state.failure_category ? `· Failure: ${human(state.failure_category)}` : ''}</li>)}</ul></details>
      {sourceFailures.length > 0 && <p>Needs attention: {sourceFailures.slice(0, 5).map(([name, row]) => `${human(name)} (${human(row.failure_category || row.source_status)})`).join(' · ')}</p>}
      {!Object.keys(sources).length && <p>No collector attempts recorded yet.</p>}
    </section>
    <section className="s3d-card"><h2>Research and learning</h2>
      <ul>{queue.map((row, i) => <li key={i}>{human(row.stage)} · {human(row.state)} · {row.n}</li>)}</ul>
      <p>General learning: {learning.eligible_records_added ?? 0} new eligible experimental records · independently verified labels remain separately gated.</p>
      <p>Compact memory: {runtime?.compact_memory?.frozen_assessments ?? 0} frozen assessments · {runtime?.compact_memory?.observed_horizons ?? 0} measured horizons · {runtime?.compact_memory?.validated_feedback ?? 0} validated feedback sets.</p>
      <p>Equity investigations: {investigations?.equity_analyses?.total ?? 'unavailable'} · Reviewed: {investigations?.equity_analyses?.reviewed ?? 'unavailable'} · Flagged: {investigations?.equity_analyses?.critique_flagged ?? 'unavailable'} · Abstained: {investigations?.equity_analyses?.abstained ?? 'unavailable'}</p>
      <ul>{Object.entries(investigations?.commodity_investigations || {}).map(([asset, row]) => <li key={asset}>{human(asset)} · {human(row.status)} · Critique {human(row.critique_verdict || row.critique_status)} · {row.requests_used ?? 'unknown'} model requests · {when(row.checked_at)}</li>)}</ul>
    </section>
    <section className="s3d-card"><h2>Storage and AI capacity</h2>
      <p>Disk: {disk.disk_utilization_pct == null ? 'Not measured yet' : `${disk.disk_utilization_pct}% used`} · Free: {disk.disk_free_bytes == null ? 'Unknown' : `${(disk.disk_free_bytes / 2 ** 30).toFixed(2)} GiB`}</p>
      <p>Last housekeeping: {when(disk.at)} · Status: {human(disk.status)}</p>
      <p>Estimated remaining capacity: {capacityDays == null ? 'not yet measurable' : `about ${capacityDays} days at measured whole-disk growth`}</p>
      <ul>{Object.entries(disk.database_bytes || {}).map(([name, bytes]) => <li key={name}>{name}: {(bytes / 2 ** 20).toFixed(1)} MiB {disk.database_growth_bytes?.[name] == null ? '· growth not measured yet' : `· change ${disk.database_growth_bytes[name] >= 0 ? '+' : ''}${(disk.database_growth_bytes[name] / 2 ** 20).toFixed(1)} MiB since prior housekeeping`}</li>)}</ul>
      <button type="button" disabled={busy} onClick={previewCleanup}>Preview safe storage cleanup</button>
      {preview && <p>Dry run: {preview.candidates.length} completed disposable files, {(preview.reclaimable_bytes / 2 ** 20).toFixed(1)} MiB reclaimable. No files deleted.</p>}
      <p>Model routes: {routes && typeof routes === 'object' ? Object.keys(routes).length : 0} reported.</p>
      <details><summary>Gemini usage and route failures</summary><ul>{Object.entries(routes).map(([name, route]) => <li key={name}><strong>{name}</strong> · {route.local_reserved_requests_today ?? 0} requests reserved today · {route.local_failed_requests_today ?? 0} failed · {route.estimated_local_remaining_requests == null ? 'Provider quota unknown' : `${route.estimated_local_remaining_requests} local safety capacity estimated`} {route.reasons?.length ? `· ${route.reasons.join(', ')}` : ''}</li>)}</ul></details>
    </section>
    <p>Storage cleanup runs only on explicitly classified completed disposable files. Review the dry-run policy before any manual cleanup.</p>
  </div>
}

