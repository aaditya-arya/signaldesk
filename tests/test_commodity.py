"""Fixtures for EIA CSV units, release timing and expectation leakage."""
import unittest
from datetime import datetime, timedelta, timezone
from server import commodity_alerts, commodity_market, commodity_sources

from server.commodity import next_release, parse_schedule, parse_storage, poll_after_release, storage_surprise


CSV = b'''Energy Information Administration
"Working Gas in Underground Storage, Lower 48"
"Released: December 10, 2026 at 10:30 a.m. (eastern time) for the Week Ending December 4, 2026"
"Next Release: December 17, 2026"
,04-Dec-26,27-Nov-26,net change (Bcf),implied flow (Bcf),stocks (Bcf),stocks (Bcf)
Total,"3,811","3,834",-23,-25,"3,771","3,642"
'''


class CommodityTests(unittest.TestCase):
    def test_parse_storage_keeps_net_change_and_implied_flow_distinct(self):
        report=parse_storage(CSV)
        self.assertEqual(report['released_at'],'2026-12-10T10:30:00-05:00')
        self.assertEqual(report['working_gas_bcf'],3811)
        self.assertEqual(report['net_change_bcf'],-23)
        self.assertEqual(report['implied_flow_bcf'],-25)
        with self.assertRaises(ValueError):
            parse_storage(CSV.replace(b'-23,-25',b'-12,-25'))

    def test_schedule_uses_eastern_dst_and_holiday_times(self):
        schedule=parse_schedule(b'''<table><tr><th>Alternate release date</th></tr>
          <tr><td>December 23, 2026 - (Updated)</td><td>Wednesday</td><td>12:00 p.m.</td><td>Christmas</td></tr></table>''')
        self.assertEqual(next_release('2026-12-23',schedule)['scheduled_at_ist'],'2026-12-23T22:30:00+05:30')
        self.assertEqual(next_release('2026-07-09',schedule)['scheduled_at_ist'],'2026-07-09T20:00:00+05:30')
        self.assertIsNone(next_release('2026-12-23')['scheduled_at'])

    def test_consensus_requires_capture_before_the_release_for_the_same_week(self):
        report=parse_storage(CSV)
        forecast={'week_ending':'2026-12-04','source_public_at':'2026-12-10T12:00:00+00:00',
                  'captured_at':'2026-12-10T15:29:00+00:00','expected_net_change_bcf':-29,'kind':'market_consensus'}
        after={**forecast,'captured_at':'2026-12-10T15:30:00+00:00','expected_net_change_bcf':-1}
        other_week={**forecast,'week_ending':'2026-11-27'}
        individual={**forecast,'kind':'individual_forecast'}
        self.assertIsNone(storage_surprise(report,[after,other_week,individual])['surprise_bcf'])
        result=storage_surprise(report,[after,forecast])
        self.assertEqual(result['surprise_bcf'],6)
        self.assertEqual(result['inventory_signal'],'looser_than_expected')

    def test_weather_revision_uses_only_dates_shared_by_both_runs(self):
        earlier={'model':'gfs_global','grid':[[40,-74]],'issued_at':'previous',
                 'source_url':'https://example.test/previous',
                 'days':{'2026-12-15':{'hdd':10,'cdd':0},'2026-12-16':{'hdd':20,'cdd':0}}}
        latest={**earlier,'issued_at':'latest','acquired_at':'acquired','source_url':'https://example.test/latest',
                'days':{'2026-12-16':{'hdd':24,'cdd':0},'2026-12-17':{'hdd':33,'cdd':0}}}
        result=commodity_sources.compare_runs(earlier,latest)
        self.assertEqual(result['common_dates'],['2026-12-16'])
        self.assertEqual(result['hdd']['change'],4)
        self.assertIsNone(commodity_sources.compare_runs(earlier,{**latest,'grid':[[41,-74]]}))

    def test_commodity_alert_requires_a_qualifying_change(self):
        report=parse_storage(CSV)
        report['acquired_at']='2026-12-10T15:31:45+00:00'
        report['surprise']={'surprise_bcf':None}
        item=next(commodity_alerts.inventory_decisions({'latest_release':report},None))
        self.assertEqual(item['importance'],'context')
        report['surprise']={'surprise_bcf':17,'expectation':{'expected_net_change_bcf':-40,
                            'source_url':'https://example.test/consensus'}}
        item=next(commodity_alerts.inventory_decisions({'latest_release':report},None))
        self.assertEqual(item['importance'],'high')
        body=commodity_alerts.render(item)
        self.assertIn('Commodity · Natural Gas',body)
        self.assertIn('Published (EIA)</b> · 10 Dec 2026 · 09:00:00 PM IST',body)
        self.assertNotIn('09:01:45 PM IST',body)

    def test_oil_schedule_is_labelled_as_scheduled(self):
        oil={'week_ending':'2026-12-04','scheduled_at':'2026-12-09T10:30:00-05:00',
             'acquired_at':'2026-12-09T15:31:00+00:00','net_change_million_bbl':7.0,
             'stock_million_bbl':420.0,'seasonal_typical_change_million_bbl':0,'source_url':commodity_sources.OIL_TABLE}
        item=next(commodity_alerts.inventory_decisions({},oil))
        text=commodity_alerts.render(item)
        self.assertIn('Scheduled release (EIA)</b> · 09 Dec 2026 · 09:00:00 PM IST',text)
        self.assertNotIn('Published',text)
        self.assertIn('🔴',text)
        self.assertIn('Official data checks · No AI',text)

    def test_next_inventory_poll_stays_close_to_a_future_release(self):
        now=datetime(2026,12,9,15,29,45,tzinfo=timezone.utc)
        due=now+timedelta(seconds=15)
        self.assertEqual(poll_after_release(due,now,3600),due.timestamp()+5)
        self.assertEqual(poll_after_release(now-timedelta(minutes=1),now,3600),now.timestamp()+60)

    def test_mcx_release_window_requires_all_exact_traded_bars(self):
        release=datetime(2026,12,10,15,30,tzinfo=timezone.utc)
        bars=[[(release+timedelta(minutes=minutes)).isoformat(),100,110,98,100+i,40]
              for i,minutes in enumerate(range(-5,30,5))]
        result=commodity_market.reaction(bars,release,{'symbol':'NATURALGAS-TEST'})
        self.assertEqual(result['return_pct'],6)
        with self.assertRaises(ValueError):
            commodity_market.reaction(bars[:3]+bars[4:],release,{'symbol':'NATURALGAS-TEST'})

    def test_signal_episode_lifecycle_blocks_stale_crossings_and_stage1_after_stage2(self):
        import sys, tempfile
        from pathlib import Path
        dw_root = Path(__file__).resolve().parents[1] / '2.0'
        if str(dw_root) not in sys.path:
            sys.path.append(str(dw_root))
        from driftwatch import commodity_technical as ct, signal_episodes as se

        with tempfile.TemporaryDirectory() as td:
            ep_db = Path(td) / 'episodes.sqlite3'
            se.initialize(ep_db)
            contract = {'asset': 'silver', 'symbol': 'SILVER05MAR27FUT', 'expiry': '2027-03-05', 'rollover_window': False}
            tfs = {
                '1h': {'status': 'ok', 'atr_14': 520.0, 'last_close': 148150.0, 'breakout': {'type': 'breakout_down', 'level': 149111.0}},
                '15m': {'status': 'ok', 'atr_14': 450.0, 'last_close': 148150.0, 'support_resistance': {'nearest_support': {'level': 148266.78, 'touches': 9}, 'nearest_resistance': {'level': 149111.0, 'touches': 2}}},
                '5m': {'status': 'ok', 'atr_14': 280.0, 'last_close': 148150.0, 'support_resistance': {'nearest_support': {'level': 148266.78, 'touches': 9}, 'nearest_resistance': {'level': 148753.20, 'touches': 5}}},
            }
            # 1. Silver 7:11 PM bug: prior close 148,150 already below support 148,266.78; LTP 148,185 bounced +35 -> NOT a fresh breakdown
            self.assertIsNone(ct.detect_provisional_early_warning('silver', contract, tfs, live_ltp=148185.0))

            # 2. Confirm Stage 2 breakdown -> Stage 1 must NEVER fire afterward for same episode
            now_dt = datetime(2026, 12, 16, 13, 41, 6, tzinfo=timezone.utc)
            synth = {
                'asset': 'silver', 'contract': contract, 'technical_direction': 'breakout_down',
                'technical_strength': 0.78, 'alert_worthy': True, 'signals': ['1h breakdown below 149111.0'],
                'mtf_structure': {'headline': 'Intraday bearish breakdown', 'agreement': 'intraday_aligned'},
                'open_interest': {'ltp': 148189.0}, 'timeframes': tfs,
            }
            d1 = se.evaluate_confirmed(ep_db, synth, now_dt=now_dt)
            self.assertTrue(d1['should_deliver'])
            self.assertEqual(d1['action'], 'new_confirmed_signal')

            d_after = se.evaluate_provisional(ep_db, {
                'asset': 'silver', 'symbol': 'SILVER05MAR27FUT', 'level_source_tf': '5m',
                'crossed_level': 148266.78, 'live_ltp': 148185.0, 'direction': 'provisional_breakdown_down',
            }, atr=450.0, now_dt=now_dt + timedelta(seconds=10), shadow_mode=False)
            self.assertFalse(d_after['should_deliver'])
            self.assertEqual(d_after['action'], 'suppressed_already_confirmed')

            # 3. Silver 7:16 PM 5m bounce to 148,900 while 1h bear @ 149,111 active -> countertrend recovery, suppressed!
            tfs['5m']['last_close'] = 148600.0
            ew_up = ct.detect_provisional_early_warning('silver', contract, tfs, live_ltp=148900.0)
            self.assertIsNotNone(ew_up)
            d_ct = se.evaluate_provisional(ep_db, ew_up, atr=450.0, now_dt=now_dt + timedelta(minutes=5), shadow_mode=False)
            self.assertFalse(d_ct['should_deliver'])
            self.assertEqual(d_ct['context'], 'countertrend_recovery')

            # 4. Invalidation on decisive closed reclaim above 149,111 + 0.55*ATR
            invs = se.expire_and_check_invalidations(
                ep_db, asset='silver', contract_symbol='SILVER05MAR27FUT',
                closed_5m_close=149500.0, closed_15m_close=149500.0, atr=450.0,
                now_dt=now_dt + timedelta(minutes=20),
            )
            self.assertEqual(len(invs), 1)
            self.assertEqual(invs[0]['action'], 'invalidation')

    def test_gold_conflicting_timeframes_never_claims_unanimous_1_00(self):
        import sys
        from pathlib import Path
        dw_root = Path(__file__).resolve().parents[1] / '2.0'
        if str(dw_root) not in sys.path:
            sys.path.append(str(dw_root))
        from driftwatch import commodity_technical as ct

        gold_tfs = {
            '1d': {'status': 'ok', 'last_close': 124701.0, 'rvol_last': 0.82, 'rvol_5bar': 0.9, 'trend_direction': 'up', 'trend_persistence': 0.62, 'net_move_20_pct': 2.1, 'breakout': {'type': 'breakout_up', 'level': 126400.0, 'volume_confirmed': False}, 'retest': None, 'atr_14': 1200.0},
            '1h': {'status': 'ok', 'last_close': 124701.0, 'rvol_last': 1.4, 'rvol_5bar': 1.3, 'trend_direction': 'down', 'trend_persistence': 0.55, 'net_move_20_pct': -0.9, 'breakout': None, 'retest': {'type': 'bearish_retest_hold', 'level': 125717.0}, 'atr_14': 350.0},
            '15m': {'status': 'ok', 'last_close': 124701.0, 'rvol_last': 1.6, 'rvol_5bar': 1.5, 'trend_direction': 'down', 'trend_persistence': 0.60, 'net_move_20_pct': -0.8, 'breakout': None, 'retest': {'type': 'bearish_retest_hold', 'level': 125279.0}, 'atr_14': 200.0},
            '5m': {'status': 'ok', 'last_close': 124701.0, 'rvol_last': 1.2, 'rvol_5bar': 1.1, 'trend_direction': 'down', 'trend_persistence': 0.52, 'net_move_20_pct': -0.6, 'breakout': None, 'retest': None, 'atr_14': 110.0},
        }
        g = ct.synthesize_commodity_technical('gold', {'asset': 'gold', 'symbol': 'GOLD05FEB27FUT', 'expiry': '2027-02-05', 'rollover_window': False}, gold_tfs)
        self.assertLessEqual(g['technical_strength'], 0.74)
        self.assertEqual(g['mtf_structure']['headline'], 'Intraday weakness')
        self.assertEqual(g['mtf_structure']['agreement'], 'divergent')
        self.assertIn('1d', g['mtf_structure']['opposing_timeframes'])
        self.assertIn('Longer-term reversal is not established', g['mtf_structure']['interpretation'])

    def test_dead_cat_bounce_and_live_price_contradiction_are_blocked(self):
        import sys
        from pathlib import Path
        dw_root = Path(__file__).resolve().parents[1] / '2.0'
        if str(dw_root) not in sys.path:
            sys.path.append(str(dw_root))
        from driftwatch import commodity_technical as ct

        # NG 20:13 regression: crashed from 372.20 down to 363.40, then 1 green bounce bar to 365.00, while live LTP dropped back to 363.80
        ng_tfs = {
            '1d': {'status': 'ok', 'last_close': 365.0, 'atr_14': 12.0, 'trend_direction': 'flat', 'trend_persistence': 0.2, 'net_move_20_pct': 0.1},
            '1h': {'status': 'ok', 'last_close': 365.0, 'atr_14': 3.5, 'trend_direction': 'flat', 'trend_persistence': 0.2, 'net_move_20_pct': 0.1},
            '15m': {'status': 'ok', 'last_close': 363.4, 'atr_14': 1.8, 'trend_direction': 'down', 'trend_persistence': 0.3, 'net_move_20_pct': -0.8,
                    'support_resistance': {'nearest_resistance': {'level': 364.47, 'touches': 6}, 'nearest_support': {'level': 361.0, 'touches': 2}}},
            '5m': {'status': 'ok', 'last_bar_time': '2026-12-16T20:00:00+05:30', 'last_close': 365.0, 'atr_14': 1.5,
                   'rvol_last': 2.14, 'rvol_5bar': 1.5, 'recent_12_high': 372.2, 'recent_12_low': 362.3, 'recent_6_move_pct': -0.9,
                   'trend_direction': 'down', 'trend_persistence': 0.4, 'net_move_20_pct': -1.4,
                   'breakout': {'type': 'breakout_up', 'level': 363.64, 'volume_confirmed': True}},
        }
        res = ct.synthesize_commodity_technical(
            'natural_gas', {'asset': 'natural_gas', 'symbol': 'NATURALGAS28DEC26FUT', 'expiry': '2026-12-28', 'rollover_window': False},
            ng_tfs, oi_info={'available': True, 'ltp': 363.8},
        )
        self.assertFalse(res['alert_worthy'])
        self.assertEqual(res['observation_time'], '2026-12-16T20:00:00+05:30')
        self.assertNotEqual(res['mtf_structure']['agreement'], 'intraday_aligned')

    def test_crude_oil_promotes_next_liquid_contract_during_rollover_window(self):
        import sys
        from pathlib import Path
        dw_root = Path(__file__).resolve().parents[1] / '2.0'
        if str(dw_root) not in sys.path:
            sys.path.append(str(dw_root))
        from driftwatch import commodity_technical as ct

        master = [
            {'exch_seg': 'MCX', 'instrumenttype': 'FUTCOM', 'name': 'CRUDEOIL', 'symbol': 'CRUDEOIL18DEC26FUT', 'token': '576264', 'expiry': '18DEC2026', 'tick_size': '100', 'lotsize': '100'},
            {'exch_seg': 'MCX', 'instrumenttype': 'FUTCOM', 'name': 'CRUDEOIL', 'symbol': 'CRUDEOIL19JAN27FUT', 'token': '580377', 'expiry': '19JAN2027', 'tick_size': '100', 'lotsize': '100'},
        ]
        now = datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc)
        sel = ct.select_active_contracts(master, now)
        co = sel['crude_oil']
        self.assertEqual(co['symbol'], 'CRUDEOIL19JAN27FUT')
        self.assertEqual(co['contract_role'], 'next_liquid_during_rollover')
        self.assertFalse(co['rollover_window'])
        self.assertEqual(co['expiring_contract']['symbol'], 'CRUDEOIL18DEC26FUT')

    def test_parallel_three_detector_versions_record_isolated_shadow_observations(self):
        import sys, tempfile
        from pathlib import Path
        dw_root = Path(__file__).resolve().parents[1] / '2.0'
        if str(dw_root) not in sys.path:
            sys.path.append(str(dw_root))
        from driftwatch import detector_versions as dv

        with tempfile.TemporaryDirectory() as td:
            db_p = Path(td) / 'cmp.sqlite3'
            dv.initialize(db_p)
            contract = {'asset': 'crude_oil', 'symbol': 'CRUDEOIL19JAN27FUT', 'token': '580377', 'expiry': '2027-01-19'}
            synth_v3 = {'technical_direction': 'breakout_up', 'technical_strength': 0.68, 'alert_worthy': True, 'signals': ['15m breakout above 7100'], 'observation_time': '2026-12-16T20:30:00+05:30', 'timeframes': {'5m': {'atr_pct': 0.25}}}
            summary = dv.run_parallel_versions('crude_oil', contract, parsed_by_tf={}, closed_by_tf={}, synth_v3=synth_v3, oi_info={'ltp': 7169.0}, db_path=db_p)
            self.assertEqual(
                set(summary.keys()),
                {
                    'v1_early_forming',
                    'v2_closed_baseline',
                    'v3_contextual_production',
                    'v4_market_structure_shadow',
                    'baseline_trend_follow',
                },
            )
            self.assertTrue(summary['v3_contextual_production']['alert_worthy'])
            ev = dv.evaluate_prospective_outcomes(db_p)
            self.assertEqual(ev['by_version_asset']['v3_contextual_production']['crude_oil']['observations'], 1)

    def _make_synth_bars(self, closes: list[float], *, spread: float = 0.4, step_min: int = 5) -> list[dict]:
        t0 = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
        bars = []
        for idx, c in enumerate(closes):
            o = closes[idx - 1] if idx > 0 else c
            hi = max(o, c) + spread
            lo = min(o, c) - spread
            dt = t0 + timedelta(minutes=step_min * idx)
            bars.append({
                'dt': dt,
                'time': dt.isoformat(),
                'open': round(o, 2),
                'high': round(hi, 2),
                'low': round(lo, 2),
                'close': round(c, 2),
                'volume': 1000.0 + (idx % 5) * 120.0,
            })
        return bars

    def test_market_structure_causal_no_repainting_and_available_at(self):
        import sys
        from pathlib import Path
        dw_root = Path(__file__).resolve().parents[1] / '2.0'
        if str(dw_root) not in sys.path:
            sys.path.append(str(dw_root))
        from driftwatch import market_structure as ms

        # Multi-swing uptrend transitioning into reversal
        path = (
            [100.0 + i * 0.1 for i in range(10)]
            + [102, 104, 106, 108, 106, 104, 103, 105, 108, 111, 114, 111, 109, 108, 111, 115, 118, 115, 112, 110, 112, 114, 115, 112, 108, 105, 103, 106, 108, 104, 100, 97]
        )
        bars = self._make_synth_bars(path, spread=0.35, step_min=5)

        prev_locked = {}
        for k in range(25, len(bars) + 1):
            sub = bars[:k]
            swings, _ = ms.extract_causal_swings(sub, tf_label='5m')
            cutoff = (sub[-1]['dt'] + timedelta(minutes=5)).isoformat()
            cur_map = {s['idx']: (s['kind'], s['price'], s['pivot_time'], s['available_at'], s['label']) for s in swings}
            # Every locked swing (all swings followed by an alternating confirmed swing) must NEVER repaint
            for pidx, sig in prev_locked.items():
                self.assertIn(pidx, cur_map)
                self.assertEqual(cur_map[pidx], sig)
            for s in swings:
                self.assertLess(s['confirm_idx'], len(sub))
                self.assertLessEqual(s['available_at'], cutoff)
            prev_locked = {
                s['idx']: (s['kind'], s['price'], s['pivot_time'], s['available_at'], s['label'])
                for s in swings[:-1]
            }
        self.assertGreaterEqual(len(prev_locked), 3)

    def test_market_structure_uptrend_to_choch_and_descriptive_structures(self):
        import sys, tempfile
        from pathlib import Path
        dw_root = Path(__file__).resolve().parents[1] / '2.0'
        if str(dw_root) not in sys.path:
            sys.path.append(str(dw_root))
        from driftwatch import market_structure as ms

        # 1. Established uptrend (HH/HL) -> Double Top / CHoCH break below last HL
        up_then_dt = (
            [100.0 + i * 0.05 for i in range(15)]
            + [102, 105, 108, 105, 103, 106, 110, 114, 110, 107, 111, 114.2, 111, 108, 105.5, 104.0]
        )
        bars_dt = self._make_synth_bars(up_then_dt, spread=0.3, step_min=15)
        snap_up = ms.analyze_market_structure(bars_dt[:26], asset='gold', contract_symbol='GOLD05FEB27FUT', tf_label='15m')
        self.assertEqual(snap_up['status'], 'ok')
        self.assertTrue(snap_up['shadow_only'])
        self.assertIsNone(snap_up['market_direction_probability'])

        snap_end = ms.analyze_market_structure(
            bars_dt, asset='gold', contract_symbol='GOLD05FEB27FUT', tf_label='15m', prior_state=snap_up['structural_state']
        )
        self.assertEqual(snap_end['status'], 'ok')
        ev_names = {e['event'] for e in snap_end['events']}
        desc_names = {d['structure'] for d in snap_end['descriptive_structures']}
        self.assertTrue(
            bool({'choch_bearish', 'bos_down'} & ev_names) or 'double_top' in desc_names,
            f'Expected bearish structural break or double_top, got events={ev_names}, desc={desc_names}, state={snap_end["structural_state"]}',
        )

        # 2. Bull flag (strong bullish impulse followed by controlled ~35% pullback)
        flag_path = (
            [100.0 + (i % 2) * 0.2 for i in range(16)]
            + [99.5, 100.0, 102.0, 104.5, 107.0, 109.5, 111.0, 109.5, 108.0, 107.0, 108.2, 109.4, 110.5]
        )
        bars_flag = self._make_synth_bars(flag_path, spread=0.25, step_min=15)
        snap_flag = ms.analyze_market_structure(bars_flag, asset='silver', contract_symbol='SILVER05MAR27FUT', tf_label='15m')
        self.assertEqual(snap_flag['status'], 'ok')
        self.assertIn('bull_flag', {d['structure'] for d in snap_flag['descriptive_structures']})

        # 3. Persistent storage writes cleanly without Windows SQLite lock leaks
        with tempfile.TemporaryDirectory() as td:
            db_p = Path(td) / 'ms.sqlite3'
            res = ms.update_persistent_structure({'15m': bars_dt}, asset='gold', contract_symbol='GOLD05FEB27FUT', db_path=db_p)
            self.assertIn('15m', res)
            self.assertTrue(db_p.exists())

    def test_weather_opposite_sign_models_never_claim_same_direction(self):
        from server import commodity_alerts as ca
        now = datetime(2026, 12, 16, 17, 40, tzinfo=timezone.utc)
        days = [(datetime(2026, 12, 22) + timedelta(days=i)).date().isoformat() for i in range(5)]
        gfs_daily = {d: {'hdd': {'previous': 23.32, 'latest': 22.18}, 'cdd': {'previous': 0.0, 'latest': 0.0}} for d in days}
        ecmwf_daily = {d: {'hdd': {'previous': 23.96, 'latest': 24.02}, 'cdd': {'previous': 0.0, 'latest': 0.0}} for d in days}
        weather = {
            'gfs_global': {'latest_issued_at': '2026-12-16T12:00:00+00:00', 'latest_acquired_at': '2026-12-16T17:30:00+00:00', 'latest_source': 'https://api.open-meteo.com/gfs', 'daily': gfs_daily},
            'ecmwf_ifs025': {'latest_issued_at': '2026-12-16T12:00:00+00:00', 'latest_acquired_at': '2026-12-16T17:30:00+00:00', 'latest_source': 'https://api.open-meteo.com/ecmwf', 'daily': ecmwf_daily},
        }
        items = list(ca.weather_decisions(weather, now))
        self.assertTrue(items)
        it = items[0]
        self.assertEqual(it['direction'], 'mixed')
        blob = ' '.join(it.get('supporting_factors', []) + it.get('opposing_factors', []) + [it['title'], it['why']]).lower()
        self.assertNotIn('same direction', blob)
        self.assertIn('opposite', blob)

    def test_signal_timing_stages_and_separate_telegram_channels(self):
        import os, sys
        from pathlib import Path
        dw_root = Path(__file__).resolve().parents[1] / '2.0'
        if str(dw_root) not in sys.path:
            sys.path.append(str(dw_root))
        from driftwatch import signal_episodes as se
        from server import live_paper as lp

        # Crude oil case: level 7205.14, price 7380 (+2.43%) MUST be extended_move
        ext = se.classify_signal_timing(7380.0, 7205.14, 'breakout_up', atr=35.0)
        self.assertEqual(ext['stage'], 'extended_move')
        self.assertAlmostEqual(ext['distance_pct'], 2.43, places=1)
        dev = se.classify_signal_timing(7220.0, 7205.14, 'breakout_up', atr=35.0)
        self.assertEqual(dev['stage'], 'developing_setup')
        mid = se.classify_signal_timing(7245.0, 7205.14, 'breakout_up', atr=35.0)
        self.assertEqual(mid['stage'], 'move_underway')
        inv = se.classify_signal_timing(7190.0, 7205.14, 'breakout_up', atr=35.0)
        self.assertEqual(inv['stage'], 'invalidated_setup')

        # Separate Telegram destination resolution with same bot token
        old = {k: os.environ.get(k) for k in ('TELEGRAM_CHAT_ID', 'TELEGRAM_EQUITIES_CHAT_ID', 'TELEGRAM_COMMODITIES_CHAT_ID', 'TELEGRAM_COMMODITIES_THREAD_ID')}
        try:
            os.environ['TELEGRAM_CHAT_ID'] = '111'
            os.environ['TELEGRAM_EQUITIES_CHAT_ID'] = '222'
            os.environ['TELEGRAM_COMMODITIES_CHAT_ID'] = '-100333'
            os.environ['TELEGRAM_COMMODITIES_THREAD_ID'] = '42'
            self.assertEqual(lp.telegram_destination('equities'), ('222', None))
            self.assertEqual(lp.telegram_destination('commodities'), ('-100333', 42))
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
