import { useSnapshot } from './CoreViews'

export function AlertFollowups({commodities=false}) {
  const {data,error}=useSnapshot('/api/alert-followups',60000)
  const rows=(data?.rows||[]).filter(r=>Boolean(r.asset)===commodities).slice(0,10)
  return <details className="alert-followups"><summary>Two hours after Telegram delivery</summary>
    <p>From the first complete minute after sending to the last complete minute within two hours. A partial session ends at market close.</p>
    {rows.map(r=><div key={r.receipt_id}>
      <strong>{r.symbol||'Instrument unresolved'}</strong>
      <span>{new Date(r.sent_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})} IST</span>
      <span>{r.return_pct!=null?`${r.return_pct.toFixed(2)}% · ${r.direction_comparison.replaceAll('_',' ')}`:r.state.replaceAll('_',' ')}
      {r.observed_minutes!=null && r.expected_open_minutes>0 && ` · ${r.observed_minutes}/${r.expected_open_minutes} minutes`}</span>
      <small>{r.direction?.replaceAll('_',' ')||'Direction unspecified'}{r.high_pct!=null&&` · high ${r.high_pct.toFixed(2)}% / low ${r.low_pct.toFixed(2)}% from entry`}
        {[5,15,60].filter(m=>r[`return_${m}m_pct`]!=null).map(m=><span key={m}> · {m===60?'1h':m+'m'} {r[`return_${m}m_pct`].toFixed(2)}%</span>)}
        {typeof r.source==='string'&&r.source.startsWith('https://')&&<> · <a href={r.source} target="_blank" rel="noreferrer">Original source ↗</a></>}</small>
    </div>)}
    {!rows.length&&<p>{error?'Follow-up data unavailable':data?'No matching receipts in recent history':'Loading receipts…'}</p>}
  </details>
}
