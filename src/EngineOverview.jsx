import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, Check, FileText, Layers3, Radio, Sparkles } from 'lucide-react'
import { number } from './format'

function Count({ value }) {
  const [display, setDisplay] = useState(value)
  const previous = useRef(value)
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || previous.current === value) {
      setDisplay(value); previous.current = value; return
    }
    const from = previous.current
    let frame, start
    const animate = (now) => {
      start ??= now
      const progress = Math.min(1, (now - start) / 650)
      setDisplay(Math.round(from + (value - from) * (1 - (1 - progress) ** 3)))
      if (progress < 1) frame = requestAnimationFrame(animate)
    }
    previous.current = value
    frame = requestAnimationFrame(animate)
    return () => cancelAnimationFrame(frame)
  }, [value])
  return <span aria-label={number(value)}><span aria-hidden="true">{number(display)}</span></span>
}

function AuroraBloom() {
  return <svg className="aurora-bloom" viewBox="0 0 200 200" aria-hidden="true">
    <defs>
      <linearGradient id="bloom-petal" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#ffd998" /><stop offset=".4" stopColor="#fc9ec8" /><stop offset=".72" stopColor="#bab4ff" /><stop offset="1" stopColor="#8be2ea" /></linearGradient>
      <filter id="bloom-shadow"><feDropShadow dx="0" dy="7" stdDeviation="5" floodColor="#897dba" floodOpacity=".16" /></filter>
    </defs>
    <g filter="url(#bloom-shadow)" className="bloom-petals">{[0, 60, 120, 180, 240, 300].map((rotation) => <path key={rotation} transform={`rotate(${rotation} 100 100)`} d="M100 101 C48 102 33 43 65 37 C91 32 116 66 100 101Z" fill="url(#bloom-petal)" />)}</g>
    <circle cx="100" cy="100" r="8" fill="#e4dbff" opacity=".65" />
  </svg>
}

function shimmer(event) {
  const bounds = event.currentTarget.getBoundingClientRect()
  event.currentTarget.style.setProperty('--pointer-x', `${(event.clientX - bounds.left) / bounds.width * 100}%`)
  event.currentTarget.style.setProperty('--pointer-y', `${(event.clientY - bounds.top) / bounds.height * 100}%`)
}

export function EngineOverview({ status }) {
  const stocks = status.instruments.filter((instrument) => instrument.role === 'stock')
  const benchmarks = status.instruments.filter((instrument) => instrument.role !== 'stock')
  const labels = status.learner.eligible_labels || 0
  const minimum = status.learner.minimum_labels || 120
  const health = Object.values(status.sources).filter((source) => source.status === 'ok').length
  const progress = Math.min(100, labels / minimum * 100)
  function inspectHistory() {
    document.getElementById('market-history')?.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start' })
  }
  return <section className="research-bento" aria-label="Research workspace overview">
    <article className="bento-card bento-coverage" onPointerMove={shimmer}>
      <div className="bento-topline"><span>Market data<br /><strong>Research coverage</strong></span><button type="button" className="bento-arrow" aria-label="View market history" onClick={inspectHistory}><ArrowUpRight size={22} /></button></div>
      <div className="coverage-number"><Count value={status.counts.candles} /><small>real candles, collected</small></div>
      <div className="coverage-orbit" aria-hidden="true"><span /><span /><i /></div>
      <div className="coverage-center"><Layers3 size={18} /><strong>{stocks.length}</strong><span>stocks in focus</span></div>
      <div className="coverage-breakdown"><span><i />Stock universe <strong>{stocks.length}</strong></span><span><i />Market & sector indices <strong>{benchmarks.length}</strong></span><span><i />Healthy data sources <strong>{health}/{Object.keys(status.sources).length}</strong></span></div>
      <div className="bento-footnote"><span className="status-dot" />Historical & closed-candle data</div>
    </article>
    <article className="bento-card bento-focus" onPointerMove={shimmer}>
      <AuroraBloom /><span className="floating-label">SignalDesk / Research</span>
      <div className="focus-copy"><span>Your infrastructure universe</span><h2>A clearer view.<br />Stronger evidence.</h2></div>
      <div className="universe-ruler" aria-label="Stored five-minute bars by stock">{stocks.map((stock) => <span key={stock.symbol} title={`${stock.symbol}: ${number(stock.five_minute_rows)} bars`} style={{ '--bar-height': `${Math.max(10, Math.min(100, stock.five_minute_rows / Math.max(1, ...stocks.map(s => s.five_minute_rows)) * 100))}%` }} />)}</div>
      <div className="ruler-caption"><span>Actual data. Every source retained.</span><Sparkles size={15} /></div>
    </article>
    <article className="bento-card bento-learning" onPointerMove={shimmer}>
      <div className="bento-topline"><span>Learning pipeline<br /><strong>Evidence comes first</strong></span><span className="glass-icon"><Sparkles size={19} /></span></div>
      <div className="learning-number"><Count value={labels} /><small>/ {minimum} verified labels</small></div>
      <div className="learning-progress" role="progressbar" aria-label="Verified labels toward training minimum" aria-valuemin={0} aria-valuemax={minimum} aria-valuenow={labels}><span style={{ width: `${progress}%` }} /></div>
      <svg className="bento-waves" viewBox="0 0 400 65" aria-hidden="true"><path d="M-20 39 C40 -12 72 90 135 35 S220 -3 260 31 S335 76 420 4" /><path d="M-20 11 C50 87 70 -14 146 29 S227 80 277 35 S350 0 420 38" /></svg>
      <p>{status.learner.probability_available ? 'Validated model available' : 'Collecting outcomes. Predictions stay off.'}</p>
    </article>
    {[
      { tone: 'pink', label: 'Announcement leads', value: status.counts.filing_leads, note: 'Official records & media leads', Icon: Radio },
      { tone: 'blue', label: 'Saved documents', value: status.counts.saved_documents, note: 'Original filing evidence', Icon: FileText },
      { tone: 'violet', label: 'Verified outcomes', value: status.counts.verified_outcomes, note: 'Reviewed, benchmark-adjusted', Icon: Check },
    ].map(({ tone, label, value, note, Icon }) => <article className={`bento-card bento-mini bento-${tone}`} key={label} onPointerMove={shimmer}>
      <div className="bento-topline"><span>{label}</span><Icon size={17} /></div><strong className="mini-number"><Count value={value} /></strong><p>{note}</p><div className="mini-dots" aria-hidden="true" />
    </article>)}
  </section>
}
