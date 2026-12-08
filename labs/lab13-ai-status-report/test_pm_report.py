import unittest
import pm_report as pm

class ReportTests(unittest.TestCase):
    def test_prs_are_not_issues(self):
        facts=pm.metrics('2026-11-16','2026-11-23')
        self.assertEqual(facts['metrics']['M1_merged_prs'],13)
        self.assertEqual(facts['metrics']['M3_closed_unique_issues'],0)
        self.assertEqual(facts['metrics']['M4_open_issues_at_end'],1)

    def test_week_boundary(self):
        facts=pm.metrics('2026-11-23','2026-11-30')
        self.assertEqual(facts['metrics']['M1_merged_prs'],3)
        self.assertEqual(facts['metrics']['M2_commits_on_main'],6)
        self.assertEqual(facts['open_issues'][0]['age_days'],11.47)

    def test_truncated_json_rejected(self):
        self.assertEqual(pm.validate_output('{"claims": ['),['invalid_json'])

    def test_actual_historical_shape_rejected(self):
        self.assertEqual(pm.validate_output('{"C1":"8"}'),['missing_claims_array'])

    def test_duplicates_rejected(self):
        import json
        result=pm.validate_output(json.dumps({'claims':[{'id':'C6','text':'x','sources':['M1']}]*6}))
        self.assertIn('incorrect_claim_ids',result)

if __name__=='__main__': unittest.main()
