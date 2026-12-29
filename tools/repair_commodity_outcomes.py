"""Audit legacy 30m-only assessments; opt-in broker-backed idempotent repair.

Default mode reads only. --apply uses exact frozen contracts and records raw
candles through commodity_outcomes; it never edits frozen assessments.
"""
import argparse
import json
from pathlib import Path

from server import commodity, commodity_outcomes, research_store as store


def stuck(path):
    with store.connect(path,readonly=True) as db:
        return [dict(row) for row in db.execute('''
            SELECT a.id,a.asset,a.captured_at,a.mcx_symbol,a.outcome_status,
                   o.status AS legacy_outcome_status,o.return_30m_pct
            FROM commodity_assessment_ledger a
            JOIN commodity_ledger_outcomes o ON o.source_ledger='fundamental' AND o.ledger_id=a.id
            WHERE a.outcome_status='pending_outcome' AND o.status='observed_30m'
            ORDER BY a.captured_at''')]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--database',type=Path,default=commodity.DB)
    parser.add_argument('--apply',action='store_true',help='Use SmartAPI historical candles; requires explicit operator action')
    args=parser.parse_args()
    rows=stuck(args.database)
    report={'stuck_count':len(rows),'records':rows,'mode':'apply' if args.apply else 'read_only',
            'note':'No 120m outcome is inferred from an old 30m row. Original frozen assessments remain untouched.'}
    if args.apply:
        report['repair']=commodity_outcomes.tick(args.database,limit=max(1,len(rows)),force=True,
                                                 assessment_ids=[row['id'] for row in rows])
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
