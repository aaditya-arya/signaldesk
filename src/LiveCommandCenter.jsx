import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity, ArrowRight, ArrowUpRight, Bell, CheckCircle2, Clock3,
  Cpu, Database, Filter, Layers3, Radio, ShieldCheck, Sparkles, Zap,
} from 'lucide-react'
import { StocksInFocus } from './StocksInFocus'

const fmt = (v, digits = 0) => v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: digits })
const human = v => (v || 'Unknown').replaceAll('_', ' ')
const when = v => v && !Number.isNaN(new Date(v).getTime())
  ? new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + ' IST'
  : 'Time pending'
const fmtDur = sec => {
  if (sec == null) return '—'
  if (sec < 60) return `${Math.round(sec)}s`
  if (sec < 3600) return `${(sec / 60).toFixed(1)}m`
  return `${(sec / 3600).toFixed(1)}h`
}

export function AnimatedNumber({ value, decimals = 0, suffix = '', showDelta = false }) {
  const num = Number(value ?? 0)
  const [shown, setShown] = useState(num)
  const [delta, setDelta] = useState(0)
  const prevRef = useRef(num)
  const mountedRef = useRef(false)

  useEffect(() => {
    const from = prevRef.current
    const diff = num - from
    prevRef.current = num
    if (mountedRef.current && showDelta && diff !== 0) {
      setDelta(diff)
      const clear = setTimeout(() => setDelta(0), 3400)
      return () => clearTimeout(clear)
    }
    mountedRef.current = true
  }, [num, showDelta])

  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setShown(num)
      return
    }
    const startVal = shown
    let frame, started
    const step = ts => {
      started ??= ts
      const t = Math.min(1, (ts - started) / 720)
      const eased = 1 - (1 - t) ** 3
      setShown(startVal + (num - startVal) * eased)
      if (t < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [num])

  return (
    <span className="s3d-num-wrap">
      <span className="s3d-num">{decimals ? shown.toFixed(decimals) : fmt(Math.round(shown))}{suffix}</span>
      {delta !== 0 && (
        <span className={`s3d-delta ${delta > 0 ? 'up' : 'down'}`}>
          {delta > 0 ? `+${fmt(delta)}` : fmt(delta)}
        </span>
      )}
    </span>
  )
}

export function TiltCard({ className = '', children, onClick, as = 'div', ...rest }) {
  const ref = useRef(null)
  const reduced = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

  const onMove = e => {
    if (reduced || !ref.current) return
    const r = ref.current.getBoundingClientRect()
    const px = (e.clientX - r.left) / r.width
    const py = (e.clientY - r.top) / r.height
    const rx = (0.5 - py) * 6.5
    const ry = (px - 0.5) * 6.5
    ref.current.style.setProperty('--rx', `${rx.toFixed(2)}deg`)
    ref.current.style.setProperty('--ry', `${ry.toFixed(2)}deg`)
    ref.current.style.setProperty('--mx', `${(px * 100).toFixed(1)}%`)
    ref.current.style.setProperty('--my', `${(py * 100).toFixed(1)}%`)
  }
  const onLeave = () => {
    if (!ref.current) return
    ref.current.style.setProperty('--rx', '0deg')
    ref.current.style.setProperty('--ry', '0deg')
  }

  const Tag = onClick ? 'button' : as
  return (
    <Tag
      ref={ref}
      type={Tag === 'button' ? 'button' : undefined}
      className={`s3d-card ${onClick ? 's3d-clickable' : ''} ${className}`}
      onMouseMove={onMove}
      onMouseLeave={onLeave}
      onClick={onClick}
      {...rest}
    >
      <span className="s3d-sheen" aria-hidden="true" />
      {children}
    </Tag>
  )
}

function DrainDonutChart({ segments, total, drainedPct, onSelectFilter }) {
  const [hovered, setHovered] = useState(null)
  const radius = 100
  const stroke = 22
  const circ = 2 * Math.PI * radius

  const computed = useMemo(() => {
    const safeTotal = Math.max(1, total)
    let acc = 0
    return segments.filter(s => s.value > 0).map(seg => {
      const frac = seg.value / safeTotal
      const len = Math.max(2, frac * circ)
      const offset = -acc * circ
      acc += frac
      return { ...seg, frac, pct: frac * 100, len, offset }
    })
  }, [segments, total, circ])

  const active = computed.find(s => s.key === hovered)

  return (
    <div className="s3d-donut-layout">
      <div className="s3d-donut-stage">
        <div className="s3d-donut-glow" aria-hidden="true" />
        <svg viewBox="0 0 260 260" className="s3d-donut-svg" role="img" aria-label={`Live news drain breakdown: ${fmt(total)} total news items`}>
          <defs>
            <filter id="s3d-drop" x="-20%" y="-20%" width="140%" height="140%">
              <feDropShadow dx="0" dy="8" stdDeviation="6" floodColor="#000" floodOpacity="0.28" />
            </filter>
          </defs>
          {/* Base 3D rim track */}
          <circle cx="130" cy="133" r={radius} fill="none" stroke="var(--s3d-track-depth)" strokeWidth={stroke + 4} />
          <circle cx="130" cy="130" r={radius} fill="none" stroke="var(--s3d-track)" strokeWidth={stroke} />
          <g transform="rotate(-90 130 130)" filter="url(#s3d-drop)">
            {computed.map(seg => {
              const isActive = hovered === seg.key
              const isDim = hovered && !isActive
              return (
                <circle
                  key={seg.key}
                  cx="130"
                  cy="130"
                  r={radius}
                  fill="none"
                  stroke={seg.color}
                  strokeWidth={isActive ? stroke + 5 : stroke}
                  strokeDasharray={`${Math.max(0, seg.len - 2.5)} ${circ}`}
                  strokeDashoffset={seg.offset}
                  strokeLinecap="butt"
                  className="s3d-donut-arc"
                  style={{ opacity: isDim ? 0.32 : 1 }}
                  onMouseEnter={() => setHovered(seg.key)}
                  onMouseLeave={() => setHovered(null)}
                  onClick={() => seg.filter && onSelectFilter?.(seg.filter)}
                />
              )
            })}
          </g>
        </svg>
        <div className="s3d-donut-center">
          <span className="s3d-donut-eyebrow">{active ? (active.shortLabel || active.label) : 'Drained'}</span>
          <strong className="s3d-donut-val">
            {active ? <AnimatedNumber value={active.value} /> : <AnimatedNumber value={drainedPct} decimals={1} suffix="%" />}
          </strong>
          <small className="s3d-donut-sub">
            {active ? `${active.pct.toFixed(1)}% share` : `${fmt(total)} acquired`}
          </small>
        </div>
      </div>

      <div className="s3d-legend">
        {computed.map(seg => (
          <button
            key={seg.key}
            type="button"
            className={`s3d-legend-item ${hovered === seg.key ? 'active' : ''}`}
            onMouseEnter={() => setHovered(seg.key)}
            onMouseLeave={() => setHovered(null)}
            onClick={() => seg.filter && onSelectFilter?.(seg.filter)}
          >
            <span className="s3d-dot" style={{ background: seg.color, boxShadow: `0 0 12px ${seg.color}` }} />
            <span className="s3d-legend-copy">
              <strong>{seg.label}</strong>
              <small>{seg.note}</small>
            </span>
            <span className="s3d-legend-metric">
              <b>{fmt(seg.value)}</b>
              <em>{seg.pct.toFixed(1)}%</em>
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}

function PipelineFunnelGraph({ stages, total, onNavigate }) {
  const [activeKey, setActiveKey] = useState(null)
  const palette = ['#38bdf8', '#2dd4bf', '#818cf8', '#a78bfa', '#34d399', '#f59e0b']
  const safeTotal = Math.max(1, total)

  return (
    <div className="s3d-funnel">
      {stages.map((st, idx) => {
        const pct = Math.min(100, (st.count / safeTotal) * 100)
        const c = palette[idx % palette.length]
        const isActive = activeKey === st.key
        return (
          <div
            key={st.key}
            className={`s3d-funnel-row ${isActive ? 'active' : ''}`}
            onMouseEnter={() => setActiveKey(st.key)}
            onMouseLeave={() => setActiveKey(null)}
            onClick={() => onNavigate?.(idx < 3 ? 'news' : 'intelligence')}
          >
            <div className="s3d-funnel-meta">
              <span className="s3d-step-pill" style={{ color: c, borderColor: `${c}55` }}>0{idx + 1}</span>
              <span className="s3d-funnel-label">{st.label}</span>
              <strong className="s3d-funnel-num"><AnimatedNumber value={st.count} /></strong>
              <span className="s3d-funnel-pct">{pct.toFixed(1)}%</span>
            </div>
            <div className="s3d-bar-track">
              <div
                className="s3d-bar-fill"
                style={{
                  width: `${Math.max(2, pct)}%`,
                  background: `linear-gradient(90deg, ${c}cc, ${c})`,
                  boxShadow: isActive ? `0 0 18px ${c}88` : `0 2px 10px ${c}44`,
                }}
              />
            </div>
          </div>
        )
      })}
    </div>
  )
}

function JobThroughputChart({ jobs, latency }) {
  const stageMeta = [
    { key: 'fast', label: 'Fast Document Intake', lat: latency?.fast?.median_seconds },
    { key: 'deep', label: 'Deep Economic Research', lat: latency?.deep?.median_seconds },
    { key: 'resolution', label: 'Critique & Evidence Check', lat: null },
    { key: 'historical_document', label: 'Historical Archive', lat: null },
    { key: 'monitor_history', label: 'Position History', lat: null },
  ]

  const rows = useMemo(() => {
    const map = {}
    for (const row of jobs || []) {
      const s = row.stage
      map[s] ??= { completed: 0, running: 0, pending: 0, expired: 0, failed: 0 }
      if (row.state === 'completed') map[s].completed += row.n
      else if (row.state === 'running') map[s].running += row.n
      else if (row.state === 'pending') map[s].pending += row.n
      else if (row.state === 'expired_stale' || row.state === 'suppressed') map[s].expired += row.n
      else map[s].failed += row.n
    }
    return stageMeta.map(m => {
      const d = map[m.key] || { completed: 0, running: 0, pending: 0, expired: 0, failed: 0 }
      const total = Math.max(1, d.completed + d.running + d.pending + d.expired + d.failed)
      const donePct = ((d.completed + d.expired) / total) * 100
      return { ...m, ...d, total, donePct }
    })
  }, [jobs, latency])

  return (
    <div className="s3d-jobs">
      {rows.map(r => (
        <div key={r.key} className="s3d-job-row">
          <div className="s3d-job-top">
            <div>
              <strong>{r.label}</strong>
              {r.lat != null && <span className="s3d-lat-pill"><Clock3 size={12} /> {fmtDur(r.lat)} median</span>}
            </div>
            <div className="s3d-job-nums">
              <span className="is-done">{fmt(r.completed)} done</span>
              {r.pending > 0 && <span className="is-pend">{fmt(r.pending)} queued</span>}
              {r.running > 0 && <span className="is-run">{r.running} live</span>}
            </div>
          </div>
          <div className="s3d-stack-bar" title={`Completed: ${r.completed} · Queued: ${r.pending} · Expired/Suppressed: ${r.expired} · Failed: ${r.failed}`}>
            <span className="seg-done" style={{ width: `${(r.completed / r.total) * 100}%` }} />
            <span className="seg-run" style={{ width: `${(r.running / r.total) * 100}%` }} />
            <span className="seg-pend" style={{ width: `${(r.pending / r.total) * 100}%` }} />
            <span className="seg-exp" style={{ width: `${(r.expired / r.total) * 100}%` }} />
            <span className="seg-fail" style={{ width: `${(r.failed / r.total) * 100}%` }} />
          </div>
        </div>
      ))}
      <div className="s3d-stack-legend">
        <span><i className="seg-done" />Completed</span>
        <span><i className="seg-run" />Running</span>
        <span><i className="seg-pend" />Queued</span>
        <span><i className="seg-exp" />Expired / Suppressed</span>
        <span><i className="seg-fail" />Retried / Failed</span>
      </div>
    </div>
  )
}

function DecisionMiniBar({ decisions, dupSightings }) {
  const entries = [
    { key: 'suppress', label: 'Suppressed locally', color: '#10b981' },
    { key: 'investigate', label: 'Routed to research', color: '#6366f1' },
    { key: 'deliver', label: 'Alert delivered', color: '#06b6d4' },
    { key: 'digest', label: 'Digest / low scale', color: '#f59e0b' },
    { key: 'not_assessed', label: 'Awaiting intake', color: '#64748b' },
  ].map(e => ({ ...e, value: decisions?.[e.key] || 0 }))
  const total = Math.max(1, entries.reduce((s, e) => s + e.value, 0))

  return (
    <div className="s3d-decisions">
      <div className="s3d-dec-strip">
        {entries.filter(e => e.value > 0).map(e => (
          <span
            key={e.key}
            style={{ width: `${Math.max(1.5, (e.value / total) * 100)}%`, background: e.color }}
            title={`${e.label}: ${fmt(e.value)} (${((e.value / total) * 100).toFixed(1)}%)`}
          />
        ))}
      </div>
      <div className="s3d-dec-grid">
        {entries.map(e => (
          <div key={e.key} className="s3d-dec-chip">
            <span className="s3d-dot" style={{ background: e.color }} />
            <span>{e.label}</span>
            <strong><AnimatedNumber value={e.value} /></strong>
          </div>
        ))}
      </div>
      {dupSightings > 0 && (
        <div className="s3d-dup-banner">
          <Filter size={15} />
          <span><strong><AnimatedNumber value={dupSightings} /></strong> duplicate feed sightings absorbed locally at zero API cost</span>
        </div>
      )}
    </div>
  )
}

export function LiveCommandCenter({ pipeline, runtime, recentNews, stocksInFocus, onOpenNews, onGoNews }) {
  const counts = runtime?.counts || {}
  const states = counts.news_states || {}
  const totalNews = counts.news || pipeline?.collected || 0

  const filteredLocal = (states.filtered_administrative || 0)
    + (states.filtered_technical_commentary || 0)
    + (states.filtered_local_ml_routine || 0)
  const docChecked = (states.official_news_ready || 0) + (states.retained_no_fast_alert || 0)
  const deferredOrHist = (states.deferred_relevance_uncertain || 0)
    + (states.quarantined_publication || 0)
    + (states.retained_historical_not_live || 0)
  const activeIntake = (states.investigate || 0)
    + (states.investigate_uncertain || 0)
    + (states.awaiting_publication_evidence || 0)

  const drainedCount = Math.max(0, totalNews - activeIntake)
  const drainedPct = totalNews > 0 ? (drainedCount / totalNews) * 100 : 0

  const workersMap = runtime?.worker_supervision?.alive || {}
  const workersTotal = Object.keys(workersMap).length
  const workersAlive = Object.values(workersMap).filter(Boolean).length
  const alertsSent = counts.alerts?.sent ?? pipeline?.selected_alerts ?? 0
  const pendingDeep = (counts.jobs || []).find(j => j.stage === 'deep' && j.state === 'pending')?.n ?? pipeline?.pending ?? 0
  const completedDeep = (counts.jobs || []).find(j => j.stage === 'deep' && j.state === 'completed')?.n ?? pipeline?.completed_investigations ?? 0

  const donutSegments = [
    { key: 'checked', label: 'Document Checked & Retained', shortLabel: 'Doc Checked', value: docChecked, color: '#38bdf8', note: 'Facts extracted or retained cleanly', filter: 'all' },
    { key: 'filtered', label: 'Filtered Locally (0 LLM)', shortLabel: 'Filtered Local', value: filteredLocal, color: '#10b981', note: 'Routine filings & local ML gate', filter: 'all' },
    { key: 'deferred', label: 'Deferred / Historical / Held', shortLabel: 'Deferred / Held', value: deferredOrHist, color: '#f59e0b', note: 'Quarantined timestamps or uncertain', filter: 'all' },
    { key: 'queued', label: 'Undrained Intake Queue', shortLabel: 'In Queue', value: activeIntake, color: '#f43f5e', note: 'Waiting for fast document read', filter: 'investigating' },
  ]

  return (
    <div className="s3d-command">
      {/* Stocks in Focus (Daily + Weekly) */}
      <StocksInFocus data={stocksInFocus} />

      {/* Ambient 3D hero glow strip */}
      <section className="s3d-kpi-grid" aria-label="Live intelligence telemetry">
        <TiltCard className="s3d-kpi kpi-cyan" onClick={() => onGoNews('all')}>
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><Database size={18} /></span>
            <span className="s3d-kpi-label">Total News Acquired</span>
            <ArrowUpRight size={16} className="s3d-arrow" />
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={totalNews} showDelta /></div>
          <div className="s3d-kpi-foot">
            <span className="s3d-live-dot" />
            <span><strong>{fmt(drainedCount)}</strong> drained ({drainedPct.toFixed(1)}%)</span>
          </div>
        </TiltCard>

        <TiltCard className="s3d-kpi kpi-emerald" onClick={() => onGoNews('reviewed')}>
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><CheckCircle2 size={18} /></span>
            <span className="s3d-kpi-label">Processed & Analyzed</span>
            <ArrowUpRight size={16} className="s3d-arrow" />
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={completedDeep + filteredLocal} showDelta /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(filteredLocal)}</strong> local · <strong>{fmt(completedDeep)}</strong> deep</span>
          </div>
        </TiltCard>

        <TiltCard className="s3d-kpi kpi-amber" onClick={() => onGoNews('investigating')}>
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><Clock3 size={18} /></span>
            <span className="s3d-kpi-label">Remaining Queue</span>
            <ArrowUpRight size={16} className="s3d-arrow" />
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={pendingDeep} showDelta /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(activeIntake)}</strong> fast · <strong>{fmt(pendingDeep)}</strong> deep pending</span>
          </div>
        </TiltCard>

        <TiltCard className="s3d-kpi kpi-violet" onClick={() => onGoNews('priority')}>
          <div className="s3d-kpi-head">
            <span className="s3d-icon-orb"><Bell size={18} /></span>
            <span className="s3d-kpi-label">Alerts & Hypotheses</span>
            <ArrowUpRight size={16} className="s3d-arrow" />
          </div>
          <div className="s3d-kpi-val"><AnimatedNumber value={alertsSent} showDelta /></div>
          <div className="s3d-kpi-foot">
            <span><strong>{fmt(pipeline?.useful_hypotheses)}</strong> reviewed hypotheses · <strong>{workersAlive}/{workersTotal || 22}</strong> workers</span>
          </div>
        </TiltCard>
      </section>

      {/* Primary Interactive Charts Row */}
      <section className="s3d-charts-grid">
        <TiltCard className="s3d-panel s3d-panel-donut">
          <div className="s3d-panel-head">
            <div>
              <span className="s3d-eyebrow">Live Drain Breakdown</span>
              <h2>News Processed vs. Remaining</h2>
            </div>
            <span className="s3d-pill-live"><Radio size={13} /> Real-time</span>
          </div>
          <DrainDonutChart
            segments={donutSegments}
            total={totalNews}
            drainedPct={drainedPct}
            onSelectFilter={onGoNews}
          />
        </TiltCard>

        <TiltCard className="s3d-panel">
          <div className="s3d-panel-head">
            <div>
              <span className="s3d-eyebrow">Intelligence Funnel</span>
              <h2>From Raw Filing to Signal</h2>
            </div>
            <span className="s3d-pill-muted">{fmt(pipeline?.completed_last_hour)} / hr</span>
          </div>
          <PipelineFunnelGraph
            stages={pipeline?.stages || []}
            total={totalNews}
            onNavigate={dest => {
              if (dest === 'news') onGoNews('all')
              else onGoNews('reviewed')
            }}
          />
        </TiltCard>
      </section>

      {/* Secondary Analytics Row: Stage Throughput + Local Efficiency */}
      <section className="s3d-charts-grid">
        <TiltCard className="s3d-panel">
          <div className="s3d-panel-head">
            <div>
              <span className="s3d-eyebrow">Pipeline Workers</span>
              <h2>Stage Processing Progress</h2>
            </div>
            <span className="s3d-pill-muted"><Cpu size={13} /> {workersAlive}/{workersTotal || 22} alive</span>
          </div>
          <JobThroughputChart jobs={counts.jobs} latency={pipeline?.latency} />
        </TiltCard>

        <TiltCard className="s3d-panel">
          <div className="s3d-panel-head">
            <div>
              <span className="s3d-eyebrow">Local-First Filtering</span>
              <h2>Importance & Routing Split</h2>
            </div>
            <span className="s3d-pill-muted"><Zap size={13} /> Local ML + MiniLM</span>
          </div>
          <DecisionMiniBar
            decisions={counts.importance_decisions}
            dupSightings={counts.duplicate_feed_sightings?.count || 0}
          />
        </TiltCard>
      </section>

      {/* Clean Priority Feed Preview */}
      <section className="s3d-feed-section">
        <div className="s3d-panel-head">
          <div>
            <span className="s3d-eyebrow">Latest Material Signals</span>
            <h2>Top Developments</h2>
          </div>
          <button type="button" className="s3d-ghost-btn" onClick={() => onGoNews('priority')}>
            Open full feed <ArrowRight size={15} />
          </button>
        </div>
        <div className="s3d-feed-grid">
          {(recentNews || []).slice(0, 6).map(item => (
            <TiltCard key={item.id} className="s3d-news-tile" onClick={() => onOpenNews(item)}>
              <div className="s3d-tile-top">
                <span className="s3d-avatar">{(item.ticker || item.company_name || 'SD').slice(0, 2).toUpperCase()}</span>
                <div className="s3d-tile-who">
                  <strong>{item.company_name}</strong>
                  <time>{when(item.published_at)}</time>
                </div>
                <span className={`s3d-status st-${/positive|material|hypothesis/.test(item.research_status) ? 'good' : /flagged|failed|negative/.test(item.research_status) ? 'warn' : 'info'}`}>
                  {human(item.research_status)}
                </span>
              </div>
              <p className="s3d-tile-headline">{item.headline}</p>
              <div className="s3d-tile-foot">
                <span>{human(item.category)}{item.ticker ? ` · ${item.ticker}` : ''}</span>
                <ArrowUpRight size={15} />
              </div>
            </TiltCard>
          ))}
          {(!recentNews || !recentNews.length) && (
            <div className="s3d-empty">
              <Sparkles size={24} />
              <p>Loading latest priority developments…</p>
            </div>
          )}
        </div>
      </section>

      <footer className="s3d-footer-note">
        <ShieldCheck size={15} />
        <span>Evidence-first paper intelligence · Predictions & automated trading disabled</span>
        <a href="#engine">Engine controls <ArrowUpRight size={13} /></a>
      </footer>
    </div>
  )
}
