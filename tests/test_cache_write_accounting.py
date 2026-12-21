"""Synthetic token accounting fixtures; these are not API observations."""
import sqlite3
import unittest
from types import SimpleNamespace
from fortune_chests.models import DataError
from fortune_chests.orchestration.performance import Performance, usage_summary

class CacheWriteAccountingTests(unittest.TestCase):
    def measure(self, **usage):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        price={'models':['fixture'],'input_usd_per_million':'2','cached_input_usd_per_million':'.1',
               'output_usd_per_million':'10','cache_write_30m_usd_per_million':'2.5',
               'cache_write_12h_usd_per_million':'5','require_cache_write_usage':True,'default_cache_write_ttl':'30m'}
        metrics=Performance(db,price)
        metrics.event('test',1,'started',{'attempt_id':'fixture','real_api':True,'model_requested':'fixture'})
        metrics.event('test',1,'completed',{'attempt_id':'fixture','seconds':.1,'model_returned':'fixture',
            'service_tier':'default','input_tokens':12000,'cached_input_tokens':4000,'output_tokens':100,**usage})
        return metrics.snapshot('test')
    def test_disjoint_cache_write_charges(self):
        result=self.measure(cache_write_tokens=7000,cache_write_30m_tokens=3000,cache_write_12h_tokens=4000)
        self.assertEqual(result['estimated_api_cost_usd'],'0.0309')
    def test_verified_default_ttl(self):
        result=self.measure(cache_write_tokens=7000)
        self.assertEqual(result['estimated_api_cost_usd'],'0.0209')
    def test_unknown_write_usage_withholds_cost(self):
        self.assertIsNone(self.measure()['estimated_api_cost_usd'])
    def test_inconsistent_write_detail_rejected(self):
        with self.assertRaises(DataError):self.measure(cache_write_tokens=7000,cache_write_30m_tokens=1,cache_write_12h_tokens=2)
    def test_provider_usage_fields(self):
        result=usage_summary(SimpleNamespace(usage={'input_tokens':12,'output_tokens':1,'input_tokens_details':{
            'cached_tokens':4,'cache_write_tokens':7,'cache_write_tokens_details':{'ttl_30m_tokens':3,'ttl_12h_tokens':4}}}))
        self.assertEqual(result['cache_write_tokens'],7)
        self.assertEqual(result['cache_write_12h_tokens'],4)
