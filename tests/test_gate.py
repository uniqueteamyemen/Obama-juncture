import importlib.util, sys, unittest
from pathlib import Path
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('gate',Path(__file__).parents[1]/'scripts'/'run_gate.py')
g=importlib.util.module_from_spec(spec); sys.modules['gate']=g; spec.loader.exec_module(g)

class GateTests(unittest.TestCase):
    def event(self):
        return {'event_id':'T-1','date':'2008-11-04','date_precision':'day',
                'event_description':'Voters elected Barack Obama as President in the 2008 general election.',
                'category':'Political','sub_category':'Election','decision_type':'formative',
                'decision_actor':'Voters','impact_scope':'national',
                'source_url':'https://www.archives.gov/electoral-college/2008','source_type':'primary',
                'included_reason':'National Archives electoral record documents the 2008 result.','interpretation':''}

    def test_offline_never_passes(self):
        row=self.event()
        r=g.inspect_event(row,{row['source_url']:{'source_level':'1','source_type':'primary'}},True)
        self.assertEqual(r.status,'gate:flagged')
        self.assertEqual(r.access,'not_checked')

    def test_semantic_mismatch_flagged(self):
        row=self.event(); reg={row['source_url']:{'source_level':'1','source_type':'primary'}}
        with patch.object(g,'fetch_source',return_value=('accessible','Indian Health Care Improvement Act reauthorization statement.','')):
            r=g.inspect_event(row,reg)
        self.assertNotEqual(r.status,'gate:passed')
        self.assertTrue(any('semantic source support' in x for x in r.issues))

    def test_supported_source_can_pass(self):
        row=self.event(); reg={row['source_url']:{'source_level':'1','source_type':'primary'}}
        body='Voters elected Barack Obama as President in the 2008 general election. 2008 Electoral College results.'
        with patch.object(g,'fetch_source',return_value=('accessible',body,'')):
            r=g.inspect_event(row,reg)
        self.assertEqual(r.status,'gate:passed')

    def test_invalid_calendar_date_rejected(self):
        self.assertFalse(g.valid_date('2008-19-44','day'))

    def test_day_precision_requires_canonical_iso_format(self):
        self.assertFalse(g.valid_date('20081104','day'))
        self.assertFalse(g.valid_date('2008-1-04','day'))
        self.assertTrue(g.valid_date('2008-11-04','day'))

    def test_numeric_identifier_must_match_exactly(self):
        score,evidence,missing,phrase=g.semantic_match('President signed the Patient Protection and Affordable Care Act, Public Law 111-148 in 2010.','President Barack Obama signed the Patient Protection and Affordable Care Act in 2010.')
        self.assertIn('111-148',missing)
        self.assertTrue(phrase)

    def test_claim_has_no_event_date_requirement(self):
        row={'claim_id':'C-1','claim_statement':'A claim about the policy record',
             'source_url':'https://www.archives.gov/electoral-college/2008','source_type':'primary',
             'falsifier':'Evidence that disproves this claim'}
        reg={row['source_url']:{'source_level':'1','source_type':'primary'}}
        with patch.object(g,'fetch_source',return_value=('accessible','A claim about the policy record.','')):
            r=g.inspect_claim(row,reg)
        self.assertNotIn('D:invalid_date_or_precision',r.issues)
        self.assertTrue(any('analytical enrichment missing' in x for x in r.warnings))

    def test_source_type_registry_mismatch_flagged(self):
        row=self.event(); row['source_type']='secondary'
        reg={row['source_url']:{'source_level':'1','source_type':'primary'}}
        with patch.object(g,'fetch_source',return_value=('accessible','Voters elected Barack Obama as President in the 2008 general election.','')):
            r=g.inspect_event(row,reg)
        self.assertNotEqual(r.status,'gate:passed')

if __name__=='__main__':
    unittest.main(verbosity=2)
