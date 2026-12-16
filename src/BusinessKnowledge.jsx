import { useEffect, useState } from 'react'
import { getJson, number } from './format'
import { RuntimeBusiness } from './RuntimeBusiness'

const link = (url, label) => <a href={url} target="_blank" rel="noreferrer">{label}</a>

export function BusinessKnowledge() {
  const [data,setData]=useState(null),[error,setError]=useState(''),[company,setCompany]=useState('company:KPIL')
  useEffect(() => {
    let active=true
    getJson('/api/research/business').then(value => {if(active)setData(value)}).catch(e => {if(active)setError(e.message)})
    return () => {active=false}
  },[])
  if(error)return <section className="panel research-panel"><p role="alert">{error}</p></section>
  if(!data?.counts)return <section className="panel research-panel"><p>{data?.scope || 'Loading retained business knowledge...'}</p></section>
  const names=Object.fromEntries(data.entities.map(e => [e.id,e.name]))
  const owned=new Set([company])
  for(let i=0;i<2;i++) {
    const parents=new Set(owned)
    data.relationships.filter(r => parents.has(r.subject) && r.predicate==='owns_subsidiary').forEach(r => owned.add(r.object))
  }
  const relationships=data.relationships.filter(r => owned.has(r.subject))
  const coverage=data.coverage.find(c => c.company_id===company)
  return <>
    <RuntimeBusiness />
    <section className="panel research-panel"><h3>Business knowledge and event-first discovery</h3><p>Start with a development, then trace sourced business connections to companies that the news may never name. This initial demonstration uses curated relationships and explicit economic rules.</p><div className="research-scorecard">{Object.entries(data.counts).map(([k,v]) => <div key={k}><small>{k.replaceAll('_',' ')}</small><strong>{number(v)}</strong></div>)}</div><p><b>Historical demonstration as of {data.coverage_as_of}.</b> It is not a complete current company map. Source-supported assertions remain provisional; no market probability or external alert is enabled.</p></section>
    {data.developments.map(({development:d,discovery}) => <section className="panel research-panel" key={d.id}><span className="eyebrow">Start with a real-world development</span><h3>{d.title}</h3><p>{d.source_fact} {link(d.source_url,'Official policy source')}</p><p>Source-posted time: {d.public_at}. {d.timing_caveat}</p><p>The plan is mapped to a transmission-demand theme through an explicitly curated rule. Its announced total is not an award or company revenue.</p>{discovery.candidates.map(c => <section className="research-output" key={c.company_id}><h3>{c.company} — potential business exposure</h3><p><b>Research hypothesis.</b> Named in the policy text: {c.company_mentioned_in_catalyst ? 'Yes' : 'No'}. Connection: {c.connection_type.replaceAll('_',' ')}.</p><p>{c.economic_transmission}</p>{c.paths.map((path,i) => <div key={i}><p><b>{path.map((r,j) => `${j===0 ? names[r.subject]+' → ' : ''}${r.predicate.replaceAll('_',' ')} → ${names[r.object]}`).join(' → ')}</b></p>{path.map(r => <p key={r.id}>“{r.quote}” — {link(r.source_url,`retained source, page ${r.page}`)} · public by {r.known_from}. {r.scope}</p>)}</div>)}<dl><div><dt>Fundamental direction</dt><dd>{c.fundamental_direction}</dd></div><div><dt>Financial materiality</dt><dd>Undetermined</dd></div><div><dt>Comparable historical evidence</dt><dd>Not acquired for this catalyst family</dd></div><div><dt>Market reaction probability</dt><dd>Unavailable</dd></div></dl><h4>Counterarguments</h4><ul>{c.counterarguments.map(x => <li key={x}>{x}</li>)}</ul><details><summary>Paper research preview — no Telegram delivery</summary><pre>{c.preview}</pre></details></section>)}<p>{discovery.caveat}</p></section>)}
    <section className="panel research-panel"><h3>Company relationship evidence</h3><label>Company <select value={company} onChange={e => setCompany(e.target.value)}>{data.entities.filter(e => e.type==='listed_company').map(e => <option key={e.id} value={e.id}>{e.name}</option>)}</select></label><p>Unmapped dimensions: {coverage?.unknown_dimensions.map(k => k.replaceAll('_',' ')).join(', ')}. Unknown does not mean the company has no exposure.</p><p>Business-geography evidence is separate from geographic revenue. Ownership percentages, input-cost shares and future procurement shares remain unknown. Existing financial research is not automatically an earnings model for this policy.</p><div className="research-scroll"><table><thead><tr><th>From</th><th>Relationship</th><th>To</th><th>Evidence</th><th>Availability and scope</th></tr></thead><tbody>{relationships.map(r => <tr key={r.id}><td>{names[r.subject]}</td><td>{r.predicate.replaceAll('_',' ')}</td><td>{names[r.object]}</td><td>{link(r.source_url,r.quote)}<small>Page {r.page} · provisional</small></td><td>{r.known_from}<small>{r.scope}</small></td></tr>)}</tbody></table></div>{!relationships.length && <p>No relationships have been mapped for this company yet.</p>}<details><summary>Source hashes and temporal qualifiers</summary><pre>{JSON.stringify(relationships,null,2)}</pre></details></section>
    <section className="panel research-panel"><h3>What remains untested</h3><ul>{data.limitations.map(x => <li key={x}>{x}</li>)}</ul><p>The existing 35-event order study tests a narrow order-announcement hypothesis. It does not validate or disprove this broader business-intelligence architecture.</p></section>
  </>
}
