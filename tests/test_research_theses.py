from datetime import datetime, timedelta, timezone

import pytest

from server import business_intelligence as bi, research_theses


def test_frozen_thesis_is_immutable_and_reassessments_append(tmp_path):
    db = tmp_path/'memory.sqlite3'
    opened = datetime(2026, 12, 27, tzinfo=timezone.utc)
    trigger, expires = research_theses.bounded_expiry('natural_gas', opened.isoformat())
    original = {
        'original_reasoning': {'mechanism': 'Cold forecasts may raise heating demand.'},
        'supporting_evidence': ['Forecast revision'],
        'contradictory_evidence': ['Storage remains high'],
        'missing_evidence': ['Current production and price response'],
        'confirmation_conditions': ['Forecast confirmation'],
        'invalidation_conditions': ['Forecast reversal'],
        'relevant_future_events': ['EIA storage release'],
        'next_investigation_trigger': trigger,
        'expires_at': expires,
    }
    thesis_id = research_theses.freeze(
        db, subject_kind='commodity', subject_id='natural_gas',
        asset='natural_gas', catalyst='weather', event_key='event-1',
        opened_at=opened.isoformat(), expires_at=expires, next_trigger_at=trigger,
        payload=original)
    assessment = (opened+timedelta(hours=2)).isoformat()
    research_theses.append_update(
        db, thesis_id, event_key='event-2', assessed_at=assessment,
        relation='strengthening',
        payload={'rationale': 'A second independent forecast agrees.',
                 'evidence_for_change': ['ECMWF agrees'],
                 'evidence_still_missing': ['Verified market expectations']})
    active = research_theses.active(db, subject_kind='commodity', asset='natural_gas')
    assert len(active) == 1
    assert active[0]['original'] == original | {'original_event_key': 'event-1'}
    assert active[0]['updates'][0]['relation'] == 'strengthening'
    with pytest.raises(ValueError, match='immutable'):
        research_theses.freeze(
            db, subject_kind='commodity', subject_id='natural_gas',
            asset='natural_gas', catalyst='weather', event_key='event-1',
            opened_at=opened.isoformat(), expires_at=expires, next_trigger_at=trigger,
            payload={'original_reasoning': {'mechanism': 'revised'}},
        )


def test_thesis_expiry_and_invalidation_block_future_reassessment(tmp_path):
    db = tmp_path/'memory.sqlite3'
    opened = datetime(2026, 12, 27, tzinfo=timezone.utc)
    trigger, expires = research_theses.bounded_expiry('gold', opened.isoformat())
    thesis_id = research_theses.freeze(
        db, subject_kind='commodity', subject_id='gold', asset='gold',
        catalyst='macro', event_key='gold-1', opened_at=opened.isoformat(),
        expires_at=expires, next_trigger_at=trigger,
        payload={'original_reasoning': {'mechanism': 'Real yields may pressure gold.'}})
    research_theses.append_update(
        db, thesis_id, event_key='gold-2', assessed_at=(opened+timedelta(hours=2)).isoformat(),
        relation='invalidation', payload={'rationale': 'The thesis was contradicted by observed evidence.'})
    assert research_theses.active(db, subject_kind='commodity', asset='gold') == []
    with pytest.raises(ValueError, match='invalidated'):
        research_theses.append_update(
            db, thesis_id, event_key='gold-3', assessed_at=(opened+timedelta(hours=3)).isoformat(),
            relation='confirmation', payload={'rationale': 'Attempted post-invalidation update.'})


def test_equity_assessments_freeze_and_reassess_without_overwriting_original(tmp_path):
    db = tmp_path/'equity-memory.sqlite3'
    first_at = datetime(2026, 12, 27, tzinfo=timezone.utc)
    development = bi.Development(
        title='Confirmed contract award', status='reported_development',
        economic_development='The issuer disclosed a new contract award.',
        products=['EPC services'], industries=['Infrastructure'], geographies=['India'],
        effective_dates_as_reported=[], previously_known_or_anticipated='Unknown',
        evidence=[bi.Citation(source_id='filing-1', page=1, quote='The issuer received the contract award.')],
        unknowns=['Execution margins are not disclosed.'])
    hypothesis = bi.Hypothesis(
        company_id='EXAMPLE', connection_claim_ids=['claim-1'],
        direction='potentially_positive', mechanism='The award can add to the disclosed order pipeline.',
        assumptions=['The contract proceeds to execution.'],
        counterarguments=['Profitability and payment terms are unknown.'],
        unknowns=['Execution margins are not disclosed.'], materiality='undetermined')
    initial = bi.Reasoning(hypotheses=[hypothesis], abstention_reason=None, evidence_limits=[])
    pack = {'source_id': 'filing-1'}
    result = {'created_at': first_at.isoformat(), 'id': 'assessment-1',
              'evidence_refresh_requests': ['Latest financial results']}
    bi.persist_equity_theses(db, pack, development, initial, result)
    first_thesis = research_theses.active(db, subject_kind='company', subject_id='EXAMPLE')[0]
    thesis_id = first_thesis['id']
    original = first_thesis['original']
    assert original['original_reasoning']['mechanism'] == hypothesis.mechanism
    assert original['confirmation_conditions'] == hypothesis.assumptions

    second_reasoning = bi.Reasoning(
        hypotheses=[hypothesis], abstention_reason=None, evidence_limits=[],
        thesis_reassessments=[bi.ThesisReassessment(
            thesis_id=research_theses.active(
                db, subject_kind='company', subject_id='EXAMPLE')[0]['id'],
            relation='weakening', rationale='A later filing indicates execution is delayed.',
            evidence_for_change=['The issuer disclosed a delay.'],
            evidence_still_missing=['Revised completion schedule.'])])
    bi.persist_equity_theses(
        db, {'source_id': 'filing-2'}, development, second_reasoning,
        {'created_at': (first_at+timedelta(days=1)).isoformat(), 'id': 'assessment-2'})
    rows = research_theses.active(db, subject_kind='company', subject_id='EXAMPLE')
    prior = next(row for row in rows if row['id'] == thesis_id)
    assert prior['original'] == original
    assert prior['updates'][0]['relation'] == 'weakening'
    assert prior['updates'][0]['evidence_still_missing'] == ['Revised completion schedule.']
