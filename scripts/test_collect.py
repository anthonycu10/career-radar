import unittest
from collect import make_job,score,relevant,years_required,canonical_url

class RankingTests(unittest.TestCase):
 def test_great_fit(self):
  j=make_job('Together AI','GTM Data Analytics Engineer','https://job-boards.greenhouse.io/togetherai/jobs/1?gh_src=tracking','San Francisco','Greenhouse Google','SQL Python dbt reporting dashboards for finance stakeholders. 1-3 years of experience')
  self.assertTrue(relevant(j));self.assertGreaterEqual(score(j)['score'],78)
 def test_senior_gap(self):
  j=make_job('Example','Senior Data Analyst','https://example.com/jobs/1','San Francisco','Example','SQL and Python required. 5+ years of experience')
  self.assertLess(score(j)['score'],65)
  self.assertTrue(score(j)['stretch'])
 def test_unsupported_location(self):
  j=make_job('Example','Data Analyst','https://example.com/jobs/1','London, UK','Jobright GitHub')
  self.assertFalse(relevant(j))
 def test_canonical(self):
  self.assertEqual(canonical_url('https://example.com/role?gh_src=ref&utm_source=x&id=2'),'https://example.com/role?id=2')
 def test_years(self):
  self.assertEqual(years_required('Qualifications: 4+ years of relevant experience'),4)
if __name__=='__main__':unittest.main()
