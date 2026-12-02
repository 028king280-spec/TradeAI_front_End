import asyncio
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.data.market_calendar import MarketCalendar
from app.services.market_service import MarketService
from app.services.signal_service import SignalService
from app.data.providers.factory import get_market_data_provider
from app.core.logging import logger

scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")
_production_eval_lock = asyncio.Lock()
_master_eval_lock = asyncio.Lock()
_research_eval_lock = asyncio.Lock()


async def pre_market_job():
    """
    Runs at 09:00 AM IST before market opens.
    Prepares market universe and refreshes previous-day closing levels.
    """
    if not MarketCalendar.is_trading_day():
        return
    logger.info("Executing Pre-Market Job: Initializing universe and cache warmup")
    await MarketService.get_indices()
    await MarketService.get_sector_heatmap()


async def intraday_refresh_job():
    """
    Runs every 2 minutes during active market hours (09:15 to 15:30 IST).
    Refreshes benchmark indices, breadth, and candidate signals.
    """
    if not MarketCalendar.is_market_open():
        return
    logger.info("Executing Intraday Refresh: Updating indices and candidate setups")
    await MarketService.get_indices()
    await MarketService.get_market_sentiment()
    await SignalService.get_top_call_candidates()
    await SignalService.get_top_put_candidates()


async def post_market_job():
    """
    Runs at 15:35 PM IST after market close.
    Saves final analysis snapshot, computes daily statistics, and runs Master AI daily learning.
    """
    if not MarketCalendar.is_trading_day():
        return
    logger.info("Executing Post-Market Job: Finalizing daily market session snapshot")
    try:
        from app.options.master_ai_engine import master_ai_engine
        provider = get_market_data_provider()
        await master_ai_engine.run_daily_learning_cycle(provider)
    except Exception as e:
        logger.warning(f"Master AI daily post-market learning failed: {e}")


async def evaluate_production_indices_job():
    """
    Evaluates 12-stage Policy A production analysis for benchmark indices (NIFTY 50, BANK NIFTY).
    Records telemetry and invokes the existing guarded paper admission manager.
    Other engines run on their own scheduled jobs, not inside this lock.
    Guards against overlapping execution using _production_eval_lock.
    """
    if not MarketCalendar.is_market_open():
        return

    if _production_eval_lock.locked():
        logger.debug("Production evaluation job already in progress; skipping cycle.")
        return

    async with _production_eval_lock:
        provider = get_market_data_provider()
        indices_to_evaluate = ["NIFTY 50", "BANK NIFTY"]
        
        from app.db.database import async_session_factory
        from app.options.pipeline_orchestrator import execute_production_signal_pipeline
        from app.models.db_models import SignalEvaluationRecord

        for index_name in indices_to_evaluate:
            try:
                async with async_session_factory() as session:
                    pipeline_res = await execute_production_signal_pipeline(
                        symbol=index_name,
                        provider=provider,
                        session=session,
                    )
                    
                    # Evaluate candidate for automated paper trading admission (11 Institutional Gates)
                    from app.options.paper_trading.auto_execution_manager import auto_paper_manager
                    auto_admission_res = await auto_paper_manager.evaluate_and_admit(
                        symbol=index_name,
                        pipeline_res=pipeline_res,
                        provider=provider,
                        session=session,
                    )

                    stage_status = dict(pipeline_res.get("stage_status") or {})
                    stage_status["signalState"] = auto_admission_res.get("state") or (
                        "LIVE_POLICY_A_QUALIFIED" if pipeline_res.get("is_trade_qualified") else "PRE_MARKET_OUTLOOK"
                    )
                    stage_status["autoPaperAdmission"] = auto_admission_res

                    # Persist decision telemetry
                    session.add(SignalEvaluationRecord(
                        symbol=index_name,
                        data_status=str((pipeline_res.get("data_quality_report") or {}).get("feedStatus") or "DATA_UNAVAILABLE"),
                        action=str(pipeline_res.get("action") or "NO_TRADE"),
                        qualified=bool(pipeline_res.get("is_trade_qualified", False)),
                        rejection_reasons=list(pipeline_res.get("rejection_reasons") or []),
                        stage_status=stage_status,
                        persisted_signal_id=pipeline_res.get("persisted_signal_id"),
                    ))
                    await session.commit()
                    logger.info(
                        f"Policy A scheduled evaluation for {index_name}: action={pipeline_res.get('action')}, "
                        f"qualified={pipeline_res.get('is_trade_qualified')}, id={pipeline_res.get('persisted_signal_id')}, "
                        f"autoAdmitted={auto_admission_res.get('admitted')}"
                    )
            except Exception as e:
                logger.warning(f"Policy A scheduled evaluation failed for {index_name}: {e}")


async def evaluate_master_ai_job():
    """Independent cadence; retain Master AI's own account and admission locks."""
    if not MarketCalendar.is_market_open() or _master_eval_lock.locked():
        return
    async with _master_eval_lock:
        from app.options.master_ai_engine import master_ai_engine
        provider = get_market_data_provider()
        for index_name in ("NIFTY 50", "BANK NIFTY"):
            try:
                await master_ai_engine.evaluate_and_trade(index_name, provider)
            except Exception as e:
                logger.warning(f"Master AI scheduled evaluation failed for {index_name}: {e}")
        # Monitoring must still run when an individual evaluation fails.
        try:
            await master_ai_engine.monitor_open_positions(provider)
        except Exception as e:
            logger.warning(f"Master AI position monitoring failed: {e}")


async def evaluate_research_indices_job():
    """Independent research evaluation; no shared SQLAlchemy session with Policy A."""
    if not MarketCalendar.is_market_open() or _research_eval_lock.locked():
        return
    async with _research_eval_lock:
        from app.options.research_setup_engine import evaluate_research_setup
        from app.models.db_models import ResearchSetupEvaluationRecord
        from app.db import database
        provider = get_market_data_provider()
        for index_name in ("NIFTY 50", "BANK NIFTY"):
            try:
                research_setup = await evaluate_research_setup(index_name, provider, None, None, None)
                async with database.ledger_session_factory() as l_session:
                    saved_payload = dict(research_setup, journalSaved=True)
                    l_session.add(ResearchSetupEvaluationRecord(
                        id=research_setup["id"], engine_id=research_setup["engineId"],
                        symbol=index_name, qualified=research_setup["qualified"], payload=saved_payload,
                    ))
                    await l_session.commit()
            except Exception as e:
                logger.warning(f"60-Point Research scheduled evaluation failed for {index_name}: {e}")


def start_scheduler():
    # Pre-market job at 09:00 AM IST Mon-Fri
    scheduler.add_job(pre_market_job, "cron", day_of_week="mon-fri", hour=9, minute=0)

    # Intraday refresh every 2 minutes
    scheduler.add_job(intraday_refresh_job, "interval", minutes=2)

    # Policy A 12-stage production analysis for NIFTY and BANKNIFTY every 2 minutes during market hours
    scheduler.add_job(
        evaluate_production_indices_job,
        "interval",
        minutes=2,
        id="production_policy_a_indices_eval",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )

    # Independent async jobs: a slow engine does not hold back the other two.
    # Keep max_instances=1 and engine-local locks to avoid duplicate execution.
    scheduler.add_job(
        evaluate_master_ai_job, "interval", minutes=2,
        id="master_ai_indices_eval", max_instances=1, coalesce=True, replace_existing=True,
    )
    scheduler.add_job(
        evaluate_research_indices_job, "interval", minutes=2,
        id="research_60_indices_eval", max_instances=1, coalesce=True, replace_existing=True,
    )

    # Post-market job at 15:35 PM IST Mon-Fri
    scheduler.add_job(post_market_job, "cron", day_of_week="mon-fri", hour=15, minute=35)

    from app.jobs.research_paper import research_paper_job
    scheduler.add_job(research_paper_job, "interval", seconds=10,
                      id="research_paper_lifecycle", max_instances=1, coalesce=True, replace_existing=True)

    scheduler.start()
    logger.info("APScheduler initialized for Indian Stock Market hours (Asia/Kolkata)")
