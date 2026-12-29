import React, { useEffect, useRef, useState } from 'react'
const states={watching:'Watchlist',long:'Bought / long',short:'Short',exited:'Exited',archived:'Archived'}
const money=v=>v==null?'—':`₹${Number(v).toLocaleString('en-IN',{maximumFractionDigits:2})}`
const when=v=>v?new Date(v).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST':'Unavailable'
export function MonitoringLink({company,catalyst}) {
 if(!company)return null
 return <a className="button" href={`#monitoring?${new URLSearchParams({company,...(catalyst?{catalyst}:{})})}`}>Monitor company</a>
}
export function MonitoringView({query}) {
 const company=query.get('company')
 const [data,setData]=useState(null),[error,setError]=useState(''),[message,setMessage]=useState(''),[busy,setBusy]=useState(false)
 const [symbol,setSymbol]=useState(company||''),[status,setStatus]=useState('long'),[entry,setEntry]=useState(''),[quantity,setQuantity]=useState(''),[date,setDate]=useState(''),[thesis,setThesis]=useState(''),[priority,setPriority]=useState('normal'),[choices,setChoices]=useState([])
 const alive=useRef(true)
 async function call(url,method='GET',body) {
  const response=await fetch(url,{method,credentials:'same-origin',headers:{'Content-Type':'application/json'},body:body==null?undefined:JSON.stringify(body)})
  const value=await response.json()
  if(!response.ok)throw new Error(value.detail||'Request failed')
  return value
 }
 async function load(){const d=await call('/api/monitoring');if(alive.current)setData(d)}
 useEffect(()=>{
  alive.current=true
  let timer
  async function init(){try{await call('/api/local/session','POST',{});await load();timer=setInterval(()=>load().catch(e=>setError(e.message)),15000)}catch(e){if(alive.current)setError(e.message)}}
  init();return()=>{alive.current=false;clearInterval(timer)}
 },[])
 useEffect(()=>{if(company)setSymbol(company)},[company])
 useEffect(()=>{
  if(symbol.trim().length<2){setChoices([]);return}
  let cancelled=false
  const id=setTimeout(()=>call('/api/monitoring/search?q='+encodeURIComponent(symbol)).then(d=>{if(!cancelled)setChoices(d.companies)}).catch(()=>{}),250)
  return()=>{cancelled=true;clearTimeout(id)}
 },[symbol])
 async function save(e){
  e.preventDefault();setBusy(true);setError('');setMessage('')
  try{
   await call('/api/monitoring/positions/'+encodeURIComponent(symbol.trim()),'PUT',{status,priority,entry_price:entry?Number(entry):null,quantity:quantity?Number(quantity):null,entry_date:date||null,thesis})
   await load();setMessage('Position saved. Prices refresh during market hours; historical prices are labelled.')
  }catch(e){setError(e.message)}finally{setBusy(false)}
 }
 function edit(p){setSymbol(p.ticker);setStatus(p.status);setEntry(p.entry_price??'');setQuantity(p.quantity??'');setDate(p.entry_date||'');setThesis(p.thesis||'');setPriority(p.priority||'normal')}
 async function track(c){setBusy(true);setError('');try{await call('/api/monitoring/catalysts/'+encodeURIComponent(c.id),'PUT',{tracked:!c.tracked,priority:c.priority||'normal'});await load()}catch(e){setError(e.message)}finally{setBusy(false)}}
 return <div className="monitor-workspace orbit-workspace">
  <header className="orbit-heading"><div><span className="orbit-eyebrow">YOUR WATCH / YOUR THESIS</span><h1>Position monitoring</h1><p>Save your entry. Track the observed price and new financial evidence.</p></div><span className="orbit-status">Paper monitoring · no orders</span></header>
  {error&&<p className="orbit-error" role="alert">{error}</p>}{message&&<p className="orbit-notice" role="status">{message}</p>}
  {data?.quote_error&&<p className="orbit-error" role="alert">Price refresh: {data.quote_error}. Retained observations remain explicitly dated.</p>}
  <section className="s3d-card orbit-position-form"><h2>Add a stock</h2>
   <form onSubmit={save}><div className="orbit-form-grid">
    <label>Company name or NSE ticker<input list="monitor-company-list" placeholder="Search Reliance, TCS…" value={symbol} onChange={e=>setSymbol(e.target.value)} required autoComplete="off"/><datalist id="monitor-company-list">{choices.map(c=><option key={c.isin} value={c.ticker}>{c.name}</option>)}</datalist></label>
    <label>Entry price (₹)<input aria-label="Entry price" type="number" min="0.0001" step="any" value={entry} onChange={e=>setEntry(e.target.value)} required={['long','short'].includes(status)} placeholder="Your actual entry"/></label>
    <label>Position<select value={status} onChange={e=>setStatus(e.target.value)}>{Object.entries(states).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
    <label>Quantity (optional)<input type="number" min="0.0001" step="any" value={quantity} onChange={e=>setQuantity(e.target.value)}/></label>
    <label>Entry date<input type="date" value={date} onChange={e=>setDate(e.target.value)} required={['long','short'].includes(status)}/></label>
    <label>Priority<select value={priority} onChange={e=>setPriority(e.target.value)}>{['high','normal','low'].map(p=><option key={p}>{p}</option>)}</select></label>
   </div><label>Why did you enter? (optional)<textarea value={thesis} onChange={e=>setThesis(e.target.value)} maxLength={4000} rows={2} placeholder="Your thesis — what would change your mind?"/></label><button className="button primary" disabled={busy||!symbol.trim()||!data}>{busy?'Saving…':'Save & monitor'}</button></form>
  </section>
  <div className="orbit-position-grid">{data?.positions?.filter(p=>p.status!=='archived').map(p=><article className="s3d-card orbit-position" key={p.company_key}>
   <div className="orbit-row"><h2>{p.ticker}</h2><span className="orbit-pill">{states[p.status]}</span></div><p>{p.name}</p>
   <div className="orbit-position-numbers"><div><small>Your entry</small><strong>{money(p.entry_price)}</strong></div><div><small>Observed price</small><strong>{money(p.quote?.price)}</strong></div><div><small>From entry</small><strong className={p.performance?.change_pct>=0?'orbit-positive':'orbit-negative'}>{p.performance?.change_pct==null?'—':`${p.performance.change_pct>=0?'+':''}${p.performance.change_pct.toFixed(2)}%`}</strong></div></div>
   {p.performance?.unrealized_pnl!=null&&<p>Marked P&amp;L {money(p.performance.unrealized_pnl)} · before costs</p>}
   <p className="orbit-source">{p.quote?.mode==='live'?'SmartAPI quote':'Historical / retained observation'} · {when(p.quote?.observed_at)}{p.quote?.stale?' · not current':''}</p>
   <p>{p.performance?.reason}</p>{p.thesis&&<p><b>Your thesis:</b> {p.thesis}</p>}
   <button className="button" onClick={()=>edit(p)}>Edit position</button>
  </article>)}</div>
  {data&&!data.positions?.length&&<div className="orbit-empty">No positions saved. Add your first stock and entry above.</div>}
  <section className="s3d-card"><h2>Financial evidence to review</h2>{data?.thesis_updates?.length?data.thesis_updates.map(u=><article key={u.event_id}><h3>{u.ticker} · {u.direction?.replaceAll('_',' ')}</h3><p>{u.mechanism}</p><p>{when(u.published_at)} · <a href={u.source_url} target="_blank" rel="noreferrer">Source</a></p></article>):<p>No new source-supported thesis updates yet. A saved entry does not create a price forecast.</p>}</section>
  <details className="s3d-card"><summary>Tracked catalysts, upcoming dates & company dossiers</summary>{data?.catalysts?.map(c=><article key={c.id}><p>{c.ticker}: {c.stage?.replaceAll('_',' ')} · {c.status} · {c.evidence?.quote}</p><button className="button" disabled={busy} onClick={()=>track(c)}>{c.tracked?'Stop tracking':'Track catalyst'}</button></article>)}{data?.upcoming?.map(e=><p key={e.id}>{e.ticker} · {e.event_date} · {e.purpose||e.kind}</p>)}{data?.dossiers?.map(d=><details key={d.company.company_key}><summary>{d.company.ticker} · {when(d.as_of)}</summary><p>{d.conclusion}</p><p>Missing: {d.missing_metrics?.join(', ')}</p></details>)}</details>
 </div>
}
