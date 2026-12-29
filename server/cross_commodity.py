"""Independent Gold, Silver, Crude Oil, geopolitical severity & cross-commodity transmission engines.

Design principles:
  - Gold and Silver are evaluated independently (never cloning Gold's conclusion onto Silver).
  - Geopolitical headlines are graded by physical disruption evidence (speculation != supply loss).
  - Cross-commodity events evaluate each commodity and affected Indian equity sectors independently
    with explicit transmission mechanisms, verification checks, and invalidation conditions.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timezone


# ---------------------------------------------------------------------------
# 1. Geopolitical & Supply-Disruption Severity Classifier (Crude & LNG)
# ---------------------------------------------------------------------------
GEOPOLITICAL_TIERS = (
    'supply_restoration',
    'quantified_supply_loss',
    'confirmed_disruption',
    'credible_escalation',
    'geopolitical_speculation',
)


def classify_geopolitical_event(title: str, body: str = '') -> dict:
    """Distinguish speculation, credible escalation, confirmed disruption, quantified loss, and restoration."""
    combined = f'{title or ""}\n{body or ""}'
    low = combined.lower()

    restoration = bool(re.search(
        r'\b(?:ceasefire|truce|reopen(?:ed|ing)?|resumed?\s+(?:transit|shipping|production|exports|operations)|'
        r'lifted?\s+(?:sanctions|blockade)|output\s+(?:hike|increase)|quota\s+increase|supply\s+restored|back\s+online)\b',
        low,
    ))
    quantified = re.search(
        r'(\d+(?:\.\d+)?)\s*(?:million\s+barrels?\s*(?:per\s+day|/d|bpd)|mbpd|mb/d|kb/d|thousand\s+barrels?\s*(?:per\s+day|/d)|bcf/d|bcf\s+per\s+day)',
        low,
    )
    confirmed_disruption = bool(re.search(
        r'\b(?:halted?\s+(?:shipments?|transits?|exports?|production)|shut\s*down|suspended?\s+(?:transits?|operations|exports)|'
        r'blockade|closed\s+the\s+strait|tanker\s+(?:struck|hit|seized|damaged)|force\s+majeure|refinery\s+(?:fire|outage)|'
        r'pipeline\s+(?:rupture|outage|shut)|lng\s+train\s+(?:offline|shut))\b',
        low,
    ))
    credible_escalation = bool(re.search(
        r'\b(?:airstrike|missile\s+strike|drone\s+attack|naval\s+(?:clash|confrontation|deployment)|'
        r'sanctions?\s+(?:imposed|announced|designated)|ofac\s+designat|embargo|military\s+escalation)\b',
        low,
    ))
    speculation = bool(re.search(
        r'\b(?:fears?\s+of|could\s+disrupt|may\s+block|threatens?\s+to|warns?\s+of|rumou?rs?|speculat|tensions?\s+rise|concerns?\s+over)\b',
        low,
    ))

    if restoration and not confirmed_disruption:
        tier = 'supply_restoration'
        direction_crude = 'potentially_negative'
        allow_high_alert = True
        rationale = 'Official or reported restoration of physical supply or maritime transit eases risk premia.'
    elif confirmed_disruption and quantified:
        tier = 'quantified_supply_loss'
        direction_crude = 'potentially_positive'
        allow_high_alert = True
        rationale = f'Confirmed physical disruption with quantified affected flow ({quantified.group(0)}).'
    elif confirmed_disruption:
        tier = 'confirmed_disruption'
        direction_crude = 'potentially_positive'
        allow_high_alert = True
        rationale = 'Confirmed operational or maritime disruption; affected physical volume and duration still require quantification.'
    elif credible_escalation:
        tier = 'credible_escalation'
        direction_crude = 'potentially_positive' if not speculation else 'mixed'
        allow_high_alert = False
        rationale = 'Credible escalation raises geopolitical risk premium, but physical barrel loss is not yet confirmed.'
    else:
        tier = 'geopolitical_speculation'
        direction_crude = 'uncertain'
        allow_high_alert = False
        rationale = 'Geopolitical headline/speculation without confirmed physical disruption; insufficient alone for a strong bullish conclusion.'

    return {
        'severity_tier': tier,
        'quantified_volume_text': quantified.group(0) if quantified else None,
        'suggested_crude_direction': direction_crude,
        'allow_breaking_alert': allow_high_alert,
        'rationale': rationale,
    }


# ---------------------------------------------------------------------------
# 2. Crude Oil Physical Balance & Spreads
# ---------------------------------------------------------------------------
def evaluate_crude_balance(oil: dict | None, macro: dict | None) -> dict:
    """Synthesize US weekly crude/product inventories, Cushing, SPR, refinery utilization & WTI-Brent spread."""
    macro = macro or {}
    wti = macro.get('DCOILWTICO') or {}
    brent = macro.get('DCOILBRENTEU') or {}
    wti_val = wti.get('value')
    brent_val = brent.get('value')
    brent_wti_spread = round(brent_val - wti_val, 2) if (isinstance(wti_val, (int, float)) and isinstance(brent_val, (int, float))) else None

    out = {
        'wti_spot_usd': wti_val,
        'brent_spot_usd': brent_val,
        'brent_wti_spread_usd': brent_wti_spread,
        'spread_interpretation': (
            'Wide Brent premium reflects tighter seaborne/global crude vs inland US supply.'
            if brent_wti_spread is not None and brent_wti_spread >= 5.0 else
            'Narrow Brent-WTI spread suggests balanced US export arbitrage.'
            if brent_wti_spread is not None else None
        ),
        'cushing_stocks_mbbl': None,
        'spr_stocks_mbbl': None,
        'refinery_utilization_pct': None,
        'us_production_mbpd': None,
        'product_confirmation': 'unavailable',
    }
    if not oil:
        return out
    bal = oil.get('balance') or {}
    if (bal.get('cushing_stocks') or {}).get('value') is not None:
        out['cushing_stocks_mbbl'] = round(bal['cushing_stocks']['value'] / 1000.0, 2)
    if (bal.get('spr') or {}).get('value') is not None:
        out['spr_stocks_mbbl'] = round(bal['spr']['value'] / 1000.0, 2)
    if (bal.get('refinery_utilization') or {}).get('value') is not None:
        out['refinery_utilization_pct'] = round(bal['refinery_utilization']['value'], 1)
    if (bal.get('production') or {}).get('value') is not None:
        out['us_production_mbpd'] = round(bal['production']['value'] / 1000.0, 2)
    gas_ch = (bal.get('gasoline') or {}).get('change')
    dist_ch = (bal.get('distillates') or {}).get('change')
    crude_ch = oil.get('net_change_million_bbl')
    if crude_ch is not None and gas_ch is not None and dist_ch is not None:
        if (crude_ch < 0 and gas_ch < 0 and dist_ch < 0) or (crude_ch > 0 and gas_ch > 0 and dist_ch > 0):
            out['product_confirmation'] = 'confirmed_broad_balance'
        elif (crude_ch < 0 and gas_ch > 0 and dist_ch > 0) or (crude_ch > 0 and gas_ch < 0 and dist_ch < 0):
            out['product_confirmation'] = 'offset_by_refined_products'
        else:
            out['product_confirmation'] = 'mixed_products'
    return out


# ---------------------------------------------------------------------------
# 3. Independent Gold & Silver Fundamental Engines
# ---------------------------------------------------------------------------
def evaluate_precious_metals(macro: dict | None, positioning: dict | None = None,
                             mcx_quotes: dict | None = None) -> dict:
    """Evaluate Gold and Silver independently, capturing real-yield/USD, inflation/Fed,
    copper/industrial demand, gold-silver ratio, USD/INR translation, and Gold vs Silver divergence.
    """
    macro = macro or {}
    positioning = positioning or {}
    mcx_quotes = mcx_quotes or {}

    y10_real = macro.get('DFII10') or {}
    y10_nom = macro.get('DGS10') or {}
    y2_nom = macro.get('DGS2') or {}
    breakeven = macro.get('T10YIE') or {}
    usd = macro.get('DTWEXBGS') or {}
    fed_funds = macro.get('DFF') or {}
    fx_inr = macro.get('DEXINUS') or {}
    copper = macro.get('PCOPPUSDM') or {}
    unrate = macro.get('UNRATE') or {}
    indpro = macro.get('INDPRO') or {}
    cpi = macro.get('CPIAUCSL') or {}
    core_cpi = macro.get('CPILFESL') or {}
    pce = macro.get('PCEPI') or {}

    # Yield curve & monetary channel
    curve_2s10s = (
        round(y10_nom['value'] - y2_nom['value'], 2)
        if y10_nom.get('value') is not None and y2_nom.get('value') is not None else None
    )
    real_bps = round(100.0 * y10_real['change'], 1) if y10_real.get('change') is not None else None
    usd_pct = (
        round(100.0 * usd['change'] / (usd['value'] - usd['change']), 2)
        if usd.get('change') is not None and usd.get('value') and usd['value'] > usd['change'] else None
    )
    fx_pct = (
        round(100.0 * fx_inr['change'] / (fx_inr['value'] - fx_inr['change']), 2)
        if fx_inr.get('change') is not None and fx_inr.get('value') and fx_inr['value'] > fx_inr['change'] else None
    )

    # Gold/Silver ratio (from live or retained MCX quotes when both are present: Gold is per 10g, Silver per 1kg => scale by 100)
    g_px = (mcx_quotes.get('gold') or {}).get('last_price')
    s_px = (mcx_quotes.get('silver') or {}).get('last_price')
    gs_ratio = round((g_px * 100.0) / s_px, 2) if (g_px and s_px and s_px > 0) else None

    # Monetary score for Gold
    gold_supp, gold_opp, gold_unknowns = [], [], []
    if real_bps is not None:
        if real_bps <= -5.0:
            gold_supp.append(f"US 10Y TIPS real yield eased {real_bps:+.0f} bps to {y10_real['value']:.2f}%, lowering holding opportunity cost.")
        elif real_bps >= 5.0:
            gold_opp.append(f"US 10Y TIPS real yield rose {real_bps:+.0f} bps to {y10_real['value']:.2f}%, increasing holding opportunity cost.")
    if usd_pct is not None:
        if usd_pct <= -0.4:
            gold_supp.append(f"Broad US Dollar softened {usd_pct:+.2f}% to {usd['value']:.2f}.")
        elif usd_pct >= 0.4:
            gold_opp.append(f"Broad US Dollar strengthened {usd_pct:+.2f}% to {usd['value']:.2f}.")
    if fx_pct is not None and abs(fx_pct) >= 0.35:
        if fx_pct > 0:
            gold_supp.append(f"INR weakened {fx_pct:+.2f}% (USD/INR ₹{fx_inr['value']:.2f}), cushioning MCX INR bullion prices.")
        else:
            gold_opp.append(f"INR strengthened {fx_pct:+.2f}% (USD/INR ₹{fx_inr['value']:.2f}), moderating MCX INR landed bullion prices.")
    if unrate.get('change') is not None and unrate['change'] >= 0.2:
        gold_supp.append(f"US unemployment ticked up {unrate['change']:+.1f}pp to {unrate['value']:.1f}%, supporting safe-haven & dovish-Fed expectations.")
    if breakeven.get('change') is not None and breakeven['change'] >= 0.08:
        gold_supp.append(f"10Y breakeven inflation expectations rose {breakeven['change']*100:+.0f} bps to {breakeven['value']:.2f}%.")

    gold_unknowns.extend([
        'Distinguish actual Fed rate moves from changes in already-priced forward rate expectations.',
        'Global central-bank monthly reserve buying and live ETF flows are not yet connected automatically.',
    ])

    if gold_supp and gold_opp:
        gold_dir = 'mixed'
    elif gold_supp:
        gold_dir = 'potentially_positive'
    elif gold_opp:
        gold_dir = 'potentially_negative'
    else:
        gold_dir = 'undetermined'

    # Silver: independent assessment combining monetary + industrial (Copper, INDPRO, recession check, G/S ratio)
    silver_supp, silver_opp, silver_unknowns = list(gold_supp), list(gold_opp), []
    industrial_weak = False
    industrial_strong = False
    if copper.get('value') is not None and copper.get('change') is not None:
        cop_pct = round(100.0 * copper['change'] / max(1.0, copper['value'] - copper['change']), 2)
        if cop_pct >= 2.0:
            industrial_strong = True
            silver_supp.append(f"Global copper rose {cop_pct:+.1f}% to ${copper['value']:,.0f}/t, reinforcing industrial/solar silver demand.")
        elif cop_pct <= -2.0:
            industrial_weak = True
            silver_opp.append(f"Global copper fell {cop_pct:+.1f}% to ${copper['value']:,.0f}/t, signaling industrial demand headwinds for silver.")
    if indpro.get('value') is not None and indpro.get('change') is not None:
        if indpro['change'] < -0.3:
            industrial_weak = True
            silver_opp.append(f"US industrial production softened ({indpro['change']:+.2f} pts to {indpro['value']:.1f}), weighing on silver's industrial demand.")
        elif indpro['change'] > 0.3:
            industrial_strong = True
            silver_supp.append(f"US industrial production expanded ({indpro['change']:+.2f} pts to {indpro['value']:.1f}), supporting industrial silver demand.")
    if gs_ratio is not None:
        if gs_ratio >= 85.0:
            silver_supp.append(f"MCX-implied Gold/Silver ratio is elevated at {gs_ratio:.1f}x (silver relatively cheap vs gold).")
        elif gs_ratio <= 65.0:
            silver_opp.append(f"MCX-implied Gold/Silver ratio is compressed at {gs_ratio:.1f}x (silver relatively rich vs gold).")

    # Recession / slowdown divergence: safe-haven bullish Gold vs industrial-headwind Silver
    recession_divergence = bool(
        (unrate.get('change') is not None and unrate['change'] >= 0.2 or (real_bps is not None and real_bps <= -8.0))
        and industrial_weak
    )
    if recession_divergence:
        silver_opp.append('Safe-haven monetary tailwind competes directly with cyclical industrial demand slowdown.')

    silver_unknowns.extend([
        'COMEX registered silver warehouse inventories, solar PV installation pace, and Chinese manufacturing PMI require external confirmation.',
        'Mine byproduct supply and scrap recycling elasticity can alter physical deficit.',
    ])

    if silver_supp and silver_opp:
        silver_dir = 'mixed'
    elif silver_supp:
        silver_dir = 'potentially_positive'
    elif silver_opp:
        silver_dir = 'potentially_negative'
    else:
        silver_dir = 'undetermined'

    return {
        'gold': {
            'direction': gold_dir,
            'supporting': gold_supp,
            'opposing': gold_opp,
            'unknowns': gold_unknowns,
            'metrics': {
                'real_yield_10y_pct': y10_real.get('value'),
                'real_yield_change_bps': real_bps,
                'nominal_10y_pct': y10_nom.get('value'),
                'nominal_2y_pct': y2_nom.get('value'),
                'curve_2s10s_pct': curve_2s10s,
                'breakeven_10y_pct': breakeven.get('value'),
                'broad_usd': usd.get('value'),
                'broad_usd_change_pct': usd_pct,
                'fed_funds_pct': fed_funds.get('value'),
                'usd_inr': fx_inr.get('value'),
                'cpi_index': cpi.get('value'),
                'core_cpi_index': core_cpi.get('value'),
                'pce_index': pce.get('value'),
                'unemployment_pct': unrate.get('value'),
                'cftc_net_contracts': (positioning.get('gold') or {}).get('net_contracts'),
            },
        },
        'silver': {
            'direction': silver_dir,
            'supporting': silver_supp,
            'opposing': silver_opp,
            'unknowns': silver_unknowns,
            'diverges_from_gold': silver_dir != gold_dir or recession_divergence,
            'recession_divergence_active': recession_divergence,
            'industrial_regime': 'expanding' if industrial_strong and not industrial_weak else ('weakening' if industrial_weak else 'neutral_or_unknown'),
            'metrics': {
                'gold_silver_ratio': gs_ratio,
                'copper_usd_per_ton': copper.get('value'),
                'industrial_production_index': indpro.get('value'),
                'real_yield_10y_pct': y10_real.get('value'),
                'broad_usd': usd.get('value'),
                'usd_inr': fx_inr.get('value'),
                'cftc_net_contracts': (positioning.get('silver') or {}).get('net_contracts'),
            },
        },
    }


# ---------------------------------------------------------------------------
# 4. Cross-Commodity & Indian Equity Causal Transmission Engine
# ---------------------------------------------------------------------------
def evaluate_cross_commodity_event(title: str, body: str = '', *, context: dict | None = None) -> dict | None:
    """Analyze multi-asset economic consequences of major macro/geopolitical/energy developments.

    Each asset is evaluated independently as a testable hypothesis — NEVER marking all commodities
    bullish by reflex. Explicitly distinguishes US Henry Hub from global LNG/TTF.
    """
    text = f'{title or ""}\n{body or ""}'
    low = text.lower()
    geo = classify_geopolitical_event(title, body)

    # Scenario 1: Strait of Hormuz / Persian Gulf / Red Sea maritime escalation
    if re.search(r'\b(?:strait of hormuz|hormuz|persian gulf|red sea|bab el[- ]mandeb|suez canal)\b', low):
        confirmed = geo['severity_tier'] in ('confirmed_disruption', 'quantified_supply_loss')
        return {
            'event_archetype': 'middle_east_maritime_chokepoint',
            'severity': geo,
            'assets': {
                'crude_oil': {
                    'direction': 'potentially_positive' if confirmed else 'mixed',
                    'confidence': 'moderate_pending_volume' if confirmed else 'low_speculation_only',
                    'mechanism': 'Strait of Hormuz handles ~20% of global petroleum liquids transit; confirmed tanker disruption tightens global Brent/WTI supply.',
                    'verify_next': ['Actual tanker AIS transits', 'OPEC+ spare-capacity pipeline bypass (East-West / Fujairah)', 'Existing WTI/Brent price move'],
                    'invalidated_if': 'Maritime transits continue uninterrupted or diplomatic de-escalation occurs.',
                },
                'natural_gas': {
                    'direction': 'mixed',
                    'confidence': 'low_indirect_henry_hub',
                    'mechanism': 'Qatar LNG (~20% of global LNG) transits Hormuz — directly bullish for European TTF / Asian JKM, while US Henry Hub (MCX NG benchmark) only benefits indirectly via sustained US LNG export utilization limits.',
                    'verify_next': ['US LNG export terminal utilization (already near capacity limits)', 'TTF-Henry Hub arbitrage spread', 'US weather & storage balance'],
                    'invalidated_if': 'US liquefaction capacity is already maxed out, preventing incremental US domestic gas draw.',
                },
                'gold': {
                    'direction': 'potentially_positive' if confirmed else 'uncertain',
                    'confidence': 'conditional_on_usd_and_yields',
                    'mechanism': 'Geopolitical safe-haven bid can support gold, but oil-driven inflation fears can push US real yields and USD higher, creating an offsetting headwind.',
                    'verify_next': ['US 10Y TIPS real yields reaction', 'Broad USD / DXY reaction', 'Spot gold vs Treasuries correlation'],
                    'invalidated_if': 'Hawkish inflation repricing lifts real yields and USD enough to overwhelm safe-haven flows.',
                },
                'silver': {
                    'direction': 'mixed',
                    'confidence': 'low_competing_channels',
                    'mechanism': 'Safe-haven bid competes directly against global industrial slowdown risk from an energy price shock.',
                    'verify_next': ['Copper and industrial metals reaction', 'Gold/Silver ratio direction'],
                    'invalidated_if': 'Energy-shock recession fears depress industrial metals more than safe-haven flows lift bullion.',
                },
            },
            'indian_equities': {
                'potentially_negative_sectors': ['Oil Marketing Companies (marketing margin squeeze if retail prices frozen)', 'Aviation (ATF fuel cost)', 'Paints & Tyres (crude-derivative raw materials)'],
                'potentially_positive_sectors': ['Upstream Oil & Gas Producers (ONGC, Oil India — subject to windfall tax policy)', 'Shipping & Tankers (freight rate spikes)'],
                'macro_transmission': 'India imports >85% of crude oil; sustained Brent spikes widen CAD, pressure INR (cushioning MCX INR commodity prices), and raise inflation.',
            },
        }

    # Scenario 2: US / Global Tariffs & Trade Restrictions (e.g. restrictions on Chinese EVs/autos/steel)
    if re.search(r'\b(?:tariffs?|import\s+restrictions?|export\s+bans?|trade\s+restrictions?|anti[- ]dumping|safeguard\s+dut(?:y|ies))\b', low):
        auto_china = bool(re.search(r'\b(?:china|chinese)\b', low) and re.search(r'\b(?:auto\w*|vehicles?|evs?|electric\s+vehicles?|cars?)\b', low))
        return {
            'event_archetype': 'trade_tariff_or_restriction',
            'severity': {'severity_tier': 'policy_action', 'rationale': 'Trade restrictions shift relative competitiveness and global demand.'},
            'assets': {
                'crude_oil': {
                    'direction': 'potentially_negative',
                    'confidence': 'conditional',
                    'mechanism': 'Broad tariff escalation weighs on global trade volumes and manufacturing fuel demand.',
                    'verify_next': ['Scope of covered goods', 'Retaliatory tariffs', 'China/US PMI trajectory'],
                    'invalidated_if': 'Exemptions or trade negotiations neutralize growth impact.',
                },
                'natural_gas': {
                    'direction': 'uncertain',
                    'confidence': 'low',
                    'mechanism': 'Impact depends on whether retaliatory tariffs target US LNG exports specifically.',
                    'verify_next': ['Chinese/EU tariffs on US LNG cargoes', 'Cargo rerouting capacity'],
                    'invalidated_if': 'LNG flows are exempted or seamlessly rerouted to other buyers.',
                },
                'gold': {
                    'direction': 'mixed',
                    'confidence': 'conditional_on_usd_and_yields',
                    'mechanism': 'Safe-haven demand competes with tariff-driven USD strength and sticky inflation keeping real yields elevated.',
                    'verify_next': ['Broad USD move', 'US 10Y real yields'],
                    'invalidated_if': 'Stronger USD dominates risk-off demand.',
                },
                'silver': {
                    'direction': 'potentially_negative',
                    'confidence': 'conditional',
                    'mechanism': 'Trade barriers hurting global manufacturing or solar supply chains directly threaten silver industrial demand.',
                    'verify_next': ['Copper price reaction', 'Solar module tariff scope'],
                    'invalidated_if': 'Domestic solar/grid stimulus offsets trade friction.',
                },
            },
            'indian_equities': {
                'investigation_checklist': [
                    'Verify whether competitors actually lose access in the exact product/price segment.',
                    'Check whether Indian issuers or subsidiaries (e.g. Tata Motors / JLR, auto ancillaries, steel) have direct capacity and geographic exposure.',
                    'Check whether tariffs ALSO hit the Indian issuer or its European/UK/Chinese supply chain.',
                    'Check whether the stock has already repriced prior to the official announcement.',
                ] if auto_china else [
                    'Identify direct vs indirect Indian sector exposure (exporters, import-substitution beneficiaries, raw-material users).',
                    'Verify effective dates, exemptions, and retaliatory risk before inferring upside.',
                ],
            },
        }

    # Scenario 3: Federal Reserve / Major Central Bank Policy Surprise
    if re.search(r'\b(?:fomc|federal reserve|fed\s+(?:cuts?|hikes?|raises?|holds?)|powell|dot\s+plot)\b', low):
        cut = bool(re.search(r'\b(?:cut|lower|reduc|dovish)\b', low))
        hike = bool(re.search(r'\b(?:hike|raise|increas|hawkish)\b', low))
        base_dir = 'mixed' if (cut and hike) else ('potentially_positive' if cut else ('potentially_negative' if hike else 'uncertain'))
        return {
            'event_archetype': 'central_bank_policy_shift',
            'severity': {'severity_tier': 'policy_event', 'rationale': 'Rate impact depends on surprise vs already-priced forward curve, not headline rate change alone.'},
            'assets': {
                'gold': {
                    'direction': base_dir,
                    'confidence': 'conditional_on_expectations_gap',
                    'mechanism': 'Surprise dovish shift lowers US real yields and USD (bullish gold); a fully priced cut with hawkish guidance can sell off gold.',
                    'verify_next': ['2Y Treasury & 10Y TIPS real yield move after release', 'Forward OIS / Fed Funds expectations vs prior pricing'],
                    'invalidated_if': 'Move was already fully priced and forward guidance surprises in the opposite direction.',
                },
                'silver': {
                    'direction': base_dir,
                    'confidence': 'conditional_on_growth_reason',
                    'mechanism': 'Follows gold on real yields, unless a rate cut is triggered by acute recession fears that depress industrial metals.',
                    'verify_next': ['Copper & equity cyclicals reaction alongside Gold/Silver ratio'],
                    'invalidated_if': 'Growth-scare cut depresses copper and industrial silver demand.',
                },
                'crude_oil': {
                    'direction': 'mixed',
                    'confidence': 'low',
                    'mechanism': 'Weaker USD supports oil, while growth concerns behind a dovish pivot can weigh on demand expectations.',
                    'verify_next': ['USD index vs demand outlook commentary'],
                    'invalidated_if': 'Recessionary growth revision outweighs USD weakness.',
                },
                'natural_gas': {
                    'direction': 'uncertain',
                    'confidence': 'low',
                    'mechanism': 'US Natural Gas is overwhelmingly driven by weather, storage, and LNG flows rather than Fed rates.',
                    'verify_next': ['Weather runs and EIA storage balance'],
                    'invalidated_if': 'Weather/storage fundamentals dominate completely.',
                },
            },
            'indian_equities': {
                'macro_transmission': 'US rate-path shifts drive FII flows, USD/INR, Indian IT/pharma valuations, and RBI policy flexibility.',
            },
        }

    return None
