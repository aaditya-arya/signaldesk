"""Operational regressions. Fixtures are not historical financial observations."""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from server import live_paper as live, research_store as store
from tools.complete_intelligence_cycles import comparable_memory


class PriorityRecoveryTests(unittest.TestCase):
    def test_stalled_source_does_not_block_other_source_or_spawn_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            service=live.LivePaper(path=Path(folder)/'live.db',research_path=Path(folder)/'research.db')
            live.controls(service.path,{'collectors':True})
            stalled=threading.Event();entered=threading.Event();other=threading.Event();calls=[]
            def collect(provider):
                calls.append(provider)
                if provider=='nse':
                    entered.set();stalled.wait(3)
                else:other.set()
            with patch('server.live_paper.SOURCES',{'nse':{},'bse':{}}),patch.object(service,'collect_source',side_effect=collect):
                try:
                    service.collect();self.assertTrue(entered.wait(1));self.assertTrue(other.wait(1))
                    service.collect();self.assertEqual(calls.count('nse'),1)
                finally:
                    stalled.set()
                    for thread in service.source_threads.values():thread.join(2)

    def test_historical_return_uses_peer_issuer_not_current_subject(self):
        analysis={'event_source':{'public_at':'2026-12-14T04:00:00+00:00'},
                  'development':{'title':'Transmission contract award','economic_development':'Transmission contract award increases order backlog','products':['transmission'],'industries':['engineering']},
                  'reasoning':{'hypotheses':[{'company_id':'CURRENT'}]}}
        memory=[{'id':'peer-event','public_at':'2024-01-01T04:00:00+00:00','source_id':'fixture-source','source_sha256':'fixture-hash','url':'https://example.invalid/fixture',
                 'companies':['PEER'],'development':{'title':'Transmission contract award','economic_development':'Transmission contract award increases order backlog'}}]
        with patch('tools.complete_intelligence_cycles.company_symbols',return_value={'CURRENT':'CURRENT-EQ','PEER':'PEER-EQ'}),patch('tools.complete_intelligence_cycles.observe',return_value={'status':'fixture_outcome'}) as observe:
            results=comparable_memory(analysis,memory,{})
        self.assertEqual(len(results),1);observe.assert_called_once_with({},'PEER-EQ',memory[0]['public_at'])
        self.assertEqual(results[0]['outcomes'][0]['company_id'],'PEER')

