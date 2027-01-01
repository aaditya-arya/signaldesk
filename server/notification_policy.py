"""Delivery policy: market telemetry and processing states stay internal."""
import json
import re

HOLD='held_internal_market_trigger'
MARKET_TYPES={'market_reaction','technical_setup','unusual_market_movement','volume_shock'}
RAW_STATES=re.compile(r'\b(?:investigation queued|awaiting (?:an? )?(?:ai|model) response|cause unknown;? investigation|dossier refreshed)\b',re.I)

def suppression_reason(payload,level=None):
 gate=payload.get('importance') or {}
 notice=payload.get('commodity_notice') or {}
 text=re.sub(r'<[^>]+>',' ',payload.get('text') or '')
 if payload.get('focus_notice') or gate.get('event_type') in ('focus_stock_move','focus_stock_movement','focus_price_move'):return 'focus_telemetry_dashboard_only'
 if gate.get('event_type') in MARKET_TYPES or notice.get('is_technical') or payload.get('equity_driftwatch'):
  return 'market_movement_is_an_internal_investigation_trigger'
 if 'unusual market movement' in text.casefold():
  return 'price_only_market_notification'
 if payload.get('capacity_notice'):
  return 'provider_processing_state_is_dashboard_only'
 plain=' '.join(re.sub(r'[^a-z0-9.%+ -]',' ',text.casefold()).split())
 if re.fullmatch(r'(?:cause unknown|investigation pending|stock (?:up|down) [+-]?[0-9.]+%)\.?',plain):
  return 'raw_market_or_processing_state'
 if RAW_STATES.search(text):
  return 'raw_internal_processing_state'
 return None

# A persisted backstop also protects against old producers and stale queued alerts.
SQL_PREDICATE="""(
 json_type(NEW.payload,'$.focus_notice')='object' OR json_extract(NEW.payload,'$.importance.event_type') IN ('focus_stock_move','focus_stock_movement','focus_price_move') OR COALESCE(json_extract(NEW.payload,'$.importance.event_type'),'') IN
 ('market_reaction','technical_setup','unusual_market_movement','volume_shock')
 OR COALESCE(json_extract(NEW.payload,'$.commodity_notice.is_technical'),0)=1
 OR json_type(NEW.payload,'$.equity_driftwatch')='object'
 OR json_type(NEW.payload,'$.capacity_notice')='object'
 OR instr(lower(COALESCE(json_extract(NEW.payload,'$.text'),'')),'unusual market movement')>0
 OR instr(lower(COALESCE(json_extract(NEW.payload,'$.text'),'')),'investigation queued')>0
 OR instr(lower(COALESCE(json_extract(NEW.payload,'$.text'),'')),'awaiting ai response')>0
 OR instr(lower(COALESCE(json_extract(NEW.payload,'$.text'),'')),'dossier refreshed')>0
)"""

def install_guard(db):
 for action in ('INSERT','UPDATE OF state,payload'):
  name='internal_market_insert_guard' if action=='INSERT' else 'internal_market_update_guard'
  old=db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",(name,)).fetchone()
  if old and 'notification_policy_v4' not in old[0]:
   db.execute('DROP TRIGGER '+name)
  db.execute(f"""CREATE TRIGGER IF NOT EXISTS {name} AFTER {action} ON live_alerts
   WHEN NEW.state IN ('pending','retry','sending') AND {SQL_PREDICATE}
   BEGIN
    SELECT 'notification_policy_v4';
    UPDATE live_alerts SET state='{HOLD}',payload=json_set(NEW.payload,'$.notification_suppression_reason','market_or_processing_state_is_internal') WHERE id=NEW.id;
   END""")
 rows=db.execute("SELECT id,level,payload FROM live_alerts WHERE state IN ('pending','retry')").fetchall()
 held=[]
 for row in rows:
  payload=json.loads(row['payload'])
  reason=suppression_reason(payload,row['level'])
  if reason:
   payload['notification_suppression_reason']=reason
   db.execute('UPDATE live_alerts SET state=?,payload=? WHERE id=?',(HOLD,json.dumps(payload),row['id']))
   held.append({'alert_id':row['id'],'reason':reason})
 return held
