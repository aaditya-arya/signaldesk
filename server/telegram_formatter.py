"""Mobile-first Telegram presentation renderer for SignalDesk.

Global equity format:
  1. First line: {badge} <b>{Company Name} | {Meaningful Event Headline}</b>
  2. Second line: 📅 {29 Dec · 3:56 PM IST} (earliest verified public disclosure timestamp)
  3. One short sentence explaining exactly what happened (never repeating the headline).
  4. Key numerical facts on individual lines (omitting unavailable optional fields).
  5. Additional context only when genuinely informative (specific material risks / contradictions).
  6. Official source and company analysis links at bottom.

Natural Gas weather preserves the existing multi-model layout with delivery timestamps
and redundant unavailable text removed.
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
    'order_win': 'Order Win',
    'order_cancellation': 'Order Cancelled',
    'contract_development': 'Contract Update',
    'acquisition_disclosure': 'Acquisition',
    'earnings_update': 'Financial Results',
    'financial_results': 'Financial Results',
    'inter_corporate_loan': 'Inter-Corporate Loan',
    'operational_restriction': 'Regulatory Restriction',
    'insolvency_or_debt_event': 'Insolvency / Debt Update',
    'business_closure_restructuring': 'Business Discontinuation',
    'capital_return_consideration': 'Capital Return',
    'capital_allocation': 'Buyback / Delisting',
    'commercial_production': 'Commercial Production Commenced',
    'capacity_expansion': 'Capacity Expansion',
    'concession_acquisition': 'Concession Award (Capital Outflow)',
    'tribunal_litigation_update': 'NCLT Proceeding Disclosed',
    'proposed_promoter_sale_mps': 'Proposed Promoter MPS Sale',
    'governance_exit': 'Leadership / Auditor Exit',
    'insider_transaction': 'Insider Share Transaction',
    'sast_shareholding': 'Substantial Shareholding Change',
    'promoter_pledge': 'Promoter Share Pledge',
    'monetary_policy_change': 'RBI Policy Update',
    'indirect_economic_catalyst': 'Sector / Policy Update',
    'funding_cost_change': 'Funding Cost Update',
    'material_corporate_development': 'Corporate Update',
}

# Generic boilerplate risks & filler sentences that add no event-specific information
_GENERIC_RISK_PATTERNS = (
    re.compile(r'execution\s+timeline,\s+margins\s+and\s+working[- ]capital\s+terms\s+are\s+not\s+yet\s+established', re.I),
    re.compile(r'contract\s+profitability,\s+execution\s+timing\s+and\s+payment\s+terms\s+may\s+limit', re.I),
    re.compile(r'statutory\s+sebi\s+(?:pit|sast)\s+disclosure\s+of\s+a\s+(?:legal\s+transaction|shareholding\s+change)', re.I),
    re.compile(r'capacity\s+utilization\s+ramp[- ]up,\s+margins\s+and\s+demand\s+realization\s+remain\s+to\s+be\s+seen', re.I),
    re.compile(r'resolution\s+plan\s+terms,\s+stay\s+orders\s+and\s+creditor\s+recovery\s+outcomes\s+remain\s+uncertain', re.I),
    re.compile(r'transition\s+plan,\s+stated\s+resignation\s+reason\s+and\s+financial\s+impact\s+require\s+detailed\s+inspection', re.I),
    re.compile(r'integration\s+execution,\s+valuation\s+multiple,\s+funding\s+structure\s+and\s+target\s+profitability\s+remain\s+to\s+be\s+evaluated', re.I),
    re.compile(r'exact\s+revenue\s+exposure,\s+remediation\s+timeline\s+and\s+appeal\s+status\s+require\s+follow[- ]up\s+review', re.I),
    re.compile(r'offer\s+price,\s+acceptance\s+ratio\s+and\s+regulatory/shareholder\s+approvals\s+remain\s+key\s+variables', re.I),
    re.compile(r'one[- ]off\s+items,\s+margins,\s+cash\s+flows\s+and\s+forward\s+guidance\s+require\s+full\s+statement\s+inspection', re.I),
    re.compile(r'financial\s+significance\s+relative\s+to\s+cash\s+balance\s+and\s+annual\s+revenue\s+requires\s+verified', re.I),
    re.compile(r'savings,\s+exit\s+costs\s+and\s+lost\s+revenue\s+have\s+not\s+yet\s+been\s+quantified', re.I),
    re.compile(r'not\s+a\s+(?:market|price)\s+prediction', re.I),
    re.compile(r'factual\s+(?:corporate\s+)?disclosure\s+verified\s+locally', re.I),
    re.compile(r'preliminary\s+factual\s+notice', re.I),
    re.compile(r'annual\s+revenue\s*/\s*cash\s+balance\s+denominator\s+unavailable', re.I),
    re.compile(r'under\s+review', re.I),
)


def dashboard_base_url() -> str:
    return (os.getenv('SIGNALDESK_DASHBOARD_URL') or DEFAULT_DASHBOARD_URL).rstrip('/')


def dashboard_link(fragment: str) -> str:
    base = dashboard_base_url()
    frag = fragment.lstrip('#')
    return f'{base}/#{frag}'


def fmt_ist_compact(iso_ts: str | None) -> str | None:
    """Format timestamp as '29 Dec · 3:56 PM IST' (mobile-first, no year clutter)."""
    if not iso_ts:
        return None
    try:
        dt = datetime.fromisoformat(iso_ts.replace('Z', '+00:00')).astimezone(IST)
        day = str(dt.day)
        hour = dt.strftime('%I').lstrip('0') or '12'
        return f"{day} {dt.strftime('%b')} · {hour}:{dt.strftime('%M %p')} IST"
    except (TypeError, ValueError):
        return None


def fmt_ist_short(iso_ts: str | None) -> str:
    if not iso_ts:
        return ''
    try:
        dt = datetime.fromisoformat(iso_ts.replace('Z', '+00:00')).astimezone(IST)
        return dt.strftime('%d %b %Y · %I:%M %p IST').lstrip('0').replace(' 0', ' ')
    except (TypeError, ValueError):
        return ''


def fmt_date_short(iso_or_date: str | None) -> str | None:
    if not iso_or_date:
        return None
    try:
        raw = str(iso_or_date).strip()
        if len(raw) == 10:
            dt = datetime.strptime(raw, '%Y-%m-%d')
        else:
            dt = datetime.fromisoformat(raw.replace('Z', '+00:00')).astimezone(IST)
        return f"{dt.day} {dt.strftime('%b %Y')}"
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


def fmt_inr_amount(value_inr: float) -> str:
    if value_inr >= 1e7:
        return f'₹{value_inr / 1e7:,.2f} Cr'
    if value_inr >= 1e5:
        return f'₹{value_inr / 1e5:,.2f} lakh'
    return f'₹{value_inr:,.0f}'


def fmt_cr_amount(value_cr: float) -> str:
    if abs(value_cr - round(value_cr)) < 0.005:
        return f'₹{value_cr:,.0f} Cr'
    return f'₹{value_cr:,.2f} Cr'


def safe_badge(direction: str | None, *, evidence_adequate: bool = True, severe_divergence: bool = False) -> str:
    """Never show a green bullish badge when evidence quality is inadequate or models strongly disagree."""
    if severe_divergence or not evidence_adequate:
        return '🟡'
    if direction in ('positive', 'potentially_positive'):
        return '🟢'
    if direction in ('negative', 'potentially_negative'):
        return '🔴'
    if direction == 'mixed':
        return '🟡'
    return '⚪'


def short_company_name(name: str, ticker: str | None = None) -> str:
    """Strip legal boilerplate ('Limited', 'Private Limited') and title-case ALL-CAPS names."""
    raw = str(name or '')
    # Strip trailing BSE scrip code "(537392)"
    raw = re.sub(r'\s*\(\d{5,7}\)\s*$', '', raw).strip()
    cleaned = re.sub(r'\b(?:private\s+limited|corporation\s+limited|india\s+limited|limited|limite|limit|limi|ltd\.?|lt\.?)\b', '', raw, flags=re.I)
    # Strip truncated single-letter/partial BSE 30-char registry suffix like "INTERARCH BUILDING SOLUTIONS L" or "Systems Lim"
    cleaned = re.sub(r'\s+(?:Lim|Li|L)$', '', cleaned, flags=re.I)
    cleaned = ' '.join(cleaned.split()).strip(' -·,.')
    if not cleaned:
        return ticker or raw or 'Company'
    # Convert ALL-CAPS exchange registry names cleanly while preserving short acronyms (SPML, UTL, KCP, IDBI)
    if cleaned.isupper() and len(cleaned) > 6:
        acronyms = {'SPML', 'UTL', 'KCP', 'IDBI', 'NCLT', 'BHEL', 'NTPC', 'ONGC', 'GAIL', 'BPCL', 'HPCL', 'IOCL', 'RVNL', 'IRCON', 'NBCC', 'KEC', 'KPIL', 'NCC', 'PNC', 'PNCINFRA', 'REIT', 'IT', 'EPC', 'SEBI'}
        words = []
        for i, w in enumerate(cleaned.split()):
            if w in acronyms or (len(w) <= 3 and w.isalpha() and w not in ('OF', 'AND', 'THE', 'FOR', 'AIR', 'OIL', 'GAS')):
                words.append(w)
            elif w in ('OF', 'AND', 'THE', 'FOR') and i > 0:
                words.append(w.lower())
            else:
                words.append(w.capitalize())
        cleaned = ' '.join(words)
    return cleaned


def _clean_prose(text: str) -> str:
    """Strip raw XBRL tags, regulatory boilerplate, and internal processing jargon from display text."""
    if not text:
        return ''
    s = str(text)
    s = re.sub(r'\b[A-Z][A-Za-z0-9]{10,}\s*\[contextRef=[^\]]+\]\s*:?\s*[^\s]*', '', s)
    s = re.sub(r'\[contextRef=[^\]]+\]', '', s)
    s = re.sub(r'\s*\(source_id\s*:\s*[^)]+\)', '', s, flags=re.I)
    s = re.sub(r'\s*Factual\s+(?:corporate\s+)?disclosure\s+verified\s+locally;?\s*(?:not\s+a\s+(?:market|price)\s+prediction(?:\s+or\s+earnings\s+forecast)?)?\.?', '', s, flags=re.I)
    s = re.sub(r'\s*Preliminary\s+factual\s+notice\.?', '', s, flags=re.I)
    s = re.sub(r'\s*Not\s+a\s+(?:market|price)\s+prediction\.?', '', s, flags=re.I)
    s = re.sub(r'\b(?:pursuant\s+to|in\s+terms\s+of|under)\s+regulation\s+(?:30|7\s*\(\s*2\s*\)|29\s*\(\s*[12]\s*\)|31\s*\(\s*[12]\s*\))[^.,;]{0,90}(?:2011|2015)[, ]*', '', s, flags=re.I)
    s = re.sub(r'\s+', ' ', s).strip(' ;,-')
    return s


def _is_generic_risk(text: str) -> bool:
    if not text or not text.strip():
        return True
    return any(p.search(text) for p in _GENERIC_RISK_PATTERNS)


def _repeats_headline(sentence: str, company: str, headline: str) -> bool:
    """Return True if sentence adds no information beyond the company + headline."""
    def toks(val: str) -> set[str]:
        stop = {'the', 'and', 'for', 'with', 'from', 'that', 'this', 'has', 'have', 'was', 'were',
                'company', 'limited', 'ltd', 'worth', 'confirmed', 'disclosed', 'received', 'reported',
                'official', 'filing', 'disclosure', 'statutory', 'sebi', 'pit', 'sast', 'inr', 'cr', 'crore'}
        return {w for w in re.findall(r'[a-z0-9]{2,}', val.lower()) if w not in stop}
    s_t = toks(sentence)
    h_t = toks(f'{company} {headline}')
    if not s_t:
        return True
    if len(s_t - h_t) == 0:
        return True
    return len(s_t) >= 4 and (len(s_t & h_t) / len(s_t)) >= 0.70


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


def _iso_date_ist(iso_ts: str | None) -> str | None:
    if not iso_ts:
        return None
    try:
        raw = str(iso_ts).strip()
        if len(raw) == 10:
            return raw
        return datetime.fromisoformat(raw.replace('Z', '+00:00')).astimezone(IST).date().isoformat()
    except (TypeError, ValueError):
        return None


def render_commodity_alert(item: dict, *, outlook: dict | None = None, mcx_quote: dict | None = None,
                           now: datetime | None = None, ai_investigation: dict | None = None) -> str:
    """Render mobile-first Telegram message for Weather, EIA Storage/Crude, Macro, News, or Scheduled Catalyst.

    Natural Gas weather preserves the existing layout, removing only delivery timestamps and redundant text.
    """
    now = now or datetime.now(timezone.utc)
    asset = item.get('asset', 'natural_gas')
    asset_hdr = ASSET_HEADERS.get(asset, asset.upper().replace('_', ' '))
    family = item.get('family') or ''
    cat = item.get('alert_category') or 'evolving_fundamental'
    direction = item.get('direction') or 'uncertain'
    links = item.get('links') or []
    dash_url = dashboard_link(f'commodities?asset={asset}')

    # 1. WEATHER FORECAST REVISION — preserve existing layout, strip delivery timestamp & redundant text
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

        if opp_dir:
            why_line = 'GFS and ECMWF moved in opposite directions; directional conviction awaits alignment.'
        elif severe_div:
            temperature_shift = ('colder' if item.get('magnitude', 0) > 0 else 'warmer') if metric == 'HDD' else ('hotter' if item.get('magnitude', 0) > 0 else 'cooler')
            why_line = f"Both models shifted {temperature_shift} for {span or 'the window'}, but disagree by {agreement.get('absolute_spread_pct', 0):.0f}% on intensity."
        elif direction == 'potentially_positive':
            why_line = f"Colder revision raises US heating demand for {span or 'the forecast window'}."
        elif direction == 'potentially_negative':
            why_line = f"Warmer revision lowers US heating demand for {span or 'the forecast window'}."
        else:
            why_line = f"US heating demand shifted for {span or 'the forecast window'}."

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
                f"{flag} <b>{m_lbl}</b> {m['previous']:.1f} → {m['latest']:.1f} {metric} ({arrow}{abs(m['change']):.1f}{pct_s}{norm_gap}){html.escape(init_s)}"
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
        if caveats:
            joined = '; '.join(caveats)
            lines.append('')
            lines.append('⚠️ ' + html.escape(joined[0].upper() + joined[1:] + '.'))

        if mcx_quote and mcx_quote.get('is_live') and mcx_quote.get('last_price'):
            px_str = f"MCX {mcx_quote['symbol']} ₹{mcx_quote['last_price']:,.2f} ({mcx_quote['change_pct']:+.2f}%)"
            lines.append(f'<b>Price</b> — {html.escape(px_str)}')

        link_pairs = [('Full analysis', dash_url)]
        for idx, u in enumerate(links[:2], 1):
            link_pairs.append((f'Model {idx}', u))
        link_bar = _safe_links(link_pairs)
        if link_bar:
            lines.append('')
            lines.append(link_bar)
        return _enforce_telegram_limit('\n'.join(lines))

    # 2. EIA STORAGE / CRUDE INVENTORY RELEASE
    if family in ('storage', 'inventory') or str(item.get('key', '')).startswith(('storage:', 'inventory:')):
        comp = item.get('comparisons') or {}
        is_gas = asset == 'natural_gas'
        title_tag = 'EIA Storage' if is_gas else 'EIA Crude Oil'
        pub_s = fmt_ist_compact(item.get('as_of'))
        lines = [f'⚡ <b>{asset_hdr} | {title_tag}</b>']
        if pub_s:
            lines.append(f'📅 {html.escape(pub_s)}')
        lines.append('')
        if is_gas:
            act = comp.get('absolute_change_bcf')
            seas_dev = comp.get('seasonal_deviation_bcf')
            surp = comp.get('consensus_surprise_bcf')
            surplus = comp.get('stock_surplus_bcf')
            if act is not None:
                verb = 'Withdrawal' if act < 0 else 'Injection'
                lines.append(f'{verb}: <b>{abs(act):g} Bcf</b> ({act:+g} Bcf)')
            if surp is not None:
                exp_v = act - surp if act is not None else None
                if exp_v is not None:
                    lines.append(f'Expected: <b>{abs(exp_v):g} Bcf</b>')
                e_icon = '🟢' if surp < 0 else ('🔴' if surp > 0 else '⚪')
                e_txt = 'tighter than expected' if surp < 0 else ('looser than expected' if surp > 0 else 'in line with expectations')
                lines.append(f'{e_icon} <b>{abs(surp):g} Bcf</b> {e_txt}')
            if seas_dev is not None and act is not None:
                seas_v = act - seas_dev
                s_icon = '🟢' if seas_dev < 0 else ('🔴' if seas_dev > 0 else '⚪')
                s_txt = 'tighter than seasonal' if seas_dev < 0 else ('looser than seasonal' if seas_dev > 0 else 'matching seasonal')
                lines.append(f'Seasonal: {abs(seas_v):g} Bcf · {s_icon} <b>{abs(seas_dev):g} Bcf</b> {s_txt}')
            if surplus is not None:
                lines.append(f'Storage vs 5Y avg: <b>{surplus:+,} Bcf</b>')
        else:
            act = comp.get('absolute_change_million_bbl')
            seas_dev = comp.get('seasonal_deviation_million_bbl')
            surp = comp.get('consensus_surprise_million_bbl')
            if act is not None:
                verb = 'Draw' if act < 0 else 'Build'
                lines.append(f'Commercial crude: <b>{verb} {abs(act):.2f}M bbl</b> ({act:+.2f}M)')
            if surp is not None:
                e_icon = '🟢' if surp < 0 else '🔴'
                lines.append(f'{e_icon} <b>{abs(surp):.2f}M</b> {"tighter" if surp < 0 else "looser"} than consensus')
            if seas_dev is not None:
                s_icon = '🟢' if seas_dev < 0 else '🔴'
                lines.append(f'{s_icon} <b>{abs(seas_dev):.2f}M</b> {"tighter" if seas_dev < 0 else "looser"} than 5Y seasonal')
        why_clean = _clean_prose(item.get('why') or item.get('facts') or '')
        if why_clean:
            lines.append('')
            lines.append(html.escape(complete_sentences(why_clean, 220)))
        if mcx_quote and mcx_quote.get('is_live') and mcx_quote.get('last_price'):
            px_str = f"MCX {mcx_quote['symbol']} ₹{mcx_quote['last_price']:,.2f} ({mcx_quote['change_pct']:+.2f}%)"
            lines.append(f'💹 {html.escape(px_str)}')
        link_pairs = []
        if links:
            link_pairs.append(('Official EIA', links[0]))
        link_pairs.append(('Commodity analysis', dash_url))
        lines.append('')
        lines.append(_safe_links(link_pairs))
        return _enforce_telegram_limit('\n'.join(lines))

    # 3. SCHEDULED EVENT REMINDER
    if cat == 'upcoming_catalyst' or family == 'upcoming_catalyst':
        lines = [
            f'⏰ <b>{asset_hdr} | Upcoming Catalyst</b>',
            html.escape(complete_sentences(item.get('title', 'Scheduled release'), 140)),
        ]
        facts_s = _clean_prose(item.get('facts', ''))
        if facts_s:
            lines.append('')
            lines.append(html.escape(complete_sentences(facts_s, 240)))
        link_pairs = []
        if links:
            link_pairs.append(('Official schedule', links[0]))
        link_pairs.append(('Commodity analysis', dash_url))
        lines.append('')
        lines.append(_safe_links(link_pairs))
        return _enforce_telegram_limit('\n'.join(lines))

    # 4. GENERAL COMMODITY CATALYST (Macro, Geopolitical, LNG, Gold/Silver)
    ev_adequate = item.get('evidence_confidence') not in ('secondary_market_report', 'open_status_unconfirmed', 'under_verification_model_divergence')
    badge = safe_badge(direction, evidence_adequate=ev_adequate)
    title_s = complete_sentences(item.get('title', 'Update'), 110).rstrip('.')
    lines = [f'{badge} <b>{asset_hdr} | {html.escape(title_s)}</b>']
    pub_s = fmt_ist_compact(item.get('as_of'))
    if pub_s:
        lines.append(f'📅 {html.escape(pub_s)}')
    elif item.get('observation_date'):
        obs_d = fmt_date_short(item['observation_date'])
        if obs_d:
            lines.append(f'📅 {html.escape(obs_d)}')
    facts_s = _clean_prose(item.get('facts', ''))
    if facts_s:
        lines.append('')
        lines.append(html.escape(complete_sentences(facts_s, 240)))
    why_s = _clean_prose(item.get('why', ''))
    if why_s and not _repeats_headline(why_s, asset_hdr, title_s) and why_s.lower() != facts_s.lower():
        lines.append(html.escape(complete_sentences(why_s, 200)))
    risks = [r for r in dict.fromkeys((item.get('opposing_factors') or []) + ([item['gaps']] if item.get('gaps') else [])) if not _is_generic_risk(r)]
    if risks:
        lines.append('')
        lines.append(f"⚠️ {html.escape(complete_sentences(risks[0], 180))}")
    if (ai_investigation and ai_investigation.get('ai_used')
            and (ai_investigation.get('investigation') or {}).get('mechanism')
            and not ai_investigation['investigation'].get('abstain')
            and ai_investigation.get('critique_status') in ('reviewed', 'not_required')):
        reviewed = ai_investigation['investigation']
        lines.append(html.escape(complete_sentences(reviewed['mechanism'], 190)))
    link_pairs = []
    if links:
        link_pairs.append(('Official source', links[0]))
    link_pairs.append(('Commodity analysis', dash_url))
    lines.append('')
    lines.append(_safe_links(link_pairs))
    return _enforce_telegram_limit('\n'.join(lines))


def _equity_headline(ev_type: str, assessment: dict, fact: dict | None, loans: list[dict]) -> str:
    order = (fact or {}).get('order_value_cr')
    foreign_amt = (fact or {}).get('foreign_order_amount')
    insider = assessment.get('insider_details') or {}

    if ev_type == 'insider_transaction':
        act = insider.get('action') or (fact or {}).get('transaction_action') or ''
        role = (insider.get('person_role') or (fact or {}).get('person_role') or '').lower()
        who_tag = 'CFO' if 'cfo' in role or 'chief financial' in role else (
            'CEO' if 'ceo' in role or 'chief executive' in role else (
                'Promoter' if 'promoter' in role else (
                    'MD' if 'managing director' in role else (
                        'Director' if 'director' in role else 'Insider'
                    )
                )
            )
        )
        if act == 'acquisition':
            return f'{who_tag} Open-Market Purchase' if insider.get('mode') == 'open_market' else f'{who_tag} Share Purchase'
        if act == 'disposal':
            return f'{who_tag} Open-Market Sale' if insider.get('mode') == 'open_market' else f'{who_tag} Share Sale'
        return f'{who_tag} Share Transaction'

    if ev_type == 'sast_shareholding':
        act = insider.get('action') or (fact or {}).get('transaction_action') or ''
        role = (insider.get('person_role') or (fact or {}).get('person_role') or '').lower()
        who_tag = 'Promoter' if ('promoter' in role or (fact or {}).get('is_promoter')) else 'Major Shareholder'
        if act == 'acquisition':
            return f'{who_tag} Stake Acquisition'
        if act == 'disposal':
            return f'{who_tag} Stake Sale'
        return 'Substantial Shareholding Change'

    if ev_type == 'promoter_pledge':
        act = insider.get('action') or (fact or {}).get('transaction_action') or ''
        if act == 'pledge_invocation':
            return 'Promoter Pledge Invoked'
        if act == 'pledge_release':
            return 'Promoter Pledge Released'
        return 'Promoter Shares Pledged'

    if loans:
        total_cr = sum(a['amount_cr'] for a in loans if a.get('amount_cr'))
        if len(loans) > 1 and total_cr:
            return f'{fmt_cr_amount(total_cr)} Inter-Corporate Loans'
        if total_cr:
            sec = loans[0].get('security', '')
            sec_s = f'{sec.capitalize()} ' if sec in ('unsecured', 'secured') else ''
            return f'{fmt_cr_amount(total_cr)} {sec_s}Loan'
        return 'Inter-Corporate Loan'

    if ev_type == 'concession_acquisition':
        cd = assessment.get('concession_details') or {}
        out_cr = cd.get('outflow_value_cr') or (fact or {}).get('outflow_value_cr')
        payable_to = cd.get('payable_to') or (fact or {}).get('counterparty') or 'NHAI'
        lbl = f'{fmt_cr_amount(out_cr)} ' if out_cr else ''
        return f'{lbl}{payable_to} TOT Concession' if 'nhai' in str(payable_to).lower() or 'tot' in str((fact or {}).get('summary') or '').lower() else f'{lbl}Concession Award'

    if ev_type == 'capacity_expansion':
        cap = assessment.get('capacity_change') or (fact or {}).get('capacity_change') or {}
        if cap.get('before') is not None and cap.get('after') is not None:
            return f"Capacity Expanded ({cap['before']:g} → {cap['after']:g} {cap.get('unit','')})"
        if cap.get('added') is not None:
            return f"{cap['added']:g} {cap.get('unit','')} Capacity Commissioned"
        return 'Capacity Expansion Commissioned'

    if ev_type in ('tribunal_litigation_update', 'tribunal_litigation'):
        return 'NCLT Proceeding Disclosed'

    if ev_type == 'proposed_promoter_sale_mps':
        return 'Proposed Promoter MPS Sale'

    if ev_type in ('order_win', 'order_cancellation'):
        suffix = 'Order Win' if ev_type == 'order_win' else 'Order Cancelled'
        if assessment.get('jv_share_undisclosed') and ev_type == 'order_win':
            suffix = 'JV Order LoA'
        per_yr = '/yr' if (fact or {}).get('is_annual_recurring') else ''
        if per_yr and ev_type == 'order_win':
            suffix = 'Annual Tariff Contract'
        if order:
            return f'{fmt_cr_amount(order)}{per_yr} {suffix}'
        if foreign_amt and foreign_amt.get('raw'):
            return f"{foreign_amt['raw']}{per_yr} {suffix}"
        return suffix

    if ev_type == 'acquisition_disclosure':
        deal_cr = (fact or {}).get('deal_value_cr')
        if deal_cr:
            return f'{fmt_cr_amount(deal_cr)} Acquisition'
        return 'Acquisition Update'

    if ev_type == 'insolvency_or_debt_event':
        wh = (assessment.get('what_happened') or '').lower()
        if ('nclt' in wh or 'national company law tribunal' in wh) and ('property' in wh or 'application' in wh):
            return 'NCLT Proceeding Disclosed'
        if 'cirp' in wh or 'insolvency' in wh:
            return 'Insolvency Proceedings'
        if 'default' in wh:
            return 'Debt Payment Default'
        return 'Insolvency / Debt Update'

    if ev_type == 'material_corporate_development':
        wh = (assessment.get('what_happened') or '').lower()
        if 'inter-corporate loan' in wh or 'loan agreement' in wh:
            return 'Inter-Corporate Loan'
        if 'solar' in wh and ('plant' in wh or 'commission' in wh or 'power' in wh):
            return 'Solar Power Project Update'
        if 'acquisit' in wh:
            return 'Acquisition Update'
        if 'capacity' in wh or 'plant' in wh:
            return 'Capacity / Plant Update'

    return EVENT_TYPE_SHORT_LABELS.get(ev_type, ev_type.replace('_', ' ').title())


def render_equity_alert(event: dict, assessment: dict, fact: dict | None = None,
                        analysis: dict | None = None, *, now: datetime | None = None,
                        notification_type: str = 'investigated_intelligence') -> str:
    """Render concise, mobile-first Telegram HTML equity alert.

    Strict structure:
      1. {badge} <b>{Company Name} | {Meaningful Headline}</b>
      2. 📅 {29 Dec · 3:56 PM IST} (earliest verified public disclosure timestamp)
      3. One short sentence explaining what happened (never repeating headline).
      4. Key numerical facts on individual lines (omitting unavailable optional fields).
      5. Additional context only when genuinely informative (specific risks / contradictions).
      6. Official source and company analysis links at bottom.
    """
    filing = assessment.get('filing')
    if filing:
        from html import escape as escape_text
        from .notification_time import filing_publication_line
        name = (assessment.get('issuer') or {}).get('name') or event.get('title') or ''
        source = filing.get('source_url') or event.get('url') or ''
        link = _safe_links([('Exchange filing', source)]) if source.startswith('https://') else ''
        return '\n'.join(filter(None, [f'<b>{escape_text(name)}</b>', escape_text(filing['summary']),
            escape_text(filing['missing']), filing_publication_line(event), link]))
    issuer = assessment.get('issuer') or {}
    ticker = issuer.get('ticker') or ''
    raw_name = issuer.get('name') or event.get('title') or ticker or 'Company'
    company_name = short_company_name(raw_name, ticker)
    if ticker and ticker.isdecimal() and issuer.get('status') not in (
        'official_security_directory', 'official_bse_index_identity_without_directory_match', 'exact_research_universe'
    ):
        company_name = ticker

    direction = assessment.get('direction') or 'uncertain'
    ev_type = assessment.get('event_type') or 'corporate_filing'
    fc = assessment.get('financial_context') or {}
    mat = assessment.get('financial_materiality') or 'undetermined'
    loans = assessment.get('loan_agreements') or []
    contradictions = assessment.get('filing_contradictions') or []

    ev_adequate = bool(
        assessment.get('evidence_quality') != 'official_source_incomplete_text'
        and direction in ('potentially_positive', 'potentially_negative', 'mixed')
        and not (loans and (mat == 'undetermined' or not fc.get('annual_revenue_cr')))
        and not contradictions
    )
    badge = safe_badge(direction, evidence_adequate=ev_adequate)
    headline = _equity_headline(ev_type, assessment, fact, loans)

    # 1. Header line: Company name | Meaningful event headline
    lines = [f'{badge} <b>{html.escape(company_name)} | {html.escape(headline)}</b>']

    # 2. Second line: earliest verified public disclosure timestamp (NO Sent time, NO relative "2m ago")
    pub_ts = None
    if event.get('publication_basis') != 'official_date_only_conservative_bound':
        pub_ts = event.get('earliest_published_at') or event.get('original_published_at') or event.get('published_at')
    pub_compact = fmt_ist_compact(pub_ts)
    if pub_compact:
        lines.append(f'📅 {html.escape(pub_compact)}')

    # 3. One short sentence explaining what happened (never repeat the headline verbatim)
    order = (fact or {}).get('order_value_cr')
    foreign_amt = (fact or {}).get('foreign_order_amount')
    insider = assessment.get('insider_details') or {}
    is_shareholding = ev_type in ('insider_transaction', 'sast_shareholding', 'promoter_pledge')

    summary = ''
    if is_shareholding:
        person = insider.get('person_name') or (fact or {}).get('person_name')
        role = insider.get('person_role') or (fact or {}).get('person_role')
        act = insider.get('action') or (fact or {}).get('transaction_action') or ''
        mode = insider.get('mode') or (fact or {}).get('transaction_mode') or 'unspecified'
        shares = insider.get('shares') or (fact or {}).get('shares')
        who_s = f'{person} ({role})' if (person and role) else (person or role or 'A company insider')
        verb_map = {
            'acquisition': 'acquired',
            'disposal': 'sold',
            'pledge_creation': 'pledged',
            'pledge_release': 'released a pledge on',
            'pledge_invocation': 'had a pledge invoked on',
        }
        verb = verb_map.get(act, 'reported a transaction in')
        qty_s = f'{shares:,} shares' if shares else 'equity shares'
        via_s = ' in the open market' if mode == 'open_market' else ''
        summary = f'{who_s} {verb} {qty_s} of {company_name}{via_s}.'
    elif ev_type == 'proposed_promoter_sale_mps':
        mps = ((fact or {}).get('event_frame') or {}).get('mps_sale_semantics') or {}
        person = insider.get('person_name') or (fact or {}).get('person_name') or mps.get('seller') or 'Promoter'
        shares = insider.get('shares') or (fact or {}).get('shares') or mps.get('proposed_shares_up_to')
        pct_eq = insider.get('pct_change') if insider.get('pct_change') is not None else (
            (fact or {}).get('pct_change') if (fact or {}).get('pct_change') is not None else mps.get('proposed_pct_of_equity')
        )
        qty_s = f'up to {shares:,} shares' if shares else 'equity shares'
        pct_s = f' (~{pct_eq:.2f}% equity)' if pct_eq is not None else ''
        summary = f'{person} proposed selling {qty_s}{pct_s} in the open market to meet the 25% minimum public shareholding requirement.'
    elif ev_type in ('tribunal_litigation_update', 'tribunal_litigation'):
        raw_wh = _clean_prose(assessment.get('what_happened') or (fact or {}).get('summary') or '')
        summary = complete_sentences(raw_wh, 220) if raw_wh else 'Disclosed an ongoing non-insolvency tribunal proceeding.'
    elif ev_type == 'concession_acquisition':
        summary = complete_sentences(_clean_prose(assessment.get('what_happened') or (fact or {}).get('summary') or ''), 210)
    elif ev_type in ('order_win', 'order_cancellation'):
        cp = (fact or {}).get('counterparty')
        proj = (fact or {}).get('project')
        if ev_type == 'order_win':
            if cp and proj:
                summary = f'Awarded a contract by {cp} for {proj[0].lower() + proj[1:] if len(proj) > 1 and proj[0].isupper() and not proj[:2].isupper() else proj}.'
            elif cp:
                summary = f'Awarded a confirmed contract by {cp}.'
            elif proj:
                summary = f'Secured a confirmed order for {proj[0].lower() + proj[1:] if len(proj) > 1 and proj[0].isupper() and not proj[:2].isupper() else proj}.'
            else:
                raw_wh = _clean_prose(assessment.get('what_happened') or '')
                if raw_wh and not _repeats_headline(raw_wh, company_name, headline):
                    summary = complete_sentences(raw_wh, 190)
        else:
            raw_wh = _clean_prose(assessment.get('what_happened') or '')
            summary = complete_sentences(raw_wh, 190) if raw_wh else f'Disclosed cancellation of a previously awarded contract.'
    else:
        raw_wh = _clean_prose(assessment.get('what_happened') or '')
        if raw_wh and not _repeats_headline(raw_wh, company_name, headline):
            summary = complete_sentences(raw_wh, 210)
        else:
            raw_why = _clean_prose(assessment.get('why_it_matters') or '')
            if raw_why and not _repeats_headline(raw_why, company_name, headline):
                summary = complete_sentences(raw_why, 210)

    if summary:
        lines.append('')
        lines.append(html.escape(complete_sentences(summary, 210)))

    # 4. Key numerical facts on individual lines (bold numbers, omit unavailable optional info)
    fact_lines: list[str] = []
    if is_shareholding:
        person = insider.get('person_name') or (fact or {}).get('person_name')
        role = insider.get('person_role') or (fact or {}).get('person_role')
        act = insider.get('action') or (fact or {}).get('transaction_action') or ''
        mode = insider.get('mode') or (fact or {}).get('transaction_mode') or 'unspecified'
        shares = insider.get('shares') or (fact or {}).get('shares')
        val_inr = insider.get('value_inr') or (fact or {}).get('transaction_value_inr')
        pct_chg = insider.get('pct_change') if insider.get('pct_change') is not None else (fact or {}).get('pct_change')
        pre_pct = insider.get('pre_holding_pct') if insider.get('pre_holding_pct') is not None else (fact or {}).get('pre_holding_pct')
        post_pct = insider.get('post_holding_pct') if insider.get('post_holding_pct') is not None else (fact or {}).get('post_holding_pct')
        tx_date = insider.get('tx_date') or (fact or {}).get('transaction_date')

        party_label = 'Buyer' if act == 'acquisition' else ('Seller' if act == 'disposal' else 'Party')
        if person:
            rel_s = f' ({role})' if role else ''
            fact_lines.append(f'👤 {party_label}: <b>{html.escape(person)}</b>{html.escape(rel_s)}')
        elif role:
            fact_lines.append(f'👤 {party_label}: <b>{html.escape(role)}</b>')
        if shares:
            pct_s = f' (<b>{pct_chg:.2f}%</b> of equity)' if pct_chg else ''
            fact_lines.append(f'📊 Shares: <b>{shares:,}</b>{pct_s}')
        elif pct_chg:
            fact_lines.append(f'📊 Stake transacted: <b>{pct_chg:.2f}%</b> of equity')
        if val_inr:
            fact_lines.append(f'💰 Value: <b>{html.escape(fmt_inr_amount(val_inr))}</b>')
        if mode and mode != 'unspecified':
            fact_lines.append(f'🧭 Method: {html.escape(mode.replace("_", " ").capitalize())}')
        lender = insider.get('lender_name') or (fact or {}).get('lender_name')
        pledge_reason = insider.get('pledge_reason') or (fact or {}).get('pledge_reason')
        pre_enc = insider.get('pre_encumbered_pct') if insider.get('pre_encumbered_pct') is not None else (fact or {}).get('pre_encumbered_pct')
        post_enc = insider.get('post_encumbered_pct') if insider.get('post_encumbered_pct') is not None else (fact or {}).get('post_encumbered_pct')
        if pre_enc is not None and post_enc is not None:
            fact_lines.append(f'🔒 Encumbered: <b>{pre_enc:.2f}% → {post_enc:.2f}%</b>')
        elif pre_pct is not None and post_pct is not None:
            fact_lines.append(f'📈 Holding: <b>{pre_pct:.2f}% → {post_pct:.2f}%</b>')
        elif post_pct is not None:
            fact_lines.append(f'📈 Current holding: <b>{post_pct:.2f}%</b>')
        if lender:
            fact_lines.append(f'🏦 Lender: {html.escape(lender)}')
        if pledge_reason:
            fact_lines.append(f'ℹ️ Reason: {html.escape(pledge_reason)}')
        if tx_date:
            pub_d = _iso_date_ist(pub_ts)
            tx_d = _iso_date_ist(tx_date)
            if tx_d and tx_d != pub_d:
                tx_fmt = fmt_date_short(tx_d)
                if tx_fmt:
                    fact_lines.append(f'🗓️ Trade date: {html.escape(tx_fmt)}')
        hist = insider.get('insider_history') or (fact or {}).get('insider_history') or {}
        if hist.get('repeated_insider_activity'):
            cnt = hist.get('same_person_90d_count', 2)
            tot_sh = hist.get('same_person_90d_shares')
            tot_s = f' ({tot_sh:,} shares total)' if tot_sh else ''
            fact_lines.append(f'🔁 Prior 90d activity: <b>{cnt} filings</b>{html.escape(tot_s)}')

    elif ev_type == 'proposed_promoter_sale_mps':
        mps = ((fact or {}).get('event_frame') or {}).get('mps_sale_semantics') or {}
        seller = insider.get('person_name') or (fact or {}).get('person_name') or mps.get('seller')
        shares = insider.get('shares') or (fact or {}).get('shares') or mps.get('proposed_shares_up_to')
        pct_eq = insider.get('pct_change') if insider.get('pct_change') is not None else (
            (fact or {}).get('pct_change') if (fact or {}).get('pct_change') is not None else mps.get('proposed_pct_of_equity')
        )
        if seller:
            fact_lines.append(f'👤 Seller: <b>{html.escape(seller)}</b> (Promoter)')
        if shares:
            pct_s = f' (~<b>{pct_eq:.2f}%</b> of equity)' if pct_eq is not None else ''
            fact_lines.append(f'📊 Proposed sale: <b>Up to {shares:,} shares</b>{pct_s}')
        elif pct_eq is not None:
            fact_lines.append(f'📊 Proposed sale: <b>~{pct_eq:.2f}%</b> of equity')
        fact_lines.append('🧭 Stage: <b>Proposed</b> (open market)')
        fact_lines.append('📌 Purpose: 25% minimum public shareholding (MPS) compliance')

    elif ev_type in ('tribunal_litigation_update', 'tribunal_litigation'):
        trib = ((fact or {}).get('event_frame') or {}).get('tribunal_context') or {}
        venue = (trib.get('venue') or 'NCLT').upper()
        basis = (fact or {}).get('legal_basis') or trib.get('legal_basis')
        claim_inr = (fact or {}).get('claim_amount_inr') or trib.get('claim_amount_inr')
        notice_rec = (fact or {}).get('notice_received')
        if notice_rec is None:
            notice_rec = trib.get('notice_received')
        fact_lines.append(f'⚖️ Venue: <b>{html.escape(venue)}</b> (non-IBC)')
        if basis:
            fact_lines.append(f'📄 Basis: {html.escape(str(basis))}')
        if claim_inr:
            fact_lines.append(f'💰 Claim/book value: <b>{html.escape(fmt_inr_amount(float(claim_inr)))}</b>')
        if notice_rec is False:
            fact_lines.append('ℹ️ Status: Formal notice/order copy not received')

    elif ev_type == 'concession_acquisition':
        cd = assessment.get('concession_details') or {}
        out_cr = cd.get('outflow_value_cr') or (fact or {}).get('outflow_value_cr')
        payable_to = cd.get('payable_to') or (fact or {}).get('counterparty')
        period = cd.get('concession_period') or (fact or {}).get('concession_period')
        length = cd.get('project_length') or (fact or {}).get('project_length')
        if payable_to:
            fact_lines.append(f'🏛️ Authority: <b>{html.escape(payable_to)}</b>')
        if out_cr:
            fact_lines.append(f'💸 Upfront fee payable: <b>{html.escape(fmt_cr_amount(out_cr))}</b> (capital outflow)')
        if period:
            fact_lines.append(f'⏱️ Concession period: <b>{html.escape(period)}</b>')
        if length:
            fact_lines.append(f'🛣️ Length: <b>{html.escape(length)}</b>')

    elif ev_type in ('capacity_expansion', 'commercial_production'):
        cap = assessment.get('capacity_change') or (fact or {}).get('capacity_change') or {}
        if cap.get('product'):
            fact_lines.append(f"🏭 Product: <b>{html.escape(cap['product'])}</b>")
        if cap.get('location'):
            fact_lines.append(f"📍 Location: {html.escape(cap['location'])}")
        u = cap.get('unit') or ''
        if cap.get('added') is not None:
            fact_lines.append(f"➕ Added: <b>{cap['added']:g} {html.escape(u)}</b>")
        if cap.get('before') is not None and cap.get('after') is not None:
            fact_lines.append(f"📈 Total capacity: <b>{cap['before']:g} {html.escape(u)} → {cap['after']:g} {html.escape(u)}</b>")
        elif cap.get('after') is not None:
            fact_lines.append(f"📈 Total capacity: <b>{cap['after']:g} {html.escape(u)}</b>")
        if cap.get('planned_total') is not None:
            fact_lines.append(f"🎯 Planned total: <b>{cap['planned_total']:g} {html.escape(u)}</b>")

    elif ev_type in ('order_win', 'order_cancellation'):
        cp = (fact or {}).get('counterparty')
        proj = (fact or {}).get('project')
        dur = (fact or {}).get('execution_duration')
        attr = assessment.get('entity_attribution') or (fact or {}).get('entity_attribution') or {}
        is_jv_undisc = bool(assessment.get('jv_share_undisclosed'))
        if cp:
            fact_lines.append(f'🏢 Customer: <b>{html.escape(cp)}</b>')
        if attr.get('jv_or_consortium'):
            jv_label = attr.get('jv_name') or 'Joint venture / consortium'
            share_s = f" ({attr['attributable_share_pct']:g}% share)" if attr.get('attributable_share_pct') is not None else ' (company share undisclosed)'
            fact_lines.append(f'🤝 Entity: <b>{html.escape(jv_label)}</b>{html.escape(share_s)}')
        if proj and (not summary or proj.lower() not in summary.lower()):
            fact_lines.append(f'🏗️ Project: {html.escape(complete_sentences(proj, 120).rstrip("."))}')
        if order:
            per_yr = '/yr' if (fact or {}).get('is_annual_recurring') else ''
            val_lbl = 'Gross JV contract' if is_jv_undisc else ('Annual tariff' if per_yr else 'Order value')
            comps = (fact or {}).get('order_components') or []
            comp_s = f" ({' + '.join(fmt_cr_amount(c) for c in comps)})" if len(comps) >= 2 else ''
            fact_lines.append(f'💰 {val_lbl}: <b>{html.escape(fmt_cr_amount(order))}{per_yr}</b>{html.escape(comp_s)}')
        elif foreign_amt and foreign_amt.get('raw'):
            fact_lines.append(f"💰 Order value: <b>{html.escape(foreign_amt['raw'])}</b>")
        ratio = assessment.get('order_revenue_ratio_pct')
        if ratio is not None and fc.get('annual_revenue_cr') and not is_jv_undisc:
            fact_lines.append(f"📊 Annual revenue comparison: <b>{ratio:.1f}%</b> of ₹{fc['annual_revenue_cr']:,.0f} Cr")
        if assessment.get('prior_disclosure_date') and assessment.get('prior_stage'):
            p_dt = fmt_date_short(assessment['prior_disclosure_date']) or assessment['prior_disclosure_date']
            p_st = assessment['prior_stage'].replace('_', ' ')
            fact_lines.append(f'📌 Stage: <b>LoA confirmed</b> (prior {html.escape(p_st)} disclosed {html.escape(p_dt)})')
        if dur:
            fact_lines.append(f'⏱️ Execution duration: <b>{html.escape(dur)}</b>')

    elif loans:
        for lg in loans[:3]:
            borrower = lg.get('borrower') or ('Subsidiary' if lg.get('related_party_or_subsidiary') else 'Counterparty')
            bits = []
            if lg.get('amount_cr'):
                bits.append(f"{'Up to ' if lg.get('is_maximum_commitment') else ''}{fmt_cr_amount(lg['amount_cr'])}")
            if lg.get('interest_rate_pct') is not None:
                bits.append(f"{lg['interest_rate_pct']:.2f}%")
            if lg.get('tenure'):
                bits.append(str(lg['tenure']))
            sec = lg.get('security')
            if sec and sec != 'unspecified':
                bits.append(sec.capitalize())
            if lg.get('equity_conversion_option'):
                bits.append('Convertible')
            if bits:
                fact_lines.append(f"💰 <b>{html.escape(borrower)}</b>: <b>{html.escape(bits[0])}</b>" + (f" ({html.escape(' · '.join(bits[1:]))})" if len(bits) > 1 else ''))

    else:
        target_name = (fact or {}).get('target_name')
        stake_pct = (fact or {}).get('stake_pct')
        existing_pct = (fact or {}).get('existing_stake_pct')
        post_pct = (fact or {}).get('post_stake_pct')
        if target_name:
            fact_lines.append(f'🏢 Target: <b>{html.escape(target_name)}</b>')
        if stake_pct is not None:
            if existing_pct is not None and post_pct is not None:
                fact_lines.append(f'📊 Stake: <b>+{stake_pct:g}%</b> ({existing_pct:g}% → {post_pct:g}%)')
            else:
                fact_lines.append(f'📊 Stake: <b>{stake_pct:g}%</b>')
        deal_cr = (fact or {}).get('deal_value_cr')
        if deal_cr:
            fact_lines.append(f'💰 Transaction value: <b>{html.escape(fmt_cr_amount(deal_cr))}</b>')
        if assessment.get('penalty_cr'):
            fact_lines.append(f"⚖️ Financial amount: <b>{html.escape(fmt_inr_amount(assessment['penalty_cr'] * 1e7))}</b>")

    if fact_lines:
        lines.append('')
        lines.extend(fact_lines)

    # 5. Additional context ONLY when genuinely informative (contradictions, specific non-generic risks, verified analogue)
    context_lines: list[str] = []
    if contradictions:
        context_lines.append(f"⚠️ <b>Filing discrepancy:</b> {html.escape(complete_sentences(contradictions[0]['summary'], 170))}")

    if not is_shareholding:
        # Preserve specific, event-grounded risks; strip generic boilerplate completely
        cand_risks = [
            _clean_prose(r) for r in (assessment.get('risks') or [])
            if r and not _is_generic_risk(r) and (not contradictions or r != contradictions[0]['summary'])
        ]
        if cand_risks:
            context_lines.append(f"⚠️ {html.escape(complete_sentences(cand_risks[0], 170))}")

    comparisons = (analysis or {}).get('historical_memory_candidates') or (analysis or {}).get('historical_market_comparables') or []
    for comp in comparisons:
        outcome = next((o for o in comp.get('outcomes') or [] if o.get('excess_return_pp') is not None
                        and comp.get('outcome_identity_version') == 2 and o.get('company_id') in comp.get('companies', [])
                        and o.get('comparable_event_id') == comp.get('event_id') and o.get('holding_sessions') == 5), None)
        if outcome:
            ctitle = (comp.get('development') or {}).get('title') or 'Prior event'
            cdate = (comp.get('public_at') or '')[:10]
            context_lines.append(f"📜 Prior comparable ({cdate}): {html.escape(complete_sentences(ctitle, 90).rstrip('.'))} (<b>{outcome['excess_return_pp']:+.2f} pp</b> 5d excess)")
            break

    if context_lines:
        lines.append('')
        lines.extend(context_lines)

    # 6. Official source(s) + Company analysis links at bottom
    link_pairs = []
    seen_urls = set()
    for src in (event.get('canonical_sources') or []):
        u = src.get('url')
        if u and u not in seen_urls:
            seen_urls.add(u)
            lbl = f"{(src.get('provider') or 'Exchange').replace('_', ' ').upper()} filing"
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
        lines.append('')
        lines.append(link_bar)
    return _enforce_telegram_limit('\n'.join(lines))


def render_institutional_alert(target: dict, *, analysis: dict | None = None) -> str:
    """Render concise, mobile-first Telegram HTML alert for Institutional / Brokerage Research.

    Includes institution, rating, previous and revised target, timestamped reference price,
    implied upside/downside, and actual reasoning (omitting any unavailable optional fields).
    """
    ticker = target.get('ticker') or ''
    company_name = short_company_name(target.get('company_name') or ticker or 'Company', ticker)
    institution = target.get('institution') or 'Institutional Research'
    rev_rec = target.get('revised_recommendation')
    prev_rec = target.get('previous_recommendation')
    rev_t = target.get('revised_target')
    prev_t = target.get('previous_target')
    currency = target.get('currency') or 'INR'
    sym = '₹' if currency == 'INR' else f'{currency} '

    rec_l = (rev_rec or '').lower()
    if any(k in rec_l for k in ('buy', 'outperform', 'overweight', 'add', 'accumulate')):
        badge = '🟢'
    elif any(k in rec_l for k in ('sell', 'underperform', 'underweight', 'reduce')):
        badge = '🔴'
    else:
        badge = '⚪'

    rating_part = f' {rev_rec}' if rev_rec else ' Target Update'
    headline = f'{institution}{rating_part}'

    lines = [f'{badge} <b>{html.escape(company_name)} | {html.escape(headline)}</b>']
    pub_ts = target.get('original_published_at') or target.get('published_at')
    if target.get('publication_time_status') == 'date_only_exact_time_unknown':
        d_s = fmt_date_short(target.get('publication_date') or pub_ts)
        if d_s:
            lines.append(f'📅 {html.escape(d_s)}')
    else:
        pub_s = fmt_ist_compact(pub_ts)
        if pub_s:
            lines.append(f'📅 {html.escape(pub_s)}')

    reasons = [r for r in (target.get('reasons') or []) if r and str(r).strip()]
    if reasons:
        lines.append('')
        lines.append(html.escape(complete_sentences(reasons[0], 210)))

    fact_lines = [f'🏦 Institution: <b>{html.escape(institution)}</b>']
    if prev_rec and rev_rec and prev_rec.lower() != rev_rec.lower():
        fact_lines.append(f'⭐ Rating: <b>{html.escape(prev_rec)} → {html.escape(rev_rec)}</b>')
    elif rev_rec:
        fact_lines.append(f'⭐ Rating: <b>{html.escape(rev_rec)}</b>')
    if prev_t is not None and rev_t is not None:
        fact_lines.append(f'🎯 Target: <b>{sym}{prev_t:,.0f} → {sym}{rev_t:,.0f}</b>')
    elif rev_t is not None:
        fact_lines.append(f'🎯 Target: <b>{sym}{rev_t:,.0f}</b>')
    ref_px = target.get('reference_price')
    if ref_px is not None:
        ref_ts = fmt_ist_compact(target.get('reference_at'))
        ts_s = f' ({ref_ts})' if ref_ts else ''
        fact_lines.append(f'💹 Reference price: <b>{sym}{ref_px:,.2f}</b>{html.escape(ts_s)}')
    upside = target.get('implied_upside_pct')
    if upside is not None:
        lbl = 'Implied upside' if upside >= 0 else 'Implied downside'
        fact_lines.append(f'📐 {lbl}: <b>{upside:+.1f}%</b>')
    if target.get('horizon_as_reported'):
        fact_lines.append(f"⏳ Horizon: {html.escape(target['horizon_as_reported'])}")
    if len(reasons) > 1:
        fact_lines.append(f'📝 Reasoning: {html.escape(complete_sentences(reasons[1], 180))}')

    lines.append('')
    lines.extend(fact_lines)

    link_pairs = []
    src_url = target.get('original_report_url') or target.get('source_url')
    if src_url:
        link_pairs.append(('Source report', src_url))
    if target.get('company_key'):
        link_pairs.append(('Company analysis', dashboard_link(f"companies/{target['company_key']}")))
    elif ticker:
        link_pairs.append(('Company analysis', dashboard_link(f'companies/{ticker}')))
    link_bar = _safe_links(link_pairs)
    if link_bar:
        lines.append('')
        lines.append(link_bar)
    return _enforce_telegram_limit('\n'.join(lines))


def render_special_notification(notification_type: str, *, title: str, subject: str, body: str,
                                facts: list[str] | None = None, watch_next: str | None = None,
                                dashboard_fragment: str = 'operations', source_url: str | None = None,
                                scheduled_at: str | None = None, published_at: str | None = None,
                                now: datetime | None = None) -> str:
    """Render specialized notification types cleanly with zero delivery-timestamp clutter."""
    if notification_type not in NOTIFICATION_TYPES:
        raise ValueError(f'Unknown notification type: {notification_type}')
    now = now or datetime.now(timezone.utc)
    if scheduled_at and notification_type == 'scheduled_reminder':
        sched_dt = datetime.fromisoformat(scheduled_at.replace('Z', '+00:00')).astimezone(timezone.utc)
        delta_s = (sched_dt - now).total_seconds()
        if delta_s < 0:
            raise ValueError('Scheduled reminder timestamp is already in the past')
        hours = delta_s / 3600.0
        countdown = f'{hours:.1f}h' if hours < 48 else f'{hours / 24.0:.1f}d'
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
    subj = short_company_name(subject) if notification_type == 'investigated_intelligence' else subject.upper()
    lines = [f'{icon} <b>{html.escape(subj)} | {html.escape(title)}</b>']
    pub_s = fmt_ist_compact(published_at)
    if pub_s:
        lines.append(f'📅 {html.escape(pub_s)}')
    body_clean = _clean_prose(body)
    if body_clean:
        lines.append('')
        lines.append(html.escape(complete_sentences(body_clean, 210)))
    if facts:
        clean_facts = [_clean_prose(f) for f in facts[:3] if f and not _is_generic_risk(f)]
        if clean_facts:
            lines.append('')
            for f in clean_facts:
                lines.append(f'• {html.escape(complete_sentences(f, 150))}')
    if watch_next:
        lines.append(f'👀 {html.escape(complete_sentences(watch_next, 140))}')
    pairs = []
    if source_url:
        pairs.append(('Official source', source_url))
    pairs.append(('Dashboard', dashboard_link(dashboard_fragment)))
    lines.append('')
    lines.append(_safe_links(pairs))
    return _enforce_telegram_limit('\n'.join(lines))


def render_intelligence_alert(
    title: str,
    *,
    published_at: str | None = None,
    what_changed: str,
    affected_companies: list[dict],
    significance: str | None = None,
    evidence_quote: str | None = None,
    invalidation: str | None = None,
    source_url: str | None = None,
    dashboard_fragment: str = 'intelligence',
) -> str:
    """Render Type B: Meaningful Open-Ended Financial Intelligence Telegram HTML alert."""
    lines = [f'🔎 <b>{html.escape(complete_sentences(title, 95).rstrip("."))}</b>']
    pub_s = fmt_ist_compact(published_at)
    if pub_s:
        lines.append(f'📅 {html.escape(pub_s)}')
    lines.append('')
    lines.append(html.escape(complete_sentences(_clean_prose(what_changed), 230)))
    if affected_companies:
        lines.append('')
        lines.append('<b>Potential exposures:</b>')
        for comp in affected_companies[:4]:
            cid = comp.get('company_id') or comp.get('ticker') or 'Company'
            d = str(comp.get('direction') or 'uncertain').lower()
            icon = '🟢' if 'positive' in d else '🔴' if 'negative' in d else '🟡' if d == 'mixed' else '⚪'
            mech = complete_sentences(_clean_prose(comp.get('mechanism') or ''), 160)
            lines.append(f'{icon} <b>{html.escape(cid)}</b>: {html.escape(mech)}')
    if significance:
        lines.append('')
        lines.append(f'📊 <b>Significance:</b> {html.escape(complete_sentences(_clean_prose(significance), 160))}')
    if evidence_quote:
        lines.append(f'🧾 <b>Evidence:</b> "{html.escape(complete_sentences(_clean_prose(evidence_quote), 160).rstrip("."))}"')
    if invalidation:
        lines.append(f'⚠️ <b>What invalidates this:</b> {html.escape(complete_sentences(_clean_prose(invalidation), 160))}')
    pairs = []
    if source_url:
        pairs.append(('Source', source_url))
    pairs.append(('Investigation', dashboard_link(dashboard_fragment)))
    lines.append('')
    lines.append(_safe_links(pairs))
    return _enforce_telegram_limit('\n'.join(lines))


def repair_company_header(payload, event=None):
    """Resolve numeric BSE headers from verified issuer evidence, without guessing names."""
    value = dict(payload)
    event = event or {}
    identities = [(payload.get('importance') or {}).get('issuer') or {}, event.get('security_identity') or {}]
    try:
        from .product import resolve_identity
        resolved = resolve_identity(event) if event else None
        if resolved:
            identities.insert(0, resolved)
    except (ValueError, OSError):
        pass
    verified = {'official_security_directory', 'official_bse_index_identity_without_directory_match', 'exact_research_universe'}
    header = re.search(r'<b>(?:BSE[: ]*)?(\d{5,8})(?=\s*[\u00b7|])', value.get('text', ''))
    if not header:
        return value
    for issuer in identities:
        name = issuer.get('name') or ''
        if issuer.get('status') not in verified or not name or name.isdecimal():
            continue
        label = short_company_name(name, issuer.get('ticker'))
        pattern = r'(<b>)(?:BSE[: ]*)?' + re.escape(header[1]) + r'(?=\s*[\u00b7|])'
        value['text'] = re.sub(pattern, lambda m: m[1] + html.escape(label), value.get('text', ''), count=1)
        break
    return value
