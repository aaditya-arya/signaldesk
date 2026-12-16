"""Refresh, inspect or capture a sourced natural gas storage expectation."""
import argparse
import json

from server import commodity, commodity_alerts, commodity_market, commodity_sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action',required=True)
    actions.add_parser('refresh')
    actions.add_parser('status')
    actions.add_parser('refresh-all',help='Collect public commodity inputs and check matured MCX windows')
    actions.add_parser('overview',help='Read collected drivers, releases, importance and outcomes')
    expectation = actions.add_parser('expectation')
    expectation.add_argument('--week-ending',required=True)
    expectation.add_argument('--change-bcf',required=True,type=float)
    expectation.add_argument('--public-at',required=True,help='Publisher timestamp with timezone')
    expectation.add_argument('--source-url',required=True)
    expectation.add_argument('--evidence',required=True,help='Verbatim excerpt containing the estimate')
    expectation.add_argument('--kind',required=True,choices=('market_consensus','individual_forecast'))
    args = vars(parser.parse_args())
    action = args.pop('action')
    if action == 'expectation':
        result = commodity.record_expectation(commodity.DB,**args)
    elif action in ('refresh-all','overview'):
        if action=='refresh-all':
            commodity.refresh()
            commodity_sources.refresh_context(force=True)
            commodity_market.refresh(force=True)
        result={'gas':commodity.status(),'context':commodity_sources.context_status(),
                'market':commodity_market.history(),'importance':commodity_alerts.assess()}
    else:
        result = commodity.refresh() if action == 'refresh' else commodity.status()
    print(json.dumps(result,indent=2,ensure_ascii=True))
    return int(result.get('source_status')=='unavailable')


if __name__=='__main__':
    raise SystemExit(main())
