from datetime import datetime
from tools.collect_service import eligible


def test_session_schedule_does_not_login_at_night_or_weekend():
    assert eligible(datetime(2026,12,7,9,15))
    assert not eligible(datetime(2026,12,6,10,0))
    assert not eligible(datetime(2026,12,7,8,0))
    assert not eligible(datetime(2026,12,7,15,35))
