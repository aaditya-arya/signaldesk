"""Structured commodity-specific economic mechanisms, horizons, and calendar-day normalization.

Encodes deterministic domain knowledge locally so SignalDesk does not repeatedly
ask general-purpose LLMs to rediscover basic commodity mechanics or confuse
30-day vs 31-day monthly totals with real daily supply shifts.
"""
from __future__ import annotations

import calendar
import math

HORIZON_TIERS = (
    'short_term_catalyst',   # e.g. new weather model revision, sudden yield/USD shift
    'daily_development',     # e.g. LNG outage/restart, pipeline/shipping disruption, sanctions
    'weekly_development',    # e.g. EIA gas storage, EIA petroleum balance, CFTC positioning
    'medium_term_trend',     # e.g. calendar-normalized monthly production / LNG export trend
    'structural_thesis',     # e.g. multi-year silver deficit, central-bank gold accumulation
)

COMMODITY_KNOWLEDGE = {
    'natural_gas': {
        'primary_drivers': ['US population-weighted weather forecast revisions (HDD/CDD)', 'Lower 48 storage level and weekly change vs seasonal reference and separate pre-release consensus', 'US dry gas production and domestic consumption (Bcf/day)', 'US LNG feedgas demand and realized exports are distinct flows'],
        'additional_drivers': ['Wellhead freeze-offs', 'Interstate pipeline disruptions', 'Export terminal outages/restarts', 'Power-burn coal-to-gas switching'],
        'primary_benchmark': 'NYMEX Henry Hub (MCX Natural Gas tracks Henry Hub, NOT European TTF)',
        'structural_theses': [
            {
                'id': 'ng_lng_export_growth',
                'title': 'Expanding US Gulf Coast LNG export capacity',
                'summary': 'New US liquefaction trains gradually tighten the baseline domestic supply-demand balance over multi-quarter horizons, while unplanned outages temporarily trap gas domestically (bearish Henry Hub, bullish TTF/JKM).',
                'watch_to_invalidate': 'Sustained US dry-gas production growth outpacing feedgas ramp or prolonged terminal outages.',
                'alert_daily': False,
            },
        ],
    },
    'crude_oil': {
        'primary_drivers': ['Global supply-demand balance', 'US commercial crude & product inventories (gasoline/distillates)', 'OPEC+ quotas & compliance'],
        'additional_drivers': ['Cushing hub stocks', 'Refinery utilization & turnarounds', 'Sanctions (OFAC) & shadow-fleet enforcement', 'Maritime chokepoint shipping disruptions'],
        'primary_benchmark': 'NYMEX WTI / ICE Brent (MCX Crude Oil settles against WTI benchmark)',
        'structural_theses': [
            {
                'id': 'crude_opec_spare_capacity',
                'title': 'OPEC+ voluntary cuts vs non-OPEC supply growth',
                'summary': 'OPEC+ spare capacity buffers upside spikes while non-OPEC output (US, Guyana, Brazil) competes for demand growth; headline crude draws must be checked against gasoline/distillate builds and refinery runs.',
                'watch_to_invalidate': 'Unscheduled OPEC+ quota rollback, major Middle East transit closure, or rapid global demand contraction.',
                'alert_daily': False,
            },
        ],
    },
    'gold': {
        'primary_drivers': ['US 10Y TIPS real yields', 'Broad US Dollar index (DXY/DTWEXBGS)', 'Federal Reserve rate path vs priced expectations'],
        'additional_drivers': ['Central-bank reserve purchases', 'Physical ETF flows', 'Geopolitical & sovereign risk premia', 'CFTC managed-money crowding'],
        'primary_benchmark': 'COMEX Gold (USD/oz) + INR FX translation for MCX Gold',
        'structural_theses': [
            {
                'id': 'gold_cb_diversification',
                'title': 'Central-bank reserve diversification & real-rate sensitivity',
                'summary': 'Falling real yields lower gold opportunity cost, but expectations already priced into forwards, USD strength, and central-bank/ETF physical flows often dominate short-term direction.',
                'watch_to_invalidate': 'Sustained rise in US real yields alongside central-bank buying slowdown or heavy ETF redemptions.',
                'alert_daily': False,
            },
        ],
    },
    'silver': {
        'primary_drivers': ['Industrial demand (photovoltaics/solar, electronics, grid)', 'Physical supply-demand balance', 'Monetary policy, real yields & USD'],
        'additional_drivers': ['Copper/industrial metals trend', 'Mine byproduct supply & recycling', 'Exchange physical inventories', 'Gold-silver ratio'],
        'primary_benchmark': 'COMEX Silver (USD/oz) + INR FX translation for MCX Silver',
        'structural_theses': [
            {
                'id': 'silver_structural_deficit_2026',
                'title': 'Persistent multi-year silver physical market deficit with solar-demand tension',
                'summary': 'Silver Institute (Nov 2026) projects a sixth consecutive annual deficit (~35M oz in 2026), providing structural tightening support, while softer overall demand and photovoltaic thrifting/weakness remain key counterweights.',
                'source': 'https://www.silverinstitute.org/',
                'as_of': '2026-11-12',
                'watch_to_invalidate': 'Sharper-than-expected photovoltaic demand contraction, rising recycling flows, or rapid exchange inventory rebuild.',
                'alert_daily': False,
            },
        ],
    },
}


def days_in_month_str(period: str | None) -> int | None:
    """Return exact calendar days for 'YYYY-MM' (or 'YYYY-MM-DD')."""
    if not period or len(period) < 7:
        return None
    try:
        year = int(period[:4])
        month = int(period[5:7])
        return calendar.monthrange(year, month)[1]
    except (TypeError, ValueError):
        return None


def normalize_monthly_volume(period: str, value: float, comparison_period: str | None,
                             comparison_value: float | None = None, *,
                             raw_change: float | None = None) -> dict:
    """Normalize monthly total volumes (e.g. Bcf/month) by exact calendar days in each month.

    Prevents 31-day vs 30-day calendar artifacts (e.g. Aug 3,589 Bcf vs Sep 3,461 Bcf:
    raw -128 Bcf = -3.57%, whereas daily average is 115.77 vs 115.37 Bcf/d = -0.35% flat!).
    """
    days = days_in_month_str(period)
    if not days or not math.isfinite(float(value)):
        return {}
    daily = float(value) / days
    prior_val = comparison_value
    if prior_val is None and raw_change is not None:
        prior_val = float(value) - float(raw_change)
    prior_days = days_in_month_str(comparison_period) if comparison_period else None
    out = {
        'days_in_month': days,
        'daily_rate': round(daily, 2),
        'daily_unit': 'Bcf/day',
    }
    if prior_val is not None and prior_days and math.isfinite(float(prior_val)) and prior_val > 0:
        prior_daily = float(prior_val) / prior_days
        daily_diff = daily - prior_daily
        daily_pct = (daily_diff / prior_daily) * 100.0 if prior_daily else None
        out.update({
            'comparison_value': round(float(prior_val), 3),
            'comparison_days_in_month': prior_days,
            'comparison_daily_rate': round(prior_daily, 2),
            'daily_change': round(daily_diff, 2),
            'daily_change_pct': round(daily_pct, 2) if daily_pct is not None else None,
            'calendar_days_differ': days != prior_days,
            'material_daily_shift': bool(daily_pct is not None and abs(daily_pct) >= 1.5),
        })
    return out


def classify_horizon(family: str, horizon_legacy: str = 'short') -> str:
    """Map driver family into the explicit 5-tier intelligence horizon taxonomy."""
    if family in ('weather', 'macro', 'upcoming_catalyst'):
        return 'short_term_catalyst'
    if family in ('lng_outage', 'lng_restart', 'lng_operations', 'tropical_weather', 'energy_sanctions', 'fomc_decision'):
        return 'daily_development'
    if family in ('storage', 'inventory', 'positioning'):
        return 'weekly_development'
    if family in ('dry_gas_production', 'lng_exports', 'industrial_demand'):
        return 'medium_term_trend'
    if family == 'structural_thesis':
        return 'structural_thesis'
    return {'immediate': 'daily_development', 'short': 'short_term_catalyst', 'medium': 'medium_term_trend'}.get(horizon_legacy, 'short_term_catalyst')
