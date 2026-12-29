"""Mobile-first, 5-second scannable Telegram notification renderer for SignalDesk.

Design rules:
  - Never truncates a sentence halfway (always uses complete_sentences).
  - Never uses generic phrases like 'material corporate development'.
  - Never shows green bullish badges when evidence quality is inadequate or weather models severely disagree.
  - Never manufactures confidence percentages.
  - Always uses Indian currency formatting (₹X Cr / ₹X lakh) and IST timestamps.
  - Separates verified facts from inference, and catalyst impact from broader outlook.
  - Includes official source links AND direct private dashboard deep links.
  - Supports 8 distinct notification types:
      1. breaking_development
      2. investigated_intelligence
      3. forecast_revision
      4. scheduled_reminder
      5. market_reaction
      6. thesis_invalidation
      7. follow_up_assessment
      8. operational_failure
"""
from __future__ import annotations

import html
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .alert_quality import compact_money, complete_sentences

IST = ZoneInfo('Asia/Kolkata')
DEFAULT_DASHBOARD_URL = 'https://signaldesk.tailc26b07.ts.net'

NOTIFICATION_TYPES = (
    'breaking_development',
    'investigated_intelligence',
    'forecast_revision',
    'scheduled_reminder',
    'market_reaction',
    'thesis_invalidation',
    'follow_up_assessment',
    'operational_failure',
)

ASSET_HEADERS = {
    'natural_gas': 'NATURAL GAS',
    'crude_oil': 'CRUDE OIL',
    'gold': 'GOLD',
    'silver': 'SILVER',
}

EVENT_TYPE_SHORT_LABELS = {
    'order_win': 'New order',
    'order_cancellation': 'Order cancelled',
    'contract_development': 'Contract update',
    'acquisition_disclosure': 'Acquisition',
    'earnings_update': 'Financial results',
    'financial_results': 'Financial results',
    'inter_corporate_loan': 'Inter-corporate loan',
    'operational_restriction': 'Regulatory restriction',
    'insolvency_or_debt_event': 'Insolvency / debt event',
    'business_closure_restructuring': 'Business exit',
    'capital_return_consideration': 'Capital return',
    'capital_allocation': 'Buyback / delisting',
    'commercial_production': 'Commercial production',
    'governance_exit': 'Leadership / auditor update',
    'insider_transaction': 'Disclosed insider transaction (SEBI PIT)',
    'sast_shareholding': 'Substantial shareholding (SEBI SAST)',
    'promoter_pledge': 'Promoter pledge (SEBI SAST)',
    'monetary_policy_change': 'RBI policy rate',
    'indirect_economic_catalyst': 'Policy / sector catalyst',
    'funding_cost_change': 'Funding cost update',
    'material_corporate_development': 'Corporate filing',
}


def dashboard_base_url() -> str:
    return (os.getenv('SIGNALDESK_DASHBOARD_URL') or DEFAULT_DASHBOARD_URL).rstrip('/')


def dashboard_link(fragment: str) -> str:
    base = dashboard_base_url()
    frag = fragment.lstrip('#')
    return f'{base}/#{frag}'


def fmt_ist_short(iso_ts: str | None) -> str:
    if not iso_ts:
        return 'Time unverified'
    try:
        dt = datetime.fromisoformat(iso_ts.replace('Z', '+00:00')).astimezone(IST)
        return dt.strftime('%d %b %Y · %I:%M %p IST').lstrip('0').replace(' 0', ' ')
    except (TypeError, ValueError):
        return 'Time unverified'


def fmt_age_label(from_ts: str | None, now: datetime | None = None) -> str | None:
    if not from_ts:
        return None
    try:
        dt = datetime.fromisoformat(from_ts.replace('Z', '+00:00')).astimezone(timezone.utc)
        ref = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        mins = max(0, int((ref - dt).total_seconds() // 60))
        if mins < 60:
            return f'{mins}m ago'
        hours, rem = divmod(mins, 60)
        if hours < 24:
            return f'{hours}h {rem}m ago' if rem else f'{hours}h ago'
        return f'{hours // 24}d ago'
    except (TypeError, ValueError):
        return None


def fmt_date_span(start_iso: str, end_iso: str) -> str:
    try:
        s = datetime.fromisoformat(start_iso)
        e = datetime.fromisoformat(end_iso)
        if s.month == e.month and s.year == e.year:
            return f"{s.day}–{e.day} {e.strftime('%b %Y')}"
        return f"{s.day} {s.strftime('%b')}–{e.day} {e.strftime('%b %Y')}"
    except (TypeError, ValueError):
        return f'{start_iso} to {end_iso}'


def safe_badge(direction: str | None, *, evidence_adequate: bool = True, severe_divergence: bool = False) -> str:
    """Never show a green bullish badge when evidence quality is inadequate or models strongly disagree."""
    if severe_divergence or not evidence_adequate:
        if direction in ('potentially_negative', 'negative'):
            return '🟡'
        return '🟡'
    if direction in ('positive', 'potentially_positive'):
        return '🟢'
    if direction in ('negative', 'potentially_negative'):
        return '🔴'
    if direction == 'mixed':
        return '🟡'
    return '⚪'


def short_company_name(name: str, ticker: str | None = None) -> str:
    """Strip legal boilerplate ('Limited', 'Corporation Limited') so headers stay crisp on mobile."""
    cleaned = re.sub(r'\b(?:corporation\s+limited|private\s+limited|limited|ltd\.?|corp\.?|india\s+limited)\b', '', str(name or ''), flags=re.I)
    cleaned = ' '.join(cleaned.split()).strip(' -·,')
    return cleaned or (ticker or str(name or 'Company'))


def _safe_links(pairs: list[tuple[str, str]]) -> str:
    out = []
    for label, url in pairs:
        if url and urlsplit(url).scheme == 'https':
            out.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(label)}</a>')
    return ' · '.join(out)


def _enforce_telegram_limit(text: str) -> str:
    if len(text.encode('utf-16-le')) // 2 > 3900:
        raise ValueError('Notification exceeds conservative Telegram length bound')
    return text


def render_commodity_alert(item: dict, *, outlook: dict | None = None, mcx_quote: dict | None = None,
                           now: datetime | None = None, ai_investigation: dict | None = None) -> str:
    """Render mobile-first Telegram message for Weather, EIA Storage/Crude, Macro, News, or Scheduled Catalyst."""
    now = now or datetime.now(timezone.utc)
    asset = item.get('asset', 'natural_gas')
    asset_hdr = ASSET_HEADERS.get(asset, asset.upper().replace('_', ' '))
    family = item.get('family') or ''
    cat = item.get('alert_category') or 'evolving_fundamental'
    direction = item.get('direction') or 'uncertain'
    links = item.get('links') or []
    dash_url = dashboard_link(f'commodities?asset={asset}')
    now_ist = fmt_ist_short(now.isoformat())

    # 1. WEATHER FORECAST REVISION (Example A design)
    if family == 'weather' or str(item.get('key', '')).startswith('weather:'):
        prov = item.get('per_model_provenance') or {}
        agreement = item.get('model_agreement') or {}
        severe_div = bool(agreement.get('severe_intensity_disagreement'))
        opp_dir = bool(agreement.get('opposite_revision_direction'))
        fp = item.get('forecast_period') or {}
        span = fmt_date_span(fp.get('start', ''), fp.get('end', '')) if fp.get('start') else ''
        metric = (fp.get('metric') or 'hdd').upper()
        normal_val = item.get('seasonal_normal_dd')

        badge = safe_badge(direction, evidence_adequate=not (severe_div or opp_dir), severe_divergence=severe_div)
        if opp_dir:
            headline = 'Weather models diverging'
        elif severe_div:
            headline = 'Colder US revision · Intensity disputed' if item.get('magnitude', 0) > 0 else 'Warmer US revision · Intensity disputed'
        else:
            headline = 'Colder US forecast' if (metric == 'HDD' and item.get('magnitude', 0) > 0) else (
                'Warmer US forecast' if metric == 'HDD' else ('Hotter US forecast' if item.get('magnitude', 0) > 0 else 'Cooler US forecast')
            )

        # Line 1: What changed; Line 2: Why it matters (60-100 word mobile target)
        if opp_dir:
            why_line = 'GFS and ECMWF moved in opposite directions — hold directional conviction until models align.'
        elif severe_div:
            temperature_shift = ("colder" if item.get("magnitude", 0) > 0 else "warmer") if metric == "HDD" else ("hotter" if item.get("magnitude", 0) > 0 else "cooler")
            why_line = f"Both models shifted {temperature_shift} for {span or 'the window'}, but disagree by {agreement.get('absolute_spread_pct', 0):.0f}% on cold intensity."
        elif direction == 'potentially_positive':
            why_line = f"Colder revision raises US heating demand for {span or 'the forecast window'}."
        elif direction == 'potentially_negative':
            why_line = f"Warmer revision lowers US heating demand for {span or 'the forecast window'}."
        else:
            why_line = f"US heating demand shifted for {span or 'the forecast window'}; cross-model confirmation pending."

        lines = [
            f'{badge} <b>{asset_hdr} · {html.escape(headline)}</b>',
            html.escape(why_line),
            '',
        ]
        if span:
            lines.append(f'📅 {html.escape(span)} ({html.escape(fp.get("window", "Forecast window"))})')
        for m_lbl, flag in (('GFS', '🇺🇸'), ('ECMWF', '🇪🇺')):
            m = prov.get(m_lbl)
            if not m:
                continue
            arrow = '↑' if m['change'] > 0 else '↓'
            pct_s = f" ({m['change_pct']:+.1f}%)" if m.get('change_pct') is not None else ''
            init_s = ''
            if m.get('model_initialized_at'):
                try:
                    init_s = f" · {datetime.fromisoformat(m['model_initialized_at'].replace('Z', '+00:00')).strftime('%d %b %HZ')}"
                except ValueError:
                    pass
            norm_gap = ''
            if m.get('anomaly_vs_normal') is not None and normal_val:
                if m['anomaly_vs_normal'] < -5.0:
                    norm_gap = f" · {abs(m['anomaly_vs_normal']):.0f} warmer than normal"
                elif m['anomaly_vs_normal'] > 5.0:
                    norm_gap = f" · {m['anomaly_vs_normal']:.0f} colder than normal"
            lines.append(
                f"{flag} <b>{m_lbl}</b> {m['previous']:.1f} → {m['latest']:.1f} HDD ({arrow}{abs(m['change']):.1f}{pct_s}{norm_gap}){html.escape(init_s)}"
            )
        if normal_val:
            lines.append(f'<i>9-division seasonal normal: ~{normal_val:.0f} {metric}</i>')

        caveats = []
        surplus = item.get('storage_surplus_bcf')
        if surplus is not None:
            caveats.append(
                f'Storage +{surplus:,} Bcf above 5Y avg' if surplus > 0 else f'Storage {surplus:,} Bcf below 5Y avg'
            )
        if agreement.get('mixed_initialization_times'):
            caveats.append('different initialization times')
        if severe_div:
            caveats.append('confidence under verification')
        if caveats:
            joined = '; '.join(caveats)
            lines.append('')
            lines.append('⚠️ ' + html.escape(joined[0].upper() + joined[1:] + '.'))

        px_str = (
            f"MCX {mcx_quote['symbol']} ₹{mcx_quote['last_price']:,.2f} ({mcx_quote['change_pct']:+.2f}%) · {mcx_quote.get('status', '')}"
            if mcx_quote and mcx_quote.get('is_live') and mcx_quote.get('last_price')
            else f"Price unavailable ({(mcx_quote or {}).get('status', 'feed offline')})"
        )
        lines.append(f'<b>Price</b> — {html.escape(px_str)}')
        lines.append('')
        lines.append(f'<i>Sent {html.escape(now_ist)}</i>')
        link_pairs = [('Full analysis', dash_url)]
        for idx, u in enumerate(links[:2], 1):
            link_pairs.append((f'Model {idx}', u))
        link_bar = _safe_links(link_pairs)
        if link_bar:
            lines.append(link_bar)
        return _enforce_telegram_limit('\n'.join(lines))

    # 2. EIA STORAGE / CRUDE INVENTORY RELEASE (Example C design)
    if family in ('storage', 'inventory') or str(item.get('key', '')).startswith(('storage:', 'inventory:')):
        comp = item.get('comparisons') or {}
        is_gas = asset == 'natural_gas'
        badge = '⚡'
        title_tag = 'EIA Storage' if is_gas else 'EIA Crude Oil'
        lines = [f'{badge} <b>{asset_hdr} · {title_tag}</b>']
        if is_gas:
            act = comp.get('absolute_change_bcf')
            seas_dev = comp.get('seasonal_deviation_bcf')
            surp = comp.get('consensus_surprise_bcf')
            surplus = comp.get('stock_surplus_bcf')
            if act is not None:
                verb = 'Withdrawal' if act < 0 else 'Injection'
                lines.append(f'{verb} — <b>{abs(act):g} Bcf</b> ({act:+g} Bcf)')
            if surp is not None:
                exp_v = act - surp if act is not None else None
                if exp_v is not None:
                    lines.append(f'Expected — {abs(exp_v):g} Bcf')
                e_icon = '🟢' if surp < 0 else ('🔴' if surp > 0 else '⚪')
                e_txt = 'tighter than expected' if surp < 0 else ('looser than expected' if surp > 0 else 'in line with expectations')
                lines.append(f'{e_icon} {abs(surp):g} Bcf {e_txt}')
            else:
                lines.append('Expected — Consensus unavailable')
            if seas_dev is not None and act is not None:
                seas_v = act - seas_dev
                s_icon = '🟢' if seas_dev < 0 else ('🔴' if seas_dev > 0 else '⚪')
                s_txt = 'tighter than seasonal' if seas_dev < 0 else ('looser than seasonal' if seas_dev > 0 else 'matching seasonal')
                lines.append(f'Seasonal — {abs(seas_v):g} Bcf · {s_icon} {abs(seas_dev):g} Bcf {s_txt}')
            if surplus is not None:
                lines.append(f'Storage vs 5Y avg — <b>{surplus:+,} Bcf</b>')
        else:
            act = comp.get('absolute_change_million_bbl')
            seas_dev = comp.get('seasonal_deviation_million_bbl')
            surp = comp.get('consensus_surprise_million_bbl')
            if act is not None:
                verb = 'Draw' if act < 0 else 'Build'
                lines.append(f'Commercial crude — <b>{verb} {abs(act):.2f}M bbl</b> ({act:+.2f}M)')
            if surp is not None:
                e_icon = '🟢' if surp < 0 else '🔴'
                lines.append(f'{e_icon} {abs(surp):.2f}M {"tighter" if surp < 0 else "looser"} than consensus')
            if seas_dev is not None:
                s_icon = '🟢' if seas_dev < 0 else '🔴'
                lines.append(f'{s_icon} {abs(seas_dev):.2f}M {"tighter" if seas_dev < 0 else "looser"} than 5Y seasonal median')
        lines.append('')
        lines.append('<b>Interpretation</b>')
        lines.append(html.escape(complete_sentences(item.get('why') or item.get('facts') or '', 260)))
        px_str = (
            f"MCX {mcx_quote['symbol']} ₹{mcx_quote['last_price']:,.2f} ({mcx_quote['change_pct']:+.2f}%)"
            if mcx_quote and mcx_quote.get('is_live') and mcx_quote.get('last_price')
            else f"Awaiting verified live feed ({(mcx_quote or {}).get('status', 'unavailable')})"
        )
        lines.append(f'<b>Price status</b> — {html.escape(px_str)}')
        pub_s = fmt_ist_short(item.get('as_of'))
        lines.append('')
        time_lbl = item.get('time_label') or 'Published'
        lines.append(f'<i>{html.escape(time_lbl)} {html.escape(pub_s)} · Sent {html.escape(now_ist)}</i>')
        link_pairs = [('Full breakdown', dash_url)]
        if links:
            link_pairs.append(('Official EIA', links[0]))
        lines.append(_safe_links(link_pairs))
        return _enforce_telegram_limit('\n'.join(lines))

    # 3. SCHEDULED EVENT REMINDER
    if cat == 'upcoming_catalyst' or family == 'upcoming_catalyst':
        lines = [
            f'⏰ <b>{asset_hdr} · Upcoming catalyst</b>',
            html.escape(complete_sentences(item.get('title', 'Scheduled release'), 160)),
            '',
            html.escape(complete_sentences(item.get('facts', ''), 320)),
            '',
            f'<i>Reminder only — not a directional signal · Sent {html.escape(now_ist)}</i>',
        ]
        link_pairs = [('Commodity workspace', dash_url)]
        if links:
            link_pairs.append(('Official schedule', links[0]))
        lines.append(_safe_links(link_pairs))
        return _enforce_telegram_limit('\n'.join(lines))

    # 4. GENERAL COMMODITY CATALYST (Macro, Geopolitical, LNG, Gold/Silver)
    ev_adequate = item.get('evidence_confidence') not in ('secondary_market_report', 'open_status_unconfirmed', 'under_verification_model_divergence')
    badge = safe_badge(direction, evidence_adequate=ev_adequate)
    lines = [
        f'{badge} <b>{asset_hdr} · {html.escape(complete_sentences(item.get("title", "Update"), 110).rstrip("."))}</b>',
    ]
    if item.get('as_of'):
        age = fmt_age_label(item['as_of'], now)
        lines.append(f"🕒 {html.escape(fmt_ist_short(item['as_of']))}" + (f' ({age})' if age else ''))
    elif item.get('observation_date'):
        lines.append(f"📅 Notice date: {html.escape(item['observation_date'])} (exact time unverified)")
    lines.append('')
    lines.append('<b>Facts</b>')
    lines.append(html.escape(complete_sentences(item.get('facts', ''), 340)))
    lines.append('')
    lines.append('<b>Why it matters</b>')
    lines.append(html.escape(complete_sentences(item.get('why', ''), 260)))
    risks = list(dict.fromkeys((item.get('opposing_factors') or []) + ([item['gaps']] if item.get('gaps') else [])))
    if risks:
        lines.append('')
        lines.append(f"<b>Risk / Watch</b> — {html.escape(complete_sentences(risks[0], 220))}")
    if outlook and outlook.get('direction') and outlook['direction'] != direction:
        lines.append(f"<b>Broader outlook</b> — {html.escape(outlook['direction'].replace('_', ' ').capitalize())}")
    if (ai_investigation and ai_investigation.get('ai_used')
            and (ai_investigation.get('investigation') or {}).get('mechanism')
            and not ai_investigation['investigation'].get('abstain')
            and ai_investigation.get('critique_status') in ('reviewed', 'not_required')):
        reviewed=ai_investigation['investigation']
        lines.append(f"<b>Research view</b> — {html.escape(complete_sentences(reviewed['mechanism'], 220))}")
        balance=reviewed.get('evidence_weighting_explanation')
        if balance:
            lines.append(f"<b>Evidence balance</b> — {html.escape(complete_sentences(balance, 220))}")
        alternatives=reviewed.get('alternative_hypotheses') or []
        if alternatives:
            lines.append(f"<b>Alternative</b> — {html.escape(complete_sentences(alternatives[0], 180))}")
        checks=reviewed.get('next_checks') or (ai_investigation.get('investigation_plan') or {}).get('missing_information') or []
        if checks:
            lines.append(f"<b>Next check</b> — {html.escape(complete_sentences(checks[0], 180))}")
        critique=ai_investigation.get('critique') or {}
        if ai_investigation.get('critique_status')=='reviewed' and critique.get('independent_reason'):
            lines.append(f"<b>Critic</b> — {html.escape(complete_sentences(critique['independent_reason'], 180))}")
    lines.append('')
    lines.append(f'<i>Sent {html.escape(now_ist)} · Verified data check · Not a price prediction</i>')
    link_pairs = [('Full analysis', dash_url)]
    if links:
        link_pairs.append(('Official source', links[0]))
    lines.append(_safe_links(link_pairs))
    return _enforce_telegram_limit('\n'.join(lines))


def render_equity_alert(event: dict, assessment: dict, fact: dict | None = None,
                        analysis: dict | None = None, *, now: datetime | None = None,
                        notification_type: str = 'investigated_intelligence') -> str:
    """Render mobile-first 5-second scannable equity Telegram alert (Example B design).

    Guarantees ZERO mid-sentence truncations, ZERO generic 'material corporate development' text,
    and explicit handling of multi-agreement disclosures (e.g. Neueon ₹40 Cr + ₹50 Cr loans).
    """
    now = now or datetime.now(timezone.utc)
    issuer = assessment.get('issuer') or {}
    ticker = issuer.get('ticker') or ''
    short_name = short_company_name(issuer.get('name') or event.get('title') or 'Company', ticker)
    direction = assessment.get('direction') or 'uncertain'
    ev_type = assessment.get('event_type') or 'corporate_filing'
    ev_label = EVENT_TYPE_SHORT_LABELS.get(ev_type, ev_type.replace('_', ' ').capitalize())
    fc = assessment.get('financial_context') or {}
    mat = assessment.get('financial_materiality') or 'undetermined'
    loans = assessment.get('loan_agreements') or []
    withheld = assessment.get('decision') != 'deliver'

    contradictions = assessment.get('filing_contradictions') or []
    # Never emit green bullish badge when financial denominator/evidence is inadequate or filing contradicts itself
    ev_adequate = bool(
        assessment.get('evidence_quality') != 'official_source_incomplete_text'
        and direction in ('potentially_positive', 'potentially_negative', 'mixed')
        and not (loans and (mat == 'undetermined' or not fc.get('annual_revenue_cr')))
        and not contradictions
    )
    badge = safe_badge(direction, evidence_adequate=ev_adequate)

    # Concise headline (no generic 'material corporate development' and no repeated full legal name)
    order = (fact or {}).get('order_value_cr')
    insider = assessment.get('insider_details') or {}
    if insider and ev_type == 'insider_transaction':
        act = insider.get('action') or 'transaction'
        headline = 'Promoter / Management Share Purchase (SEBI PIT)' if act == 'acquisition' else (
            'Promoter / Management Share Sale (SEBI PIT)' if act == 'disposal' else 'Disclosed Insider Transaction (SEBI PIT)'
        )
    elif loans:
        total_cr = sum(a['amount_cr'] for a in loans if a.get('amount_cr'))
        if len(loans) > 1 and total_cr:
            headline = f'₹{total_cr:,.0f} Cr loans ({len(loans)} agreements)'
        elif total_cr:
            sec = loans[0].get('security', '')
            sec_s = f'{sec} ' if sec in ('unsecured', 'secured') else ''
            headline = f'₹{total_cr:,.0f} Cr {sec_s}loan'
        else:
            headline = 'Inter-corporate loan'
    elif order and ev_type in ('order_win', 'order_cancellation'):
        headline = f"₹{order:,.0f} Cr {'order win' if ev_type == 'order_win' else 'order cancelled'}"
    else:
        headline = ev_label

    header_ident = ticker if ticker else short_name.upper()[:24]
    if ticker.isdecimal() and issuer.get('name') and issuer.get('status') in (
            'official_security_directory','official_bse_index_identity_without_directory_match','exact_research_universe'):
        header_ident = short_name
    summary = assessment.get('what_happened') or assessment.get('reason') or ''
    if not analysis and order and ev_type in ('order_win', 'order_cancellation'):
        action = 'received a confirmed order' if ev_type == 'order_win' else 'disclosed a contract cancellation'
        cp = (fact or {}).get('counterparty')
        summary = f'{short_name} {action} worth ₹{order:,.2f} Cr' + (f' from {cp}.' if cp else '.')
    why = assessment.get('why_it_matters') or ''
    # Strip internal processing boilerplate so mobile notifications stay concise and factual
    why = re.sub(r'\s*Factual corporate disclosure verified locally; not a market prediction or earnings forecast\.?', '', why, flags=re.I).strip()
    distinct_why = why if (why and why.strip().lower() != summary.strip().lower()) else ''

    # Line 1: Header; Line 2: Verified fact; Line 3: Financial / insider figures (concise, zero internal jargon)
    lines = [f'{badge} <b>{html.escape(header_ident)} · {html.escape(headline)}</b>']
    if summary:
        lines.append(html.escape(complete_sentences(summary, 240)))
    if distinct_why:
        lines.append(f'<b>Potential impact:</b> {html.escape(complete_sentences(distinct_why, 180))}')

    # Structured scannable facts for insider disclosures, loans, or orders
    if insider and ev_type == 'insider_transaction':
        bits = []
        if insider.get('person_name'):
            who = insider['person_name'] + (f" ({insider['person_role']})" if insider.get('person_role') else '')
            bits.append(f'👤 {who}')
        if insider.get('shares'):
            bits.append(f"📊 {insider['shares']:,} shares")
        if insider.get('value_inr'):
            v = insider['value_inr']
            bits.append(f"💰 ₹{v/1e7:,.2f} Cr" if v >= 1e7 else f"💰 ₹{v/1e5:,.2f} lakh")
        if insider.get('mode') and insider['mode'] != 'unspecified':
            bits.append(insider['mode'].replace('_', ' ').title())
        if insider.get('tx_date'):
            bits.append(f"Date: {insider['tx_date']}")
        if bits:
            lines.append('')
            lines.append(html.escape(' · '.join(bits)))
        hist = insider.get('insider_history') or {}
        if hist.get('repeated_insider_activity'):
            cnt = hist.get('same_person_90d_count', 2)
            tot_sh = hist.get('same_person_90d_shares')
            lines.append(html.escape(f"🔁 Repeated activity: {cnt} disclosed filings in 90 days" + (f" ({tot_sh:,} shares total)" if tot_sh else "")))
        lines.append('<i>Statutory SEBI PIT disclosure of a legal transaction (not an allegation of unlawful insider trading).</i>')
    elif loans:
        lines.append('')
        for idx, lg in enumerate(loans[:3], 1):
            borrower = lg.get('borrower') or ('Subsidiary' if lg.get('related_party_or_subsidiary') else 'Counterparty')
            amt_s = f"{'Up to ' if lg.get('is_maximum_commitment') else ''}₹{lg['amount_cr']:,.0f} Cr" if lg.get('amount_cr') else 'Amount N/A'
            rate_s = f"{lg['interest_rate_pct']:.2f}%" if lg.get('interest_rate_pct') is not None else 'Rate N/A'
            ten_s = lg.get('tenure') or 'Tenure N/A'
            sec_s = lg.get('security', 'unspecified').capitalize()
            tags = [rate_s, ten_s, sec_s]
            if lg.get('related_party_or_subsidiary'):
                tags.append('Subsidiary')
            if lg.get('equity_conversion_option'):
                tags.append('Convertible')
            lines.append(f"💰 <b>{html.escape(borrower)}</b> · {html.escape(amt_s)} ({html.escape(' · '.join(tags))})")
    else:
        figures = []
        if order:
            figures.append(f'💰 Order: ₹{order:,.2f} Cr')
        ratio = assessment.get('order_revenue_ratio_pct')
        if ratio is not None and fc.get('annual_revenue_cr'):
            figures.append(f"📊 {ratio:.1f}% of ₹{fc['annual_revenue_cr']:,.0f} Cr revenue")
        if assessment.get('penalty_cr'):
            figures.append(f"⚖️ Penalty: ₹{assessment['penalty_cr']*100:,.2f} lakh")
        if figures:
            lines.append('')
            lines.append(' · '.join(figures))

    if contradictions:
        lines.append('')
        lines.append(f"⚠️ <b>Filing discrepancy:</b> {html.escape(complete_sentences(contradictions[0]['summary'], 170))}")

    # Key risk / counterargument (skip for insider disclosures since statutory note is already shown)
    if ev_type != 'insider_transaction':
        risks = [r for r in (assessment.get('risks') or assessment.get('unknowns') or [])
                 if not contradictions or r != contradictions[0]['summary']]
        if risks:
            lines.append('')
            lines.append(f'<b>Key risk:</b> {html.escape(complete_sentences(risks[0], 170))}')

    # Only show financial significance when verified (avoid internal "Under review (revenue/cash unavailable)" clutter)
    if mat in ('high', 'moderate') and (fc.get('annual_revenue_cr') or ev_type in ('order_win', 'order_cancellation', 'insider_transaction', 'insolvency_or_debt_event', 'operational_restriction', 'governance_exit')):
        lines.append(f'<b>Significance:</b> {html.escape(str(mat).replace("_", " ").capitalize())}')

    # Historical comparable (if verified)
    comparisons = (analysis or {}).get('historical_memory_candidates') or (analysis or {}).get('historical_market_comparables') or []
    for comp in comparisons:
        outcome = next((o for o in comp.get('outcomes') or [] if o.get('excess_return_pp') is not None
                        and comp.get('outcome_identity_version') == 2 and o.get('company_id') in comp.get('companies', [])
                        and o.get('comparable_event_id') == comp.get('event_id') and o.get('holding_sessions') == 5), None)
        if outcome:
            ctitle = (comp.get('development') or {}).get('title') or 'Prior event'
            cdate = (comp.get('public_at') or '')[:10]
            lines.append(f"<b>Historical analogue</b> — {html.escape(complete_sentences(ctitle, 90).rstrip('.'))} ({cdate}): {outcome['excess_return_pp']:+.2f} pp 5d excess")
            break

    # Timestamps & information age (strictly earliest known public disclosure; NEVER reset by duplicates!)
    if event.get('publication_basis') == 'official_date_only_conservative_bound':
        pub_ts = None
        pub_s = 'time unavailable'
        age_s = ''
    else:
        pub_ts = event.get('earliest_published_at') or event.get('original_published_at') or event.get('published_at')
        pub_s = fmt_ist_short(pub_ts) if pub_ts else 'Time unverified'
        age_s = fmt_age_label(pub_ts, now)
    sent_s = fmt_ist_short(now.isoformat())
    lines.append('')
    lines.append(f"<i>Published {html.escape(pub_s)}" + (f" ({age_s})" if age_s else '') + f" · Sent {html.escape(sent_s)}</i>")

    # Source(s) + Dashboard deep links (retain every exchange source link when combined)
    link_pairs = []
    seen_urls = set()
    for src in (event.get('canonical_sources') or []):
        u = src.get('url')
        if u and u not in seen_urls:
            seen_urls.add(u)
            lbl = f"{(src.get('provider') or 'Exchange').upper()} filing"
            link_pairs.append((lbl, u))
    if event.get('url') and event['url'] not in seen_urls:
        link_pairs.append(('Official filing' if event.get('source_authority') != 'publisher_report' else 'Source report', event['url']))
    if issuer.get('company_key'):
        link_pairs.append(('Company analysis', dashboard_link(f"companies/{issuer['company_key']}")))
    elif ticker:
        link_pairs.append(('Company analysis', dashboard_link(f'companies/{ticker}')))
    else:
        link_pairs.append(('Live research', dashboard_link('live')))
    link_bar = _safe_links(link_pairs[:4])
    if link_bar:
        lines.append(link_bar)
    return _enforce_telegram_limit('\n'.join(lines))


def render_special_notification(notification_type: str, *, title: str, subject: str, body: str,
                                facts: list[str] | None = None, watch_next: str | None = None,
                                dashboard_fragment: str = 'operations', source_url: str | None = None,
                                scheduled_at: str | None = None,
                                now: datetime | None = None) -> str:
    """Render specialized notification types cleanly (~60-100 words), computing scheduled countdowns dynamically."""
    if notification_type not in NOTIFICATION_TYPES:
        raise ValueError(f'Unknown notification type: {notification_type}')
    now = now or datetime.now(timezone.utc)
    if scheduled_at and notification_type == 'scheduled_reminder':
        sched_dt = datetime.fromisoformat(scheduled_at.replace('Z', '+00:00')).astimezone(timezone.utc)
        delta_s = (sched_dt - now).total_seconds()
        if delta_s < 0:
            raise ValueError('Scheduled reminder timestamp is already in the past')
        hours = delta_s / 3600.0
        countdown = f'{hours:.1f}h' if hours < 48 else f'{hours/24.0:.1f}d'
        title = f'{title} (in {countdown} · {fmt_ist_short(sched_dt.isoformat())})'
    icons = {
        'breaking_development': '🚨',
        'investigated_intelligence': '🔎',
        'forecast_revision': '🌦️',
        'scheduled_reminder': '⏰',
        'market_reaction': '📊',
        'thesis_invalidation': '⚠️',
        'follow_up_assessment': '🧾',
        'operational_failure': '🛠️',
    }
    icon = icons[notification_type]
    lines = [
        f'{icon} <b>{html.escape(subject.upper())} · {html.escape(title)}</b>',
        html.escape(complete_sentences(body, 220)),
    ]
    if facts:
        lines.append('')
        for f in facts[:3]:
            lines.append(f'• {html.escape(complete_sentences(f, 140))}')
    if watch_next:
        lines.append(f'👀 <b>Next:</b> {html.escape(complete_sentences(watch_next, 140))}')
    lines.append('')
    lines.append(f'<i>{html.escape(notification_type.replace("_", " ").capitalize())} · {html.escape(fmt_ist_short(now.isoformat()))}</i>')
    pairs = [('Dashboard', dashboard_link(dashboard_fragment))]
    if source_url:
        pairs.append(('Source', source_url))
    lines.append(_safe_links(pairs))
    return _enforce_telegram_limit('\n'.join(lines))


def repair_company_header(payload,event=None):
    """Resolve numeric BSE headers from verified issuer evidence, without guessing names."""
    value=dict(payload)
    event=event or {}
    identities=[(payload.get('importance') or {}).get('issuer') or {},event.get('security_identity') or {}]
    try:
        from .product import resolve_identity
        resolved=resolve_identity(event) if event else None
        if resolved:identities.insert(0,resolved)
    except (ValueError,OSError):
        pass
    verified={'official_security_directory','official_bse_index_identity_without_directory_match','exact_research_universe'}
    header=re.search(r'<b>(?:BSE[: ]*)?(\d{5,8})(?=\s*[\u00b7|])',value.get('text',''))
    if not header:return value
    for issuer in identities:
        name=issuer.get('name') or ''
        if issuer.get('status') not in verified or not name or name.isdecimal():
            continue
        label=short_company_name(name,issuer.get('ticker'))
        pattern=r'(<b>)(?:BSE[: ]*)?'+re.escape(header[1])+r'(?=\s*[\u00b7|])'
        value['text']=re.sub(pattern,lambda m:m[1]+html.escape(label),value.get('text',''),count=1)
        break
    return value
