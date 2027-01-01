import { useEffect, useState } from 'react'
import { AlertTriangle, ArrowUpRight, CheckCircle2, RefreshCw } from 'lucide-react'
import './home-status.css'

function stamp(value) {
  return value ? new Date(value).toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
    hourCycle: 'h23'
  }) : 'Unknown'
}

const gib = bytes => bytes == null ? 'Unknown' : (bytes / 2 ** 30).toFixed(2) + ' GiB'

export function HomeStatus() {
  const [data, setData] = useState(null)
  const [failed, setFailed] = useState(false)
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    let current = true
    let timer
    let req
    async function check() {
      req = new AbortController()
      const deadline = setTimeout(() => req.abort(), 8000)
      try {
        const response = await fetch('/api/operations/home', { cache: 'no-store', signal: req.signal })
        if (!response.ok) throw Error()
        const next = await response.json()
        if (!Array.isArray(next.attention) || !next.checked) throw Error()
        if (current) {
          setData(next)
          setFailed(Math.abs(Date.now() - Date.parse(next.checked)) > 120000)
        }
      } catch {
        if (current) setFailed(true)
      } finally {
        clearTimeout(deadline)
        if (current) timer = setTimeout(check, 30000)
      }
    }
    check()
    return () => { current = false; clearTimeout(timer); req?.abort() }
  }, [refresh])
  const pending = data?.pending && Math.max(0, Math.floor((Date.parse(data.checked) - Date.parse(data.pending)) / 60000))
  return <section className="desk-home">
    <header><h2>Needs attention</h2><button aria-label="Refresh status" onClick={() => setRefresh(v => v + 1)}><RefreshCw size={16}/></button></header>
    {failed && <div className="desk-warning" role="alert">Status disconnected · Last refresh {stamp(data?.checked)} IST</div>}
    {!data && !failed && <p>Checking delivery and feeds…</p>}
    {data && <>
      {data.attention.map((item,i) => <div className="desk-warning" key={i}>
        <strong><AlertTriangle size={16}/> {item.title}</strong>
        <p>{item.action}</p>
        <small>Since {stamp(item.since)} · Last success {stamp(item.success)}</small>
      </div>)}
      {!failed && !data.attention.length && <strong><CheckCircle2 size={17}/> No issues detected</strong>}
      <div className="desk-grid">
        <div>Last confirmed delivery<b>{stamp(data.last)}</b></div>
        <div>Oldest due candidate<b>{pending == null ? 'None' : pending + ' min'}</b></div>
        {['equities','commodities'].map(key => <div key={key}>{key==='equities'?'Equities':'Commodities'} today
          <b>{data.usage[key] ?? '—'} / {data.limits[key] ?? '—'}</b></div>)}
      </div>
      <h3>Data freshness</h3>
      <p>NSE {data.market_open ? 'in session' : 'closed'} · All times IST</p>
      {Object.entries(data.freshness).map(([name,time]) => <div className="desk-line" key={name}>{name}<b>{stamp(time)}</b></div>)}
      <details><summary>Delivery holds · {Object.values(data.held).reduce((a,b)=>a+b,0)}</summary>
        {Object.entries(data.held).map(([reason,count]) => <div className="desk-line" key={reason}>{reason.replace(/^held_/, '').replaceAll('_',' ')}<b>{count}</b></div>)}
      </details>
      <div className="desk-line">Free / required<b>{gib(data.free)} / {gib(data.required)}</b></div>
      <div className="desk-line">Running build<code>{data.build.slice(0,12)}</code></div>
      <small>Refreshed {stamp(data.checked)} IST</small>
      {data.cards.map((card,i) => <article key={i}>
        <strong>{card.issuer}</strong><p>{card.summary}</p>
        {card.missing && <p>{card.missing}</p>}
        {card.next && <details><summary>Evidence and next check</summary>
          {card.why && <p>{card.why}</p>}
          {[...new Set([...(card.contrary || []), ...(card.gaps || []),card.next])].filter(x=>x && x!==card.missing).map(line=><p key={line}>{line}</p>)}
        </details>}
        <a href={card.url} rel="noreferrer" target="_blank">{stamp(card.public)} IST · Filing <ArrowUpRight size={14}/></a>
      </article>)}
      <a href="#operations">Operations and diagnostics <ArrowUpRight size={15}/></a>
    </>}
  </section>
}
