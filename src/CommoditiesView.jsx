import { useMemo } from 'react'
import {
  Activity, AlertTriangle, CloudSun, Droplets, ExternalLink, Flame,
  Globe2, Radio, ShieldCheck, Sparkles, TrendingUp,
} from 'lucide-react'
import { useSnapshot } from './CoreViews'
import { AnimatedNumber, TiltCard } from './LiveCommandCenter'

const fmt = (v, d = 0) => v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d })
const signed = (v, d = 1) => v == null ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toLocaleString('en-IN', { maximumFractionDigits: d })}`
const human = s => (s || 'Unknown').replaceAll('_', ' ')
const when = v => v && !Number.isNaN(new Date(v).getTime())
  ? new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + ' IST'
  : 'Pending'

const ASSETS = [
  { key: 'natural_gas', label: 'Natural Gas', bench: 'Henry Hub / MCX', icon: Flame, tone: 'kpi-cyan' },
  { key: 'crude_oil', label: 'Crude Oil', bench: 'WTI & Brent / MCX', icon: Droplets, tone: 'kpi-amber' },
  { key: 'gold', label: 'Gold', bench: 'COMEX / Real Yields', icon: Sparkles, tone: 'kpi-violet' },
  { key: 'silver', label: 'Silver', bench: 'COMEX / Industrial', icon: TrendingUp, tone: 'kpi-emerald' },
]

export function CommoditiesView({ refreshTick = 0 }) {
  const { data, error } = useSnapshot(`/api/commodities${refreshTick ? `?t=${refreshTick}` : ''}`, 30000)

  const latestOutlook = useMemo(() => {
    const hist = data?.outlook || []
    return hist.length ? hist[0] : null
  }, [data])

  if (!data) {
    return (
      <section className="s3d-card s3d-empty">
        <Flame size={26} />
        <h2>{error ? 'Commodity feed unavailable' : 'Loading commodity intelligence…'}</h2>
        <p>{error || 'Reading EIA balances, weather revisions, macro rates, and CFTC positioning.'}</p>
      </section>
    )
  }

  const ng = data.natural_gas_storage?.latest_release
  const ctx = data.context || {}
  const crude = ctx.crude_oil
  const weather = Object.values(ctx.weather || {}).filter(Boolean)
  const macro = Object.entries(ctx.macro || {})
  const positioning = Object.entries(ctx.positioning || {})
  const importance = data.importance || []
  const news = (data.continuous_news || []).slice(0, 8)
  const sources = Object.entries(ctx.sources || {})
  const healthySources = sources.filter(([, s]) => !s?.error).length

  const assetCards = ASSETS.map(a => {
    const outItem = (latestOutlook?.assets || {})[a.key] || {}
    const relImp = importance.filter(i => i.asset === a.key)
    const freshCount = relImp.filter(i => i.fresh).length
    let metric = '—'
    let sub = outItem.stance ? human(outItem.stance) : 'Monitoring live sources'
    if (a.key === 'natural_gas' && ng) {
      metric = `${signed(ng.net_change_bcf, 0)} Bcf`
      sub = `${fmt(ng.working_gas_bcf)} Bcf stored · ${signed(ng.surplus_to_five_year_average_bcf, 0)} vs 5Y`
    } else if (a.key === 'crude_oil' && crude) {
      metric = `${signed(crude.net_change_million_bbl, 2)}M bbl`
      sub = `${fmt(crude.stock_million_bbl, 1)}M bbl · Wk ${crude.week_ending}`
    } else if (a.key === 'gold' && ctx.macro?.DFII10) {
      metric = `${Number(ctx.macro.DFII10.value).toFixed(2)}%`
      sub = `US 10Y Real Yield · ${ctx.macro.DFII10.period}`
    } else if (a.key === 'silver' && ctx.macro?.DTWEXBGS) {
      metric = `${Number(ctx.macro.DTWEXBGS.value).toFixed(1)}`
      sub = `Broad USD Index · ${ctx.macro.DTWEXBGS.period}`
    }
    return { ...a, metric, sub, freshCount, totalSignals: relImp.length }
  })

  return (
    <div className="s3d-command">
      {/* 4 Commodity Hero Cards */}
      <section className="s3d-kpi-grid" aria-label="Commodity benchmarks">
        {assetCards.map(c => {
          const Icon = c.icon
          return (
            <TiltCard key={c.key} className={`s3d-kpi ${c.tone}`}>
              <div className="s3d-kpi-head">
                <span className="s3d-icon-orb"><Icon size={18} /></span>
                <span className="s3d-kpi-label">{c.label}</span>
                {c.freshCount > 0 && <span className="s3d-pill-live">{c.freshCount} fresh</span>}
              </div>
              <div className="s3d-kpi-val" style={{ fontSize: '1.75rem' }}>{c.metric}</div>
              <div className="s3d-kpi-foot"><span>{c.sub}</span></div>
            </TiltCard>
          )
        })}
      </section>

      {/* Active Commodity Assessments & Weather/Macro Grid */}
      <section className="s3d-charts-grid">
        <TiltCard className="s3d-panel">
          <div className="s3d-panel-head">
            <div>
              <span className="s3d-eyebrow">Active Assessments</span>
              <h2>Commodity Signals & Catalysts</h2>
            </div>
            <span className="s3d-pill-live"><Radio size={13} /> <AnimatedNumber value={importance.length} /> tracked</span>
          </div>
          <div className="s3d-clean-list">
            {importance.slice(0, 6).map(item => (
              <div key={`${item.asset}-${item.key}`} className="s3d-dec-chip" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 5 }}>
                <div style={{ display: 'flex', width: '100%', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <strong>{human(item.asset)} · {item.title}</strong>
                  <span className={`s3d-status ${item.importance === 'high' ? 'st-warn' : item.fresh ? 'st-good' : 'st-info'}`}>
                    {human(item.importance)}{item.fresh ? ' · fresh' : ''}
                  </span>
                </div>
                <span style={{ fontSize: '0.8rem', color: 'var(--s3d-text-muted)' }}>{item.facts || item.explanation}</span>
              </div>
            ))}
            {!importance.length && <p style={{ color: 'var(--s3d-text-muted)' }}>No active commodity signals assessed yet.</p>}
          </div>
        </TiltCard>

        <TiltCard className="s3d-panel">
          <div className="s3d-panel-head">
            <div>
              <span className="s3d-eyebrow">Fundamentals & Drivers</span>
              <h2>Weather, Macro & Positioning</h2>
            </div>
            <span className="s3d-pill-muted"><CloudSun size={13} /> {healthySources}/{sources.length} feeds healthy</span>
          </div>

          <div className="s3d-dec-grid">
            {weather.map(w => (
              <div key={w.model} className="s3d-dec-chip" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 3 }}>
                <span style={{ fontSize: '0.74rem', color: 'var(--s3d-accent)', fontWeight: 700 }}>
                  {w.model === 'gfs_global' ? 'NOAA GFS' : 'ECMWF IFS'} Forecast
                </span>
                <strong>{signed(w.hdd?.change, 1)} HDD · {signed(w.cdd?.change, 1)} CDD</strong>
                <small style={{ fontSize: '0.73rem', color: 'var(--s3d-text-soft)' }}>
                  {w.common_dates?.[0]} → {w.common_dates?.at(-1)}
                </small>
              </div>
            ))}
            {macro.slice(0, 4).map(([key, item]) => (
              <div key={key} className="s3d-dec-chip" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 3 }}>
                <span style={{ fontSize: '0.74rem', color: 'var(--s3d-text-muted)' }}>{item.name}</span>
                <strong>{fmt(item.value, 2)} <small>{item.unit}</small></strong>
                <small style={{ fontSize: '0.73rem', color: 'var(--s3d-text-soft)' }}>
                  {item.change != null ? `${signed(item.change, 2)} (5-obs)` : item.period}
                </small>
              </div>
            ))}
          </div>

          {positioning.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              {positioning.map(([asset, item]) => (
                <span key={asset} className="s3d-pill-muted">
                  CFTC {human(asset)}: <strong style={{ color: 'var(--s3d-text)' }}>{signed(item.net_contracts, 0)}</strong>
                </span>
              ))}
            </div>
          )}

          {sources.some(([, s]) => s?.error) && (
            <div className="s3d-dup-banner" style={{ background: 'rgba(245, 158, 11, 0.10)', borderColor: 'rgba(245, 158, 11, 0.25)', color: 'var(--s3d-amber)' }}>
              <AlertTriangle size={15} />
              <span>
                Degraded feeds: {sources.filter(([, s]) => s?.error).map(([k]) => human(k)).join(', ')} (auto-retrying cleanly)
              </span>
            </div>
          )}
        </TiltCard>
      </section>

      {/* Latest Official Commodity Developments */}
      <section className="s3d-feed-section">
        <div className="s3d-panel-head">
          <div>
            <span className="s3d-eyebrow">Official Commodity Feed</span>
            <h2>Recent Releases & Notices</h2>
          </div>
          <span className="s3d-pill-muted"><Globe2 size={13} /> EIA · Fed · NHC · OFAC · LNG</span>
        </div>
        <div className="s3d-feed-grid">
          {news.map((item, idx) => (
            <TiltCard key={item.id || idx} className="s3d-news-tile">
              <div className="s3d-tile-top">
                <span className="s3d-avatar">{(item.publisher || 'CM').slice(0, 2).toUpperCase()}</span>
                <div className="s3d-tile-who">
                  <strong>{human(item.publisher || item.source || 'Commodity source')}</strong>
                  <time>{when(item.published_at || item.acquired_at)}</time>
                </div>
                {item.urgency && <span className="s3d-status st-info">{human(item.urgency)}</span>}
              </div>
              <p className="s3d-tile-headline">{item.title || item.summary}</p>
              <div className="s3d-tile-foot">
                <span>{human(item.asset || 'macro')}</span>
                {item.url && <a href={item.url} target="_blank" rel="noreferrer" style={{ color: 'var(--s3d-accent)', display: 'inline-flex', alignItems: 'center', gap: 4, textDecoration: 'none' }}>Source <ExternalLink size={12} /></a>}
              </div>
            </TiltCard>
          ))}
        </div>
      </section>

      <footer className="s3d-footer-note">
        <ShieldCheck size={15} />
        <span>Commodity Telegram alerts fire only for fresh high-urgency shocks or adverse risk on active MCX positions.</span>
      </footer>
    </div>
  )
}
