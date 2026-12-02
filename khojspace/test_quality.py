import unittest
from datetime import date
from quality import *

class QualityTests(unittest.TestCase):
    def setUp(self): self.now=date(2026,12,2)
    def test_boundary(self):
        self.assertTrue(eligible(posting_window('2026-09-03',self.now),self.now))
        self.assertFalse(eligible(posting_window('2026-09-02',self.now),self.now))
        self.assertFalse(eligible(posting_window('2026-09-03',self.now),date(2026,12,3)))
    def test_relative(self):
        w=posting_window('1 week ago',self.now)
        self.assertEqual(w,(date(2026,11,18),date(2026,11,25)))
        self.assertTrue(eligible(w,self.now))
        self.assertFalse(eligible(posting_window('3 months ago',self.now),self.now))
    def test_unknown_date(self):
        self.assertFalse(eligible(posting_window(None,self.now),self.now))
        self.assertIsNone(posting_window('Last Update: 1 week ago',self.now))
        self.assertIsNone(posting_window('2026-12-03',self.now))
    def test_distance(self):
        self.assertAlmostEqual(distance_km(*CENTER),0)
        self.assertAlmostEqual(distance_km(CENTER[0]+.01,CENTER[1]),1.112,places=3)
        self.assertIsNone(distance_km(None,None))
        self.assertIsNone(distance_km(float('nan'),0))
    def test_filters(self):
        p={'posted_earliest':'2026-11-20','posted_latest':'2026-11-20','rent':40000,'rooms':4,'distance':1.8,'area':'Satdobato'}
        self.assertTrue(matches(p,budget=40000,rooms=3,radius=2,area='Satdobato',as_of=self.now))
        self.assertFalse(matches(p,budget=39999,as_of=self.now))
        self.assertFalse(matches(p,rooms=5,as_of=self.now))
        self.assertFalse(matches(p,radius=1,as_of=self.now))
        self.assertFalse(matches(dict(p,distance=None),radius=2,as_of=self.now))
        self.assertTrue(matches(dict(p,distance=None),as_of=self.now))
        self.assertFalse(matches(dict(p,rent=None),budget=40000,as_of=self.now))
    def test_url(self):
        self.assertEqual(canonical_url('https://Example.com/listing/?utm_source=x&id=8#photo'),'https://example.com/listing?id=8')
        self.assertIsNone(canonical_url('javascript:alert(1)'))
if __name__=='__main__': unittest.main(verbosity=2)
