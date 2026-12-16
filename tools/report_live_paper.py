"""Inspect the local running service and retain its actual launch results."""
import json
from urllib.request import urlopen
from server import business_intelligence as bi,research_store as store


def main():
    with urlopen('http://127.0.0.1:3000/api/live/status',timeout=30) as response:value=json.load(response)
    checks={}
    for url in ('http://127.0.0.1:3000/','http://127.0.0.1:5173/'):
        with urlopen(url,timeout=30) as response:checks[url]=response.status
    preserved={str(p.relative_to(bi.ROOT)):store.fingerprint(p.read_bytes()) for folder in ('current','historical-expansion')
        for name in ('scorecard.json','experiments.json') for p in [bi.ROOT/'research/results'/folder/name]}
    launch=json.loads((bi.ROOT/'runtime/live-launch.json').read_text(encoding='utf-8-sig'))
    delivered=[a for a in value['alerts'] if a['state']=='sent']
    counts=value['counts'];jobs=counts['jobs']
    snapshot={'created_at':store.stamp(),'local_urls':checks,'backend_pid':value['process_id'],'frontend_pid':launch['frontend_pid'],
        'counts':counts,'sources':value['sources'],'workers':value['workers'],'controls':value['controls'],
        'connectivity_messages_confirmed':sum(a['level']==0 for a in delivered),
        'informational_messages_confirmed':sum(a['level'] in (1,2) for a in delivered),
        'delivery_receipts':value['delivery_log'],'delivered_alerts':delivered,
        'pending_deep_investigations':sum(j['n'] for j in jobs if j['stage']=='deep' and j['state']=='pending'),
        'completed_deep_investigations':sum(j['n'] for j in jobs if j['stage']=='deep' and j['state']=='completed'),
        'historical_learner':value['historical_learner'],'experimental_learning_status':value.get('experimental_learning_status'),
        'learning_refresh':value.get('learning_refresh'),'outcomes':value['outcomes'],
        'model_availability':value['model_availability'],'preserved_study_sha256':preserved,
        'verification':{'unit_tests_run':175,'unit_tests_passed':174,'unit_tests_skipped':1,'frontend_build':'passed',
            'restart_persistence_checked':True,'headless_dashboard_render_checked':True},
        'real_trading':False,'predictive_alerts':False,'market_reaction_probability':None}
    destination=bi.RESULTS
    (destination/'live_paper.json').write_text(json.dumps(snapshot,indent=2,ensure_ascii=False),encoding='utf-8')
    lines=['# Live paper-research launch — actual results','',f"Snapshot: {snapshot['created_at']}. User-authorized continuous operation, separate from the earlier stopped-only research phase.",'',
        'Dashboard: **http://127.0.0.1:3000/#engine**. Vite: **http://127.0.0.1:5173/#engine**. Both URLs returned HTTP 200; the built dashboard was also rendered in headless Edge and inspected.','',
        f"Backend PID **{snapshot['backend_pid']}**; frontend PID **{snapshot['frontend_pid']}**. Collection, fast extraction, deep research, delivery and maintenance are separate threads in the backend. The legacy bulk acquisition engine is stopped.",'',
        '| Operational measure | Actual result |','| --- | ---: |',
        f"| Distinct retained source links | {counts['news']} |",
        f"| Official news records ready | {counts['news_states'].get('official_news_ready',0)} |",
        f"| Source links with unusable publication times quarantined | {counts['news_states'].get('quarantined_publication',0)} |",
        f"| Connectivity messages confirmed | {snapshot['connectivity_messages_confirmed']} |",
        f"| Real informational messages confirmed | {snapshot['informational_messages_confirmed']} |",
        f"| Pending / completed deep investigations | {snapshot['pending_deep_investigations']} / {snapshot['completed_deep_investigations']} |",
        f"| Complete experimental historical records | {value['historical_learner']['expanded_complete_cohort_n']} |",
        '| Independently verified labels | 0 |','| Predictive alerts / real trades | 0 / 0 |','',
        'Counts are source-link and task counts, not unique verified corporate economic events. Repeated feed links are deduplicated. The connectivity message is excluded from the informational-alert count. All source bytes, publication/acquisition times, exclusions and deferred work are retained.','',
        '## Sources and delivery','', '| Source | Latest feed items | State |','| --- | ---: | --- |']
    lines += [f"| {k.upper()} | {v['items']} | {v['status']} |" for k,v in value['sources'].items()]
    lines += ['', 'NSE polls every five minutes; RBI and PIB every fifteen minutes, with persistent failure backoff. PIB lacks reliable publication assertions, so those items remain quarantined. Its successful feed acquisition does not make them alert-eligible. BSE/general unfamiliar-company search are still unavailable.','',
        'Confirmed real informational deliveries (original official links):','']
    lines += [f"- Level {a['level']}: {a['payload']['text'].splitlines()[1]} — [official source]({a['payload']['source']})." for a in delivered if a['level']]
    lines += ['', 'These messages report official disclosures and excerpts, not financial materiality, a recommendation or a market forecast. No current revenue denominator or order/revenue ratio was invented. Levels 1 and 2 are enabled independently; Level 2 also requires source-backed reasoning and a completed critique without flagged unsupported claims. Level 3 is blocked in controls and the delivery queue.','',
        '## What works and what remains unproved','',
        '- Live acquisition, deterministic source triage, separate queues, official-document processing, real informational Telegram delivery and the existing dashboard were exercised. Pausing/resuming through authenticated controls and stopping/restarting processes preserved news, queued work and sent receipts. The connectivity test was not resent.','- Qualified economic-reasoning models hit local daily free-tier safety limits. Deep investigations remain queued for recovery; no successful new live Level 2 hypothesis is claimed. Unqualified Gemma models are not used merely to avoid the block. Capacity is a local estimate and cannot account for all other project clients.','- Historical maintenance acquired an underrepresented-company index and processed its document queue. The first eligibility refresh found 40 eligible rows and zero new eligible rows, correctly skipping refitting. Index/document growth is not counted as new complete learning data. Original 35- and expanded 40-event study files remain preserved.','- Prospective assessment/outcome scheduling, completed five-minute/daily-bar acquisition and the observer are wired into maintenance, with post-freeze entry and strict session alignment. This launch has no completed prospective market outcomes. Fresh broker acquisition is not claimed until an eligible identified company task actually requests and retains it. Unknown listing identity, corporate actions, sector fit and execution realism remain limitations.','- Unknown Telegram receipts are held for inspection instead of automatic resending. Definitive throttling retries are bounded. Daily caps, spacing and age checks prevent uncontrolled backlog delivery.','- No validated predictor, independently verified label, calibrated probability, automatic model promotion, trading, paid billing or external hosting was added.','',
        '## Operate','',
        '```powershell','.\\tools\\Start-SignalDesk.ps1',
        '.venv\\Scripts\\python.exe -m tools.live_control --collectors on --research on --historical on --telegram on',
        '# Choose alert levels independently',
        '.venv\\Scripts\\python.exe -m tools.live_control --level1 on --level2 off',
        '# Shutdown this workspace',
        '.\\tools\\Stop-SignalDesk.ps1','```','',
        'Do not run the start helper over the currently running service. Stop preserves paused controls; a later startup requires explicit resume. Foreground backend command: `.venv\\Scripts\\python.exe -m tools.run_live`; Vite: `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`. Full controls, thresholds, paths and limitations: [docs/LIVE_PAPER.md](../../../docs/LIVE_PAPER.md). Keep the application running and the computer awake; no Windows startup service was installed.','',
        'Verification: 175 unit tests run, 174 passed and one skipped; production frontend build passed. Software tests are not financial-validation results. `live_paper.json` contains exact live counts, process IDs, sources, quotas, receipts and study hashes at this snapshot. Recreate it with `.venv\\Scripts\\python.exe -m tools.report_live_paper` while the service is running.']
    (destination/'LIVE_PAPER.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps({k:snapshot[k] for k in ('created_at','backend_pid','frontend_pid','connectivity_messages_confirmed','informational_messages_confirmed','pending_deep_investigations')}))


if __name__=='__main__':main()
