import { useSnapshot } from './CoreViews'
import { AlertFollowups } from './AlertFollowups'
const pct=v=>v==null?'Unavailable':`${v>=0?'+':''}${Number(v).toFixed(2)}%`
const num=v=>v==null?'Unavailable':Number(v).toLocaleString('en-IN',{maximumFractionDigits:0})
const when=v=>v?new Date(v).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST':'Unknown'
function Spark({values=[]}) {
 if(values.length<2)return null
 const lo=Math.min(...values),span=Math.max(...values)-lo||1
 return <svg width="120" height="34" viewBox="0 0 120 34" aria-label="Actual closed-candle price path"><polyline fill="none" stroke="#10b981" strokeWidth="2" points={values.map((v,i)=>`${i*120/(values.length-1)},${31-(v-lo)*28/span}`).join(' ')}/></svg>
}
function Finding({entry}) {
 const a=entry.analysis,i=entry.importance||{},review=a?.financial_review
 const hypotheses=a?.reasoning?.hypotheses||[]
 return <article style={{padding:'16px 0',borderTop:'1px solid #8884'}}>
  <a href={entry.source.url} target="_blank" rel="noreferrer">{entry.source.title} ↗</a>
  <p>Published {when(entry.source.published_at)} · {entry.status?.replaceAll('_',' ')}</p>
  <div style={{display:'flex',gap:12,flexWrap:'wrap'}}><span>Direction: {i.direction}</span><span>Materiality: {i.financial_materiality}</span><span>Novelty: {i.novelty}</span><span>Evidence: {i.evidence_quality?.replaceAll('_',' ')}</span></div>
  {i.what_happened&&<p><b>What happened:</b> {i.what_happened}</p>}
  {i.why_it_matters&&<p><b>Financial significance:</b> {i.why_it_matters}</p>}
  {hypotheses.map((h,n)=><div key={n}><p><b>{h.direction}:</b> {h.mechanism}</p><p>Materiality: {h.materiality} · {h.materiality_basis||'Not quantified'}</p><p>Counterarguments: {h.counterarguments?.join('; ')||'See review'}</p><p>Unknowns: {h.essential_unknowns?.join('; ')||'See review'}</p></div>)}
  {a?.reasoning?.abstention_reason&&<p>Abstention: {a.reasoning.abstention_reason}</p>}
  {review?.unsupported_or_overstated_claims?.length>0&&<p role="alert">Critique flagged: {review.unsupported_or_overstated_claims.join('; ')}</p>}
  {entry.error&&<p>Analysis incomplete: {entry.error}</p>}
  {entry.source_excerpts?.length>0&&<details><summary>Exact source excerpts — context requires review</summary>{entry.source_excerpts.map((q,j)=><blockquote key={j}>“{q.quote}” · page {q.page}</blockquote>)}</details>}
  <p>{entry.requests} model requests · {entry.models?.map(m=>m.model).filter(Boolean).join(', ')||'No model called'}</p>
 </article>
}
function Stock({row}) {
 const b=row.brief,ratio=row.relative_volume
 return <details className="orbit-stock">
  <summary style={{cursor:'pointer',listStyle:'none'}}>
   <div style={{display:'flex',justifyContent:'space-between',gap:12}}><span><strong className="orbit-ticker">{row.ticker}</strong><small className="orbit-company">{row.name}</small></span><span aria-hidden>⌄</span></div>
   <div style={{display:'flex',gap:20,alignItems:'center',marginTop:12,flexWrap:'wrap'}}><strong className="orbit-positive" style={{fontSize:22}}>{pct(row.price_change_pct)}</strong><span>Vol {pct(row.volume_jump_pct)} · {ratio==null?'Ratio unavailable':ratio.toFixed(2)+'×'}</span>{row.lane==='sustained'&&<Spark values={row.intraday?.sparkline}/>}</div>
   <div style={{height:5,background:'#8882',borderRadius:4,marginTop:10}}><div style={{height:5,borderRadius:4,background:'#10b981',width:`${Math.min(100,Math.max(0,(ratio||0)*10))}%`}}/></div>
   <p style={{fontSize:13,marginBottom:0}}>Observed {when(row.observed_at)}{row.stale?' · STALE':''}</p>
   <p className="orbit-source">Shares {num(row.volume)} · average {num(row.baseline_volume)}</p>
   {row.rally?.peak_gain_pct!=null&&<p>Session high {pct(row.rally.peak_gain_pct)} vs previous close · {pct(row.rally.off_high_pct)} from high</p>}
  </summary>
  <dl style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:10,marginTop:20}}><dt>Traded shares</dt><dd>{num(row.volume)}</dd><dt>Historical average shares</dt><dd>{num(row.baseline_volume)}</dd><dt>Compared cumulative shares</dt><dd>{num(row.compared_volume??row.volume)}</dd><dt>Prior-session sample</dt><dd>{row.baseline_sessions??row.intraday?.baseline_sessions??'Unavailable'}</dd></dl>
  <p>{row.baseline_basis}</p>
  {row.intraday&&<p>Candles: {row.intraday.bars}/{row.intraday.expected_bars}; trend persistence: {pct(row.intraday.trend_persistence==null?null:row.intraday.trend_persistence*100)}; maximum pullback: {pct(row.intraday.max_pullback_pct)}. {row.intraday.gap}</p>}
  <h3>Fundamental intelligence</h3>
  <p>{b?.causality_warning||'Market activity is a research trigger, not proof of positive news or institutional buying.'}</p>
  {!b&&<p>Queued for focused evidence acquisition. No financial reason inferred from the price movement.</p>}
  {b?.error&&<p role="alert">Source acquisition gap: {b.error}</p>}
  {b&&<p>{b.available_documents?.length||0} cached documents · {b.index_count||0}/3 annual index slices · {b.processing_seconds}s last pass · public requests {b.requests_this_pass?.public||0} · model requests {b.requests_this_pass?.llm||0}</p>}
  {b?.developments?.map((e,j)=><Finding key={e.source.source_id||j} entry={e}/>)}
  {b?.available_documents?.length>0&&<details><summary>Historical document sources</summary>{b.available_documents.map((d,j)=><p key={j}><a href={d.url} target="_blank" rel="noreferrer">{d.title}</a> · {when(d.published_at)}</p>)}</details>}
  {b?.preview&&<details><summary>Telegram preview / suppression reason</summary><pre style={{whiteSpace:'pre-wrap',fontFamily:'inherit'}}>{b.preview}</pre><p>{b.telegram_decision?.replaceAll('_',' ')}</p></details>}
  {b?.unknowns?.map((u,j)=><p key={j}>{u}</p>)}
 </details>
}
export function VolumeShockers() {
 const {data,error}=useSnapshot('/api/volume-shockers',5000)
 const historical=data?.data_mode==='historical_replay',c=data?.coverage||{}
 return <section className="orbit-workspace">
  <header className="orbit-heading"><div><span className="orbit-eyebrow">SIGNALDESK / MARKET ACTIVITY</span><h1>Volume shockers</h1><p>Spot unusual participation. Open the evidence. Keep the financial thesis separate from price movement.</p></div><span className="orbit-status">{historical?'Historical replay · '+data.session:'Live observations'}</span></header>
  <div className="orbit-stats">{[[data?.rows?.filter(r=>r.lane==='shock').length||0,'Price + volume','Current shortlist'],[data?.rows?.filter(r=>r.lane==='sustained').length||0,'Sustained rises','Controlled-pullback screen'],[`${c.daily_matched||0} / ${data?.universe_count||0}`,'Daily coverage','Identified eligible securities'],[c.intraday_complete||0,'Complete candle grids','Missing data is excluded']].map(([value,title,note])=><div className="orbit-stat" key={title}><small>{title}</small><strong>{value}</strong><span>{note}</span></div>)}</div>
  <p role="status">{error?'Cannot reach scanner':data?.status?.replaceAll('_',' ')||'Loading saved rankings…'} · {c.daily_matched??data?.rows?.length??0}/{data?.universe_count||0} daily matches · {c.baseline_ready||0} daily baselines · {c.intraday_analysed||0} intraday analyses</p>
  <p>Market-cap basis: {c.universe?.cap_basis||'Saved eligible universe'}, as of {c.universe?.cap_as_of||'not available'}; above ₹600 crore. Historical assessments never trigger historical Telegram messages.</p>
  {data?.expected_session!==data?.session&&data?.session&&<p role="alert">Expected {data.expected_session}; latest acquired session is {data.session}. Source is delayed.</p>}
  {data?.error&&<p role="alert">{data.error}</p>}
  <div className="orbit-scanners">
   {[['shock','Price + volume shocks',historical?'At least +3% versus previous close and 2× prior daily average volume.':'At least +3%; volume compares equivalent closed-bar session times only.'],['sustained','Sustained rising price','Closed-candle persistence, controlled pullbacks and continued participation. Volume may taper; institutional buying is not established.']].map(([lane,title,rule])=><section key={lane} className="s3d-card" style={{padding:24}}><h2>{title} <small>({data?.rows?.filter(r=>r.lane===lane).length||0})</small></h2><p>{rule}</p><div style={{maxHeight:'72vh',overflowY:'auto',paddingRight:10}}>{data?.rows?.filter(r=>r.lane===lane).map(r=><Stock key={r.ticker} row={r}/>)}</div>{!data?.rows?.some(r=>r.lane===lane)&&<p>No qualifying results among the evidence acquired so far.</p>}</section>)}
  </div>
  <details style={{marginTop:20}}><summary>Coverage gaps & API consumption</summary><p>Missing daily matches: {c.daily_missing?.join(', ')||'None reported'}</p><p>Intraday complete: {c.intraday_complete||0}; missing/unacquired: {c.intraday_missing||0}; equivalent-time baselines ready: {c.equivalent_time_baseline_ready||0}.</p><p>SmartAPI requests this scanner run: {data?.metrics?.smartapi_requests||0} (candles {data?.metrics?.candle_requests||0}, quotes {data?.metrics?.quote_requests||0}). Cache hits: {data?.metrics?.cache_hits||0}.</p>{data?.metrics?.failures?.map((f,i)=><p key={i}>{f.ticker}: {f.message}</p>)}</details>
  <section className="s3d-card" style={{padding:24,marginTop:24}}><h2>Rallies that faded</h2><p>Reached +3%, gave back at least half the gain and recorded at least twice normal volume by observation time. Seller identity and intent are unknown.</p>
   {data?.rows?.filter(r=>r.lane==='faded').map(r=><Stock key={r.ticker} row={r}/>)}
   {!data?.rows?.some(r=>r.lane==='faded')&&<p>No qualifying retracement in this snapshot.</p>}</section>
  <AlertFollowups/>
 </section>
}
