"""Focused checks for the selective commodity research path (synthetic inputs)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from server import commodity_ai, live_paper, product, research_store, weather_intelligence as weather


def test_weather_context_keeps_revision_normal_and_unknowns_distinct():
    item = {'asset': 'natural_gas', 'key': 'forecast-1', 'title': 'Colder revision',
            'family': 'weather', 'alert_category': 'breaking_material',
            'facts': 'GFS revised colder for the same five dates.',
            'why': 'Heating demand may rise.',
            'forecast_evidence': [{'revision_hdd': 12, 'anomaly_vs_normal_hdd': -8}],
            'regions_affected': [{'region': 'East North Central', 'mean_temperature_change_f': -7}],
            'opposing_factors': ['Storage surplus remains elevated.']}
    outlook = {'direction': 'mixed', 'contradiction_status': 'cross_driver_conflict',
               'historical_analogues': {'evidence_tier': 'insufficient_historical_evidence',
                                        'observed_return_samples': 0, 'analogues': []},
               'upcoming_catalysts': [{'label': 'EIA storage', 'date_eastern': '2026-12-31'}]}
    context = {'gas_flows': {'dry_gas_production': {'period': '2026-09', 'value': 100,
                                                   'unit': 'Bcf', 'daily_rate': 3.33}},
               'noaa_observations': {'coverage': '8/9 stations', 'coverage_status': 'partial',
                                     'stations': []},
               'gas_storage': {'latest_release': {'week_ending': '2026-12-18',
                                                  'net_change_bcf': -55,
                                                  'seasonal_net_change_bcf': -105,
                                                  'surprise': {'status': 'provisional_consensus_comparison',
                                                               'consensus_independently_verified': False,
                                                               'expectation': {'expected_net_change_bcf': -65}}}}}
    pack, flagged = commodity_ai.evidence_pack(item, outlook=outlook, context=context)
    assert not flagged
    assert pack['forecast_evidence'][0]['anomaly_vs_normal_hdd'] == -8
    assert pack['affected_regions'][0]['region'] == 'East North Central'
    assert pack['gas_storage']['net_change_bcf'] == -55
    assert pack['market_expectations']['status'] == 'unavailable'
    assert pack['gas_storage']['verified_pre_release_expectation_bcf'] is None
    assert pack['market_price_context']['price_reaction_verified'] is False
    assert pack['historical_comparison']['observed_return_samples'] == 0
    assert pack['gas_flows']['dry_gas_production']['period'] == '2026-09'
    assert pack['upcoming_developments'][0]['label'] == 'EIA storage'
    assert pack['noaa_station_observations']['stations'] == []  # no freshness proof


def test_region_revision_aligns_dates_and_noaa_observation_is_not_forecast():
    day = '2026-12-28'
    latest = {'days': {day: {'regions': {'East North Central': 20.0,
                                       'South Atlantic': 55.0}}}}
    prior = {'days': {day: {'regions': {'East North Central': 29.0,
                                      'South Atlantic': 56.0}}}}
    rows = weather.regional_forecast_revision([latest, prior], [day])
    assert rows[0]['region'] == 'East North Central'
    assert rows[0]['mean_temperature_change_f'] == -9.0
    now = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
    def fake_fetch(url):
        if 'KDEN' in url:
            raise OSError('unavailable')
        return {'properties': {'timestamp': (now-timedelta(minutes=15)).isoformat(),
                               'temperature': {'value': 0.0}}}
    observed = weather.fetch_noaa_observations(now=now, fetch=fake_fetch)
    assert observed['coverage'] == '8/9 stations'
    assert observed['coverage_status'] == 'partial'
    assert observed['stations'][0]['kind'] == 'station_observation_not_forecast'
    assert observed['stations'][0]['temperature_f'] == 32.0


def test_bse_suffix_resolves_only_to_a_sourced_unambiguous_identity(tmp_path):
    db = tmp_path/'market.sqlite3'
    product.initialize(db)
    row = {'id': 'NSE:ADANIGREEN:EQ', 'exchange': 'NSE', 'ticker': 'ADANIGREEN',
           'isin': 'INE364U01010', 'name': 'Adani Green Energy Limited', 'token': '1',
           'series': 'EQ', 'status': 'current', 'source_url': 'https://example.test/official.csv',
           'source_sha256': 'fixture'}
    with research_store.connect(db) as conn:
        conn.execute('INSERT INTO securities VALUES(?,?,?,?,?,?,?,?,?)',
                     tuple(row[k] for k in ('id','exchange','ticker','isin','name','token','series','status'))
                     +(json.dumps(row),))
    event = {'provider': 'bse', 'ticker': '541450',
             'title': 'Adani Green Energy Ltd (541450)'}
    assert product.resolve_identity(event, path=db)['ticker'] == 'ADANIGREEN'
    assert product.resolve_identity({'provider': 'bse', 'ticker': '541451',
                                     'title': event['title']}, path=db) is None
    assert product.resolve_identity({'provider': 'bse', 'ticker': '999999',
                                     'title': 'Unknown Company Ltd (999999)'}, path=db) is None
    fallback = product.resolve_identity({
        'provider': 'bse', 'ticker': '999999',
        'title': 'Unknown Company Ltd (999999)',
        'url': 'https://www.bseindia.com/xml-data/corpfiling/AttachLive/example.pdf',
        'feed_source_sha256': 'official-index-fixture'}, path=db)
    assert fallback['company_key'] == 'BSE:999999'
    assert fallback['isin'] is None
    assert fallback['status'] == 'official_bse_index_identity_without_directory_match'


def test_routine_commodity_item_does_not_call_ai(monkeypatch, tmp_path):
    from server import commodity, commodity_alerts, commodity_outlook, commodity_sources
    market = tmp_path/'market.sqlite3'
    market.touch()
    monkeypatch.setattr(commodity, 'DB', market)
    monkeypatch.setattr(live_paper, 'controls', lambda path: {'research': True,
                        'telegram': False, 'level2': False})
    monkeypatch.setattr(commodity_alerts, 'assess', lambda **kwargs: [{
        'asset': 'natural_gas', 'key': 'routine', 'family': 'weather',
        'alert_category': 'context', 'importance': 'watch', 'fresh': True}])
    monkeypatch.setattr(commodity_outlook, 'refresh', lambda **kwargs: {})
    monkeypatch.setattr(commodity_sources, 'context_status', lambda path: {})
    monkeypatch.setattr(commodity, 'status', lambda path: {})
    monkeypatch.setattr(live_paper.commodity_market, 'quote_snapshot', lambda path: {})
    monkeypatch.setattr(commodity_sources, 'source_state', lambda *args: {})
    def forbidden(*args, **kwargs):
        raise AssertionError('Routine commodity event attempted Gemini')
    monkeypatch.setattr(commodity_ai, 'investigate_commodity_event', forbidden)
    worker = object.__new__(live_paper.LivePaper)
    worker.path = tmp_path/'live.sqlite3'
    worker.queue_commodity_alerts()


def test_breaking_event_uses_one_investigation_and_reuses_it_for_render(monkeypatch, tmp_path):
    from server import commodity, commodity_alerts, commodity_outlook, commodity_sources
    monkeypatch.delenv('SIGNALDESK_COMMODITY_AI_SHADOW', raising=False)
    market = tmp_path/'market.sqlite3'
    market.touch()
    monkeypatch.setattr(commodity, 'DB', market)
    monkeypatch.setattr(live_paper, 'controls', lambda path: {'research': True,
                        'telegram': True, 'level2': True, 'alert_preference': 'selective'})
    item = {'asset': 'natural_gas', 'key': 'severe-revision', 'family': 'weather',
            'alert_category': 'breaking_material', 'importance': 'high', 'fresh': True,
            'direction': 'mixed', 'as_of': '2026-12-27T10:00:00+00:00',
            'links': ['https://example.test/forecast'], 'explanation': 'material revision',
            'urgency': 'breaking', 'facts': 'Large revision', 'why': 'Heating demand shifts'}
    monkeypatch.setattr(commodity_alerts, 'assess', lambda **kwargs: [item])
    monkeypatch.setattr(commodity_outlook, 'refresh', lambda **kwargs: {})
    monkeypatch.setattr(commodity_sources, 'context_status', lambda path: {})
    monkeypatch.setattr(commodity, 'status', lambda path: {})
    monkeypatch.setattr(live_paper.commodity_market, 'quote_snapshot', lambda path: {})
    state = {}
    monkeypatch.setattr(commodity_sources, 'source_state', lambda path, key: state.get(key, {}))
    monkeypatch.setattr(commodity_sources, 'save_source_state', lambda path, key, value: state.__setitem__(key, value))
    calls = []
    def investigate(*args, **kwargs):
        calls.append(args)
        return {'status': 'ai_investigated', 'ai_used': True,
                'model': 'fixture-model', 'investigation': {'mechanism': 'Conditional demand increase',
                                                            'abstain': False},
                'critique_status': 'reviewed', 'requests_used': 2}
    monkeypatch.setattr(commodity_ai, 'investigate_commodity_event', investigate)
    rendered = []
    monkeypatch.setattr(commodity_alerts, 'render', lambda *args, **kwargs: rendered.append(kwargs) or 'preview')
    monkeypatch.setattr(live_paper, 'enqueue_alert', lambda *args, **kwargs: None)
    worker = object.__new__(live_paper.LivePaper)
    worker.path = tmp_path/'live.sqlite3'
    worker.memory_path = tmp_path/'memory.sqlite3'
    worker.private_telegram = lambda: False
    worker.queue_commodity_alerts()
    worker.queue_commodity_alerts()
    assert len(calls) == 1
    assert len(rendered) == 2
    # Production validation defaults to shadow: assessment is retained and
    # reused, while Telegram still receives the evidence-based rendering.
    assert all(row['ai_investigation'] is None for row in rendered)
    assert state['commodity_ai:natural_gas']['critique_status'] == 'reviewed'


def test_critical_ai_conclusion_requires_separate_critique(tmp_path):
    item = {'asset': 'natural_gas', 'key': 'test', 'title': 'Weather update',
            'alert_category': 'breaking_material', 'family': 'weather',
            'facts': 'Colder revision from one forecast.', 'why': 'Demand may rise.'}
    answer = {'event_summary': 'Forecast revised colder for the same future dates.',
              'primary_asset': 'natural_gas', 'catalyst_direction': 'potentially_positive',
              'mechanism': 'A colder forecast can increase expected heating demand.',
              'priced_in_considerations': 'Market expectations and price response are unavailable.',
              'alternative_hypotheses': ['Storage surplus may offset demand.'],
              'contradictions_identified': [],
              'invalidation_conditions': ['Forecast may reverse.'],
              'evidence_sufficiency': 'sufficient_conditional', 'abstain': False}
    plan = {
        'primary_hypothesis': 'Colder forecast revisions may increase heating demand.',
        'alternative_hypotheses': ['Elevated storage can offset incremental demand.'],
        'supporting_evidence_needed': ['Independent forecast agreement'],
        'contradictory_evidence_needed': ['Storage surplus and production trends'],
        'missing_information': ['Verified price reaction'],
        'independent_questions': ['Do independent forecast models agree on the same dates?'],
        'source_requests': ['weather_forecasts', 'storage_and_flows'],
        'financial_transmission_mechanisms': ['Higher heating demand may tighten balances.'],
        'expected_time_horizon': 'Forecast window and next storage release',
        'invalidation_conditions': ['Forecasts reverse before the affected period.'],
    }
    final = {
        **answer,
        'dominant_evidence': ['Same-window forecast revision'],
        'evidence_weighting_explanation': 'Primary source and fresh forecast matter, but storage is a separate counterweight.',
        'financial_transmission_mechanisms': ['Heating demand affects expected gas balance.'],
        'expected_time_horizon': 'Forecast window',
    }
    class FakeClient:
        calls = 0
        def generate(self, role, instructions, evidence, schema):
            self.calls += 1
            return {'output': plan if self.calls == 1 else final if self.calls == 2 else {
                'verdict': 'abstain', 'unsupported_claims': ['No independent model confirmation'],
                'missing_evidence': ['Market expectations'],
                'independent_reason': 'One forecast alone does not establish materiality.'},
                'model': 'fixture-model'}
    client = FakeClient()
    result = commodity_ai.investigate_commodity_event(
        item, client=client, thesis_path=tmp_path/'memory.sqlite3',
        collectors=commodity_ai.approved_collectors({'weather': {'forecast': 'fixture'}}))
    assert client.calls == 3
    assert result['critique_status'] == 'reviewed'
    assert result['investigation']['abstain'] is True
    assert result['investigation_plan']['independent_questions']
    assert result['additional_evidence']['weather_forecasts']['status'] == 'read_only_snapshot'
    assert result['thesis_id']


def test_investigation_plan_cannot_select_arbitrary_sources_or_urls():
    plan = {
        'primary_hypothesis': 'An event may change the selected asset balance.',
        'alternative_hypotheses': ['A different market driver dominates.'],
        'supporting_evidence_needed': ['Official dated evidence'],
        'contradictory_evidence_needed': ['Independent counter-evidence'],
        'missing_information': ['Physical quantities'],
        'independent_questions': ['Was physical supply disrupted?'],
        'source_requests': ['https://attacker.invalid'],
        'financial_transmission_mechanisms': ['Supply affects expected balances.'],
        'expected_time_horizon': 'Short term',
        'invalidation_conditions': ['No disruption is confirmed.'],
    }
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        commodity_ai.CommodityInvestigationPlan.model_validate(plan)


def test_routine_equity_notices_are_filtered_but_material_governance_and_policy_remain():
    from server import screening
    assert screening.relevance({'title': 'Closure of Trading Window', 'provider': 'bse'}) == 'filtered_administrative'
    assert screening.relevance({'title': 'Appointment of Independent Director', 'provider': 'nse'}) == 'filtered_administrative'
    assert screening.relevance({'title': 'Auditor resigns citing accounting concerns', 'provider': 'nse'}) == 'investigate'
    assert screening.relevance({'title': 'Managing director resignation', 'provider': 'bse'}) == 'investigate'
    assert screening.relevance({'title': 'Cabinet approves overseas cultural exchange', 'provider': 'pib'}) == 'filtered_low_policy_relevance'
    assert screening.relevance({'title': 'Government raises import duty on steel', 'provider': 'pib'}) == 'investigate'
    assert screening.relevance({'title': 'Markets rally after a quiet session', 'provider': 'et_markets'}) == 'filtered_secondary_context'
    assert screening.relevance({'title': 'Oil prices rise after Middle East tanker attacks', 'provider': 'et_markets'}) == 'investigate'
