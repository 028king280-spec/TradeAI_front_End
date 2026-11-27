"""
FastAPI Routes for Master AI Self-Learning Engine (Isolated PAPER_TRADING_ONLY).
"""

from typing import Optional
from fastapi import APIRouter, Query
from app.data.providers.factory import get_market_data_provider
from app.options.master_ai_engine import master_ai_engine

router = APIRouter(prefix="/master-ai", tags=["Master AI Self-Learning Engine"])


@router.get("/status")
async def get_master_ai_status(index: Optional[str] = Query(None)):
    """Returns live Master AI status, ML/NN metrics, open/closed trades, and self-corrections."""
    return master_ai_engine.get_status(index_symbol=index)


@router.post("/evaluate")
async def trigger_master_ai_evaluation(index: str = Query("NIFTY")):
    """Runs an immediate live evaluation & isolated paper trade check for the index."""
    provider = get_market_data_provider()
    eval_res = await master_ai_engine.evaluate_and_trade(index, provider)
    await master_ai_engine.monitor_open_positions(provider)
    return {
        "evaluation": eval_res,
        **master_ai_engine.get_status(index_symbol=index),
    }


@router.post("/learn")
async def trigger_master_ai_learning():
    """Runs immediate daily market swing scan and retrains XGBoost + MLP Neural Network."""
    provider = get_market_data_provider()
    learn_res = await master_ai_engine.run_daily_learning_cycle(provider)
    return {
        "learnResult": learn_res,
        **master_ai_engine.get_status(),
    }


@router.post("/toggle")
async def toggle_master_ai(enabled: Optional[bool] = Query(None)):
    """Enables or disables Master AI automatic isolated paper trading."""
    return master_ai_engine.toggle(enabled=enabled)
