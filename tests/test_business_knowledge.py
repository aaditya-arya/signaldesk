"""Isolated relationship/routing fixtures; never real research facts or outcomes."""
import copy
import unittest
from server.business_knowledge import active_relationships,discover,make_relationship
from server import research_store as store


def edge(subject='company:A',predicate='operates_in',target='sector:T',geo='geography:IN',known='2024-01-01T23:59:59+05:30'):
    return {'id':subject+predicate+target,'subject':subject,'predicate':predicate,'object':target,
        'known_from':known,'valid_from':None,'valid_to':None,'status':'source_supported_provisional',
        'geographies':[geo] if geo else [],'source_url':'https://example.invalid/isolated',
        'source_id':'fixture','quote':'Isolated test only','page':1}


def graph(edges):
    entities=[{'id':'company:A','type':'listed_company','name':'Isolated company A'},
        {'id':'company:B','type':'listed_company','name':'Isolated company B'},
        {'id':'subsidiary:S','type':'subsidiary','name':'Isolated subsidiary'}]
    known={e['id'] for e in entities}
    entities += [{'id':r['object'],'type':'isolated_target','name':r['object']} for r in edges if r['object'] not in known and not known.add(r['object'])]
    return {'entities':entities, 'relationships':edges}


def development(kind='transmission_investment_plan',target='sector:T',geo='geography:IN'):
    return {'event_type':kind,'target_entities':[target],'geographies':[geo] if geo else [],
        'public_at':'2024-06-01T18:00:00+05:30','title':'Isolated hypothetical fixture',
        'source_text_for_name_check':'No listed companies are mentioned in this isolated fixture.'}


class BusinessKnowledgeTests(unittest.TestCase):
    def test_discovers_company_not_named_in_catalyst_without_market_prediction(self):
        result=discover(graph([edge()]),development())
        c=result['candidates'][0]
        self.assertFalse(c['company_mentioned_in_catalyst'])
        self.assertIsNone(c['market_reaction_probability'])
        self.assertIsNone(c['financial_materiality']['earnings_impact'])
        self.assertFalse(c['external_delivery'])
        self.assertIn('not a prediction',c['preview'])

    def test_subsidiary_route_and_business_geography_stay_on_same_actor(self):
        edges=[edge(predicate='owns_subsidiary',target='subsidiary:S',geo=None),
            edge(subject='subsidiary:S',geo='geography:SE')]
        g=graph(edges)
        self.assertEqual(discover(g,development())['candidates'],[])
        c=discover(g,development(geo='geography:SE'))['candidates'][0]
        self.assertEqual(c['connection_type'],'via_subsidiary')
        self.assertEqual(len(c['paths'][0]),2)

    def test_future_old_expired_and_disputed_evidence_cannot_route(self):
        future=edge(known='2024-07-01T00:00:00+05:30')
        old=edge(known='2021-01-01T00:00:00+05:30')
        expired=edge();expired['valid_to']='2024-05-01T00:00:00+05:30'
        disputed=edge();disputed['status']='disputed'
        self.assertEqual(active_relationships(graph([future,old,expired,disputed]),development()['public_at']),[])

    def test_common_customer_does_not_establish_competitor_or_beneficiary(self):
        g=graph([edge(predicate='supplies_to',target='organization:C')])
        self.assertEqual(discover(g,development(target='organization:C'))['candidates'],[])

    def test_producer_consumer_can_have_opposing_conditional_directions(self):
        g=graph([edge(predicate='consumes',target='material:M',geo=None),
            edge(subject='company:B',predicate='produces',target='material:M',geo=None)])
        c=discover(g,development('input_price_increase','material:M',None))['candidates']
        self.assertIn('cost pressure',c[0]['fundamental_direction'])
        self.assertIn('Potential benefit',c[1]['fundamental_direction'])
        c=discover(g,development('input_price_decrease','material:M',None))['candidates']
        self.assertIn('Potential benefit',c[0]['fundamental_direction'])
        self.assertIn('realization pressure',c[1]['fundamental_direction'])

    def test_ownership_cycle_is_bounded(self):
        g=graph([edge(predicate='owns_subsidiary',target='subsidiary:S',geo=None),
            edge(subject='subsidiary:S',predicate='owns_subsidiary',target='company:A',geo=None)])
        self.assertEqual(discover(g,development())['candidates'],[])

    def test_relationship_requires_exact_quote_hash_and_bound_document(self):
        raw=b'<p>An isolated business uses steel.</p>'
        s={'id':'s','content':raw,'content_type':'text/html','sha256':store.fingerprint(raw),'url':'https://example.invalid'}
        d={'id':'s','public_at':'2024-01-01T23:59:59+05:30'}
        spec={'subject':'company:A','predicate':'consumes','object':'material:M','source_id':'s','quote':'uses steel','geographies':[]}
        r=make_relationship(spec,s,d);self.assertEqual(r['known_from'],d['public_at'])
        self.assertFalse(r['independently_verified'])
        bad=copy.deepcopy(spec);bad['quote']='uses copper'
        with self.assertRaises(ValueError):make_relationship(bad,s,d)
        with self.assertRaises(ValueError):make_relationship(spec,{**s,'content':b'changed'},d)
        with self.assertRaises(ValueError):make_relationship(spec,s,{**d,'id':'other'})

    def test_unsupported_catalyst_does_not_fabricate_mapping(self):
        result=discover(graph([edge()]),development('unimplemented_trade_restrictions'))
        self.assertEqual(result['status'],'unsupported_catalyst_type')
        self.assertEqual(result['candidates'],[])


if __name__=='__main__':unittest.main()
