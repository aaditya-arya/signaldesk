"""Causal early-watch candidate; original confirmed detector stays unchanged."""
import json
from pathlib import Path
from .detector import WindowScorer,rank


def configure(cfg,profile='developing'):
    if profile=='confirmed':
        reset={'window_min':15,'window_max':30} if cfg.get('detector_profile')=='developing' else {}
        return {**cfg,**reset,'detector_profile':'confirmed'}
    if profile!='developing':raise ValueError('Unknown detector profile')
    settings=json.loads((Path(__file__).resolve().parents[1]/'developing-profile.json').read_text())
    if not 6<=settings['window_min']<=settings['window_max']<=14:raise ValueError('Invalid developing windows')
    if not 1<=settings['recent_progress_bars']<settings['window_min'] or not 0<settings['recent_min_move_share']<=1:raise ValueError('Invalid recent progress settings')
    if not 1<=settings['recent_extreme_bars']<=settings['recent_progress_bars']:raise ValueError('Invalid recent extreme settings')
    return {**cfg,**settings}


def ongoing(window,signal,cfg):
    sign=1 if signal.direction=='UP' else -1
    closes=[c.close for c in window];n=cfg['recent_progress_bars']
    progress=(closes[-1]-closes[-1-n])*sign
    total=abs(closes[-1]-window[0].open)
    if progress<=0 or progress<total*cfg['recent_min_move_share']:return False,'recent_stall_or_reversal'
    recent=closes[-cfg['recent_extreme_bars']:]
    extreme=max(closes) if sign==1 else min(closes)
    fresh=max(recent) if sign==1 else min(recent)
    if abs(extreme-fresh)>cfg['tick_size']*.5:return False,'no_fresh_closing_extreme'
    return True,'forming'


def detect(rows,cfg,diagnostics=None):
    tail=rows[-(cfg['baseline']+cfg['window_max']):]
    scorer=WindowScorer(tail,cfg);best=None;counts={}
    for n in range(cfg['window_min'],cfg['window_max']+1):
        signal,reason=scorer.evaluate(len(tail),n)
        if signal and signal.score>=cfg['min_score']:
            accepted,reason=ongoing(tail[-n:],signal,cfg)
            if accepted and (best is None or rank(signal)>rank(best)):best=signal
        counts[reason]=counts.get(reason,0)+1
    if diagnostics is not None:diagnostics.update(profile='developing',candidate_counts=counts,reason='forming' if best else 'no_early_setup')
    return best
