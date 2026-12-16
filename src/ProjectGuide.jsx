import { useEffect, useState } from 'react'
import { ArrowDown, ArrowUpRight, Check, CircleDashed, Code2, Database, Layers3, ShieldCheck } from 'lucide-react'
import { getJson, number } from './format'

const CAPABILITIES = [
  ['Data acquisition', 'Bounded research', 'SmartAPI candles, exact instrument mapping, NSE RSS, media leads, official PDF downloads, persistent checkpoints and source backoff.'],
  ['Financial extraction', 'Review required', 'PDF text, amount/unit and execution-period candidates, company-role checks and retained source evidence. Financial facts are not automatically verified.'],
  ['Materiality & matching', 'Implemented', 'Order / annual revenue, rules, Wilson bounds, point-in-time comparable snapshots and peer comparisons when reviewed inputs are supplied.'],
  ['Reaction tracking', 'Partially complete', 'Raw 5m/15m/1h diagnostics plus seven scheduled horizons for reviewed paper events. Validated outcomes need reviewed calendars, adjustments and complete bars.'],
  ['Learning baseline', 'Implemented · gated', 'Logistic regression and a separate calibrator; chronological 60/20/20 day partitions, label purging, Brier scores and a constant-rate baseline.'],
  ['Predictions & delivery', 'Informational only', 'Live paper operation supports official-news and provisional fundamental Telegram alerts. Predictive delivery and trading remain disabled. See Data engine for actual delivery status.'],
]

const STEPS = [
  ['Start the workspace', 'Load local configuration, open the real SQLite workspace, acquire a collector lock and start the background acquisition worker.'],
  ['Collect source records', 'Read NSE and media RSS; retain original content, hashes, source publication time and the time SignalDesk first received it. Poll every five minutes by default.'],
  ['Extract filing evidence', 'Download official linked PDFs, extract page text and candidate financial facts. Scanned pages, ambiguous company roles and missing facts stay flagged for review.'],
  ['Build market history', 'Authenticate SmartAPI, resolve exact instrument identities, then download and validate closed OHLCV candles for stocks and both benchmarks. Resume from checkpoints and record provider price revisions.'],
  ['Verify & assess materiality', 'A reviewed import supplies canonical event identity, confirmed contract terms, annual revenue available at publication, financial context, calendar and adjustment evidence. Rules then assess materiality and historical comparables.'],
  ['Observe the market reaction', 'Raw source-timestamp diagnostics remain separate. Reviewed paper events use aligned stock/market/sector prices over 5m, 15m, 1h, 1D, 5D, 20D and 60D. Missing or unverified inputs stay pending.'],
  ['Learn from verified outcomes', 'Only verified real 1D labels enter the baseline. At least 120 labels across 20 acquisition days are required, with enough examples in chronological training, calibration and test sets.'],
  ['Check connections & repeat', 'Check the Telegram bot and destination once, without sending. Save the heartbeat and wait until the next collection cycle. Any fitted model remains a candidate for independent validation; predictions and delivery remain off.'],
]

const STACK = [
  ['Interface', 'React 19 · JavaScript / JSX', 'Stateful screens, source filters, dialogs, theme controls and a responsive dashboard.'],
  ['Build & visuals', 'Vite 7 · CSS · Lucide · SVG / Canvas', 'Local fonts, theme tokens, gradient surfaces, motion, icons and charts. No animation framework is required.'],
  ['API & validation', 'Python · FastAPI · Pydantic · Uvicorn', 'Typed input validation, authenticated writes, read endpoints and local HTTP serving.'],
  ['Storage & worker', 'SQLite WAL · Python threads', 'Durable data, raw artifacts, price revisions, jobs, checkpoints and a single collector lock.'],
  ['Sources & extraction', 'Angel SmartAPI · RSS XML · pypdf · regex', 'Read-only broker access, announcement feeds, PDF page text and evidence-preserving candidate extraction.'],
  ['Learning & evaluation', 'Custom Python logistic baseline', 'Gradient-based fitting, separate probability calibration, chronological purging and Brier / reliability evaluation.'],
  ['Delivery & checks', 'Telegram API · unittest · Playwright', 'Read-only bot/chat checks, paper previews, isolated backend tests and browser checks.'],
]

export function ProjectGuide() {
  const [status, setStatus] = useState(null)
  useEffect(() => {
    const controller = new AbortController()
    getJson('/api/engine/status', { signal: controller.signal }).then(setStatus).catch(() => {})
    return () => controller.abort()
  }, [])
  return <div className="project-guide">
    <section className="panel guide-intro"><span className="eyebrow"><Layers3 size={15} />The system, explained</span><h2>From a filing<br />to evidence you can inspect.</h2><p>The current multi-company fundamental workbench is in Research. It shows actual historical financial context, cross-company comparisons, acquisition diagnostics and model blockers. Live paper-research collection and informational delivery are available in Data engine, with persistent pause controls. Predictive validation remains incomplete.</p><p><a href="#research">Open current fundamental research and results →</a></p><div className="guide-live-chips"><span><Database size={14} />{status?.counts ? `${number(status.counts.candles)} stored candles` : 'Collection status available in Data engine'}</span><span><ShieldCheck size={14} />{status?.counts ? `${number(status.counts.verified_outcomes)} verified outcomes` : 'Verified outcomes only enter learning'}</span><span><CircleDashed size={14} />Paper mode</span></div></section>
    <section className="panel"><div className="card-header"><div><span className="eyebrow">01 / Current state</span><h2>What is implemented</h2></div><Check size={18} /></div><div className="capability-list">{CAPABILITIES.map(([name, state, description]) => <article key={name}><div><h3>{name}</h3><span className={`capability-state ${['Running', 'Implemented'].includes(state) ? 'ready' : ''}`}>{state}</span></div><p>{description}</p></article>)}</div></section>
    <section className="panel"><div className="card-header"><div><span className="eyebrow">02 / Processing order</span><h2>How the engine works</h2></div><ArrowDown size={18} /></div><ol className="process-timeline">{STEPS.map(([title, detail], index) => <li key={title}><span className="step-number">{String(index + 1).padStart(2, '0')}</span><div><h3>{title}</h3><p>{detail}</p></div></li>)}</ol><p className="inner-note">Within an acquisition cycle, feeds and filing documents are handled before the incremental market refresh, then reviewed outcomes, raw diagnostics and learner readiness are updated. Financial verification is a required review step outside automatic acquisition; missing evidence keeps outcomes pending.</p></section>
    <section className="panel"><div className="card-header"><div><span className="eyebrow">03 / Under the hood</span><h2>The technology stack</h2></div><Code2 size={18} /></div><div className="outcome-scroll"><table className="paper-table stack-table"><thead><tr><th>Layer</th><th>Technology</th><th>Purpose</th></tr></thead><tbody>{STACK.map(([layer, technology, purpose]) => <tr key={layer}><th>{layer}</th><td>{technology}</td><td>{purpose}</td></tr>)}</tbody></table></div></section>
    <section className="panel guide-missing"><div className="card-header"><div><span className="eyebrow">04 / Remaining work</span><h2>What still needs to be built or validated</h2></div><CircleDashed size={18} /></div><ul><li><strong>Financial verification:</strong> reliable point-in-time revenue, margins, debt, order book, execution capacity, peer context and market expectations.</li><li><strong>Document coverage:</strong> OCR for scanned PDFs and deeper semantic extraction. FinBERT / LLM extraction is not integrated.</li><li><strong>Data completeness:</strong> licensed BSE ingestion, complete exchange calendars, corporate-action / dividend adjustments, source corrections and cross-exchange canonical events.</li><li><strong>Research validation:</strong> full historical replay, survivorship controls, liquidity / slippage models and independent validation of predictions.</li><li><strong>Production learning:</strong> sufficient verified labels and a validated deployment policy. CatBoost and LightGBM are installed and execution-tested; a local pretrained encoder assists historical memory. Real predictive evaluation and operational model promotion remain gated.</li><li><strong>Delivery & operation:</strong> explicitly enabled Telegram delivery with send deduplication, broader operational monitoring and an optional OS startup service.</li></ul></section>
    <section className="panel guide-design"><div><span className="eyebrow">05 / This design update</span><h2>A softer workspace. The same evidence.</h2><p>Persistent light / dark themes, colorful data cards, a floating navigation bar, an animated abstract bloom, chart entrances, smooth hover feedback, and motion preferences that respect reduced-motion settings.</p></div><a className="button primary" href="#engine">Back to the engine <ArrowUpRight size={16} /></a></section>
  </div>
}
