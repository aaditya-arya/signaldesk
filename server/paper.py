"""Evidence-backed paper measurements on an explicit exchange-session calendar.

The initial adapter accepts saved, reviewed text from a permitted official feed.
It deliberately does not scrape exchange websites or infer holiday calendars.
"""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .intelligence import HORIZONS, excess_return

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Document(Strict):
    url: str = Field(min_length=1, max_length=2000)
    reference: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=100000)
    published_at: AwareDatetime
    retrieved_at: AwareDatetime
    excerpt: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def evidence(self):
        parsed = urlparse(self.url)
        if parsed.scheme != "https" or parsed.hostname not in {
            "www.bseindia.com", "bseindia.com", "nsearchives.nseindia.com", "archives.nseindia.com", "nsearchives.nseindia.in"
        } or parsed.username or parsed.password:
            raise ValueError("Use an HTTPS official exchange document URL.")
        if self.excerpt not in self.text:
            raise ValueError("Evidence excerpt must occur verbatim in saved source text.")
        if self.retrieved_at < self.published_at:
            raise ValueError("Retrieval cannot precede publication.")
        return self


class Session(Strict):
    opens_at: AwareDatetime
    closes_at: AwareDatetime

    @model_validator(mode="after")
    def valid(self):
        seconds = (self.closes_at - self.opens_at).total_seconds()
        if seconds <= 0 or seconds % 300 or seconds > 86400:
            raise ValueError("Session must contain whole five-minute bars.")
        return self


class Calendar(Strict):
    source: str = Field(min_length=1, max_length=2000)
    reviewed_by: str = Field(min_length=1, max_length=100)
    coverage_start: AwareDatetime
    coverage_end: AwareDatetime
    sessions: list[Session] = Field(min_length=1, max_length=400)

    @model_validator(mode="after")
    def valid(self):
        if self.coverage_end <= self.coverage_start:
            raise ValueError("Calendar coverage must increase.")
        previous = self.coverage_start
        for session in self.sessions:
            if session.opens_at < previous or session.closes_at > self.coverage_end:
                raise ValueError("Sessions must be sorted, disjoint and inside reviewed calendar coverage.")
            previous = session.closes_at
        return self


class Candle(Strict):
    timestamp: AwareDatetime
    open: Positive
    high: Positive
    low: Positive
    close: Positive
    volume: Annotated[float, Field(ge=0, allow_inf_nan=False)]

    @model_validator(mode="after")
    def valid(self):
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close) or self.high < self.low:
            raise ValueError("Invalid candle OHLC.")
        return self


class Series(Strict):
    symbol: str = Field(min_length=1, max_length=100)
    token: str = Field(min_length=1, max_length=30)
    exchange: Literal["NSE", "BSE"]
    provider: Literal["smartapi", "fixture"]
    retrieved_at: AwareDatetime
    adjustment: Literal["split_bonus_adjusted", "no_actions_in_window", "unknown"]
    adjustment_source: str = Field(min_length=1, max_length=2000)
    adjustment_reviewed_by: str = Field(min_length=1, max_length=100)
    adjustment_start: AwareDatetime
    adjustment_end: AwareDatetime
    candles: list[Candle] = Field(max_length=50000)

    @model_validator(mode="after")
    def valid(self):
        stamps = [c.timestamp for c in self.candles]
        if stamps != sorted(set(stamps)):
            raise ValueError("Candles must be sorted without duplicate timestamps.")
        if self.adjustment_end <= self.adjustment_start:
            raise ValueError("Adjustment coverage must increase.")
        if any(c.timestamp + timedelta(minutes=5) > self.retrieved_at for c in self.candles):
            raise ValueError("Only candles closed by retrieval time are accepted.")
        return self


class Prices(Strict):
    stock: Series
    market: Series
    sector: Series


class Evidence(Strict):
    mode: Literal["fixture", "real"]
    permission_reference: str = Field(min_length=1, max_length=2000)
    filing: Document
    revenue: Document
    revenue_period_end: AwareDatetime
    revenue_basis: Literal["standalone", "consolidated"]
    reviewer: str = Field(min_length=1, max_length=100)
    reviewed_at: AwareDatetime
    calendar: Calendar
    prices: Prices
    execution_delay_seconds: int = Field(default=60, ge=0, le=3600)
    round_trip_cost_bps: Annotated[float, Field(default=20, ge=0, le=10000, allow_inf_nan=False)]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def text_digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def check_amount(excerpt, expected):
    # Narrow first adapter: explicit INR crore only, no guessing lakh/FX/GST/JV shares.
    amounts = re.findall(r"(?:INR|Rs\.?|₹)\s*([\d,]+(?:\.\d+)?)\s*(?:crore|cr)\b", excerpt, re.I)
    if len(amounts) != 1 or abs(float(amounts[0].replace(",", "")) - expected) > 0.000001:
        raise ValueError("Evidence must contain exactly one explicit INR crore amount matching the normalized fact.")


def validate_evidence(event, evidence: Evidence, now):
    if evidence.filing.published_at != event.published_at or evidence.filing.url != str(event.source_url):
        raise ValueError("Filing publication and URL must match the event.")
    if evidence.filing.reference != event.source_id:
        raise ValueError("Filing reference must match the stable event source ID.")
    if evidence.revenue.published_at > event.published_at or evidence.revenue_period_end > evidence.revenue.published_at:
        raise ValueError("Annual revenue and its fiscal period must be available before the filing.")
    if evidence.reviewed_at < max(evidence.filing.retrieved_at, evidence.revenue.retrieved_at):
        raise ValueError("Fact review cannot precede document retrieval.")
    if max(evidence.reviewed_at, evidence.prices.stock.retrieved_at,
           evidence.prices.market.retrieved_at, evidence.prices.sector.retrieved_at) > now:
        raise ValueError("Review and retrieval timestamps cannot be in the future.")
    check_amount(evidence.filing.excerpt, event.order_value_cr)
    check_amount(evidence.revenue.excerpt, event.annual_revenue_cr)
    if event.contract_status != ("confirmed" if event.kind == "win" else "cancelled"):
        raise ValueError("Only reviewed confirmed wins or cancellations enter this adapter.")
    if evidence.mode == "fixture":
        if event.verified or event.extraction_verified:
            raise ValueError("Fixture filings must remain unverified.")
    elif not event.verified or not event.extraction_verified:
        raise ValueError("Real imports require source and fact review attestations.")
    for series in evidence.prices.model_dump().values():
        if (series["provider"] == "fixture") != (evidence.mode == "fixture"):
            raise ValueError("Fixture and real providers cannot be mixed.")
    symbols = [s.symbol for s in (evidence.prices.stock, evidence.prices.market, evidence.prices.sector)]
    if len(set(symbols)) != 3:
        raise ValueError("Stock, market and sector must be distinct instruments.")
    if evidence.prices.stock.symbol.rsplit("-", 1)[0] != event.ticker:
        raise ValueError("Stock instrument must match the event ticker.")
    if any(s.exchange != event.exchange for s in (evidence.prices.stock, evidence.prices.market, evidence.prices.sector)):
        raise ValueError("The first adapter requires all three instruments on the filing exchange.")


def schedule(evidence: Evidence, published):
    ready = max(published, evidence.reviewed_at) + timedelta(seconds=evidence.execution_delay_seconds)
    calendar = evidence.calendar
    if ready < calendar.coverage_start or ready >= calendar.coverage_end:
        raise ValueError("Reviewed calendar does not cover information availability plus execution delay.")
    sessions = calendar.sessions
    slots = []
    for i, session in enumerate(sessions):
        stamp = session.opens_at
        while stamp < session.closes_at:
            if stamp >= ready:
                slots.append((i, stamp))
            stamp += timedelta(minutes=5)
    if not slots:
        raise ValueError("Calendar must include a tradable entry after the filing is available.")
    entry_session, entry = slots[0]
    jobs = {}
    for horizon in HORIZONS:
        count = {"5m": 1, "15m": 3, "1h": 12}.get(horizon)
        if count:
            target = slots[count - 1][1] + timedelta(minutes=5) if len(slots) >= count else None
        else:
            offset = int(horizon[:-1])
            target = sessions[entry_session + offset].closes_at if entry_session + offset < len(sessions) else None
        jobs[horizon] = {"horizon": horizon, "entry_at": entry.isoformat(),
                         "target_at": target.isoformat() if target else None,
                         "status": "pending", "reason": "Awaiting prices" if target else "Calendar coverage missing"}
    return jobs


def measure(evidence: Evidence, jobs, prices: Prices, now):
    results = {}
    for horizon, original in jobs.items():
        job = dict(original)
        results[horizon] = job
        if not job["target_at"]:
            continue
        start, end = datetime.fromisoformat(job["entry_at"]), datetime.fromisoformat(job["target_at"])
        if end > now:
            job.update(status="pending", reason="Horizon has not closed")
            continue
        expected = []
        for session in evidence.calendar.sessions:
            stamp = max(start, session.opens_at)
            while stamp < min(end, session.closes_at):
                expected.append(stamp)
                stamp += timedelta(minutes=5)
        returns, audit, available = {}, {}, []
        for role in ("stock", "market", "sector"):
            series = getattr(prices, role)
            if series.adjustment == "unknown" or series.adjustment_start > start or series.adjustment_end < end:
                job.update(status="pending", reason=f"{role}: corporate-action review missing for measurement window")
                break
            candles = {c.timestamp: c for c in series.candles}
            if not expected or any(stamp not in candles for stamp in expected):
                job.update(status="pending", reason=f"{role}: missing aligned five-minute candles")
                break
            used = [candles[stamp] for stamp in expected]
            if role == "stock" and any(c.volume <= 0 for c in used):
                job.update(status="pending", reason="stock: zero-volume bar; liquidity review required")
                break
            first, last = used[0], used[-1]
            value = (last.close / first.open - 1) * 100
            returns[f"{role}_return_pct"] = value
            available.append(series.retrieved_at)
            audit[role] = {"symbol": series.symbol, "token": series.token, "exchange": series.exchange,
                           "entry_open": first.open, "exit_close": last.close, "bars": len(used),
                           "adjustment": series.adjustment, "adjustment_source": series.adjustment_source,
                           "provider": series.provider, "retrieved_at": series.retrieved_at.isoformat()}
        else:
            excess = excess_return(*[returns[f"{role}_return_pct"] for role in ("stock", "market", "sector")])
            job.update(status="measured", reason=None, outcome={
                **returns, "observed_at": end.isoformat(),
                "data_retrieved_at": max(available).isoformat(), "available_at": now.isoformat(), "excess_return_pct": excess,
                "net_excess_return_pct": excess - evidence.round_trip_cost_bps / 100,
                "round_trip_cost_bps": evidence.round_trip_cost_bps, "prices": audit,
                "measurement_mode": evidence.mode, "entry_at": start.isoformat(),
            })
    return results
