"""Read-only live evening commodity session recorder (0 extra API calls, 0 live Telegram sends).

Records real operational telemetry across an evening commodity session (17:30–23:58 IST),
including scheduled US data releases (e.g. Wednesday 21:00 IST EIA Petroleum / Thursday 21:00 IST EIA Gas):
  - Fresh developments acquired (with publication vs acquisition timestamps)
  - Telegram alerts delivered & exact publication-to-alert latency
  - Persistent fundamental outlook changes across Natural Gas, Crude Oil, Gold, Silver
  - Independent DriftWatch 2.0 technical signals & combined observations
  - Contract-specific MCX benchmark quotes & ledger outcome observations
  - External API usage & feed failures

Writes rolling JSON snapshots to runtime/evening-session-<YYYY-MM-DD>.json
and updates EVENING_SESSION_OBSERVATION_<YYYY-MM-DD>.md continuously through session close.
"""
from __future__ import annotations

import json
import sqlite3
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
IST = ZoneInfo('Asia/Kolkata')
COMM_DB = ROOT / 'runtime' / 'commodity.sqlite3'
LIVE_DB = ROOT / 'runtime' / 'live-paper.sqlite3'
CORR_DB = ROOT / 'runtime' / 'signal-correlation.sqlite3'
ROUTER_DB = ROOT / 'runtime' / 'inference' / 'gemini' / 'router.sqlite3'


def _ro_connect(path: Path):
    conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def take_snapshot(session_start_utc: str) -> dict:
    now_utc = datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(IST)
    snap: dict = {
        'captured_at_utc': now_utc.isoformat(),
        'captured_at_ist': now_ist.isoformat(),
        'session_start_utc': session_start_utc,
    }

    # 1. Live HTTP health & market schedule (read-only)
    try:
        cm = json.loads(urllib.request.urlopen('http://127.0.0.1:3000/api/commodities', timeout=15).read())
        ls = json.loads(urllib.request.urlopen('http://127.0.0.1:3000/api/live/status?compact=true', timeout=15).read())
        snap['server_pid'] = ls.get('process_id')
        snap['workers_total'] = len(ls.get('workers') or {})
        snap['market_schedule'] = ls.get('market_schedule')
        snap['mcx_quotes'] = ((cm.get('context') or {}).get('mcx_benchmarks') or {}).get('quotes') or {}
        snap['crude_latest'] = (cm.get('context') or {}).get('crude_oil')
        snap['ng_latest'] = (cm.get('natural_gas_storage') or {}).get('latest_release')
        snap['weather_latest'] = {
            m: {'latest_issued_at': w.get('latest_issued_at'), 'hdd': w.get('hdd'), 'cdd': w.get('cdd')}
            for m, w in ((cm.get('context') or {}).get('weather') or {}).items() if isinstance(w, dict)
        }
        snap['outlooks'] = {
            a: {
                'direction': (snaps[0] or {}).get('direction'),
                'supporting_n': len((snaps[0] or {}).get('supporting_factors') or []),
                'opposing_n': len((snaps[0] or {}).get('opposing_factors') or []),
                'changes_since_previous': (snaps[0] or {}).get('changes_since_previous') or [],
                'captured_at': (snaps[0] or {}).get('captured_at'),
            }
            for a, snaps in (cm.get('outlook') or {}).items() if snaps
        }
        snap['technical'] = {
            a: {
                'symbol': (v.get('contract') or {}).get('symbol'),
                'direction': v.get('technical_direction'),
                'strength': v.get('technical_strength'),
                'alert_worthy': v.get('alert_worthy'),
                'signals': v.get('signals') or [],
                'oi': v.get('open_interest'),
            }
            for a, v in ((cm.get('technical') or {}).get('assets') or {}).items()
        }
        snap['commodity_correlation'] = cm.get('commodity_correlation')
        snap['feed_errors'] = {
            k: v.get('error') for k, v in ((cm.get('context') or {}).get('sources') or {}).items() if v.get('error')
        }
    except Exception as exc:
        snap['api_error'] = f"{type(exc).__name__}: {str(exc)[:180]}"

    # 2. Fresh developments acquired since session start (read-only SQLite)
    if COMM_DB.exists():
        with _ro_connect(COMM_DB) as db:
            devs = [dict(r) for r in db.execute(
                "SELECT publisher, source_url, public_date, acquired_at, json_extract(payload,'$.title') AS title, json_extract(payload,'$.published_at') AS published_at, json_extract(payload,'$.interpretation.family') AS family FROM commodity_developments WHERE acquired_at>=? ORDER BY acquired_at DESC LIMIT 50",
                (session_start_utc,),
            )]
            snap['fresh_developments'] = devs
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='commodity_ledger_outcomes'").fetchone():
                snap['ledger_outcomes'] = [dict(r) for r in db.execute(
                    'SELECT source_ledger, asset, contract_symbol, status, return_30m_pct, return_120m_pct, mfe_120m_pct, mae_120m_pct, rollover_proximity, overlapping_events, observed_at FROM commodity_ledger_outcomes ORDER BY observed_at DESC LIMIT 20'
                )]
            snap['release_outcomes_count'] = db.execute('SELECT COUNT(*) FROM commodity_market_outcomes').fetchone()[0]

    # 3. Commodity Telegram alerts delivered since session start & exact latencies
    if LIVE_DB.exists():
        with _ro_connect(LIVE_DB) as db:
            alerts = []
            for r in db.execute("""
                SELECT a.id, a.state, a.created_at, a.payload,
                       (SELECT MAX(at) FROM live_delivery_log l WHERE l.alert_id=a.id AND l.status='sent') AS sent_at
                FROM live_alerts a
                WHERE json_extract(a.payload, '$.commodity_notice') IS NOT NULL
                  AND a.created_at >= ?
                ORDER BY a.created_at ASC
            """, (session_start_utc,)):
                p = json.loads(r['payload'])
                cn = p.get('commodity_notice') or {}
                as_of = cn.get('as_of')
                sent_at = r['sent_at']
                pub_to_sent_s = None
                if as_of and sent_at:
                    try:
                        pub_to_sent_s = round((datetime.fromisoformat(sent_at.replace('Z', '+00:00')) - datetime.fromisoformat(as_of.replace('Z', '+00:00'))).total_seconds(), 1)
                    except ValueError:
                        pass
                alerts.append({
                    'state': r['state'],
                    'asset': cn.get('asset'),
                    'category': cn.get('alert_category'),
                    'key': cn.get('key'),
                    'as_of': as_of,
                    'created_at': r['created_at'],
                    'sent_at': sent_at,
                    'pub_to_sent_seconds': pub_to_sent_s,
                    'header': (p.get('text') or '').splitlines()[0][:100],
                })
            snap['telegram_alerts'] = alerts

    # 4. External LLM API usage during the session (confirming commodities use 0 LLM calls!)
    if ROUTER_DB.exists():
        try:
            with _ro_connect(ROUTER_DB) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='requests'").fetchone():
                    snap['llm_requests_since_start'] = db.execute(
                        "SELECT COUNT(*) FROM requests WHERE created_at >= ?", (session_start_utc,)
                    ).fetchone()[0]
        except Exception:
            pass

    return snap


def write_report(day_str: str, snapshots: list[dict]) -> None:
    latest = snapshots[-1]
    first = snapshots[0]
    out_md = ROOT / f'EVENING_SESSION_OBSERVATION_{day_str}.md'
    lines = [
        f'# SignalDesk Live Evening Commodity Session Observation ({day_str})',
        '',
        f'- **Observation window:** `{first["captured_at_ist"][:19]} IST` → `{latest["captured_at_ist"][:19]} IST` ({len(snapshots)} snapshots)',
        f'- **Live server PID:** `{latest.get("server_pid")}` · Workers: `{latest.get("workers_total")}` · Schedule window: `{(latest.get("market_schedule") or {}).get("window")}`',
        '',
        '## 1. MCX Benchmark Prices & Fundamental Assessments',
        '',
        '| Commodity | MCX Contract | Latest LTP | Outlook | Supporting / Opposing | Technical (DriftWatch 2.0) | Correlation |',
        '|---|---|---:|---|---|---|---|',
    ]
    for asset in ('natural_gas', 'crude_oil', 'gold', 'silver'):
        q = (latest.get('mcx_quotes') or {}).get(asset) or {}
        ol = (latest.get('outlooks') or {}).get(asset) or {}
        td = (latest.get('technical') or {}).get(asset) or {}
        cc = ((latest.get('commodity_correlation') or {}).get('assets') or {}).get(asset) or {}
        ltp = f"₹{q['last_price']:,.2f} ({q.get('change_pct', 0):+.2f}%)" if q.get('last_price') else 'Unavailable'
        lines.append(
            f"| {asset} | `{q.get('symbol') or td.get('symbol') or '—'}` | {ltp} | `{ol.get('direction', '—')}` "
            f"| {ol.get('supporting_n', 0)} / {ol.get('opposing_n', 0)} | `{td.get('direction', '—')}` ({td.get('strength', 0)}) | `{cc.get('relationship', '—')}` |"
        )

    lines += [
        '',
        '## 2. Scheduled US Release Check (EIA Crude Oil)',
        f"- Latest retained EIA Crude week ending: `{(latest.get('crude_latest') or {}).get('week_ending')}` · net change: `{(latest.get('crude_latest') or {}).get('net_change_million_bbl')}M bbl` · acquired: `{(latest.get('crude_latest') or {}).get('acquired_at')}`",
        '',
        f"## 3. Fresh Commodity Developments Acquired ({len(latest.get('fresh_developments') or [])})",
    ]
    for d in (latest.get('fresh_developments') or [])[:15]:
        lines.append(f"- `{d['publisher']}` | pub=`{d.get('published_at') or d.get('public_date')}` | acq=`{str(d.get('acquired_at'))[:19]}` | {d.get('title')}")

    lines += ['', f"## 4. Commodity Telegram Alerts Delivered ({len(latest.get('telegram_alerts') or [])})"]
    for a in (latest.get('telegram_alerts') or []):
        lines.append(f"- `{a['state']}` | `{a['asset']}` | `{a['category']}` | pub→sent=`{a['pub_to_sent_seconds']}s` | {a['header']}")

    lines += ['', f"## 5. Observed Contract-Specific MCX Ledger Outcomes ({len(latest.get('ledger_outcomes') or [])})"]
    for o in (latest.get('ledger_outcomes') or [])[:10]:
        lines.append(
            f"- `{o['source_ledger']}` · `{o['asset']}` (`{o['contract_symbol']}`) · `{o['status']}` · 30m=`{o['return_30m_pct']}%` · 120m=`{o['return_120m_pct']}%` · MFE=`{o['mfe_120m_pct']}%` · MAE=`{o['mae_120m_pct']}%` · rollover_prox=`{o['rollover_proximity']}`"
        )

    lines += [
        '',
        '## 6. Feed Failures & External API Usage',
        f"- Active feed errors: `{json.dumps(latest.get('feed_errors') or {})}`",
        f"- External LLM requests since session start (equities only; commodities use 0 LLM): `{latest.get('llm_requests_since_start')}`",
    ]
    out_md.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    start_utc = datetime.now(timezone.utc)
    day_str = start_utc.astimezone(IST).date().isoformat()
    json_out = ROOT / 'runtime' / f'evening-session-{day_str}.json'
    snapshots = []
    if json_out.exists():
        try:
            snapshots = json.loads(json_out.read_text(encoding='utf-8'))
        except Exception:
            snapshots = []
    start_iso = snapshots[0]['session_start_utc'] if snapshots else start_utc.isoformat()

    while True:
        now_ist = datetime.now(IST)
        snap = take_snapshot(start_iso)
        snapshots.append(snap)
        json_out.write_text(json.dumps(snapshots, indent=2), encoding='utf-8')
        write_report(day_str, snapshots)
        # Stop cleanly right after MCX close (23:58 IST) or next day
        if now_ist.date().isoformat() != day_str or (now_ist.hour == 23 and now_ist.minute >= 57):
            break
        # Sample faster (every 2 min) during the 20:55–21:35 IST EIA release window, otherwise every 15 min
        in_eia_window = (now_ist.hour == 20 and now_ist.minute >= 55) or (now_ist.hour == 21 and now_ist.minute <= 35)
        time.sleep(120 if in_eia_window else 900)


if __name__ == '__main__':
    main()
