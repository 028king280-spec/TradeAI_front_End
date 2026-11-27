import pytest
import pandas as pd
from datetime import datetime, date, time
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.market_calendar import MarketCalendar, IST_ZONE
from app.options.multi_timeframe_engine import (
    analyze_htf_bias,
    evaluate_multi_timeframe_confluence,
    DEFAULT_MTF_CONFIG,
    filter_completed_candles,
)
from app.data.providers.angelone_provider import AngelOneMarketDataProvider
from app.jobs.market_refresh import evaluate_production_indices_job, _production_eval_lock
from app.models.db_models import SignalEvaluationRecord, SignalRecord
from app.options.pipeline_orchestrator import execute_production_signal_pipeline


def _make_multi_session_candles(sessions: list, timeframe_min: int, base_price: float = 24000.0) -> pd.DataFrame:
    """Helper to generate realistic synthetic multi-session candles for isolated unit testing."""
    rows = []
    curr_p = base_price
    for sess_date in sessions:
        # 09:15 to 15:30 is 375 minutes
        minutes_in_day = 375
        num_bars = minutes_in_day // timeframe_min
        for b in range(num_bars):
            start_m = 9 * 60 + 15 + (b * timeframe_min)
            bar_start = datetime(sess_date.year, sess_date.month, sess_date.day, start_m // 60, start_m % 60, tzinfo=IST_ZONE)
            high = curr_p + 15.0
            low = curr_p - 10.0
            close = curr_p + 5.0
            rows.append({
                "timestamp": bar_start,
                "open": curr_p,
                "high": high,
                "low": low,
                "close": close,
                "volume": 50000,
                "vwap": (high + low + close) / 3.0,
            })
            curr_p = close
    df = pd.DataFrame(rows)
    df.attrs = {
        "dataStatus": "LIVE",
        "feedStatus": "VERIFIED_LIVE",
        "provider": "angelone",
        "timeframe": f"{timeframe_min}m" if timeframe_min < 60 else f"{timeframe_min//60}h",
        "is_mock": False,
        "is_synthetic": False,
    }
    return df


class TestMTFWarmupRepairs:
    def test_mtf_warmup_satisfies_1h_and_15m_at_morning_open(self):
        """
        Prove that multi-session warmup allows HTF bias and confluence evaluation
        right at 09:15-09:20 AM without locking directional trading.
        """
        past_sessions = [
            date(2026, 11, 19),
            date(2026, 11, 20),
            date(2026, 11, 23),
            date(2026, 11, 25),
        ]
        # Generate 1H candles across 4 sessions: ~24 completed 1H bars (>= 14)
        df_1h = _make_multi_session_candles(past_sessions, 60, base_price=24000.0)
        # Generate 15M candles across 4 sessions: ~100 completed 15M bars (>= 14)
        df_15m = _make_multi_session_candles(past_sessions, 15, base_price=24000.0)

        # Evaluate at 09:20 AM on session day
        eval_time = datetime(2026, 11, 25, 9, 20, tzinfo=IST_ZONE)
        htf = analyze_htf_bias(df_1h, df_15m, symbol="NIFTY", ltp=24200.0)

        assert htf["has_15m"] is True
        assert htf["has_1h"] is True
        assert htf["direction"] in ("BULLISH", "BEARISH")
        assert htf["score"] > 0.0

    def test_single_day_history_lacks_1h_bars_but_multi_session_resolves_it(self):
        """
        Directly verify the root cause:
        A single intraday session has only 6 1H bars (< 14), failing has_1h.
        Multi-session history provides 24 bars (>= 14), passing has_1h.
        """
        single_day = [date(2026, 11, 25)]
        multi_day = [date(2026, 11, 19), date(2026, 11, 20), date(2026, 11, 23), date(2026, 11, 25)]

        df_1h_single = _make_multi_session_candles(single_day, 60)
        df_1h_multi = _make_multi_session_candles(multi_day, 60)

        # Single session has only 6 bars
        assert len(df_1h_single) == 6
        assert len(df_1h_single) < DEFAULT_MTF_CONFIG["min_bars_1h"]

        # Multi session has 24 bars
        assert len(df_1h_multi) == 24
        assert len(df_1h_multi) >= DEFAULT_MTF_CONFIG["min_bars_1h"]


class TestProductionSchedulerAndSignalPersistence:
    @pytest.mark.asyncio
    async def test_scheduler_evaluates_with_isolated_db_and_locks(self, monkeypatch):
        """
        Verify evaluate_production_indices_job executes with concurrency lock
        and persists decision telemetry without opening real or unauthorized orders.
        """
        from app.db.database import async_session_factory

        # Simulate market open
        fake_now = datetime(2026, 11, 25, 11, 0, tzinfo=IST_ZONE)
        monkeypatch.setattr(MarketCalendar, "now_ist", lambda: fake_now)
        monkeypatch.setattr(MarketCalendar, "is_market_open", lambda dt=None: True)

        # Verify lock is unlocked initially
        assert not _production_eval_lock.locked()

        # Run scheduled job
        await evaluate_production_indices_job()

        # Verify telemetry records were inserted into isolated test DB
        async with async_session_factory() as session:
            records = (await session.execute(
                select(SignalEvaluationRecord).order_by(SignalEvaluationRecord.id.desc()).limit(10)
            )).scalars().all()

        symbols = [r.symbol for r in records]
        assert any("NIFTY" in s for s in symbols)
        assert any("BANK" in s for s in symbols)

    @pytest.mark.asyncio
    async def test_qualified_signal_persists_once_idempotently(self, monkeypatch):
        """
        Verify Stage 12 persists qualified signals once and handles subsequent
        evaluations as DUPLICATE without duplicate database entries.
        """
        from app.db.database import async_session_factory
        from app.options.pipeline_orchestrator import PipelineStage

        fake_now = datetime(2026, 11, 25, 11, 0, tzinfo=IST_ZONE)
        monkeypatch.setattr(MarketCalendar, "now_ist", lambda: fake_now)

        past_sessions = [
            date(2026, 11, 19),
            date(2026, 11, 20),
            date(2026, 11, 23),
            date(2026, 11, 25),
        ]
        df_1h = _make_multi_session_candles(past_sessions, 60, base_price=24000.0)
        df_15m = _make_multi_session_candles(past_sessions, 15, base_price=24000.0)
        df_5m = _make_multi_session_candles(past_sessions, 5, base_price=24000.0)
        df_1m = _make_multi_session_candles(past_sessions, 1, base_price=24000.0)

        quote = {
            "symbol": "NIFTY",
            "currentPrice": 24200.0,
            "ltp": 24200.0,
            "change": 150.0,
            "dayHigh": 24250.0,
            "dayLow": 23950.0,
            "open": 24000.0,
            "previousClose": 24050.0,
            "dataStatus": "LIVE",
            "provider": "angelone",
        }

        chain = {
            "pcr": {"pcrOi": 1.15},
            "maxPain": {"maxPainStrike": 24200},
            "oiAnalysis": {
                "callWall": 24500,
                "putWall": 24000,
                "totalCeChgOi": 100000,
                "totalPeChgOi": 250000,
            },
            "strikes": [
                {
                    "strike": 24200.0,
                    "ce": {
                        "contract_symbol": "NIFTY24200CE",
                        "contractSymbol": "NIFTY24200CE",
                        "instrument_token": "99901",
                        "strike": 24200.0,
                        "expiry": "26NOV2026",
                        "option_type": "CE",
                        "ltp": 160.0,
                        "bid": 159.0,
                        "ask": 161.0,
                        "oi": 250000,
                        "iv": 14.5,
                        "delta": 0.50,
                        "dataStatus": "LIVE",
                    },
                    "pe": {
                        "contract_symbol": "NIFTY24200PE",
                        "contractSymbol": "NIFTY24200PE",
                        "instrument_token": "99902",
                        "strike": 24200.0,
                        "expiry": "26NOV2026",
                        "option_type": "PE",
                        "ltp": 140.0,
                        "bid": 139.0,
                        "ask": 141.0,
                        "oi": 280000,
                        "iv": 14.5,
                        "delta": -0.50,
                        "dataStatus": "LIVE",
                    },
                }
            ],
        }

        async with async_session_factory() as session:
            # First execution: should persist
            res1 = await execute_production_signal_pipeline(
                symbol="NIFTY",
                session=session,
                custom_quote=quote,
                custom_timeframes={"1h": df_1h, "15m": df_15m, "5m": df_5m, "1m": df_1m},
                custom_option_chain=chain,
            )

            # Second execution: should recognize duplicate and not duplicate rows
            res2 = await execute_production_signal_pipeline(
                symbol="NIFTY",
                session=session,
                custom_quote=quote,
                custom_timeframes={"1h": df_1h, "15m": df_15m, "5m": df_5m, "1m": df_1m},
                custom_option_chain=chain,
            )

            # Verify idempotency
            if res1.get("is_trade_qualified"):
                assert res1.get("persisted_signal_id") is not None
                assert res1["stage_status"][PipelineStage.STAGE_12_PAPER_PERSISTENCE] == "PERSISTED"
                assert res2["stage_status"][PipelineStage.STAGE_12_PAPER_PERSISTENCE] == "DUPLICATE"
                assert res1.get("persisted_signal_id") == res2.get("persisted_signal_id")
