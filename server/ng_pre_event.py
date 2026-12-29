"""Point-in-time natural-gas report-day research & operational pre-event priced-in intelligence.

Captures pre-event and post-event windows without inferring participant geography from the clock.
All expectations are strictly gated by their pre-release publication timestamp.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
EASTERN = ZoneInfo('America/New_York')
WINDOWS_MIN = (-120, -60, -30, -5, 5, 15, 30, 60, 120, 240)


def _utc(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Timestamp needs timezone')
    return result.astimezone(timezone.utc)


def _last_before(bars: list[dict], at: datetime, contract: str):
    eligible = [b for b in bars if b['contract'] == contract and _utc(b['at']) <= at]
    if not eligible:
        return None
    result = max(eligible, key=lambda b: _utc(b['at']))
    if (at - _utc(result['at'])).total_seconds() > 10 * 60:
        return None
    return result


def _ret(a, b):
    return round((b['price'] / a['price'] - 1) * 100, 4) if a and b and a['price'] > 0 and b['price'] > 0 else None


def evaluate_priced_in(*, pre_120_pct: float | None, ist_10_pct: float | None,
                       prev_session_pct: float | None, post_30_pct: float | None = None,
                       surprise_bcf: float | None = None,
                       weather_revision_hdd: float | None = None) -> dict:
    """Assess whether price appears to have moved ahead of a report/catalyst, with explicit evidence & uncertainty.

    Never hardcodes universal trading rules and never infers participant geography from clock time.
    """
    evidence = []
    available_pre = [x for x in (pre_120_pct, ist_10_pct, prev_session_pct) if isinstance(x, (int, float)) and math.isfinite(x)]
    if not available_pre:
        return {
            'status': 'unverifiable_no_price_data',
            'priced_in_risk': 'unknown',
            'evidence': ['Verified intraday/pre-release contract prices unavailable.'],
            'uncertainty': 'Cannot judge whether market expectations were already priced in without contract price history.',
        }
    if pre_120_pct is not None:
        evidence.append(f'T-120m to release move: {pre_120_pct:+.2f}%.')
    if ist_10_pct is not None:
        evidence.append(f'10:00 IST to release move: {ist_10_pct:+.2f}%.')
    if prev_session_pct is not None:
        evidence.append(f'24h prior move: {prev_session_pct:+.2f}%.')
    if weather_revision_hdd is not None:
        evidence.append(f'Contemporaneous weather revision: {weather_revision_hdd:+.1f} HDD.')

    dominant_pre = ist_10_pct if ist_10_pct is not None else (pre_120_pct if pre_120_pct is not None else prev_session_pct)
    # Tighter storage (negative surprise_bcf) is fundamentally bullish; looser (positive surprise_bcf) is bearish.
    surprise_bullish = (surprise_bcf < -3.0) if isinstance(surprise_bcf, (int, float)) else None
    pre_move_large = abs(dominant_pre) >= 2.0

    status = 'moderate_pre_event_activity'
    risk = 'low_to_moderate'
    if pre_move_large:
        if surprise_bullish is True and dominant_pre >= 2.0:
            status = 'potentially_anticipated_bullish_exhaustion_risk'
            risk = 'elevated'
            evidence.append('Price rallied >=2% ahead of release in the same direction as the tighter storage surprise.')
        elif surprise_bullish is False and dominant_pre <= -2.0:
            status = 'potentially_anticipated_bearish_exhaustion_risk'
            risk = 'elevated'
            evidence.append('Price sold off >=2% ahead of release in the same direction as the looser storage surprise.')
        elif surprise_bullish is not None:
            status = 'pre_move_opposed_to_surprise'
            risk = 'low'
            evidence.append('Pre-release move ran counter to the actual storage surprise.')
        else:
            status = 'large_pre_event_move_pending_surprise'
            risk = 'elevated'
            evidence.append('Large pre-release price move (>=2%) observed; remaining post-event opportunity may be compressed.')
    elif abs(dominant_pre) < 0.75:
        status = 'muted_pre_event_move'
        risk = 'low'

    post_reversal = None
    if post_30_pct is not None and abs(dominant_pre) >= 1.0:
        post_reversal = bool(dominant_pre * post_30_pct < 0 and abs(post_30_pct) >= 0.75)
        if post_reversal:
            evidence.append(f'Post-release 30m reaction ({post_30_pct:+.2f}%) reversed the pre-event direction.')

    return {
        'status': status,
        'priced_in_risk': risk,
        'dominant_pre_return_pct': dominant_pre,
        'post_30m_reversal_observed': post_reversal,
        'evidence': evidence,
        'uncertainty': (
            'Pre-event movement may reflect contemporaneous weather shifts, LNG/production flows, FX, or positioning '
            'rather than storage anticipation alone; clock windows do not establish which participant group traded.'
        ),
    }


def evaluate_forecast_providers(reports: list[dict]) -> dict:
    """Compute strictly leak-free historical MAE and bias per storage forecast provider."""
    errors = defaultdict(list)
    signed = defaultdict(list)
    for report in reports:
        actual = report.get('actual_bcf')
        if not isinstance(actual, (int, float)) or not math.isfinite(actual):
            continue
        released = _utc(report['published_at'])
        valid = [e for e in (report.get('expectations') or []) if _utc(e['published_at']) < released]
        latest = {}
        for item in sorted(valid, key=lambda x: _utc(x['published_at'])):
            latest[item['provider']] = item
        for prov, item in latest.items():
            exp = item.get('expected_bcf')
            if isinstance(exp, (int, float)) and math.isfinite(exp):
                err = actual - exp
                errors[prov].append(abs(err))
                signed[prov].append(err)
    return {
        prov: {
            'reports_evaluated': len(errs),
            'mae_bcf': round(sum(errs) / len(errs), 2),
            'mean_bias_bcf': round(sum(signed[prov]) / len(signed[prov]), 2),
        }
        for prov, errs in errors.items()
    }


def study_report(report: dict, bars: list[dict], *, control_days=()) -> dict:
    """All estimates are gated by their own publication timestamps."""
    released = _utc(report['published_at'])
    contract = report['contract']
    if not contract:
        raise ValueError('Exact contract identity required')
    ordered = sorted(bars, key=lambda b: _utc(b['at']))
    selected = {key: _last_before(ordered, released + timedelta(minutes=key), contract)
                for key in WINDOWS_MIN}
    reference = _last_before(ordered, released, contract)
    expectations = [x for x in report.get('expectations', []) if _utc(x['published_at']) < released]
    # A provider revision is a separate dated estimate. The latest estimate
    # from each provider is retained; no post-release revision can leak in.
    latest = {}
    for item in sorted(expectations, key=lambda x: _utc(x['published_at'])):
        latest[item['provider']] = item
    actual = report.get('actual_bcf')
    surprises = {p: actual - v['expected_bcf'] for p, v in latest.items()
                 if isinstance(actual, (int, float)) and isinstance(v.get('expected_bcf'), (int, float))}
    prev = _last_before(ordered, released - timedelta(hours=24), contract)
    local_day = released.astimezone(IST).date()
    local_points = {label: _last_before(ordered, datetime.combine(local_day,
                    datetime.strptime(label, '%H:%M').time(), IST).astimezone(timezone.utc), contract)
                    for label in ('09:00', '10:00')}
    regional_windows = {}
    for label, window in (report.get('participation_windows') or {}).items():
        begin = _utc(window['start_at'])
        end = _utc(window['end_at'])
        if begin >= end or end > released:
            continue
        regional_windows[label] = {
            'return_pct': _ret(_last_before(ordered, begin, contract), _last_before(ordered, end, contract)),
            'time_basis': window.get('source') or 'unspecified',
        }
    next_session = next((b for b in ordered if b['contract'] == contract and
                         _utc(b['at']).astimezone(IST).date() > local_day and
                         datetime.strptime('09:00', '%H:%M').time() <= _utc(b['at']).astimezone(IST).time()
                         <= datetime.strptime('09:10', '%H:%M').time()), None)
    controls = []
    for day in control_days:
        control_at = _utc(day['comparison_at'])
        if control_at.weekday() != released.weekday() or day.get('report_day'):
            continue
        item_contract = day.get('contract')
        if item_contract != contract:
            continue
        c0 = _last_before(ordered, control_at, contract)
        c1 = _last_before(ordered, control_at + timedelta(minutes=120), contract)
        change = _ret(c0, c1)
        if change is not None:
            controls.append(change)
    missing = [f'T{key:+d}' for key, value in selected.items() if value is None]
    if not reference:
        missing.append('release_reference')
    if not latest:
        missing.append('pre_release_expectations')
    if not controls:
        missing.append('matched_non_report_days')
    if not next_session:
        missing.append('next_session_open')

    window_returns = {
        f'T{key:+d}': _ret(value, reference) if key < 0 else _ret(reference, value)
        for key, value in selected.items()
    }
    prev_proxy = _ret(prev, reference)
    ist_10_ret = _ret(local_points['10:00'], reference)
    median_surprise = median(surprises.values()) if surprises else None
    priced_in = evaluate_priced_in(
        pre_120_pct=window_returns.get('T-120'),
        ist_10_pct=ist_10_ret,
        prev_session_pct=prev_proxy,
        post_30_pct=window_returns.get('T+30'),
        surprise_bcf=median_surprise,
        weather_revision_hdd=report.get('weather_revision_hdd'),
    )

    return {
        'release_at': report['published_at'], 'contract': contract,
        'forecast_providers': {p: {'expected_bcf': v['expected_bcf'], 'published_at': v['published_at']}
                               for p, v in latest.items()},
        'actual_bcf': actual, 'surprise_bcf_by_provider': surprises,
        'previous_session_proxy_return_pct': prev_proxy,
        'ist_09_to_release_pct': _ret(local_points['09:00'], reference),
        'ist_10_to_release_pct': ist_10_ret,
        'regional_clock_windows': regional_windows,
        'next_session_open_return_pct': _ret(reference, next_session),
        'window_return_pct': window_returns,
        'volume_at_release': reference.get('volume') if reference else None,
        'open_interest_at_release': reference.get('open_interest') if reference else None,
        'contract_spread_at_release': reference.get('contract_spread') if reference else None,
        'usd_inr_at_release': reference.get('usd_inr') if reference else None,
        'matched_control_days': len(controls),
        'median_non_report_t_plus_120_pct': median(controls) if controls else None,
        'priced_in_assessment': priced_in,
        'missing': missing,
        'causal_attribution': 'unestablished',
        'limitations': ['Clock-hour windows do not establish participant identity.',
                        'Weather, contract spreads, FX and rollover require separate contemporaneous evidence.'],
    }


def live_pre_event_context(commodity_db: Path, *, now: datetime | None = None) -> dict:
    """Operational bridge: assemble current NG pre-event state from commodity.sqlite3 for dashboard & alerts."""
    from . import commodity, commodity_market, commodity_sources as sources
    now = now or datetime.now(timezone.utc)
    gas = commodity.status(commodity_db)
    next_rel = gas.get('next_release') or {}
    latest_rel = gas.get('latest_release') or {}
    mcx = (commodity_market.quote_snapshot(commodity_db, now=now).get('quotes') or {}).get('natural_gas') or {}
    upcoming_fc = sources.latest_context(commodity_db, 'arc_individual_forecast')
    hours_to_release = None
    if next_rel.get('scheduled_at'):
        try:
            hours_to_release = round((_utc(next_rel['scheduled_at']) - now).total_seconds() / 3600.0, 2)
        except ValueError:
            hours_to_release = None
    pre_move = mcx.get('change_pct') if mcx.get('is_live') else None
    priced_in = evaluate_priced_in(
        pre_120_pct=None,
        ist_10_pct=pre_move,
        prev_session_pct=pre_move,
    )
    return {
        'next_eia_release': next_rel,
        'hours_to_release': hours_to_release,
        'report_day_active': bool(hours_to_release is not None and -4.0 <= hours_to_release <= 14.0),
        'latest_storage': {
            'week_ending': latest_rel.get('week_ending'),
            'working_gas_bcf': latest_rel.get('working_gas_bcf'),
            'surplus_vs_5y_bcf': latest_rel.get('surplus_to_five_year_average_bcf'),
            'seasonal_net_change_bcf': latest_rel.get('seasonal_net_change_bcf'),
        } if latest_rel else None,
        'upcoming_forecast': upcoming_fc,
        'mcx_live_quote': mcx,
        'priced_in_assessment': priced_in,
    }

