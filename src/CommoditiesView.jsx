import { useEffect, useMemo } from 'react'
import {
  Activity, AlertTriangle, CalendarClock, CloudSun, Droplets, ExternalLink, Flame,
  Globe2, HelpCircle, Radio, ShieldCheck, Sparkles, TrendingDown, TrendingUp,
} from 'lucide-react'
import { useSnapshot } from './CoreViews'
import { AnimatedNumber, TiltCard } from './LiveCommandCenter'
import { pulseCropFocus } from './motion'
import { AlertFollowups } from './AlertFollowups'

const fmt = (v, d = 0) => v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d })
const signed = (v, d = 1) => v == null ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toLocaleString('en-IN', { maximumFractionDigits: d })}`
const human = s => (s || 'Unknown').replaceAll('_', ' ')
const when = v => v && !Number.isNaN(new Date(v).getTime())
  ? new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + ' IST'
  : 'Unverified'

// Strict timestamp integrity: NEVER substitute collection time (acquired_at) for publication time.
const officialWhen = item => {
  if (item?.published_at) return when(item.published_at)
  if (item?.public_date) return `Notice date: ${item.public_date} (time unverified)`
  return 'Publication time unverified'
}

const CAT_META = {
  breaking_material: { label: 'Breaking', cls: 'st-bad' },
  evolving_fundamental: { label: 'Developing', cls: 'st-warn' },
  upcoming_catalyst: { label: 'Upcoming', cls: 'st-info' },
  context: { label: 'Context', cls: 'st-muted' },
}

const DIR_META = {
  potentially_positive: { label: 'Potentially bullish', cls: 'st-good' },
  potentially_negative: { label: 'Potentially bearish', cls: 'st-bad' },
  mixed: { label: 'Mixed / evolving', cls: 'st-warn' },
  undetermined: { label: 'Undetermined', cls: 'st-info' },
  uncertain: { label: 'Uncertain', cls: 'st-info' },
}

const ASSETS = [
  { key: 'natural_gas', label: 'Natural Gas', bench: 'Henry Hub / MCX', icon: Flame, tone: 'kpi-cyan' },
  { key: 'crude_oil', label: 'Crude Oil', bench: 'WTI & Brent / MCX', icon: Droplets, tone: 'kpi-amber' },
  { key: 'gold', label: 'Gold', bench: 'COMEX / Real Yields', icon: Sparkles, tone: 'kpi-violet' },
  { key: 'silver', label: 'Silver', bench: 'COMEX / Industrial', icon: TrendingUp, tone: 'kpi-emerald' },
]

export function CommoditiesView({ refreshTick = 0 }) {
  const { data, error } = useSnapshot(`/api/commodities${refreshTick ? `?t=${refreshTick}` : ''}`, 30000)
  const { data: diag } = useSnapshot('/api/commodities/diagnostics', 60000)

  // Support Telegram deep links like #commodities?asset=natural_gas
  useEffect(() => {
    const hash = window.location.hash || ''
    const qIdx = hash.indexOf('?')
    if (qIdx < 0) return
    const asset = new URLSearchParams(hash.slice(qIdx + 1)).get('asset')
    if (!asset) return
    const timer = setTimeout(() => {
      const el = document.getElementById(`commodity-analyst-${asset}`)
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' })
        pulseCropFocus(el)
      }
    }, 250)
    return () => clearTimeout(timer)
  }, [data])

  // commodity_outlook.history() returns a dict { asset: [latest, previous, ...] }
  const outlooksByAsset = useMemo(() => {
    const hist = data?.outlook || {}
    const current = data?.current_outlook || {}
    const out = {}
    for (const a of ASSETS) {
      const list = hist[a.key]
      out[a.key] = current[a.key] || (Array.isArray(list) && list.length ? list[0] : null)
    }
    return out
  }, [data])

  if (!data) {
    return (
      <section className="s3d-card s3d-empty">
        <Flame size={26} />
        <h2>{error ? 'Commodity feed unavailable' : 'Loading commodity intelligence…'}</h2>
        <p>{error || 'Reading EIA balances, weather revisions, macro rates, MCX contracts, and CFTC positioning.'}</p>
      </section>
    )
  }

  const ng = data.natural_gas_storage?.latest_release
  const ctx = data.context || {}
  const crude = ctx.crude_oil
  const mcxQuotes = ctx.mcx_benchmarks?.quotes || {}
  const weather = Object.values(ctx.weather || {}).filter(Boolean)
  const macro = Object.entries(ctx.macro || {})
  const positioning = Object.entries(ctx.positioning || {})
  const importance = [...(data.importance || [])].sort((a,b)=>Number(b.fresh)-Number(a.fresh)||(b.importance_score||0)-(a.importance_score||0)||String(b.as_of||'').localeCompare(String(a.as_of||'')))
  const news = (data.continuous_news || []).slice(0, 10)
  const sources = Object.entries(ctx.sources || {})
  const healthySources = sources.filter(([, s]) => !s?.error).length
  const ledger = data.outlook_ledger || { total: 0, by_asset: {}, by_status: {} }

  const actionableSignals = importance.filter(i =>
    ['breaking_material', 'evolving_fundamental', 'upcoming_catalyst'].includes(i.alert_category) || i.importance === 'high'
  )

  const assetCards = ASSETS.map(a => {
    const ol = outlooksByAsset[a.key] || {}
    const mcx = mcxQuotes[a.key] || ol.mcx_context || null
    const relImp = importance.filter(i => i.asset === a.key)
    const freshCount = relImp.filter(i => i.fresh && i.alert_category !== 'context').length
    let metric = '—'
    let sub = ol.direction ? human(ol.direction) : 'Monitoring live sources'
    if (a.key === 'natural_gas' && ng) {
      metric = `${signed(ng.net_change_bcf, 0)} Bcf`
      sub = `${fmt(ng.working_gas_bcf)} Bcf stored · ${signed(ng.surplus_to_five_year_average_bcf, 0)} vs 5Y`
    } else if (a.key === 'crude_oil' && crude) {
      metric = `${signed(crude.net_change_million_bbl, 2)}M bbl`
      sub = `${fmt(crude.stock_million_bbl, 1)}M bbl · vs seasonal ${signed(crude.seasonal_typical_change_million_bbl, 2)}M`
    } else if (a.key === 'gold' && ctx.macro?.DFII10) {
      metric = `${Number(ctx.macro.DFII10.value).toFixed(2)}%`
      sub = `US 10Y Real Yield · ${ctx.macro.DFII10.period}`
    } else if (a.key === 'silver' && ctx.macro?.PCOPPUSDM) {
      metric = `$${fmt(ctx.macro.PCOPPUSDM.value, 0)}/t`
      sub = `Copper industrial proxy · USD ${ctx.macro?.DTWEXBGS ? Number(ctx.macro.DTWEXBGS.value).toFixed(1) : '—'}`
    } else if (a.key === 'silver' && ctx.macro?.DTWEXBGS) {
      metric = `${Number(ctx.macro.DTWEXBGS.value).toFixed(1)}`
      sub = `Broad USD Index · ${ctx.macro.DTWEXBGS.period}`
    }
    return { ...a, ol, mcx, metric, sub, freshCount, totalSignals: relImp.length }
  })

  return (
    <div className="s3d-command commodity-reading">
      <AlertFollowups commodities/>
      {/* 4 Commodity Hero Cards with MCX Context & Direction */}
      <section className="s3d-kpi-grid" aria-label="Commodity benchmarks">
        {assetCards.map(c => {
          const Icon = c.icon
          const dirMeta = DIR_META[c.ol?.direction] || DIR_META.undetermined
          const jumpToAnalyst = () => {
            const el = document.getElementById(`commodity-analyst-${c.key}`)
            if (el) {
              el.scrollIntoView({ behavior: 'smooth', block: 'center' })
              pulseCropFocus(el)
            }
          }
          return (
            <TiltCard key={c.key} className={`s3d-kpi ${c.tone}`} onClick={jumpToAnalyst}>
              <div className="s3d-kpi-head">
                <span className="s3d-icon-orb"><Icon size={18} /></span>
                <span className="s3d-kpi-label">{c.label}</span>
                <span className={`s3d-status ${dirMeta.cls}`} style={{ fontSize: '0.7rem' }}>{dirMeta.label}</span>
              </div>
              <div className="s3d-kpi-val" style={{ fontSize: '1.65rem' }}>{c.metric}</div>
              <div className="s3d-kpi-foot" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 3 }}>
                <span>{c.sub}</span>
                <span style={{ fontSize: '0.74rem', color: c.mcx?.last_price ? 'var(--s3d-accent)' : 'var(--s3d-text-soft)' }}>
                  {c.mcx?.last_price
                    ? `MCX ${c.mcx.symbol} (exp ${c.mcx.expiry}) · ₹${fmt(c.mcx.last_price, 2)}${c.mcx.change_pct != null ? ` (${signed(c.mcx.change_pct, 2)}%)` : ''} · ${c.mcx.status || 'UNAVAILABLE'} · ${c.mcx.feed_time ? when(c.mcx.feed_time) : 'time unverified'}`
                    : `MCX price unavailable · ${c.bench}`}
                </span>
              </div>
            </TiltCard>
          )
        })}
      </section>

      <section className="s3d-card gas-balance">
        <h2>US natural gas balance</h2>
        <div>{[['Production','dry_gas_production'],['Consumption','domestic_consumption'],['LNG exports','lng_exports']].map(([label,key])=>{
          const flow=ctx.gas_flows?.[key]
          return <article key={key}><strong>{label}</strong><p>{flow?.daily_rate!=null?`${fmt(flow.daily_rate,2)} Bcf/day · ${flow.period}`:'Monthly series unavailable'}</p>
            {flow?.source_url&&<a href={flow.source_url} target="_blank" rel="noreferrer">EIA series ↗</a>}</article>
        })}<article><strong>Storage</strong><p>{ng?`${fmt(ng.working_gas_bcf)} Bcf · week ending ${ng.week_ending}`:'Release unavailable'}</p>
          {ng&&<p>{signed(ng.net_change_bcf,0)} Bcf weekly · {ng.seasonal_net_change_bcf==null?'seasonal change unavailable':signed(ng.seasonal_net_change_bcf,0)+' Bcf seasonal'}</p>}</article></div>
        <p>Monthly averages can lag today’s flows. Weekly stocks are measured in Bcf. A market surprise requires a forecast recorded before the release.</p>
      </section>
      {/* Persistent Fundamental Analyst Outlook per Commodity */}
      <section className="s3d-feed-section">
        <div className="s3d-panel-head">
          <div>
            <span className="s3d-eyebrow">Persistent Fundamental Assessment</span>
            <h2>Live Commodity Analyst Sheet</h2>
          </div>
          <span className="s3d-pill-live">
            <Activity size={13} /> <AnimatedNumber value={ledger.total || 0} /> pre-outcome assessments logged
          </span>
        </div>

        <div className="s3d-charts-grid">
          {assetCards.map(c => {
            const ol = c.ol || {}
            const dirMeta = DIR_META[ol.direction] || DIR_META.undetermined
            const supp = ol.supporting_factors || []
            const opp = ol.opposing_factors || []
            const unknowns = ol.unknowns || []
            const changes = ol.changes_since_previous || []
            const fresh = ol.evidence_freshness || {}
            return (
              <TiltCard key={c.key} id={`commodity-analyst-${c.key}`} className="s3d-panel" style={{ gap: 10 }}>
                <div className="s3d-panel-head" style={{ marginBottom: 0 }}>
                  <div>
                    <span className="s3d-eyebrow">{c.bench}</span>
                    <h3 style={{ margin: '2px 0 0', fontSize: '1.05rem' }}>{c.label}</h3>
                  </div>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                    <span className={`s3d-status ${dirMeta.cls}`}>{dirMeta.label}</span>
                    <span className="s3d-pill-muted" style={{ fontSize: '0.72rem' }}>
                      {fresh.fresh_drivers ?? 0} fresh · {fresh.stale_drivers ?? 0} older
                    </span>
                  </div>
                </div>

                {changes.length > 0 && (
                  <div style={{ fontSize: '0.78rem', padding: '6px 10px', borderRadius: 8, background: 'rgba(56,189,248,0.08)', border: '1px solid rgba(56,189,248,0.2)', color: 'var(--s3d-text)' }}>
                    <strong>Since previous:</strong> {changes.join(' ')}
                  </div>
                )}

                {c.mcx?.change_pct!=null&&<p>MCX {c.mcx.symbol} moved {signed(c.mcx.change_pct,2)}% from its previous close
                  {c.mcx.feed_time?' as of '+new Date(c.mcx.feed_time).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST':''}.
                  {((c.mcx.change_pct<0&&ol.direction==='potentially_positive')||(c.mcx.change_pct>0&&ol.direction==='potentially_negative'))
                    ?' Price moved against the fundamental assessment. Review the opposing evidence below.':' The observed move alone cannot identify its cause.'}</p>}
                <div className="commodity-factors">
                  <div>
                    <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--s3d-emerald)', marginBottom: 4, display: 'flex', alignItems: 'center', gap: 4 }}>
                      <TrendingUp size={12} /> Supporting ({supp.length})
                    </div>
                    {supp.length ? (
                      <ul style={{ margin: 0, paddingLeft: 14, fontSize: '0.77rem', color: 'var(--s3d-text-muted)', display: 'flex', flexDirection: 'column', gap: 4 }}>
                        {supp.slice(0, 3).map((f, i) => (
                          <li key={i}><strong style={{ color: 'var(--s3d-text)' }}>{f.title}:</strong> {f.fact}</li>
                        ))}
                      </ul>
                    ) : <span style={{ fontSize: '0.76rem', color: 'var(--s3d-text-soft)' }}>No active bullish drivers</span>}
                  </div>

                  <div>
                    <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--s3d-amber)', marginBottom: 4, display: 'flex', alignItems: 'center', gap: 4 }}>
                      <TrendingDown size={12} /> Opposing ({opp.length})
                    </div>
                    {opp.length ? (
                      <ul style={{ margin: 0, paddingLeft: 14, fontSize: '0.77rem', color: 'var(--s3d-text-muted)', display: 'flex', flexDirection: 'column', gap: 4 }}>
                        {opp.slice(0, 3).map((f, i) => (
                          <li key={i}><strong style={{ color: 'var(--s3d-text)' }}>{f.title}:</strong> {f.fact}</li>
                        ))}
                      </ul>
                    ) : <span style={{ fontSize: '0.76rem', color: 'var(--s3d-text-soft)' }}>No active bearish drivers</span>}
                  </div>
                </div>

                {unknowns.length > 0 && (
                  <div style={{ fontSize: '0.74rem', color: 'var(--s3d-text-soft)', borderTop: '1px solid rgba(255,255,255,0.06)', paddingTop: 6, display: 'flex', gap: 6, alignItems: 'flex-start' }}>
                    <HelpCircle size={13} style={{ flexShrink: 0, marginTop: 2 }} />
                    <span><strong>Unknowns:</strong> {unknowns.slice(0, 2).join(' · ')}</span>
                  </div>
                )}

                {ol.invalidation_conditions?.length > 0 && (
                  <div style={{ fontSize: '0.74rem', color: 'var(--s3d-amber)', borderTop: '1px solid rgba(255,255,255,0.06)', paddingTop: 6 }}>
                    <strong>Invalidation:</strong> {ol.invalidation_conditions[0]}
                  </div>
                )}

                {ol.historical_analogues && (
                  <div style={{ fontSize: '0.73rem', color: 'var(--s3d-text-soft)', borderTop: '1px solid rgba(255,255,255,0.06)', paddingTop: 6 }}>
                    <strong>Historical analogues:</strong>{' '}
                    {ol.historical_analogues.observed_return_samples > 0
                      ? `${ol.historical_analogues.observed_return_samples} prior clusters · median ${signed(ol.historical_analogues.median_return_pct, 2)}% (${human(ol.historical_analogues.evidence_tier)})`
                      : 'No observed prior outcome clusters yet (awaiting verified market outcomes)'}
                  </div>
                )}
              </TiltCard>
            )
          })}
        </div>
      </section>

      {/* Active Commodity Assessments (3 Categories) & Weather/Macro Grid */}
      <section className="s3d-charts-grid">
        <TiltCard className="s3d-panel">
          <div className="s3d-panel-head">
            <div>
              <span className="s3d-eyebrow">3-Category Signal Engine</span>
              <h2>Breaking, Developing & Upcoming Catalysts</h2>
            </div>
            <span className="s3d-pill-live">
              <Radio size={13} /> <AnimatedNumber value={actionableSignals.length} /> actionable / {importance.length} total
            </span>
          </div>
          <div className="s3d-clean-list">
            {importance.slice(0, 8).map(item => {
              const cat = CAT_META[item.alert_category] || CAT_META.context
              return (
                <div key={`${item.asset}-${item.key}`} className="s3d-dec-chip" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 5 }}>
                  <div style={{ display: 'flex', width: '100%', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <strong>{human(item.asset)} · {item.title}</strong>
                    <div style={{ display: 'flex', gap: 5, alignItems: 'center', flexShrink: 0 }}>
                      <span className={`s3d-status ${cat.cls}`}>{cat.label}</span>
                      <span title={item.importance_basis}>{item.importance_score}/10 priority</span>
                      {item.fresh && <span className="s3d-status st-good">fresh</span>}
                    </div>
                  </div>
                  <span style={{ fontSize: '0.8rem', color: 'var(--s3d-text-muted)' }}>{item.facts || item.explanation}</span>
                  <p>{item.why}</p>
                  <small>{item.as_of?new Date(item.as_of).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST':item.observation_date} · {item.fresh?'Fresh':'Older context'}</small>
                  {item.links?.[0]&&<a href={item.links[0]} target="_blank" rel="noreferrer">Source ↗</a>}
                  {item.opposing_factors?.length > 0 && (
                    <span style={{ fontSize: '0.74rem', color: 'var(--s3d-amber)' }}>
                      Caveat: {item.opposing_factors[0]}
                    </span>
                  )}
                </div>
              )
            })}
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
                  {w.model === 'gfs_global' ? 'NOAA GFS' : 'ECMWF IFS'} · {w.latest_issued_at ? new Date(w.latest_issued_at).toISOString().slice(5, 16).replace('T', ' ') + 'Z' : ''}
                </span>
                <strong>{signed(w.hdd?.change, 1)} HDD ({fmt(w.hdd?.latest, 1)}) · {signed(w.cdd?.change, 1)} CDD</strong>
                <small style={{ fontSize: '0.72rem', color: 'var(--s3d-text-soft)' }}>
                  {w.common_dates?.[0]} → {w.common_dates?.at(-1)}
                  {w.revision_step_hours ? ` · ${w.revision_step_hours}h step` : ''}
                  {w.provider_available_at ? ` · pub ${when(w.provider_available_at)}` : ''}
                </small>
              </div>
            ))}
            {diag?.ng_pre_event?.hours_to_release != null && (
              <div className="s3d-dec-chip" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 3 }}>
                <span style={{ fontSize: '0.74rem', color: 'var(--s3d-accent)', fontWeight: 700 }}>NG Pre-Event Watch</span>
                <strong>EIA in {fmt(diag.ng_pre_event.hours_to_release, 1)}h</strong>
                <small style={{ fontSize: '0.72rem', color: 'var(--s3d-text-soft)' }}>
                  Priced-in risk: {human(diag.ng_pre_event.priced_in_assessment?.priced_in_risk)}
                </small>
              </div>
            )}
            {macro.slice(0, 6).map(([key, item]) => (
              <div key={key} className="s3d-dec-chip" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 3 }}>
                <span style={{ fontSize: '0.74rem', color: 'var(--s3d-text-muted)' }}>{item.name}</span>
                <strong>{fmt(item.value, 2)} <small>{item.unit}</small></strong>
                <small style={{ fontSize: '0.73rem', color: 'var(--s3d-text-soft)' }}>
                  {item.change != null ? `${signed(item.change, 2)} (${item.period})` : item.period}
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

          {data.natural_gas_storage?.next_release?.scheduled_at_ist && (
            <div className="s3d-pill-muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <CalendarClock size={13} />
              Next EIA Gas Storage: <strong style={{ color: 'var(--s3d-text)' }}>{when(data.natural_gas_storage.next_release.scheduled_at_ist)}</strong>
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

      {/* Latest Official Commodity Developments — Strict Official Publication Dates (NEVER acquired_at) */}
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
                  <time title={item.acquired_at ? `Collected: ${when(item.acquired_at)}` : undefined}>
                    {officialWhen(item)}
                  </time>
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
        <span>Commodity alerts cover breaking shocks, developing fundamental changes, upcoming scheduled catalysts, and active MCX position risk. Local numerical checks run independently of equity queues &amp; AI availability; price-reaction probabilities remain unvalidated.</span>
      </footer>
    </div>
  )
}
