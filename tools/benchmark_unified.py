"""Offline fixture workload; never starts workers or calls external providers."""
from __future__ import annotations

import ctypes
import json
import os
import sqlite3
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server import intelligence_memory as memory, learning_feedback, live_paper, research_store


def rss_bytes() -> int | None:
    if os.name == 'posix':
        try:
            for line in Path('/proc/self/status').read_text().splitlines():
                if line.startswith('VmRSS:'):
                    return int(line.split()[1])*1024
        except OSError:
            return None
    if os.name == 'nt':
        class Counters(ctypes.Structure):
            _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong),
                      ('PeakWorkingSetSize',ctypes.c_size_t),('WorkingSetSize',ctypes.c_size_t),
                      ('QuotaPeakPagedPoolUsage',ctypes.c_size_t),('QuotaPagedPoolUsage',ctypes.c_size_t),
                      ('QuotaPeakNonPagedPoolUsage',ctypes.c_size_t),('QuotaNonPagedPoolUsage',ctypes.c_size_t),
                      ('PagefileUsage',ctypes.c_size_t),('PeakPagefileUsage',ctypes.c_size_t)]
        value=Counters();value.cb=ctypes.sizeof(value)
        get_handle=ctypes.windll.kernel32.GetCurrentProcess
        get_handle.restype=ctypes.c_void_p
        get_memory=ctypes.windll.psapi.GetProcessMemoryInfo
        get_memory.argtypes=(ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong)
        if get_memory(get_handle(),ctypes.byref(value),value.cb):
            return int(value.WorkingSetSize)
    return None


def run(*, equity_events=2500, commodity_events=250, queued_jobs=1000) -> dict:
    with tempfile.TemporaryDirectory(prefix='signaldesk-unified-benchmark-') as folder:
        root=Path(folder);live=root/'live.sqlite3';memo=root/'memory.sqlite3'
        peak=[rss_bytes() or 0];stop=threading.Event()
        def sample():
            while not stop.wait(.02):peak[0]=max(peak[0],rss_bytes() or 0)
        monitor=threading.Thread(target=sample,daemon=True);monitor.start()
        cpu=time.process_time();wall=time.perf_counter()
        live_paper.initialize(live);memory.initialize(memo)
        at=datetime(2026,12,20,tzinfo=timezone.utc).isoformat()
        with research_store.connect(live) as db:
            db.executemany('INSERT INTO live_news VALUES(?,?,?,?,?,?)',
                ((f'e{i}','fixture',at,at,'retained',json.dumps({'title':f'Fixture company {i}',
                    'source_url':f'https://example.invalid/{i}'})) for i in range(equity_events)))
            db.executemany('INSERT INTO live_jobs VALUES(?,?,?,?,?,?,?,?,?)',
                ((f'j{i}',f'e{i%equity_events}','fast','pending',0,0,0,'','{}') for i in range(queued_jobs)))
        for i in range(commodity_events):
            event={'id':f'c{i}','subject_kind':'commodity','subject_id':('natural_gas','crude_oil','gold','silver')[i%4],
                   'catalyst':'mocked_offline_release','published_at':at,'acquired_at':at}
            memory.add_event(memo,event)
            source={'url':f'https://example.invalid/release/{i}','sha256':memory.fingerprint(i),
                    'published_at':at,'acquired_at':at}
            sid=memory.add_source(memo,source);memory.attach_source(memo,event['id'],sid)
        feedback=learning_feedback.evaluate(memo,cutoff=datetime(2026,12,24,tzinfo=timezone.utc).isoformat(),horizon='5m')
        duration=time.perf_counter()-wall;cpu_used=time.process_time()-cpu
        stop.set();monitor.join(timeout=1)
        disk=sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
        return {'kind':'offline_fixture_not_live_capacity_proof','equity_events':equity_events,
                'commodity_events':commodity_events,'queued_jobs':queued_jobs,
                'wall_seconds':round(duration,3),'cpu_seconds':round(cpu_used,3),
                'peak_process_rss_bytes':peak[0],'sqlite_bytes':disk,
                'external_api_requests':0,'learning_status':feedback['status'],
                'aws_2gb_sufficiency':'unverified'}


if __name__=='__main__':print(json.dumps(run(),sort_keys=True))
