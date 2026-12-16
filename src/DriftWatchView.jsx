import { useMemo, useState } from 'react'
import {
  Activity, ArrowDownRight, ArrowUpRight, BarChart3, ExternalLink,
  Flame, Layers3, RefreshCw, Search, ShieldCheck, TrendingUp, Zap,
} from 'lucide-react'
import { useSnapshot } from './CoreViews'
import { AnimatedNumber, TiltCard } from './LiveCommandCenter'

const fmt = (v, d = 0) => v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d })
const signed = (v, d = 2) => v == null ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(d)}%`
const when = v => v && !Number.isNaN(new Date(v).getTime())
  ? new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + ' IST'
  : 'Pending'

const PATTERN_META = {
  accumulation_up: { label: 'Accumulation ↑', cls: 'st-good' },
  coiling_buildup: { label: 'Coiling Buildup', cls: 'st-info' },
  distribution_down: { label: 'Distribution ↓', cls: 'st-warn' },
  volatile_surge: { label: 'Volatile Surge', cls: 'st-info' },
}

function VolumeSparkBars({ values = [], pattern }) {
  if (!values.length) return null
  const hi = Math.max(2.5, ...values)
  const color = pattern === 'accumulation_up' ? '#10b981' : pattern === 'distribution_down' ? '#f43f5e' : '#38bdf8'
  const w = 104
  const h = 28
  const gap = 2
  const bw = Math.max(3, (w - gap * (values.length - 1)) / values.length)
  return (
    <svg viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-label="Daily relative volume sparkbars" style={{ display: 'block', flexShrink: 0 }}>
      {/* 1.0x baseline guide */}
      <line x1="0" x2={w} y1={h - (1.0 / hi) * (h - 4) - 2} y2={h - (1.0 / hi) * (h - 4) - 2} stroke="rgba(148,163,184,0.3)" strokeDasharray="2 2" strokeWidth="1" />
      {values.map((v, idx) => {
        const bh = Math.max(3, Math.min(h - 2, (v / hi) * (h - 4)))
        const x = idx * (bw + gap)
        const isHot = v >= 1.5
        return (
          <rect
            key={idx}
            x={x}
            y={h - bh}
            width={bw}
            height={bh}
            rx={1.5}
            fill={isHot ? color : 'rgba(148,163,184,0.38)'}
          >
            <title>{`Day ${idx + 1}: ${v.toFixed(2)}x baseline`}</title>
          </rect>
        )
      })}
    </svg>
  )
}

export function DriftWatchView({ refreshTick = 0 }) {
  const [windowKey, setWindowKey] = useState('5')
  const [pattern, setPattern] = useState('all')
  const [capFilter, setCapFilter] = useState('all')
  const [query, setQuery] = useState('')
  const [scanTick, setScanTick] = useState(0)
  const [triggerMsg, setTriggerMsg] = useState('')
  const [busy, setBusy] = useState(false)

  const { data, error } = useSnapshot(`/api/driftwatch/volume-surge?t=${refreshTick}-${scanTick}`, 12000)

  const scan = data?.scan
  const win = scan?.windows?.[windowKey]

  const filtered = useMemo(() => {
    const items = win?.items || []
    const q = query.trim().toLowerCase()
    return items.filter(item => {
      if (pattern !== 'all' && item.pattern !== pattern) return false
      if (capFilter !== 'all' && item.cap_category !== capFilter) return false
      if (q && !`${item.ticker} ${item.name} ${item.isin}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [win, pattern, capFilter, query])

  async function runScan() {
    setBusy(true)
    setTriggerMsg('')
    try {
      const resp = await fetch('/api/driftwatch/volume-surge/scan', { method: 'POST' })
      const val = await resp.json()
      setTriggerMsg(val.message || 'Scan triggered.')
      setTimeout(() => setScanTick(n => n + 1), 2500)
    } catch (err) {
      setTriggerMsg(err.message || 'Scan request failed.')
    } finally {
      setBusy(false)
    }
  }

  if (!data) {
    return (
      <section className="s3d-card s3d-empty">
        <BarChart3 size={26} />
        <h2>{error ? 'DriftWatch 2.0 unavailable' : 'Loading DriftWatch 2.0 volume scanner…'}</h2>
        <p>{error || 'Reading >₹600 Cr NSE abnormal volume-rise & accumulation signals.'}</p>
      </section>
    )
  }

  const accCount = win?.pattern_counts?.accumulation_up || 0
  const coilCount = win?.pattern_counts?.coiling_buildup || 0
  const distCount = win?.pattern_counts?.distribution_down || 0

  return (
    <div className="s3d-command">
      {/* 4 3D Hero KPI Cards */}
      <section className="s3d-kpi-grid" aria-label="DriftWatch 2.0 telemetry">
        <TiltCard className="s3d-kpi kpi-cyan">
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><Layers3 size={18} /></span>
            <span className="s3d-kpi-label">Universe &gt; ₹600 Cr</span>
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={scan?.universe?.universe_count || data.universe_summary?.securities || 0} /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(win?.evaluated_stocks || 0)}</strong> scored up to TCS &amp; Reliance</span>
          </div>
        </TiltCard>

        <TiltCard className="s3d-kpi kpi-emerald">
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><Zap size={18} /></span>
            <span className="s3d-kpi-label">{windowKey}-Day Volume Surges</span>
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={win?.abnormal_surge_count || 0} /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(win?.surge_ge_2x_count || 0)}</strong> stocks at ≥ 2.0× baseline</span>
          </div>
        </TiltCard>

        <TiltCard className="s3d-kpi kpi-violet">
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><TrendingUp size={18} /></span>
            <span className="s3d-kpi-label">Accumulation / Coiling</span>
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={accCount + coilCount} /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(accCount)}</strong> up · <strong>{fmt(coilCount)}</strong> coiling · <strong>{fmt(distCount)}</strong> down</span>
          </div>
        </TiltCard>

        <TiltCard className="s3d-kpi kpi-amber">
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><Flame size={18} /></span>
            <span className="s3d-kpi-label">Latest NSE Session</span>
          </div>
          <div className="s3d-kpi-val" style={{ fontSize: '1.62rem' }}>{scan?.latest_session_date || 'Not scanned'}</div>
          <div className="s3d-kpi-foot">
            <span><strong>{scan?.sessions_count || 0}</strong> official sessions cached</span>
          </div>
        </TiltCard>
      </section>

      {/* Clean Interactive Controls Bar */}
      <section className="s3d-toolbar">
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          <div className="s3d-pills" role="group" aria-label="Session window">
            <button type="button" aria-pressed={windowKey === '5'} onClick={() => setWindowKey('5')}>5 Sessions</button>
            <button type="button" aria-pressed={windowKey === '14'} onClick={() => setWindowKey('14')}>14 Sessions</button>
          </div>
          <div className="s3d-pills" role="group" aria-label="Volume pattern filter">
            {[
              ['all', 'All surges'],
              ['accumulation_up', 'Accumulation ↑'],
              ['coiling_buildup', 'Coiling'],
              ['distribution_down', 'Distribution ↓'],
            ].map(([id, label]) => (
              <button key={id} type="button" aria-pressed={pattern === id} onClick={() => setPattern(id)}>{label}</button>
            ))}
          </div>
          <div className="s3d-pills" role="group" aria-label="Market cap filter">
            {['all', 'Large Cap', 'Mid Cap', 'Small Cap'].map(c => (
              <button key={c} type="button" aria-pressed={capFilter === c} onClick={() => setCapFilter(c)}>
                {c === 'all' ? 'All Caps' : c.replace(' Cap', '')}
              </button>
            ))}
          </div>
        </div>

        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <label className="s3d-search-box" style={{ minWidth: 220 }}>
            <Search size={15} />
            <input aria-label="Search ticker or company" placeholder="Filter ticker or company…" value={query} onChange={e => setQuery(e.target.value)} />
          </label>
          <button
            type="button"
            className="s3d-ghost-btn"
            disabled={busy || data.scanning}
            onClick={runScan}
          >
            <RefreshCw size={14} className={busy || data.scanning ? 'spinning' : ''} />
            {data.scanning ? 'Scanning NSE…' : 'Refresh Scan'}
          </button>
        </div>
      </section>

      {(triggerMsg || data.last_error) && (
        <div className="s3d-dup-banner">
          <Activity size={15} />
          <span>{data.last_error || triggerMsg}</span>
        </div>
      )}

      {/* Ranked Abnormal Volume-Rise Cards */}
      <section className="s3d-panel s3d-card" style={{ padding: '20px 22px' }}>
        <div className="s3d-panel-head">
          <div>
            <span className="s3d-eyebrow">DriftWatch 2.0 · Abnormal Volume Rise</span>
            <h2>Top {windowKey}-Session Accumulation &amp; Surge Candidates</h2>
          </div>
          <span className="s3d-pill-muted">
            Showing {fmt(filtered.length)} of {fmt(win?.items?.length || 0)} · {scan?.generated_at ? `Updated ${when(scan.generated_at)}` : 'No scan yet'}
          </span>
        </div>

        {!scan ? (
          <div className="s3d-empty">
            <BarChart3 size={24} />
            <p>Click <strong>Refresh Scan</strong> to run DriftWatch 2.0 across all &gt;₹600 Cr NSE stocks.</p>
          </div>
        ) : !filtered.length ? (
          <div className="s3d-empty">
            <Layers3 size={24} />
            <p>No stocks match this pattern / market-cap filter.</p>
          </div>
        ) : (
          <div className="s3d-clean-list">
            {filtered.slice(0, 60).map((item, idx) => {
              const pMeta = PATTERN_META[item.pattern] || { label: item.pattern, cls: 'st-info' }
              const up = item.price_drift_pct >= 0
              return (
                <div
                  key={item.ticker}
                  className="s3d-clean-row"
                  style={{
                    borderRadius: 16,
                    background: 'var(--s3d-surface-soft)',
                    border: '1px solid var(--s3d-border)',
                    flexWrap: 'wrap',
                  }}
                >
                  <span className="s3d-step-pill" style={{ color: 'var(--s3d-accent)', borderColor: 'var(--s3d-border-hi)' }}>
                    #{idx + 1}
                  </span>
                  <div className="s3d-clean-row-body" style={{ minWidth: 190 }}>
                    <div className="s3d-clean-row-top">
                      <strong>{item.ticker}</strong>
                      <span className="s3d-pill-muted">{item.cap_category} · ₹{fmt(item.market_cap_crore, 0)} Cr</span>
                      <span className={`s3d-status ${pMeta.cls}`}>{pMeta.label}</span>
                    </div>
                    <p>{item.name} · Close ₹{fmt(item.latest_close, 2)} ({signed(item.latest_day_pct)} last day)</p>
                  </div>

                  <VolumeSparkBars values={item.spark_rvol} pattern={item.pattern} />

                  <div style={{ display: 'flex', gap: 18, alignItems: 'center', fontVariantNumeric: 'tabular-nums', flexWrap: 'wrap' }}>
                    <div style={{ textAlign: 'right' }}>
                      <small style={{ display: 'block', fontSize: '0.7rem', color: 'var(--s3d-text-soft)' }}>{windowKey}d Avg Vol</small>
                      <strong style={{ fontSize: '1.02rem', color: 'var(--s3d-accent)' }}>{item.window_surge_ratio.toFixed(2)}×</strong>
                    </div>
                    <div style={{ textAlign: 'right' }}>
                      <small style={{ display: 'block', fontSize: '0.7rem', color: 'var(--s3d-text-soft)' }}>Latest RVOL</small>
                      <strong style={{ fontSize: '0.96rem', color: item.latest_rvol >= 2 ? 'var(--s3d-emerald)' : 'var(--s3d-text)' }}>{item.latest_rvol.toFixed(2)}×</strong>
                    </div>
                    <div style={{ textAlign: 'right' }}>
                      <small style={{ display: 'block', fontSize: '0.7rem', color: 'var(--s3d-text-soft)' }}>Hot Days</small>
                      <strong style={{ fontSize: '0.92rem' }}>{item.expansion_days}/{item.window_days}</strong>
                    </div>
                    <div style={{ textAlign: 'right', minWidth: 68 }}>
                      <small style={{ display: 'block', fontSize: '0.7rem', color: 'var(--s3d-text-soft)' }}>{windowKey}d Drift</small>
                      <strong style={{ fontSize: '0.92rem', color: up ? 'var(--s3d-emerald)' : 'var(--s3d-rose)', display: 'inline-flex', alignItems: 'center', gap: 2 }}>
                        {up ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}
                        {signed(item.price_drift_pct)}
                      </strong>
                    </div>
                    <div style={{ textAlign: 'right', minWidth: 46 }}>
                      <small style={{ display: 'block', fontSize: '0.7rem', color: 'var(--s3d-text-soft)' }}>Score</small>
                      <strong style={{ fontSize: '0.95rem' }}>{item.surge_score.toFixed(0)}</strong>
                    </div>
                    <div style={{ display: 'flex', gap: 6 }}>
                      {item.isin && (
                        <a
                          href={`#companies?company=${encodeURIComponent(item.isin)}`}
                          className="s3d-icon-btn"
                          title={`Open ${item.ticker} profile in SignalDesk`}
                          aria-label={`Open ${item.ticker} profile`}
                        >
                          <ArrowUpRight size={14} />
                        </a>
                      )}
                      <a
                        href={`https://www.tradingview.com/chart/?symbol=${encodeURIComponent(item.chart_symbol)}&interval=5`}
                        target="_blank"
                        rel="noreferrer"
                        className="s3d-icon-btn"
                        title={`Open ${item.ticker} 5m chart on TradingView`}
                        aria-label={`TradingView ${item.ticker}`}
                      >
                        <ExternalLink size={14} />
                      </a>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      <footer className="s3d-footer-note">
        <ShieldCheck size={15} />
        <span>Hard-wired inside 2.0/ · Official NSE UDiFF Bhavcopy · Ranks purely by abnormal volume surge &amp; accumulation across &gt;₹600 Cr equities (zero cap bias, zero real orders).</span>
      </footer>
    </div>
  )
}
