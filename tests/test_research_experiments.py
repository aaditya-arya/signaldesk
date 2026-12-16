"""Isolated method fixtures. Never training data or reported research results."""
import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server.research_experiments import assign_tiers, split, describe, correlation, assess, evaluate_fold


PROTOCOL=json.loads((Path(__file__).resolve().parents[1]/'research/experimental-protocol.json').read_text())


def fixture(index=1, company='A'):
    day=f'2024-01-{index:02d}'
    return {'id':str(index),'event':{'public_lower':day+'T00:00:00+05:30','public_at':day+'T23:59:59+05:30',
        'company':company,'order_value_cr':10,'identity_key':str(index),'kind':'win','contract_status':'confirmed_candidate',
        'event_class':'confirmed_order_candidate','segment':'transmission','economic_development':'test only','source_url':'https://example.invalid',
        'source_sha256':'fixture','pdf_date':day,'title':'Isolated fixture'},
        'facts':{},'features':{'missing':[],'materiality_pct':index,'net_debt_to_annual_revenue':.2,
            'annual_ebitda_margin_pct':8,'optional_model_inputs':{'debt_change_to_annual_revenue':index/100}},
        'outcomes':{'1D':{'outcome_public_after':day+'T23:59:59+05:30','label':index%2,
            'excess_return_pct':(-1)**index,'stock_return_pct':(-1)**index}},
        'flags':[],'eligibility':'provisional','research_verified':False,'eligible_for_training':False,
        'experimental_evidence':{'tier':'C','experimental_model_eligible':True},
        'volume_context':{'last_session_vs_prior20_median':index/4}}


class ExperimentalResearchTests(unittest.TestCase):
    def test_same_day_grouping_and_outcome_purge(self):
        rows=[fixture(i) for i in range(1,16)];rows.append(copy.deepcopy(rows[9]));rows[-1]['id']='same-day'
        rows[0]['outcomes']['1D']['outcome_public_after']='2024-01-25T23:59:59+05:30'
        train,test,purged,cut=split(rows,PROTOCOL)
        self.assertIn(rows[0],purged)
        self.assertEqual({r['event']['public_lower'][:10] for r in train}&{r['event']['public_lower'][:10] for r in test},set())
        self.assertTrue(all(r['outcomes']['1D']['outcome_public_after'][:10]<cut for r in train))

    def test_company_holdout_excludes_issuer_before_fit(self):
        rows=[fixture(i,'A' if i%2 else 'B') for i in range(1,21)]
        train,test,_,_=split(rows,PROTOCOL,'B')
        self.assertEqual({r['event']['company'] for r in train},{'A'})
        self.assertEqual({r['event']['company'] for r in test},{'B'})

    def test_missing_values_not_financial_zero_or_counted_in_descriptions(self):
        rows=[fixture(i) for i in range(1,8)]
        rows[0]['features']['materiality_pct']=None
        result=describe(rows,PROTOCOL)
        self.assertEqual(result['materiality_pct']['n'],6)
        self.assertEqual(result['materiality_pct']['missing'],1)
        self.assertIsNone(correlation([(1,2)]*5))

    def test_evidence_tiers_do_not_promote_verified_or_alert_state(self):
        r=fixture();before=copy.deepcopy(r)
        with tempfile.TemporaryDirectory() as d,patch('server.research_experiments.publication_audit',return_value=({},[],{})):
            result=assign_tiers([r],Path(d),{})
        self.assertEqual(r['experimental_evidence']['tier'],'C')
        self.assertEqual(r['eligible_for_training'],before['eligible_for_training'])
        self.assertEqual(r['research_verified'],False)
        self.assertFalse(r['experimental_evidence']['experimental_model_eligible'])
        self.assertEqual(result['event_counts'],{'C':1})

    def test_later_exchange_financial_evidence_excludes_event(self):
        from server import research_store as store
        r=fixture(2);raw=b'original'
        f={'id':'f','source_id':'s','source_sha256':store.fingerprint(raw),'basis':'consolidated',
            'value':100,'public_at':'2024-01-01T23:59:59+05:30'}
        r['facts']={'annual_revenue_cr':f}
        p={'f':{'exchange_published_at':'2024-01-03T12:00:00+05:30','issuer_source_sha256':f['source_sha256'],'claim_value':100}}
        with tempfile.TemporaryDirectory() as d,patch('server.research_experiments.publication_audit',return_value=(p,[],{})):
            assign_tiers([r],Path(d),{'s':{'content':raw}})
        self.assertEqual(r['experimental_evidence']['tier'],'D')
        self.assertFalse(r['experimental_evidence']['experimental_model_eligible'])

    def test_unknown_amount_is_retained_as_provisional_not_false_conflict(self):
        r=fixture();r['eligibility']='raw';r['flags']=['order_amount_unknown_or_range']
        r['event']['order_value_cr']=None;r['features']['missing']=['materiality_pct'];r['outcomes']={}
        with tempfile.TemporaryDirectory() as d,patch('server.research_experiments.publication_audit',return_value=({},[],{})):
            assign_tiers([r],Path(d),{})
        self.assertEqual(r['experimental_evidence']['tier'],'C')
        self.assertFalse(r['experimental_evidence']['experimental_model_eligible'])

    def test_no_selection_no_cost_result_and_no_portfolio_claim(self):
        m=assess([{'p':.3,'label':0,'excess_return_pp':-1,'stock_return_pct':-2}],PROTOCOL)
        self.assertEqual(m['hypothetical_long_trades'],0)
        self.assertIsNone(m['mean_selected_stock_return_after_cost_pct']['50'])
        self.assertIsNone(m['portfolio_drawdown'])

    @unittest.skipUnless(importlib.util.find_spec('sklearn'),'Research environment runs actual fit test')
    def test_real_fit_has_train_only_scaling_and_past_only_memory(self):
        rows=[fixture(i,'A' if i%3 else 'B') for i in range(1,22)]
        # This extreme observation is exclusively in the test period.
        rows[-1]['features']['materiality_pct']=1000000
        result=evaluate_fold(rows,PROTOCOL)
        self.assertEqual(result['status'],'experimental_only')
        fit=result['models']['logistic_order_size']['fit']
        self.assertLess(fit['scaler_means'][0],1)
        self.assertFalse(result['calibration_model_fitted'])
        by_id={r['id']:r for r in rows}
        for row in result['memory_audit']:
            for match in row['matches']:
                self.assertIn(match['id'],result['train_ids'])
                self.assertLess(match['outcome_public_after'],by_id[row['id']]['event']['public_lower'])


if __name__=='__main__':unittest.main()
