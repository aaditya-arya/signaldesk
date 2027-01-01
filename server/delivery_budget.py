"""Receipt-based channel accounting. Caller holds the claim transaction."""
from datetime import timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')

def usage(db, now):
    start = now.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    result = dict(equities=0, commodities=0, technical=0, focus=0)
    rows = db.execute("""
        SELECT DISTINCT a.id, json_type(a.payload,'$.focus_notice')='object' AS focus,
            json_type(a.payload,'$.commodity_notice')='object' AS commodity,
            json_extract(a.payload,'$.commodity_notice.is_technical') AS technical,
            json_extract(a.payload,'$.importance.event_type') AS kind
        FROM live_alerts a LEFT JOIN live_delivery_log l ON a.id=l.alert_id AND l.status='sent'
          AND julianday(l.at)>=julianday(?) AND julianday(l.at)<julianday(?)
        WHERE a.level>0 AND (l.id IS NOT NULL OR a.state='sending')
    """, (start.isoformat(), (start+timedelta(days=1)).isoformat()))
    for row in rows:
        if row['focus'] or row['kind']=='focus_stock_move':
            result['focus'] += 1
        elif row['kind'] != 'market_reaction':
            result['commodities' if row['commodity'] else 'equities'] += 1
            if row['commodity'] and row['technical']:
                result['technical'] += 1
    return result
