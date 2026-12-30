import unittest
from server.alert_quality import compact_money,event_dates
from server import news_importance as gate,live_paper as live

class AlertQualityTests(unittest.TestCase):
    def test_compact_explicit_rupees_preserves_existing_units(self):
        self.assertEqual(compact_money('Rs. 1,260,000,000 excluding GST'),'₹126 Cr excluding GST')
        self.assertEqual(compact_money('INR 599,75,31,712 including GST'),'₹599.75 Cr including GST')
        self.assertEqual(compact_money('INR 1,56,44,66,189.83'),'₹156.45 Cr')
        self.assertEqual(compact_money('₹126 crore; USD 7000000; 20261218'),'₹126 crore; USD 7000000; 20261218')

    def assessment(self,text,title='Company order',provider='nse'):
        event={'title':title,'description':'','provider':provider,'published_at':'2026-12-18T08:36:01+00:00','url':'https://example.com/filing'}
        pack={'source_id':'test','pages':[{'page':1,'text':text}]}
        return gate.assess(event,pack,None,live.DEFAULTS)

    def test_old_contract_cannot_be_fresh_alert(self):
        text='DateOfOccurrenceOfEventOrInformation [contextRef=MainI]: 2026-09-18\nAmountOfTheOrdersOrContracts: 1260000000'
        r=self.assessment(text)
        self.assertEqual(r['novelty'],'historical_event_republished')
        self.assertNotEqual(r['decision'],'deliver')

    def test_rate_minutes_not_new_policy(self):
        r=self.assessment('MPC voted to increase the policy repo rate by 50 basis points.',title='Minutes of the Monetary Policy Committee Meeting',provider='rbi')
        self.assertEqual(r['event_type'],'policy_minutes')
        self.assertNotEqual(r['decision'],'deliver')

    def test_existing_insolvency_not_new_admission(self):
        r=self.assessment('Prior intimation of Committee of Creditors meeting scheduled today. Under Corporate Insolvency Resolution Process.')
        self.assertEqual(r['decision'],'suppress')
        r=self.assessment('Union Bank assigned rights to asset reconstruction company. Assignment agreement; existing CIRP.')
        self.assertEqual(r['event_type'],'debt_assignment')
        self.assertNotEqual(r['decision'],'deliver')

    def test_weather_message_explains_dates_and_timestamp(self):
        from server.commodity_alerts import weather_decisions,render
        from datetime import datetime,timedelta,timezone
        issue=datetime(2026,12,17,18,tzinfo=timezone.utc)
        daily={}
        for i in range(15):
            d=(datetime(2026,12,18)+timedelta(days=i)).date().isoformat()
            daily[d]={'hdd':{'previous':8.,'latest':12.},'cdd':{'previous':0.,'latest':0.}}
        run={'latest_issued_at':issue.isoformat(),'latest_acquired_at':(issue+timedelta(hours=6)).isoformat(),
             'daily':daily,'latest_source':'https://example.com/weather'}
        # Exercise production generator using an isolated numerical fixture.
        try:items=list(weather_decisions({'gfs':run},issue+timedelta(hours=7)))
        except KeyError as exc:self.fail(f'Fixture lacks generator input: {exc}')
        medium=next(i for i in items if i['horizon']=='medium')
        text=render(medium)
        self.assertIn('28 Dec',text)
        self.assertIn('1 Jan 2027',text)
        self.assertIn('Days 11–15',text)
        self.assertIn('17 Dec 18Z',text)
        self.assertIn('NATURAL GAS',text)
        self.assertNotIn('<b>Supporting factors</b>',text)
        self.assertNotIn('<b>Monitoring</b>',text)
        self.assertNotIn('USD/INR',text)
        self.assertLess(len(text),1400)

    def test_short_equity_message_preserves_amount_time_risk_source(self):
        event={'title':'Example','provider':'nse','published_at':'2026-12-18T08:36:01+00:00','url':'https://example.com/source'}
        assessment={'decision':'deliver','issuer':{'name':'Example Ltd','ticker':'EXAMPLE'},'direction':'potentially_positive',
            'event_type':'order_win','what_happened':'Received a contract worth Rs. 1,260,000,000 excluding GST.',
            'why_it_matters':'Adds contract visibility; realized revenue depends on execution.',
            'risks':['Contract margin is undisclosed.'],'unknowns':[],'financial_context':{}}
        text=gate.render(event,assessment)
        self.assertIn('126 Cr',text)
        self.assertIn('excluding GST',text)
        self.assertIn('18 Dec',text)
        self.assertIn('IST',text)
        self.assertIn('Contract margin is undisclosed.',text)
        self.assertIn('https://example.com/source',text)
        self.assertLess(len(text),800)
