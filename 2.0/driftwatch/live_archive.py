"""Full-day live archives; broker-confirmed and mixed screening bars stay separate."""
from datetime import timedelta
from threading import RLock

from .sessions import IST, is_candle_open, session_bounds
from .universe import save_json
from .week import packed


class LiveArchive:
    def __init__(self, folder, day, tokens):
        self.folder, self.day = folder, day
        self.tokens = list(tokens)
        self.lock = RLock()
        self.rows = {'broker': {}, 'screening': {}}
        for source in self.rows:
            (folder/f'{source}-candles').mkdir(parents=True, exist_ok=True)

    def record(self, source, token, candles):
        selected = [c for c in candles if c.time.astimezone(IST).date() == self.day
                    and is_candle_open(c.time)]
        if not selected:
            return
        with self.lock:
            saved = self.rows[source].setdefault(str(token), {})
            saved.update({c.time: c for c in selected})
            ordered = [saved[t] for t in sorted(saved)]
            save_json(self.folder/f'{source}-candles'/f'{token}.json', packed(ordered))

    def coverage(self, now):
        start, end = session_bounds(self.day)
        expected = [start+timedelta(minutes=5*i) for i in range(75)
                    if start+timedelta(minutes=5*(i+1), seconds=8) <= min(now, end+timedelta(seconds=8))]
        with self.lock:
            rows = []
            for token in self.tokens:
                broker = self.rows['broker'].get(token, {})
                screening = self.rows['screening'].get(token, {})
                rows.append(dict(token=token, broker_bars=len(broker), screening_bars=len(screening),
                                 broker_opening_present=start in broker,
                                 screening_opening_present=start in screening,
                                 broker_missing_closed_opens=[t.isoformat() for t in expected if t not in broker]))
            result = dict(day=str(self.day), as_of=now.isoformat(), expected_closed_bars=len(expected),
                          securities=len(self.tokens),
                          broker_tokens=sum(r['broker_bars'] > 0 for r in rows),
                          broker_opening_tokens=sum(r['broker_opening_present'] for r in rows),
                          broker_complete_tokens=sum(bool(expected) and not r['broker_missing_closed_opens'] for r in rows),
                          screening_tokens=sum(r['screening_bars'] > 0 for r in rows),
                          note='Screening bars may mix quote samples and broker seeds. Only broker-candles are authoritative. Missing bars are never fabricated.',
                          per_security=rows)
            save_json(self.folder/'data-coverage.json', result)
            return {k:v for k,v in result.items() if k != 'per_security'}
