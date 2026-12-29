"""Small, explicit Telegram rehearsal using actual broker chart screenshots."""
import os
from pathlib import Path
from types import SimpleNamespace

from .angel_chart import AngelChartBrowser
from .delivery import upload_photo
from .market import load_universe, now_ist
from .universe import save_json


def verify_charts(cfg, runtime):
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1]/'.env')
    missing = [k for k in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID') if not os.getenv(k, '').strip()]
    if missing:
        raise ValueError('Fill local .env: '+', '.join(missing))
    universe = load_universe(cfg, runtime)
    selected = []
    for category in ('Large Cap', 'Mid Cap', 'Small Cap'):
        match = next((r for r in universe.values() if r.get('cap_category') == category), None)
        if match:
            selected.append(match)
    if not selected:
        raise ValueError('No market-cap-classified stocks available for chart verification.')
    end = now_ist()
    manifest = runtime/f'chart-verification-{end:%Y%m%d_%H%M%S_%f}.json'
    result = {'status': 'capturing', 'telegram_sent': 0, 'images': []}
    save_json(manifest, result)
    browser = AngelChartBrowser(cfg, runtime).open()
    try:
        # Prepare every image before posting any of them; wrong symbols fail closed.
        for instrument in selected:
            path = browser.capture(instrument, SimpleNamespace(end=end, direction='VERIFY'))
            result['images'].append({'symbol': instrument['symbol'], 'category': instrument['cap_category'],
                                     'path': str(path), 'caption':
                                     f"CHART VERIFICATION ONLY - no drift signal claimed\n{instrument['symbol']} | "
                                     f"{instrument['cap_category']} | actual Angel One 5-minute web chart\n"
                                     'Image shows the current visible chart, not a historical reconstruction.'})
            save_json(manifest, result)
        result['status'] = 'sending'
        save_json(manifest, result)
        for item in result['images']:
            item['delivery_status'] = 'attempting'
            save_json(manifest, result)
            item['message_id'] = upload_photo(Path(item['path']), item['caption'])
            item['delivery_status'] = 'acknowledged'
            result['telegram_sent'] += 1
            save_json(manifest, result)
        result['status'] = 'completed'
        print(f"Telegram acknowledged {result['telegram_sent']} Angel chart verification photos. No signals claimed.")
        return result
    except Exception:
        result['status'] = 'failed_or_delivery_unknown'
        raise
    finally:
        save_json(manifest, result)
        browser.close()
