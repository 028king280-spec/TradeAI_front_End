"""Isolated fixtures only; no production market samples or training writes."""
import unittest
from datetime import datetime, timezone, timedelta
from app.services.index_stock_focus import parse_members, valid_quote, summarize

class FocusTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 1, 6, tzinfo=timezone.utc)
        self.q = dict(currentPrice=100, changePercent=2, dataStatus='LIVE', provider='test-fixture', timestamp=self.now.isoformat())

    def test_csv_identity_and_duplicates(self):
        header = 'Company Name,Industry,Symbol,Series,ISIN Code\n'
        rows = [f'Company {i},Sector,S{i},EQ,INE{i:09d}' for i in range(50)]
        self.assertEqual(len(parse_members(header+'\n'.join(rows),'NIFTY50')),50)
        with self.assertRaises(ValueError): parse_members(header+'\n'.join(rows[:-1]),'NIFTY50')
        with self.assertRaises(ValueError): parse_members(header+'\n'.join(rows[:-1]+[rows[0]]),'NIFTY50')
        with self.assertRaises(ValueError): parse_members('<html>blocked</html>','NIFTY50')

    def test_live_freshness_and_future(self):
        self.assertIsNotNone(valid_quote(self.q,self.now,self.now.date()))
        for delta in (-301,1):
            self.assertIsNone(valid_quote({**self.q,'timestamp':(self.now+timedelta(seconds=delta)).isoformat()},self.now,self.now.date()))

    def test_fake_missing_nan_quotes(self):
        for changes in ({'is_mock':True},{'is_synthetic':True},{'currentPrice':float('nan')},{'changePercent':float('nan')},{'dataStatus':'UNKNOWN'},{'timestamp':None},{'provider':None}):
            self.assertIsNone(valid_quote({**self.q,**changes},self.now,self.now.date()))

    def test_eod_session(self):
        eod={**self.q,'dataStatus':'MARKET_CLOSED','tradingSessionDate':'2026-12-01'}
        self.assertIsNotNone(valid_quote(eod,self.now,self.now.date()))
        self.assertIsNone(valid_quote({**eod,'tradingSessionDate':'2026-11-30'},self.now,self.now.date()))

    def test_scope_sort_and_partial_breadth(self):
        members=[{'symbol':s} for s in ('A','B','C','D')]
        result=summarize(members,{'A':self.q,'B':{**self.q,'changePercent':-3},'D':{**self.q,'changePercent':0},'OUTSIDE':self.q},self.now,self.now.date())
        self.assertEqual([m['symbol'] for m in result['items']],['B','A','D','C'])
        self.assertEqual(result['coverage'],dict(total=4,available=3,advancing=1,declining=1,unchanged=1))
        self.assertIsNone(result['weightedContribution'])
        self.assertFalse(result['predictionEnabled'])

class RouteTests(unittest.TestCase):
    def test_readonly_contract_and_index_validation(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from unittest.mock import AsyncMock, patch
        from app.api.routes.stocks import router
        app=FastAPI()
        app.include_router(router, prefix='/api')
        with TestClient(app) as client, patch('app.services.index_stock_focus.get_focus', new=AsyncMock(return_value={'index':'NIFTY50','items':[],'mode':'OBSERVATION_ONLY'})):
            response=client.get('/api/stocks/index-focus?index=NIFTY50')
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['data']['mode'],'OBSERVATION_ONLY')
            self.assertEqual(client.get('/api/stocks/index-focus?index=OTHER').status_code,422)
            self.assertEqual(client.post('/api/stocks/index-focus').status_code,405)

class SourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_source_failure_no_fabricated_members(self):
        import httpx
        from unittest.mock import AsyncMock, patch
        from app.services.index_stock_focus import get_focus
        with patch('app.services.index_stock_focus.CacheService.get',new=AsyncMock(return_value=None)), patch('app.services.index_stock_focus.CacheService.set',new=AsyncMock()), patch('httpx.AsyncClient.get',new=AsyncMock(side_effect=httpx.ConnectError('isolated fixture'))):
            result=await get_focus('NIFTY50')
        self.assertEqual(result['items'],[])
        self.assertEqual(result['dataStatus'],'UNAVAILABLE')
        self.assertFalse(result['predictionEnabled'])

if __name__ == '__main__': unittest.main()

