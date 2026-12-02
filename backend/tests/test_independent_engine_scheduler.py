"""Scheduler orchestration only. Stub engines, providers and sessions; no trades or training."""
import asyncio
import sys
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.jobs import market_refresh as jobs
from app.db import database

class IndependentSchedulerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(jobs.MarketCalendar, 'is_market_open', return_value=True))
        self.stack.enter_context(patch.object(jobs, 'get_market_data_provider', return_value=object()))
        self.stack.enter_context(patch.object(jobs, '_production_eval_lock', asyncio.Lock()))
        self.stack.enter_context(patch.object(jobs, '_master_eval_lock', asyncio.Lock()))
        self.stack.enter_context(patch.object(jobs, '_research_eval_lock', asyncio.Lock()))
        self.pipeline = AsyncMock(return_value={})
        self.master = SimpleNamespace(evaluate_and_trade=AsyncMock(), monitor_open_positions=AsyncMock())
        self.research = AsyncMock(side_effect=lambda *a: {'id':a[0], 'engineId':'fixture', 'qualified':False})
        self.stack.enter_context(patch.dict(sys.modules, {
            'app.options.pipeline_orchestrator': SimpleNamespace(execute_production_signal_pipeline=self.pipeline),
            'app.options.master_ai_engine': SimpleNamespace(master_ai_engine=self.master),
            'app.options.research_setup_engine': SimpleNamespace(evaluate_research_setup=self.research),
            'app.options.paper_trading.auto_execution_manager': SimpleNamespace(auto_paper_manager=SimpleNamespace(evaluate_and_admit=AsyncMock(return_value={}))),
        }))
        self.sessions=[]
        def factory():
            session=SimpleNamespace(add=MagicMock(),commit=AsyncMock())
            self.sessions.append(session)
            context=MagicMock()
            context.__aenter__=AsyncMock(return_value=session)
            context.__aexit__=AsyncMock(return_value=False)
            return context
        self.stack.enter_context(patch.object(database,'async_session_factory',factory))
        self.stack.enter_context(patch.object(database,'ledger_session_factory',factory))

    async def test_slow_policy_does_not_block_master_or_research(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def slow(**kwargs):
            started.set()
            await release.wait()
            return {}
        self.pipeline.side_effect=slow
        task=asyncio.create_task(jobs.evaluate_production_indices_job())
        try:
            await asyncio.wait_for(started.wait(),1)
            await asyncio.wait_for(asyncio.gather(jobs.evaluate_master_ai_job(),jobs.evaluate_research_indices_job()),1)
            self.assertFalse(task.done())
            self.assertEqual(self.master.evaluate_and_trade.await_count,2)
            self.assertEqual(self.research.await_count,2)
            self.assertEqual(len(self.sessions),3)  # pending policy + two distinct research sessions
        finally:
            release.set()
            await task

    async def test_engine_failure_isolated_per_symbol(self):
        self.master.evaluate_and_trade.side_effect=RuntimeError('fixture failure')
        self.research.side_effect=[RuntimeError('first symbol'),{'id':'second','engineId':'fixture','qualified':False}]
        await asyncio.gather(jobs.evaluate_master_ai_job(),jobs.evaluate_research_indices_job())
        self.assertEqual(self.master.evaluate_and_trade.await_count,2)
        self.master.monitor_open_positions.assert_awaited_once()
        self.assertEqual(self.research.await_count,2)
        self.assertEqual(len(self.sessions),1)

    async def test_overlap_is_skipped_only_for_same_engine(self):
        async with jobs._master_eval_lock:
            await jobs.evaluate_master_ai_job()
            await jobs.evaluate_research_indices_job()
        self.master.evaluate_and_trade.assert_not_awaited()
        self.assertEqual(self.research.await_count,2)

    async def test_market_closed_skips_all(self):
        with patch.object(jobs.MarketCalendar,'is_market_open',return_value=False):
            await asyncio.gather(jobs.evaluate_master_ai_job(),jobs.evaluate_research_indices_job(),jobs.evaluate_production_indices_job())
        self.master.evaluate_and_trade.assert_not_awaited()
        self.research.assert_not_awaited()
        self.pipeline.assert_not_awaited()

    async def test_cancellation_releases_engine_lock(self):
        started=asyncio.Event()
        async def blocked(*args):
            started.set()
            await asyncio.Event().wait()
        self.master.evaluate_and_trade.side_effect=blocked
        task=asyncio.create_task(jobs.evaluate_master_ai_job())
        await asyncio.wait_for(started.wait(),1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError): await task
        self.assertFalse(jobs._master_eval_lock.locked())

    async def test_three_separate_jobs_keep_overlap_guards(self):
        scheduler=MagicMock()
        with patch.object(jobs,'scheduler',scheduler), patch.dict(sys.modules,{'app.jobs.research_paper':SimpleNamespace(research_paper_job=AsyncMock())}):
            jobs.start_scheduler()
        registered={call.kwargs.get('id'):call for call in scheduler.add_job.call_args_list}
        for key, fn in [('production_policy_a_indices_eval',jobs.evaluate_production_indices_job),('master_ai_indices_eval',jobs.evaluate_master_ai_job),('research_60_indices_eval',jobs.evaluate_research_indices_job)]:
            call=registered[key]
            self.assertIs(call.args[0],fn)
            self.assertEqual(call.kwargs['max_instances'],1)
            self.assertTrue(call.kwargs['coalesce'])
            self.assertEqual(call.kwargs['minutes'],2)

if __name__ == '__main__': unittest.main()
