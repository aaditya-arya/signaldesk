from datetime import datetime,timedelta
import importlib.util
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('engine',ROOT/'tools/run_engine.py')
engine=importlib.util.module_from_spec(spec);spec.loader.exec_module(engine)


def test_health_caption_distinguishes_stale_status_from_fresh_quotes_and_deliveries():
    now=datetime.fromisoformat('2026-12-03T11:00:00+05:30')
    state={'health_at':now.isoformat(),'fresh_quote_tokens':1234,'universe_size':1363,
           'confirmed_cases':8,'delivered_photos':3}
    text=engine.health_message(state,now)
    assert '1234/1363' in text and 'Confirmed 8' in text and 'photos sent 3' in text
    assert len(text)<160
    state['health_at']=(now-timedelta(minutes=4)).isoformat()
    assert 'stale' in engine.health_message(state,now)
    assert '1234/1363' not in engine.health_message(state,now)
    assert 'market closed' in engine.health_message(state,now.replace(hour=15,minute=45))
