import { useMemo, useState } from 'react'
import {
  Activity, AlertTriangle, ArrowDownRight, ArrowUpRight, BarChart3, CheckCircle2,
  ExternalLink, Flame, GitMerge, Layers3, RefreshCw, Search, ShieldCheck, TrendingUp, Zap,
} from 'lucide-react'
import { useSnapshot } from './CoreViews'
import { AnimatedNumber, TiltCard } from './LiveCommandCenter'

const fmt = (v, d = 0) => v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d })
const signed = (v, d = 2) => v == null ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(d)}%`
const human = s => (s || 'Unknown').replaceAll('_', ' ')
const when = v => v && !Number.isNaN(new Date(v).getTime())
  ? new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + ' IST'
  : 'Pending'

const PATTERN_META = {
  accumulation_up: { label: 'Accumulation ↑', cls: 'st-good' },
  coiling_buildup: { label: 'Coiling Buildup', cls: 'st-info' },
  distribution_down: { label: 'Distribution ↓', cls: 'st-warn' },
  volatile_surge: { label: 'Volatile Surge', cls: 'st-info' },
}

const COHORT_META = {
  both_agree: { label: 'Combined · Agree', cls: 'st-good' },
  both_disagree: { label: 'Conflicting Signals', cls: 'st-warn' },
  fundamental_alone: { label: 'Fundamental Only', cls: 'st-info' },
  technical_alone: { label: 'Technical Only', cls: 'st-info' },
}

function ScoreMeter({ label, value, tone = '#38bdf8' }) {
  const known = value != null
  const pct = known ? Math.max(4, Math.min(100, value * 100)) : 0
  return (
    <div style={{ minWidth: 112 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.72rem', marginBottom: 4 }}>
        <span style={{ color: 'var(--s3d-text-soft)' }}>{label}</span>
        <strong style={{ color: known ? 'var(--s3d-text)' : 'var(--s3d-text-soft)', fontVariantNumeric: 'tabular-nums' }}>
          {known ? value.toFixed(2) : 'Unknown'}
        </strong>
      </div>
      <div className="s3d-bar-track" style={{ height: 6 }}>
        <div className="s3d-bar-fill" style={{ width: `${pct}%`, background: known ? tone : 'transparent' }} />
      </div>
    </div>
  )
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
      <line x1="0" x2={w} y1={h - (1.0 / hi) * (h - 4) - 2} y2={h - (1.0 / hi) * (h - 4) - 2} stroke="rgba(148,163,184,0.3)" strokeDasharray="2 2" strokeWidth="1" />
      {values.map((v, idx) => {
        const bh = Math.max(3, Math.min(h - 2, (v / hi) * (h - 4)))
        const x = idx * (bw + gap)
        return (
          <rect key={idx} x={x} y={h - bh} width={bw} height={bh} rx={1.5} fill={v >= 1.5 ? color : 'rgba(148,163,184,0.38)'}>
            <title>{`Day ${idx + 1}: ${v.toFixed(2)}× baseline`}</title>
          </rect>
        )
      })}
    </svg>
  )
}

export function DriftWatchView({ refreshTick = 0 }) {
  const [mode, setMode] = useState('technical')
  const [windowKey, setWindowKey] = useState('5')
  const [pattern, setPattern] = useState('all')
  const [capFilter, setCapFilter] = useState('all')
  const [cohortFilter, setCohortFilter] = useState('all')
  const [query, setQuery] = useState('')
  const [scanTick, setScanTick] = useState(0)
  const [triggerMsg, setTriggerMsg] = useState('')
  const [busy, setBusy] = useState(false)

  const { data, error } = useSnapshot(`/api/driftwatch/volume-surge?t=${refreshTick}-${scanTick}`, 15000)
  const { data: corr } = useSnapshot(`/api/intelligence/correlated?window=${windowKey}&t=${refreshTick}-${scanTick}`, 20000)
  const { data: eqLive } = useSnapshot(`/api/driftwatch/equities/live?t=${refreshTick}-${scanTick}`, 20000)
  const { data: journal } = useSnapshot(`/api/driftwatch/paper-journal?limit=60&t=${refreshTick}-${scanTick}`, 25000)

  const scan = data?.scan
  const win = scan?.windows?.[windowKey]

  const filteredTech = useMemo(() => {
    const items = win?.items || []
    const q = query.trim().toLowerCase()
    return items.filter(item => {
      if (pattern !== 'all' && item.pattern !== pattern) return false
      if (capFilter !== 'all' && item.cap_category !== capFilter) return false
      if (q && !`${item.ticker} ${item.name} ${item.isin}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [win, pattern, capFilter, query])

  const filteredCorr = useMemo(() => {
    const items = corr?.items || []
    const q = query.trim().toLowerCase()
    return items.filter(item => {
      if (cohortFilter !== 'all' && item.cohort !== cohortFilter) return false
      if (q && !`${item.ticker} ${item.company_name} ${item.company_key}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [corr, cohortFilter, query])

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
        <h2>{error ? 'DriftWatch 2.0 unavailable' : 'Loading DriftWatch 2.0 intelligence…'}</h2>
        <p>{error || 'Reading >₹600 Cr NSE abnormal volume, drift, and correlation signals.'}</p>
      </section>
    )
  }

  const accCount = win?.pattern_counts?.accumulation_up || 0
  const coilCount = win?.pattern_counts?.coiling_buildup || 0
  const distCount = win?.pattern_counts?.distribution_down || 0
  const cCounts = corr?.active_cohort_counts || {}
  const lCounts = corr?.ledger_cohort_counts || {}

  return (
    <div className="s3d-command">
      {/* 4 3D Hero KPI Cards */}
      <section className="s3d-kpi-grid" aria-label="DriftWatch 2.0 and correlation telemetry">
        <TiltCard className="s3d-kpi kpi-cyan" onClick={() => setMode('technical')}>
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><Layers3 size={18} /></span>
            <span className="s3d-kpi-label">Universe &gt; ₹600 Cr</span>
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={scan?.universe?.universe_count || data.universe_summary?.securities || 0} /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(win?.evaluated_stocks || 0)}</strong> scored · {scan?.latest_session_date || '—'}</span>
          </div>
        </TiltCard>

        <TiltCard className="s3d-kpi kpi-emerald" onClick={() => setMode('technical')}>
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><Zap size={18} /></span>
            <span className="s3d-kpi-label">{windowKey}d Volume Surges</span>
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={win?.abnormal_surge_count || 0} /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(accCount)}</strong> up · <strong>{fmt(coilCount)}</strong> coiling · <strong>{fmt(distCount)}</strong> down</span>
          </div>
        </TiltCard>

        <TiltCard className="s3d-kpi kpi-violet" onClick={() => { setMode('correlated'); setCohortFilter('both_agree') }}>
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><GitMerge size={18} /></span>
            <span className="s3d-kpi-label">Combined Agreement</span>
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={cCounts.both_agree || 0} /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(cCounts.both_disagree || 0)}</strong> conflicts · <strong>{fmt(cCounts.fundamental_alone || 0)}</strong> fund-only</span>
          </div>
        </TiltCard>

        <TiltCard className="s3d-kpi kpi-amber" onClick={() => setMode('correlated')}>
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><Flame size={18} /></span>
            <span className="s3d-kpi-label">Pre-Outcome Ledger</span>
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={corr?.ledger_total_signals || 0} /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(lCounts.both_agree || 0)}</strong> agree · <strong>{fmt(lCounts.both_disagree || 0)}</strong> conflict · <strong>{fmt(lCounts.technical_alone || 0)}</strong> tech</span>
          </div>
        </TiltCard>
      </section>

      {/* Primary Mode Switch + Controls */}
      <section className="s3d-toolbar">
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          <div className="s3d-pills" role="group" aria-label="View mode">
            <button type="button" aria-pressed={mode === 'technical'} onClick={() => setMode('technical')}>DriftWatch (8 Metrics)</button>
            <button type="button" aria-pressed={mode === 'intraday'} onClick={() => setMode('intraday')}>Live Intraday</button>
            <button type="button" aria-pressed={mode === 'journal'} onClick={() => setMode('journal')}>Paper Journal (₹1L)</button>
            <button type="button" aria-pressed={mode === 'correlated'} onClick={() => setMode('correlated')}>Combined Correlation</button>
          </div>

          <div className="s3d-pills" role="group" aria-label="Session window">
            <button type="button" aria-pressed={windowKey === '5'} onClick={() => setWindowKey('5')}>5 Sessions</button>
            <button type="button" aria-pressed={windowKey === '14'} onClick={() => setWindowKey('14')}>14 Sessions</button>
          </div>

          {mode === 'technical' ? (
            <>
              <div className="s3d-pills" role="group" aria-label="Volume pattern filter">
                {[['all', 'All'], ['accumulation_up', 'Accumulation ↑'], ['coiling_buildup', 'Coiling'], ['distribution_down', 'Distribution ↓']].map(([id, label]) => (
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
            </>
          ) : (
            <div className="s3d-pills" role="group" aria-label="Correlation cohort filter">
              {[
                ['all', 'All Signals'],
                ['both_agree', 'Both Agree'],
                ['both_disagree', 'Conflicts'],
                ['fundamental_alone', 'Fundamental Only'],
                ['technical_alone', 'Technical Only'],
              ].map(([id, label]) => (
                <button key={id} type="button" aria-pressed={cohortFilter === id} onClick={() => setCohortFilter(id)}>{label}</button>
              ))}
            </div>
          )}
        </div>

        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <label className="s3d-search-box" style={{ minWidth: 210 }}>
            <Search size={15} />
            <input aria-label="Search ticker or company" placeholder="Filter ticker or company…" value={query} onChange={e => setQuery(e.target.value)} />
          </label>
          <button type="button" className="s3d-ghost-btn" disabled={busy || data.scanning} onClick={runScan}>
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

      {/* MODE 1: Independent DriftWatch 2.0 (All 8 Metrics) */}
      {mode === 'technical' && (
        <section key={`tech-${windowKey}-${pattern}-${capFilter}`} className="s3d-panel s3d-card s3d-route-stage" data-dir="pop" style={{ padding: '20px 22px' }}>
          <div className="s3d-panel-head">
            <div>
              <span className="s3d-eyebrow">Independent Technical Engine · All 8 Behaviour Metrics</span>
              <h2>Top {windowKey}-Session Abnormal Volume &amp; Drift Candidates</h2>
            </div>
            <span className="s3d-pill-muted">
              Showing {fmt(filteredTech.length)} · {scan?.generated_at ? `Updated ${when(scan.generated_at)}` : 'No scan yet'}
            </span>
          </div>

          {!filteredTech.length ? (
            <div className="s3d-empty"><Layers3 size={24} /><p>No stocks match this filter.</p></div>
          ) : (
            <div className="s3d-clean-list">
              {filteredTech.slice(0, 60).map((item, idx) => {
                const pMeta = PATTERN_META[item.pattern] || { label: item.pattern, cls: 'st-info' }
                const up = item.price_drift_pct >= 0
                return (
                  <div
                    key={item.ticker}
                    className="s3d-clean-row"
                    style={{ borderRadius: 16, background: 'var(--s3d-surface-soft)', border: '1px solid var(--s3d-border)', flexWrap: 'wrap' }}
                  >
                    <span className="s3d-step-pill" style={{ color: 'var(--s3d-accent)', borderColor: 'var(--s3d-border-hi)' }}>#{idx + 1}</span>
                    <div className="s3d-clean-row-body" style={{ minWidth: 210 }}>
                      <div className="s3d-clean-row-top">
                        <strong>{item.ticker}</strong>
                        <span className="s3d-pill-muted">{item.cap_category} · ₹{fmt(item.market_cap_crore, 0)} Cr</span>
                        <span className={`s3d-status ${pMeta.cls}`}>{pMeta.label}</span>
                        {item.pv_divergence && item.pv_divergence !== 'neutral' && (
                          <span className="s3d-pill-muted">{human(item.pv_divergence)}</span>
                        )}
                      </div>
                      <p>
                        {item.name} · Close ₹{fmt(item.latest_close, 2)} ({signed(item.latest_day_pct)}) · Liquidity context: ₹{fmt(item.recent_avg_turnover_cr, 1)} Cr/day
                      </p>
                    </div>

                    <VolumeSparkBars values={item.spark_rvol} pattern={item.pattern} />

                    <div style={{ display: 'flex', gap: 14, alignItems: 'center', fontVariantNumeric: 'tabular-nums', flexWrap: 'wrap' }}>
                      <div style={{ textAlign: 'right' }}>
                        <small style={{ display: 'block', fontSize: '0.68rem', color: 'var(--s3d-text-soft)' }}>5d / 14d RVOL</small>
                        <strong style={{ fontSize: '0.94rem', color: 'var(--s3d-accent)' }}>
                          {(item.rvol_5d ?? item.window_surge_ratio).toFixed(1)}× / {(item.rvol_14d ?? item.window_surge_ratio).toFixed(1)}×
                        </strong>
                      </div>
                      <div style={{ textAlign: 'right' }}>
                        <small style={{ display: 'block', fontSize: '0.68rem', color: 'var(--s3d-text-soft)' }}>Accel / Streak</small>
                        <strong style={{ fontSize: '0.9rem' }}>
                          {(item.volume_acceleration ?? 1).toFixed(2)}× · {item.consecutive_high_vol_sessions ?? 0}d
                        </strong>
                      </div>
                      <div style={{ textAlign: 'right' }}>
                        <small style={{ display: 'block', fontSize: '0.68rem', color: 'var(--s3d-text-soft)' }}>Consistency</small>
                        <strong style={{ fontSize: '0.9rem' }}>{((item.trend_consistency ?? 0) * 100).toFixed(0)}%</strong>
                      </div>
                      <div style={{ textAlign: 'right', minWidth: 64 }}>
                        <small style={{ display: 'block', fontSize: '0.68rem', color: 'var(--s3d-text-soft)' }}>{windowKey}d Drift</small>
                        <strong style={{ fontSize: '0.9rem', color: up ? 'var(--s3d-emerald)' : 'var(--s3d-rose)', display: 'inline-flex', alignItems: 'center', gap: 2 }}>
                          {up ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}
                          {signed(item.price_drift_pct)}
                        </strong>
                      </div>
                      <div style={{ textAlign: 'right', minWidth: 50 }}>
                        <small style={{ display: 'block', fontSize: '0.68rem', color: 'var(--s3d-text-soft)' }}>Tech Str</small>
                        <strong style={{ fontSize: '0.95rem', color: 'var(--s3d-emerald)' }}>
                          {(item.technical_signal_strength ?? (item.surge_score / 100)).toFixed(2)}
                        </strong>
                      </div>
                      <div style={{ display: 'flex', gap: 6 }}>
                        {item.isin && (
                          <a href={`#companies?company=${encodeURIComponent(item.isin)}`} className="s3d-icon-btn" title={`Open ${item.ticker} in SignalDesk`}>
                            <ArrowUpRight size={14} />
                          </a>
                        )}
                        <a href={`https://www.tradingview.com/chart/?symbol=${encodeURIComponent(item.chart_symbol)}&interval=5`} target="_blank" rel="noreferrer" className="s3d-icon-btn" title={`TradingView 5m chart`}>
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
      )}

      {/* MODE 2: Independent & Combined Correlation Layer */}
      {mode === 'correlated' && (
        <section key={`corr-${windowKey}-${cohortFilter}`} className="s3d-panel s3d-card s3d-route-stage" data-dir="pop" style={{ padding: '20px 22px' }}>
          <div className="s3d-panel-head">
            <div>
              <span className="s3d-eyebrow">Non-Blocking Correlation Layer · SignalDesk + DriftWatch 2.0</span>
              <h2>Independent &amp; Combined Intelligence Signals</h2>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <span className="s3d-pill-live"><CheckCircle2 size={12} /> SignalDesk: {corr?.engines?.signaldesk?.status || 'running'}</span>
              <span className="s3d-pill-live"><CheckCircle2 size={12} /> DriftWatch: {corr?.engines?.driftwatch?.status || 'running'}</span>
            </div>
          </div>

          {!filteredCorr.length ? (
            <div className="s3d-empty"><GitMerge size={24} /><p>No correlated signals match this cohort filter right now.</p></div>
          ) : (
            <div className="s3d-clean-list">
              {filteredCorr.slice(0, 60).map(item => {
                const cMeta = COHORT_META[item.cohort] || { label: human(item.cohort), cls: 'st-info' }
                const s = item.scores || {}
                return (
                  <div
                    key={item.signal_id}
                    className="s3d-clean-row"
                    style={{ borderRadius: 16, background: 'var(--s3d-surface-soft)', border: '1px solid var(--s3d-border)', flexWrap: 'wrap', gap: 16 }}
                  >
                    <div className="s3d-clean-row-body" style={{ minWidth: 230 }}>
                      <div className="s3d-clean-row-top">
                        <strong>{item.ticker}</strong>
                        <span className={`s3d-status ${cMeta.cls}`}>
                          {item.cohort === 'both_disagree' && <AlertTriangle size={11} style={{ marginRight: 4 }} />}
                          {cMeta.label}
                        </span>
                        <span className="s3d-pill-muted">{human(item.alert_classification)}</span>
                      </div>
                      <p>
                        {item.fundamental?.headline
                          ? `News: ${item.fundamental.headline}`
                          : item.technical
                            ? `Unexplained market activity · 5d RVOL ${item.technical.rvol_5d}× · ${human(item.technical.pattern)} (${signed(item.technical.price_drift_pct)})`
                            : item.company_name}
                      </p>
                    </div>

                    <div style={{ display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap' }}>
                      <ScoreMeter label="Fundamental" value={s.fundamental_significance} tone="#818cf8" />
                      <ScoreMeter label="Evidence Qual" value={s.fundamental_evidence_quality} tone="#38bdf8" />
                      <ScoreMeter label="Technical Str" value={s.technical_signal_strength} tone={item.cohort === 'both_disagree' ? '#f59e0b' : '#10b981'} />
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </section>
      )}

      {/* MODE 2: Live Intraday NSE Equity DriftWatch (>600 Cr) */}
      {mode === 'intraday' && (
        <section key="eq-intraday-live" className="s3d-panel s3d-card s3d-route-stage" data-dir="pop" style={{ padding: '20px 22px' }}>
          <div className="s3d-panel-head">
            <div>
              <p className="s3d-eyebrow">NSE Live Intraday · 09:20–15:25 IST · Closed-Candle Lifecycle</p>
              <h2>Live Abnormal-Volume &amp; Breakout Stocks</h2>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <span className="s3d-pill-live">
                <Activity size={12} /> {eqLive?.latest?.scanned_at ? `Scanned ${when(eqLive.latest.scanned_at)}` : 'Awaiting first NSE intraday sweep (09:20 IST)'}
              </span>
              {eqLive?.latest?.sweep && (
                <span className="s3d-pill-muted">
                  {fmt(eqLive.latest.sweep.quotes_acquired)} quotes · {fmt(eqLive.latest.sweep.abnormal_movers_count)} abnormal movers
                </span>
              )}
            </div>
          </div>

          {!(eqLive?.latest?.items?.length || eqLive?.latest?.top_movers?.length) ? (
            <div className="s3d-empty">
              <Zap size={24} />
              <p>Live intraday equity DriftWatch runs automatically every 5 minutes during NSE market hours (09:20–15:25 IST) across all &gt;₹600 Cr NSE stocks.</p>
            </div>
          ) : (
            <div className="s3d-clean-list">
              {(eqLive.latest.items || []).map(item => {
                const bull = ['breakout_up', 'bullish_drift'].includes(item.technical_direction)
                const bear = ['breakout_down', 'bearish_drift'].includes(item.technical_direction)
                const mtf = item.mtf_structure || {}
                return (
                  <div
                    key={item.ticker}
                    className="s3d-clean-row"
                    style={{ borderRadius: 16, background: 'var(--s3d-surface-soft)', border: '1px solid var(--s3d-border)', flexWrap: 'wrap', gap: 16 }}
                  >
                    <div className="s3d-clean-row-body" style={{ minWidth: 250 }}>
                      <div className="s3d-clean-row-top">
                        <strong>{item.ticker}</strong>
                        <span className={`s3d-status ${bull ? 'st-good' : bear ? 'st-warn' : 'st-info'}`}>
                          {bull ? <ArrowUpRight size={12} style={{ marginRight: 3 }} /> : bear ? <ArrowDownRight size={12} style={{ marginRight: 3 }} /> : null}
                          {mtf.headline || human(item.technical_direction)}
                        </span>
                        {item.qualifies_for_alert && <span className="s3d-pill-live">Alert Qualified</span>}
                        <span className="s3d-pill-muted">₹{fmt(item.market_cap_crore)} Cr · {item.cap_category}</span>
                      </div>
                      <p>
                        ₹{fmt(item.ltp, 2)} ({signed(item.day_pct)}) · Pace RVOL <strong>{item.intraday_rvol != null ? `${item.intraday_rvol.toFixed(2)}×` : '—'}</strong> · Turnover ₹{fmt(item.today_turnover_cr, 1)} Cr
                        {item.episode?.level ? ` · Key level ₹${fmt(item.episode.level, 2)} (${item.episode.timeframe || '5m'})` : ''}
                      </p>
                      {mtf.interpretation && <p style={{ fontSize: '0.8rem', opacity: 0.85 }}>{mtf.interpretation}</p>}
                    </div>
                    <div style={{ display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap' }}>
                      <ScoreMeter label="Tech Strength" value={item.technical_strength} tone={bull ? '#10b981' : bear ? '#f43f5e' : '#38bdf8'} />
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </section>
      )}

      {/* MODE 3: Visual ₹1,00,000 Paper-Trade Journal (Entry vs 15:30 IST / Close Screenshots) */}
      {mode === 'journal' && (
        <section key="eq-comm-paper-journal" className="s3d-panel s3d-card s3d-route-stage" data-dir="pop" style={{ padding: '20px 22px' }}>
          <div className="s3d-panel-head">
            <div>
              <p className="s3d-eyebrow">₹1,00,000 Simulated Entry Per Signal · Point-in-Time Entry vs. 15:30 IST / Close Charts</p>
              <h2>DriftWatch 2.0 Visual Paper-Trade Journal</h2>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <span className="s3d-pill-live">
                Total: {fmt(journal?.total_trades || 0)} · Open: {fmt(journal?.open_trades || 0)} · Settled: {fmt(journal?.settled_trades || 0)}
              </span>
              <span className="s3d-pill-muted">
                Win rate: {journal?.win_rate_pct != null ? `${journal.win_rate_pct}%` : '—'} · Net PnL: ₹{fmt(journal?.total_net_pnl_inr || 0)}
              </span>
            </div>
          </div>

          {!journal?.trades?.length ? (
            <div className="s3d-empty">
              <BarChart3 size={24} />
              <p>Every DriftWatch 2.0 stock and commodity conclusion automatically records a ₹1,00,000 paper trade with an Entry screenshot and settles at 15:30 IST (or MCX close) with a Close screenshot.</p>
            </div>
          ) : (
            <div className="s3d-clean-list">
              {journal.trades.map(t => {
                const isLong = t.direction === 'long'
                const settled = t.status === 'settled'
                const posPnl = (t.net_pnl_inr || 0) >= 0
                const eFile = t.entry_chart_path ? t.entry_chart_path.split('/').pop() : null
                const cFile = t.close_chart_path ? t.close_chart_path.split('/').pop() : null
                return (
                  <div
                    key={t.trade_id}
                    className="s3d-clean-row"
                    style={{ borderRadius: 16, background: 'var(--s3d-surface-soft)', border: '1px solid var(--s3d-border)', flexDirection: 'column', alignItems: 'stretch', gap: 12 }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                      <div className="s3d-clean-row-top">
                        <span className="s3d-pill-muted">{t.asset_class.toUpperCase()}</span>
                        <strong>{t.symbol}</strong>
                        <span className={`s3d-status ${isLong ? 'st-good' : 'st-warn'}`}>{t.direction.toUpperCase()}</span>
                        <span className="s3d-pill-muted">Entry ₹{fmt(t.entry_price, 2)} · {when(t.entry_at)}</span>
                      </div>
                      <span className={`s3d-status ${!settled ? 'st-info' : posPnl ? 'st-good' : 'st-warn'}`}>
                        {settled
                          ? `Net ₹${t.net_pnl_inr >= 0 ? '+' : ''}${fmt(t.net_pnl_inr, 0)} (${signed(t.net_return_pct)}) · ₹1,00,000 → ₹${fmt(t.final_value_inr, 0)}`
                          : `OPEN · Settles ${when(t.settle_after)}`}
                      </span>
                    </div>
                    <p style={{ margin: 0, fontSize: '0.84rem', color: 'var(--s3d-text-soft)' }}>
                      {t.conclusion} · Strength {Number(t.technical_strength || 0).toFixed(2)}
                      {settled && t.mfe_pct != null ? ` · MFE +${Number(t.mfe_pct).toFixed(2)}% (₹${fmt(t.mfe_inr, 0)}) · MAE ${Number(t.mae_pct).toFixed(2)}% (₹${fmt(t.mae_inr, 0)})` : ''}
                    </p>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12 }}>
                      <div style={{ background: '#0b1120', borderRadius: 10, padding: 8, border: '1px solid var(--s3d-border)' }}>
                        <div style={{ fontSize: '0.74rem', color: '#94a3b8', marginBottom: 6 }}>Entry Point-in-Time Chart (No Future Candles)</div>
                        {eFile ? (
                          <img src={`/api/driftwatch/paper-journal/charts/${eFile}`} alt={`${t.symbol} entry`} style={{ width: '100%', borderRadius: 6, display: 'block' }} />
                        ) : <div style={{ padding: 24, textAlign: 'center', color: '#64748b' }}>Entry chart unavailable</div>}
                      </div>
                      <div style={{ background: '#0b1120', borderRadius: 10, padding: 8, border: '1px solid var(--s3d-border)' }}>
                        <div style={{ fontSize: '0.74rem', color: '#94a3b8', marginBottom: 6 }}>15:30 IST / Close Outcome Chart</div>
                        {cFile ? (
                          <img src={`/api/driftwatch/paper-journal/charts/${cFile}`} alt={`${t.symbol} close`} style={{ width: '100%', borderRadius: 6, display: 'block' }} />
                        ) : <div style={{ padding: 24, textAlign: 'center', color: '#64748b' }}>Awaiting automatic 15:30 IST / session closeout screenshot…</div>}
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </section>
      )}

      <footer className="s3d-footer-note">
        <ShieldCheck size={15} />
        <span>SignalDesk and DriftWatch 2.0 run independently — neither blocks the other. Scores are signal-strength measurements, not profit probabilities; real trading remains disabled.</span>
      </footer>
    </div>
  )
}
