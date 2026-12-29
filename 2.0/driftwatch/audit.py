"""Explain real cached-candle rejections without changing detector thresholds."""
import json

from .detector import detect
from .universe import save_json
from .sessions import session_coverage


def candle_quality(rows, days):
    requested=set(map(str,days))
    selected=[row for row in rows if str(row.time.date()) in requested]
    sessions = session_coverage(rows, days)
    missing = [stamp for session in sessions for stamp in session['missing_opens']]
    return {'rows': len(selected), 'context_rows':len(rows)-len(selected),
            'expected_rows': len(days)*75, 'missing_count': len(missing),
            'missing_opens': missing, 'zero_volume_count': sum(row.volume <= 0 for row in selected),
            'sessions': sessions}


def audit_cache(cfg,runtime,folder=None):
    from .backtest import rescore_cache
    report = rescore_cache(cfg,runtime)
    save_json(runtime/'detector-audit.json',report)
    print('Candidate outcomes:',dict(report['candidate_counts']))
    return report
