"""Conservative, evidence-preserving triage. Numeric candidates are not verified facts."""
import hashlib
import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo
from math import isfinite

ALIASES = {
    "RVNL": ["RVNL", "Rail Vikas Nigam"], "RAILTEL": ["Railtel"], "IRCON": ["Ircon"],
    "KEC": ["KEC International"], "KPIL": ["Kalpataru Projects", "KPIL"],
    "NCC": ["NCC Limited", "NCC Ltd", "NCC"], "NBCC": ["NBCC"],
    "PNCINFRA": ["PNC Infratech"],
    "LT": ["Larsen & Toubro", "Larsen and Toubro", "L&T"], "REPL": ["Rudrabhishek Enterprises", "REPL"],
}
ORDER = re.compile(r"\b(orders?|contracts?|letter of acceptance|loa|work order|l1 bidder|lowest bidder|mou)\b", re.I)
CANCEL = re.compile(r"\b(cancel(?:led|lation|s)?|terminat(?:ed|ion)|revok(?:ed|es))\b", re.I)
CONFIRMED = re.compile(r"\b(wins?|won|awarded|secures?|secured|bagged|bags|bagging|received|receives|receiving|letter of acceptance)\b", re.I)
SPECULATION = re.compile(r"\b(may|might|could|expected|reportedly|rumou?r|likely|potential)\b", re.I)


def business_order(text):
    if not ORDER.search(text):
        return False
    if re.search(r"in order to|orders? passed|court order|nclt|tax demand|epfo|penalt", text, re.I):
        return False
    return True


def entity_role(title, ticker, official=False):
    if official:
        return "issuer_candidate"
    aliases = "(?:" + "|".join(re.escape(a) for a in ALIASES.get(ticker, [ticker])) + ")"
    if re.search(r"\bfrom\s+" + aliases + r"\b", title, re.I):
        return "awarding_customer_candidate"
    subject = re.split(r"\b(?:wins?|won|secures?|bags?|bagged|receives?|awarded|shares?|stock|rises?|rallies|lands?)\b", title, maxsplit=1, flags=re.I)[0]
    if re.search(r"(?<!\w)" + aliases + r"(?!\w)", subject, re.I):
        return "beneficiary_candidate"
    return "mentioned_entity_unverified"


def plain(value):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", value or ""))).strip()


def extract(text):
    clean = plain(text)
    amounts = []
    pattern = r"(?:(?:₹|INR|Rs\.?)\s*)?([\d,]+(?:\.\d+)?)\s*[-–]?\s*(crores?|cr\.?|lakhs?|lacs?|millions?|billions?)\b"
    for match in re.finditer(pattern, clean, re.I):
        value, unit = float(match[1].replace(",", "")), match[2].lower().rstrip(".")
        if not isfinite(value) or value > 1e12:
            continue
        factor = .01 if unit.startswith(("lakh", "lac")) else .1 if unit.startswith("million") else 100 if unit.startswith("billion") else 1
        foreign = re.search(r"(USD|US\$|\$|EUR|GBP)\s*$", clean[max(0, match.start() - 12):match.start()], re.I)
        amounts.append({"value_cr": None if foreign else value * factor, "unit": unit,
                        "native_value": value, "currency": foreign[1].upper() if foreign else "INR_candidate",
                        "excerpt": clean[max(0, match.start() - 65):min(len(clean), match.end() + 95)]})
    related = business_order(clean)
    kind = "cancellation" if related and CANCEL.search(clean) else "win" if related else "other"
    status = "cancelled" if kind == "cancellation" else "mou" if re.search(r"\b(mou|memorandum of understanding)\b", clean, re.I) else "unconfirmed"
    if status == "unconfirmed" and related and CONFIRMED.search(clean) and not SPECULATION.search(clean) and not re.search(r"\b(l1|lowest bidder)\b", clean, re.I):
        status = "confirmed"
    duration = re.search(r"\b(\d{1,3})\s*(months?|years?)\b", clean, re.I)
    return {"kind": kind, "contract_status": status, "amount_candidates": amounts[:30],
            "duration_months": int(duration[1]) * (12 if duration[2].lower().startswith("year") else 1) if duration else None,
            "speculative": bool(SPECULATION.search(clean)), "facts_verified": False,
            "needs_review": ["Official filing identity", "Order amount and tax/JV basis", "Annual revenue available at publication",
                             "Execution period and capacity", "Margins and order book", "Market expectations", "Corporate actions"],
            "parser_version": 2}


def parse_feed(data, source, observed_at, universe):
    if len(data) > 3_000_000 or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("Oversized or unsafe RSS content")
    rows = []
    for item in ET.fromstring(data).findall("./channel/item")[:5000]:
        title, description = plain(item.findtext("title")), plain(item.findtext("description"))
        text = title + " " + description
        tickers = [ticker for ticker in universe if any(re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text, re.I)
                                                        for alias in ALIASES.get(ticker, [ticker]))]
        if not tickers or not business_order(text):
            continue
        raw_time = item.findtext("pubDate") or ""
        try:
            published = parsedate_to_datetime(raw_time)
        except (ValueError, TypeError):
            try:
                published = datetime.fromisoformat(raw_time)
            except ValueError:
                if source != "nse_rss":
                    continue
                try:
                    published = datetime.strptime(raw_time, "%d-%b-%Y %H:%M:%S").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
                except ValueError:
                    continue
        if published.tzinfo is None or published > observed_at:
            continue
        url = (item.findtext("link") or "").strip()
        if urlparse(url).scheme != "https":
            continue
        guid = (item.findtext("guid") or url).strip()
        publisher = item.findtext("source") or ("NSE RSS" if source == "nse_rss" else "Media RSS")
        for ticker in tickers:
            key = hashlib.sha256((source + "|" + guid + "|" + ticker).encode()).hexdigest()
            rows.append({"source_key": key, "source": source, "ticker": ticker, "title": title,
                         "description": description, "url": url, "publisher": publisher,
                         "published_at": published.astimezone(timezone.utc).isoformat(),
                         "first_seen": observed_at.isoformat(), "publication_basis": "exchange_feed" if source == "nse_rss" else "media_headline",
                         "source_verified": False, "entity_role": entity_role(title, ticker, source == "nse_rss"), "extraction": extract(text)})
    return rows
