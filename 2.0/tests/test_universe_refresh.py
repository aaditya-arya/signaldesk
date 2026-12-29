import json
from unittest.mock import patch
from driftwatch.market import load_universe


def test_lower_floor_rediscovers_previously_excluded_stocks(tmp_path):
    (tmp_path/'universe.json').write_text('[]')
    (tmp_path/'universe-summary.json').write_text(json.dumps({'min_market_cap_crore':1000}))
    cfg = {'min_market_cap_crore':600, 'series':['EQ']}
    with patch('driftwatch.market.discover', return_value={'new':'stock'}) as discover:
        assert load_universe(cfg, tmp_path) == {'new':'stock'}
        discover.assert_called_once_with(cfg, tmp_path)
