"""Auditable equity universe. Missing capitalisation is never silently included."""
import json
import re
import time
from collections import Counter
from datetime import date, datetime
from math import isfinite

AMFI_PAGE = 'https://www.amfiindia.com/otherdata/categorisation-of-stocks'


def save_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2, default=str), encoding='utf-8')
    # Windows indexers/antivirus can briefly hold the destination open.
    for attempt in range(5):
        try:
            temporary.replace(path)
            break
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(.05*(attempt+1))


def read_cap_workbook(path):
    from openpyxl import load_workbook
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = book.worksheets[0]
        rows = sheet.iter_rows(values_only=True)
        title = str(next(rows)[0])
        match = re.search(r'ended\s+(\d{1,2}\s+[A-Za-z]+\s+\d{4})', title)
        if not match:
            raise ValueError('Unrecognised AMFI capitalisation date; universe not changed.')
        asof = datetime.strptime(match[1], '%d %B %Y').date()
        header = [str(v or '').strip() for v in next(rows)]
        symbol_index = header.index('NSE Symbol')
        cap_index = next(i for i, v in enumerate(header) if v.startswith('NSE 6 month Avg Total Market Cap'))
        category_index = next(i for i, v in enumerate(header) if v.startswith('Categorization'))
        result = {}
        for row in rows:
            symbol, cap = row[symbol_index], row[cap_index]
            if not symbol or symbol == '-' or not isinstance(cap, (float, int)):
                continue
            if not isfinite(cap) or cap <= 0:
                continue
            if symbol in result:
                raise ValueError('Duplicate NSE symbol in market-cap source; inspect workbook.')
            result[symbol] = {'market_cap_crore': float(cap), 'cap_category': row[category_index]}
        if not result:
            raise ValueError('Market-cap workbook returned no NSE equities.')
        return {'as_of': str(asof), 'basis': 'NSE six-month average full market capitalisation',
                'title': title, 'stocks': result}
    finally:
        book.close()


def capitalisations(runtime, today=None):
    import requests
    today = today or date.today()
    cached = runtime/'market-caps.json'
    if cached.exists():
        data = json.loads(cached.read_text())
        age = (today-date.fromisoformat(data['as_of'])).days
        if data.get('fetched_on') == str(today) and 0 <= age <= 220:
            return data
    page = requests.get(AMFI_PAGE, timeout=60)
    page.raise_for_status()
    urls = re.findall(r'https://portal\.amfiindia\.com/spages/AverageMarketCapitalization\d{2}[A-Za-z]{3}\d{4}\.xlsx', page.text)
    if not urls:
        raise ValueError('AMFI workbook link unavailable; refusing an unfiltered universe.')
    url = max(set(urls), key=lambda u: datetime.strptime(re.search(r'(\d{2}[A-Za-z]{3}\d{4})\.xlsx', u)[1], '%d%b%Y'))
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    path = runtime/'market-cap-source.xlsx'
    path.write_bytes(response.content)
    data = read_cap_workbook(path)
    age = (today-date.fromisoformat(data['as_of'])).days
    if age < 0 or age > 220:
        raise ValueError('Market-cap snapshot is future-dated or older than 220 days; refresh source.')
    data.update(source_url=url, source_page=AMFI_PAGE, fetched_on=str(today))
    save_json(cached, data)
    return data


def filter_capitalisations(instruments, caps, threshold):
    selected, excluded = {}, []
    for token, instrument in instruments.items():
        symbol = instrument['symbol'].rsplit('-', 1)[0]
        info = caps['stocks'].get(symbol)
        reason = 'missing_market_cap' if info is None else 'at_or_below_market_cap_floor' if info['market_cap_crore'] <= threshold else None
        if reason:
            excluded.append({'symbol': instrument['symbol'], 'token': token, 'reason': reason})
            continue
        selected[token] = {**instrument, **info, 'market_cap_as_of': caps['as_of'],
                           'market_cap_basis': caps['basis']}
    return selected, excluded


def record_universe(instruments, runtime, cfg, excluded=None, caps=None):
    for i, instrument in enumerate(instruments.values()):
        instrument['coverage'] = 'stream' if i < 3000 else 'historical_poll'
    save_json(runtime/'universe.json', list(instruments.values()))
    excluded = excluded or []
    save_json(runtime/'universe-excluded.json', excluded)
    summary = {'securities': len(instruments), 'min_market_cap_crore': cfg.get('min_market_cap_crore', 0),
               'excluded_counts': dict(Counter(row['reason'] for row in excluded)),
               'categories': dict(Counter(row.get('cap_category', 'unclassified') for row in instruments.values())),
               'cap_as_of': caps['as_of'] if caps else None,
               'cap_basis': caps['basis'] if caps else None,
               'cap_source': caps.get('source_url') if caps else None,
               'note': 'Capitalisation is a dated six-month average, not current spot market cap.' if caps else ''}
    if caps:
        matched = {row['symbol'].rsplit('-', 1)[0] for row in instruments.values()}
        unmatched = [{'symbol': symbol, **row} for symbol, row in caps['stocks'].items()
                     if row['market_cap_crore'] > cfg['min_market_cap_crore'] and symbol not in matched]
        save_json(runtime/'universe-cap-unmatched.json', unmatched)
        summary['eligible_cap_symbols_absent_from_angel_series'] = len(unmatched)
    save_json(runtime/'universe-summary.json', summary)
    return instruments
