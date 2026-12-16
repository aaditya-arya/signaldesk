import { useEffect, useState } from 'react'
import { getJson, number } from './format'

export function RuntimeBusiness() {
  const [data,setData]=useState(null),[error,setError]=useState('')
  useEffect(() => {
    let active=true
    getJson('/api/research/business/runtime').then(x => {if(active)setData(x)}).catch(e => {if(active)setError(e.message)})
    return () => {active=false}
  },[])
  const analyses=Object.values(Object.fromEntries((data?.analyses || []).map(a => [a.event_source.source_id,a])))
  return <section className="panel research-panel"><h3>Runtime generative research</h3>
    <p>Public source documents → Gemini extraction → dated business evidence → event interpretation → economic hypotheses → financial critique. Generated evidence remains provisional. This panel reads retained results and makes no model requests.</p>
    {error && <p role="alert">{error}</p>}
    {!data && !error && <p>Loading retained runtime results…</p>}
    {data && !data.available && <p>{data.status}</p>}
    {data?.available && <>
      <div className="research-scorecard">{Object.entries(data.counts).map(([k,v]) => <div key={k}><small>{k.replaceAll('_',' ')}</small><strong>{number(v)}</strong></div>)}</div>
      <p>Model roles: {Object.entries(data.configured_models).map(([k,v]) => `${k.replaceAll('_',' ')}: ${v}`).join(' · ')}.</p>
      <p>No independent reasoning accuracy, calibrated market probability, external alert or trading is enabled.</p>
      <details open><summary>Runtime stage status</summary><pre>{JSON.stringify(data.stage_status,null,2)}</pre></details>
      <details><summary>Actual requests, token usage and provider failures</summary><pre>{JSON.stringify(data.call_summary,null,2)}</pre></details>
      <details><summary>Free-tier quota and retry scheduling</summary><pre>{JSON.stringify(data.quota_state,null,2)}</pre></details>
      <details><summary>Automatic model routes, quality smoke tests and unfinished tasks</summary><p>Only task-qualified free models can receive a fallback. Local usage is not the remaining shared project quota. The live paper-research worker resumes eligible queued work when enabled. Counts below are retained historical study snapshots; current workers and quotas are shown in Data engine.</p><pre>{JSON.stringify(data.model_routing,null,2)}</pre></details>
      <details><summary>Active research — model queries, selected sources and acquisition gaps</summary><p>Model-authored queries were executed through the coding agent's search bridge. Search leads are checked against original sources. The local app has no unattended free search connector configured.</p><pre>{JSON.stringify(data.active_research_artifacts,null,2)}</pre></details>
      <details><summary>Bounded paper previews, evidence freshness and runtime source acquisition</summary><p>The runtime can consult configured official issuer indexes and feeds without the coding-agent bridge. General product-to-company web search remains unavailable. Historical previews are research replays, with no numerical prediction confidence or external delivery.</p><pre>{JSON.stringify(data.paper_research,null,2)}</pre></details>
      <details><summary>Actual policy interpretations and dated retrieval previews</summary><pre>{JSON.stringify(data.classified_developments,null,2)}</pre></details>
      <details><summary>Actual financial-model critiques — provisional</summary><pre>{JSON.stringify(data.standalone_financial_critiques,null,2)}</pre></details>
      <details><summary>Company coverage and source evidence</summary><pre>{JSON.stringify({profiles:data.profiles,claims:data.claims},null,2)}</pre></details>
      {analyses.map(a => <article className="research-output" key={a.id}><h4>{a.development.title}</h4><p>{a.development.economic_development}</p><p><a href={a.event_source.source_url} target="_blank" rel="noreferrer">Official source</a> · publication bound {a.event_source.public_at} · {a.development.status.replaceAll('_',' ')}</p>
        {a.reasoning.hypotheses.map((h,i) => <div key={i}><h4>{h.company_id} — {h.direction.replaceAll('_',' ')}</h4><p>{h.mechanism}</p><p>Financial materiality: undetermined. Market reaction probability: unavailable.</p><p><b>Assumptions:</b> {h.assumptions.join('; ')}</p><p><b>Counterarguments:</b> {h.counterarguments.join('; ')}</p><p><b>Unknown:</b> {h.unknowns.join('; ')}</p></div>)}
        {a.reasoning.abstention_reason && <p><b>Abstention:</b> {a.reasoning.abstention_reason}</p>}
        <p><b>Financial critique:</b> {a.financial_review?.unsupported_or_overstated_claims.join('; ') || 'No financial critique flags recorded; this is not independent verification.'}</p>
        <details><summary>Retrieved relationships, exact quotes, models and financial critique</summary><pre>{JSON.stringify({actual_calls:data.call_summary.filter(c => [a.classification_call_id,a.reasoning_call_id,a.financial_review_call_id].includes(c.id)),retrieval:a.retrieval,financial_review:a.financial_review},null,2)}</pre></details>
        <details><summary>Earlier developments, observed outcomes and confidence decision</summary><p>Subsequent price changes are observations, not proof that this development caused them. Costs are explicit scenarios; price adjustments remain unverified.</p><pre>{JSON.stringify(data.intelligence_cycles?.cycles.find(c => c.analysis_id===a.id),null,2)}</pre></details>
      </article>)}
      <details><summary>Latest bounded run and unresolved limitations</summary><pre>{JSON.stringify(data.run,null,2)}</pre><ul>{data.limitations.map(x => <li key={x}>{x}</li>)}</ul></details>
    </>}
  </section>
}
