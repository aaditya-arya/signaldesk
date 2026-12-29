import {
  Activity, ArrowUpRight, CalendarClock, Clock3, ExternalLink,
  Flame, Radio, TrendingDown, TrendingUp, Zap,
} from 'lucide-react'

const fmtNum = (v, digits = 2) =>
  v == null ? '—' : Number(v).toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits })

const fmtSession = iso => {
  if (!iso) return 'Next session'
  const parts = String(iso).split('-').map(Number)
  if (parts.length !== 3 || parts.some(Number.isNaN)) return iso
  const d = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2], 6, 0, 0))
  return d.toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short' })
}

const fmtPublished = iso => {
  if (!iso) return ''
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return ''
  return dt.toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).replace(/\b(am|pm)\b/i, m => m.toUpperCase()) + ' IST'
}

const fmtTimeOnly = iso => {
  if (!iso) return ''
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return ''
  return dt.toLocaleTimeString('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).replace(/\b(am|pm)\b/i, m => m.toUpperCase()) + ' IST'
}

const dirMeta = direction => {
  const d = String(direction || '').toLowerCase()
  if (d === 'potentially_positive') return { label: 'Positive catalyst', cls: 'is-pos', Icon: TrendingUp }
  if (d === 'potentially_negative') return { label: 'Negative catalyst', cls: 'is-neg', Icon: TrendingDown }
  return { label: 'Watch catalyst', cls: 'is-neutral', Icon: Activity }
}

const safeHttp = url => {
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? url : ''
  } catch {
    return ''
  }
}

function FocusCard({ item, weekly = false }) {
  const { label: dirLabel, cls: dirCls, Icon: DirIcon } = dirMeta(item.catalyst_direction)
  const quote = item.quote || null
  const pctOpen = quote?.change_from_open_pct
  const hasMove = typeof pctOpen === 'number' && Number.isFinite(pctOpen)
  const moveCls = !hasMove ? '' : pctOpen >= 0 ? 'orbit-positive' : 'orbit-negative'
  const volSurge = Boolean(quote?.volume_surge)
  const sourceHref = safeHttp(item.source_url)
  const companyHref = item.company_key ? `#companies?company=${encodeURIComponent(item.company_key)}` : ''
  const latestAlert = (item.triggered_today || [])[0] || null

  return (
    <article className="s3d-card sif-card">
      <div className="sif-card-top">
        <div className="sif-identity">
          <span className="s3d-avatar">{(item.ticker || item.company_name || 'EQ').slice(0, 2).toUpperCase()}</span>
          <div className="sif-who">
            <div className="sif-title-row">
              <strong>{item.company_name}</strong>
              {item.ticker && <span className="s3d-pill-muted">{item.ticker}</span>}
            </div>
            <time className="sif-time">
              <Clock3 size={12} />
              <span>{fmtPublished(item.catalyst_published_at) || `Focus ${fmtSession(item.focus_session)}`}</span>
            </time>
          </div>
        </div>
        <span className={`sif-dir-badge ${dirCls}`}>
          <DirIcon size={12} />
          <span>{dirLabel}</span>
        </span>
      </div>

      <p className="sif-catalyst">{item.catalyst_headline || 'Material corporate disclosure'}</p>

      <div className="sif-market-strip">
        {hasMove ? (
          <>
            <div className="sif-price-pair">
              <span className="sif-ltp">₹{fmtNum(quote.ltp)}</span>
              <strong className={`sif-pct ${moveCls}`}>
                {pctOpen >= 0 ? `+${pctOpen.toFixed(2)}%` : `${pctOpen.toFixed(2)}%`} from open
              </strong>
            </div>
            <div className="sif-sub-metrics">
              <span>Open ₹{fmtNum(quote.open)}</span>
              {volSurge && (
                <span className="sif-vol-badge">
                  <Zap size={12} />
                  <span>Volume surge{quote.volume_ratio ? ` (${Number(quote.volume_ratio).toFixed(1)}×)` : ''}</span>
                </span>
              )}
            </div>
          </>
        ) : (
          <div className="sif-awaiting">
            <CalendarClock size={14} />
            <span>
              {weekly
                ? `Watching intraday · ${item.weekly_sessions_remaining || 1} trading session${(item.weekly_sessions_remaining || 1) === 1 ? '' : 's'} left`
                : `Ready before open · Target session ${fmtSession(item.focus_session)}`}
            </span>
          </div>
        )}
      </div>

      {latestAlert && (
        <div className="sif-alert-pill">
          <Radio size={12} />
          <span>
            Telegram sent {latestAlert.change_from_open_pct != null
              ? `${latestAlert.change_from_open_pct >= 0 ? '+' : ''}${Number(latestAlert.change_from_open_pct).toFixed(1)}%`
              : latestAlert.milestone} at {fmtTimeOnly(latestAlert.sent_at)}
            {latestAlert.volume_surge ? ' · Volume surge' : ''}
          </span>
        </div>
      )}

      <div className="sif-card-foot">
        <span className="sif-session-tag">
          {weekly
            ? `From ${fmtSession(item.focus_session)} · Until ${fmtSession(item.weekly_until)}`
            : `Focus session: ${fmtSession(item.focus_session)}`}
        </span>
        <div className="sif-links">
          {companyHref && (
            <a href={companyHref} className="sif-link">
              Company <ArrowUpRight size={13} />
            </a>
          )}
          {sourceHref && (
            <a href={sourceHref} target="_blank" rel="noopener noreferrer" className="sif-link">
              Filing <ExternalLink size={12} />
            </a>
          )}
        </div>
      </div>
    </article>
  )
}

export function StocksInFocus({ data }) {
  const focus = data?.focus || []
  const weekly = data?.weekly || []
  const marketOpen = Boolean(data?.market_open)
  const activeSession = data?.active_session
  const watchStatus = data?.watch_status || {}

  return (
    <div className="sif-stack">
      {/* Section 1: Stocks in Focus (Immediate / Next Session) */}
      <section className="sif-section" aria-label="Stocks in Focus">
        <div className="s3d-panel-head sif-head">
          <div>
            <span className="s3d-eyebrow">
              Material Catalyst Watch · Session {fmtSession(activeSession)}
            </span>
            <h2 className="sif-heading">
              <Flame size={19} className="sif-flame" />
              <span>Stocks in Focus</span>
              <span className="sif-count">{focus.length}</span>
            </h2>
            <p className="sif-subtitle">
              Automatically added when material stock news arrives — ready before market open and watched intraday from opening price.
            </p>
          </div>
          <div className="sif-status-group">
            <span className={marketOpen ? 's3d-pill-live' : 's3d-pill-muted'}>
              <Radio size={13} />
              <span>{marketOpen ? 'Intraday Watch Live' : 'Ready for Next Open'}</span>
            </span>
            {watchStatus.checked_at && marketOpen && (
              <span className="sif-checked-at">Checked {fmtTimeOnly(watchStatus.checked_at)}</span>
            )}
          </div>
        </div>

        {focus.length > 0 ? (
          <div className="sif-grid">
            {focus.map(item => (
              <FocusCard key={item.company_key} item={item} />
            ))}
          </div>
        ) : (
          <div className="s3d-card sif-empty">
            <Flame size={20} />
            <div>
              <strong>No stocks queued for {fmtSession(activeSession)} yet</strong>
              <p>Material order wins, insider buying, acquisitions and verified equity disclosures appear here automatically as soon as they arrive.</p>
            </div>
          </div>
        )}
      </section>

      {/* Section 2: Stocks in Focus — Weekly (Carryover from prior sessions) */}
      <section className="sif-section sif-weekly" aria-label="Stocks in Focus Weekly">
        <div className="s3d-panel-head sif-head">
          <div>
            <span className="s3d-eyebrow">Carryover Watch · Rolling 5 Trading Sessions</span>
            <h2 className="sif-heading">
              <CalendarClock size={18} className="sif-cal-icon" />
              <span>Stocks in Focus — Weekly</span>
              <span className="sif-count">{weekly.length}</span>
            </h2>
            <p className="sif-subtitle">
              Stocks whose initial focus session has passed automatically roll here so delayed moves and follow-through breakouts are still tracked intraday.
            </p>
          </div>
        </div>

        {weekly.length > 0 ? (
          <div className="sif-grid">
            {weekly.map(item => (
              <FocusCard key={item.company_key} item={item} weekly />
            ))}
          </div>
        ) : (
          <div className="s3d-card sif-empty">
            <CalendarClock size={20} />
            <div>
              <strong>No weekly carryover stocks yet</strong>
              <p>Once a focus stock completes its next trading session, it moves here automatically for the rest of the trading week.</p>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
