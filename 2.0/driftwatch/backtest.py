"""Network-free cached comparison of strict v2 and the current scorer. Never sends alerts."""
import json
import logging
import os
import re
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor,as_completed
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path

from .detector import scan_sessions,DETECTOR_VERSION,detector_fingerprint
from .universe import save_json
from .week import unpacked

LOG = logging.getLogger(__name__)


def cached_universe(cfg,runtime):
    rows = json.loads((runtime/'universe.json').read_text())
    selected = [r for r in rows if r['symbol'].rsplit('-',1)[-1] in cfg['series']
                and not re.fullmatch(r'\d*NSETEST\d*-[A-Z]+',r['symbol'],re.I)]
    if cfg.get('min_market_cap_crore',0):
        if any('market_cap_crore' not in r for r in selected):
            raise ValueError('Refresh the filtered universe first; rescore mode never downloads missing cap data.')
        selected = [r for r in selected if r['market_cap_crore'] > cfg['min_market_cap_crore']]
    return selected


def score_cached(payload):
    instrument,path,cfg,days,legacy_cfg = payload
    from .detector_legacy import detect as strict_detect
    rows = unpacked(json.loads(Path(path).read_text()))
    counts,pool = {},{}
    token = instrument['token']
    def observe(end,candidate,detail):
        day = str(rows[end-1].time.date())
        if candidate:
            kind = 'candidate' if candidate.score >= cfg['min_score'] else 'borderline'
            key = day,kind
            record = {'token':token,'symbol':instrument['symbol'],'day':day,'end_index':end,
                      'end':candidate.end.isoformat(),'window':candidate.window,
                      'score':candidate.score,'direction':candidate.direction,'kind':kind}
            old = pool.get(key)
            if old is None or (candidate.score,candidate.window) > (old['score'],old['window']):
                pool[key] = record
        elif detail['reason'] in ('explosion_candle','consecutive_outliers','three_consecutive_outliers',
                                  'multiple_outlier_pairs','too_many_outliers','single_step_dominates','slope_direction'):
            n = min(24,end-cfg['baseline'])
            if n >= cfg['window_min'] and rows[end-n].time.date() == rows[end-1].time.date():
                pool.setdefault((day,'guard_rejected'),dict(token=token,symbol=instrument['symbol'],day=day,
                    end_index=end,end=(rows[end-1].time+timedelta(minutes=5)).isoformat(),
                    window=n,score=0,direction='UP' if rows[end-1].close > rows[end-n].open else 'DOWN',
                    kind='guard_rejected',guard=detail['reason']))
    signals = scan_sessions(rows,days,cfg,counts,observe)
    grouped = defaultdict(list)
    for row in rows:
        if str(row.time.date()) in days:
            grouped[str(row.time.date())].append(row)
    strict = []
    size = legacy_cfg['baseline']+legacy_cfg['window']
    for day,bars in grouped.items():
        for end in range(size,len(bars)+1):
            signal = strict_detect(bars[end-size:end],legacy_cfg)
            if signal:
                strict.append({'day':day,'end':signal.end.isoformat()})
                break
    context = sum(str(c.time.date()) < days[0] for c in rows)
    return {'symbol':instrument['symbol'],'token':token,'rows':len(rows),'counts':counts,
            'signals':[{**asdict(s),'symbol':instrument['symbol'],'token':token} for s in signals],
            'legacy_signals':strict,'first_day_baseline_rows':context,'review_pool':list(pool.values())}


def rescore_cache(cfg,runtime,limit=None):
    from .locking import historical_lock
    with historical_lock(runtime):
        folders = sorted((runtime/'week').glob('*_*'))
        if not folders:
            raise ValueError('No cached weekly history exists.')
        folder = folders[-1]
        old = json.loads((folder/'summary.json').read_text())
        days = old['days']
        instruments = cached_universe(cfg,runtime)
        if limit:
            instruments = instruments[:limit]
        output = folder/f'scored-v{DETECTOR_VERSION}'
        output.mkdir(exist_ok=True)
        target = output/('summary.json' if limit is None else f'summary-limit-{limit}.json')
        legacy_cfg = json.loads((Path(__file__).resolve().parents[1]/'configs/legacy-strict.json').read_text())
        report = dict(status='running',mode='cached_rescore_no_network_no_delivery',detector_version=DETECTOR_VERSION,
                      detector_fingerprint=detector_fingerprint(),
                      days=days,settings=cfg,selected=len(instruments),processed=0,uncached=[],empty=[],failures=[],
                      first_day_without_prior_baseline=[],candidate_counts=Counter(),signals=[],legacy_signals=[],
                      candle_quality=old.get('candle_quality',[]),
                      counts_per_day={d:0 for d in days},legacy_counts_per_day={d:0 for d in days},
                      note='Highest-scoring historical window per stock/day is retrospective. No precision/recall without human labels.')
        save_json(target,report)
        pool,jobs = [],[]
        for instrument in instruments:
            path = folder/'candles'/f"{instrument['token']}.json"
            if path.exists():
                jobs.append((instrument,str(path),cfg,days,legacy_cfg))
            else:
                report['uncached'].append(instrument['symbol'])
        # CPU workers, not autonomous agents; no credentials or network access.
        with ProcessPoolExecutor(max_workers=min(4,os.cpu_count() or 1)) as executor:
            futures = {executor.submit(score_cached,job):job[0]['symbol'] for job in jobs}
            for future in as_completed(futures):
                try:
                    result = future.result()
                    report['candidate_counts'].update(result['counts'])
                    if not result['rows']:
                        report['empty'].append(result['symbol'])
                    if result['first_day_baseline_rows'] < cfg['baseline']:
                        report['first_day_without_prior_baseline'].append(result['symbol'])
                    report['signals'] += result['signals']
                    for s in result['signals']:
                        report['counts_per_day'][str(s['start'].date())] += 1
                    for s in result['legacy_signals']:
                        report['legacy_counts_per_day'][s['day']] += 1
                        report['legacy_signals'].append({'symbol':result['symbol'],**s})
                    pool += result['review_pool']
                except Exception as error:
                    report['failures'].append({'symbol':futures[future],'type':type(error).__name__})
                report['processed'] += 1
                if report['processed']%25 == 0 or report['processed'] == len(jobs):
                    save_json(target,report)
                    LOG.info('RESCORE %d/%d | scored stock/day matches=%d | strict matches=%d | failures=%d',
                             report['processed'],len(jobs),len(report['signals']),len(report['legacy_signals']),len(report['failures']))
        report['status'] = 'completed' if not report['failures'] and not report['uncached'] else 'completed_with_missing_data'
        report['signals'].sort(key=lambda r:(r['symbol'],str(r['start'])))
        save_json(target,report)
        if limit is None:
            from .review import build_review
            review = build_review(cfg,folder,output,pool)
            report['review'] = review
            save_json(target,report)
        LOG.info('RESCORE done: per-day counts %s; strict %s. Report: %s',report['counts_per_day'],report['legacy_counts_per_day'],target)
        return report
