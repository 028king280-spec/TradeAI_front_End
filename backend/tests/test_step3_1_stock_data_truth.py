"""
AIVOLVE v3.0 — STEP 3.1: Technical Data Truth & Stock Analysis Contract Test Suite
Verifies:
1. Deterministic Stock Analysis Contract under 9 specific data conditions:
   - Condition 1: Authenticated valid data
   - Condition 2: Missing candles
   - Condition 3: Unauthenticated provider
   - Condition 4: Insufficient EMA history (<200 candles)
   - Condition 5: Missing RSI
   - Condition 6: Missing VWAP
   - Condition 7: Zero-volume sessions
   - Condition 8: Provider error
   - Condition 9: Malformed timestamps
2. Grounded AI Explainer safeguards:
   - Truthful headlines and explanations under insufficient data
   - Rejection of unsupported claims
   - Schema validation for malformed explanation payloads
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.services.analysis_service import AnalysisService
from app.ai.grounded_explainer import GroundedAIExplainer
from app.core.cache import CacheService


def _create_mock_candles(num_candles: int = 220, base_price: float = 2500.0, zero_volume: bool = False, flat: bool = False) -> pd.DataFrame:
    """Helper to generate deterministic candle dataframes for testing."""
    dates = pd.date_range(end=datetime.now(timezone.utc), periods=num_candles, freq="1D")
    records = []
    price = base_price
    for i, d in enumerate(dates):
        if flat:
            c = base_price
            o, h, l = base_price, base_price, base_price
        else:
            trend_step = 0.5 * (i % 5 - 2)
            o = price
            c = price + trend_step
            h = max(o, c) + 5.0
            l = min(o, c) - 5.0
            price = c

        vol = 0 if zero_volume else 100000 + (i * 1000)
        records.append({
            "timestamp": d,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": vol,
            "vwap": c if not zero_volume else None,
        })
    df = pd.DataFrame(records)
    df.attrs["dataStatus"] = "LIVE"
    return df


@pytest.fixture(autouse=True)
async def clear_cache():
    """Clear Redis / memory cache before each test."""
    await CacheService.clear_all()
    yield
    await CacheService.clear_all()


# =========================================================================
# TASK 2: DETERMINISTIC STOCK ANALYSIS CONTRACT (9 CONDITIONS)
# =========================================================================

@pytest.mark.asyncio
async def test_01_stock_analysis_authenticated_valid_data():
    """Condition 1: Authenticated valid data produces complete analysis and LIVE status."""
    df_daily = _create_mock_candles(num_candles=250, base_price=2500.0)
    df_intraday = _create_mock_candles(num_candles=30, base_price=2500.0)

    mock_provider = MagicMock()
    mock_provider._is_logged_in = True
    mock_provider.get_quote = AsyncMock(return_value={
        "symbol": "RELIANCE",
        "companyName": "Reliance Industries Ltd",
        "exchange": "NSE",
        "currentPrice": 2500.0,
        "ltp": 2500.0,
        "change": 15.0,
        "changePercent": 0.60,
        "openPrice": 2485.0,
        "dayHigh": 2510.0,
        "dayLow": 2480.0,
        "volume": 5000000,
        "dataStatus": "LIVE",
        "timestamp": "2026-11-22T15:30:00+05:30",
    })
    mock_provider.get_historical_candles = AsyncMock(return_value=df_daily)
    mock_provider.get_intraday_candles = AsyncMock(return_value=df_intraday)
    mock_provider.get_all_indices = AsyncMock(return_value=[{"symbol": "NIFTY 50", "name": "NIFTY 50", "changePercent": 0.5}])
    mock_provider.get_market_breadth = AsyncMock(return_value={"advances": 30, "declines": 20, "advancing": 30, "declining": 20})
    mock_provider.get_sector_data = AsyncMock(return_value=[{"sector": "Energy", "change": 0.4}])

    with patch("app.services.analysis_service.get_market_data_provider", return_value=mock_provider):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stocks/RELIANCE/analysis")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            payload = data["data"]
            assert payload["symbol"] == "RELIANCE"
            assert payload["currentPrice"] == 2500.0
            assert payload["dataStatus"] == "LIVE"
            assert payload["probabilities"]["upside"] is not None
            assert payload["probabilities"]["downside"] is not None
            assert payload["expectedHigh"]["min"] is not None
            assert payload["expectedHigh"]["max"] is not None
            assert "Reliance Industries" in payload["summary"]


@pytest.mark.asyncio
async def test_02_stock_analysis_missing_candles():
    """Condition 2: Missing candles returns INSUFFICIENT_DATA and explicit null metrics."""
    mock_provider = MagicMock()
    mock_provider._is_logged_in = True
    mock_provider.get_quote = AsyncMock(return_value={
        "symbol": "RELIANCE",
        "companyName": "Reliance Industries Ltd",
        "exchange": "NSE",
        "currentPrice": 2500.0,
        "ltp": 2500.0,
        "change": 0.0,
        "changePercent": 0.0,
        "dataStatus": "INSUFFICIENT_DATA",
        "timestamp": "2026-11-22T15:30:00+05:30",
    })
    mock_provider.get_historical_candles = AsyncMock(return_value=pd.DataFrame())
    mock_provider.get_intraday_candles = AsyncMock(return_value=pd.DataFrame())
    mock_provider.get_all_indices = AsyncMock(return_value={})
    mock_provider.get_market_breadth = AsyncMock(return_value={})
    mock_provider.get_sector_data = AsyncMock(return_value=[])

    with patch("app.services.analysis_service.get_market_data_provider", return_value=mock_provider):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stocks/RELIANCE/analysis")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            payload = data["data"]
            assert payload["trend"] == "INSUFFICIENT_DATA"
            assert payload["probabilities"]["upside"] is None
            assert payload["probabilities"]["downside"] is None
            assert payload["expectedHigh"]["min"] is None
            assert payload["expectedHigh"]["max"] is None
            assert payload["analysisScore"]["totalScore"] is None
            assert "insufficient" in payload["aiInsights"]["headlineQuestion"].lower()


@pytest.mark.asyncio
async def test_03_stock_analysis_unauthenticated_provider():
    """Condition 3: Unauthenticated provider marks dataStatus=DATA_OFFLINE with no fabricated price."""
    mock_provider = MagicMock()
    mock_provider._is_logged_in = False
    mock_provider.get_quote = AsyncMock(return_value={
        "symbol": "RELIANCE",
        "companyName": "Reliance Industries Ltd",
        "exchange": "NSE",
        "currentPrice": None,
        "ltp": None,
        "dataStatus": "DATA_OFFLINE",
        "timestamp": None,
    })
    mock_provider.get_historical_candles = AsyncMock(return_value=pd.DataFrame())
    mock_provider.get_intraday_candles = AsyncMock(return_value=pd.DataFrame())
    mock_provider.get_all_indices = AsyncMock(return_value={})
    mock_provider.get_market_breadth = AsyncMock(return_value={})
    mock_provider.get_sector_data = AsyncMock(return_value=[])

    with patch("app.services.analysis_service.get_market_data_provider", return_value=mock_provider):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stocks/RELIANCE/analysis")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            payload = data["data"]
            assert payload["dataStatus"] == "DATA_OFFLINE"
            assert payload["currentPrice"] is None
            assert payload["trend"] == "DATA_OFFLINE"
            assert payload["analysisScore"]["totalScore"] is None
            assert "DATA_OFFLINE" in payload["summary"]


@pytest.mark.asyncio
async def test_04_stock_analysis_insufficient_ema_history():
    """Condition 4: Short history (< 200 candles) leaves 200 EMA null without unhandled exceptions."""
    df_short = _create_mock_candles(num_candles=15, base_price=2500.0)

    mock_provider = MagicMock()
    mock_provider._is_logged_in = True
    mock_provider.get_quote = AsyncMock(return_value={
        "symbol": "RELIANCE",
        "companyName": "Reliance Industries Ltd",
        "exchange": "NSE",
        "currentPrice": 2500.0,
        "ltp": 2500.0,
        "change": 5.0,
        "changePercent": 0.20,
        "dataStatus": "LIVE",
    })
    mock_provider.get_historical_candles = AsyncMock(return_value=df_short)
    mock_provider.get_intraday_candles = AsyncMock(return_value=pd.DataFrame())
    mock_provider.get_all_indices = AsyncMock(return_value={})
    mock_provider.get_market_breadth = AsyncMock(return_value={})
    mock_provider.get_sector_data = AsyncMock(return_value=[])

    with patch("app.services.analysis_service.get_market_data_provider", return_value=mock_provider):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stocks/RELIANCE/analysis")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            payload = data["data"]
            assert payload["technicalIndicators"]["ema200"]["currentValue"] is None


@pytest.mark.asyncio
async def test_05_stock_analysis_missing_rsi():
    """Condition 5: Flat prices lead to uncomputable RSI; probabilities remain null."""
    df_flat = _create_mock_candles(num_candles=50, base_price=2500.0, flat=True)

    mock_provider = MagicMock()
    mock_provider._is_logged_in = True
    mock_provider.get_quote = AsyncMock(return_value={
        "symbol": "RELIANCE",
        "companyName": "Reliance Industries Ltd",
        "exchange": "NSE",
        "currentPrice": 2500.0,
        "ltp": 2500.0,
        "change": 0.0,
        "changePercent": 0.0,
        "dataStatus": "LIVE",
    })
    mock_provider.get_historical_candles = AsyncMock(return_value=df_flat)
    mock_provider.get_intraday_candles = AsyncMock(return_value=pd.DataFrame())
    mock_provider.get_all_indices = AsyncMock(return_value={})
    mock_provider.get_market_breadth = AsyncMock(return_value={})
    mock_provider.get_sector_data = AsyncMock(return_value=[])

    with patch("app.services.analysis_service.get_market_data_provider", return_value=mock_provider):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stocks/RELIANCE/analysis")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            payload = data["data"]
            # RSI of completely flat series is None
            assert payload["technicalIndicators"]["rsi"]["currentValue"] is None
            # When RSI is missing, model probabilities are safely null
            assert payload["probabilities"]["upside"] is None
            assert payload["probabilities"]["downside"] is None


@pytest.mark.asyncio
async def test_06_stock_analysis_missing_vwap():
    """Condition 6: Missing VWAP keeps probabilities null and reports Insufficient Data."""
    df_no_vwap = _create_mock_candles(num_candles=100, base_price=2500.0, zero_volume=True)
    # Remove vwap from technical calculation output by mocking technical
    mock_provider = MagicMock()
    mock_provider._is_logged_in = True
    mock_provider.get_quote = AsyncMock(return_value={
        "symbol": "RELIANCE",
        "companyName": "Reliance Industries Ltd",
        "exchange": "NSE",
        "currentPrice": 2500.0,
        "ltp": 2500.0,
        "dataStatus": "LIVE",
    })
    mock_provider.get_historical_candles = AsyncMock(return_value=df_no_vwap)
    mock_provider.get_intraday_candles = AsyncMock(return_value=pd.DataFrame())
    mock_provider.get_all_indices = AsyncMock(return_value={})
    mock_provider.get_market_breadth = AsyncMock(return_value={})
    mock_provider.get_sector_data = AsyncMock(return_value=[])

    with patch("app.services.analysis_service.get_market_data_provider", return_value=mock_provider):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stocks/RELIANCE/analysis")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            payload = data["data"]
            assert payload["probabilities"]["upside"] is None
            assert payload["probabilities"]["downside"] is None


@pytest.mark.asyncio
async def test_07_stock_analysis_zero_volume_sessions():
    """Condition 7: Zero volume sessions do not trigger ZeroDivisionError."""
    df_zero_vol = _create_mock_candles(num_candles=100, base_price=2500.0, zero_volume=True)

    mock_provider = MagicMock()
    mock_provider._is_logged_in = True
    mock_provider.get_quote = AsyncMock(return_value={
        "symbol": "RELIANCE",
        "companyName": "Reliance Industries Ltd",
        "exchange": "NSE",
        "currentPrice": 2500.0,
        "ltp": 2500.0,
        "volume": 0,
        "dataStatus": "LIVE",
    })
    mock_provider.get_historical_candles = AsyncMock(return_value=df_zero_vol)
    mock_provider.get_intraday_candles = AsyncMock(return_value=pd.DataFrame())
    mock_provider.get_all_indices = AsyncMock(return_value={})
    mock_provider.get_market_breadth = AsyncMock(return_value={})
    mock_provider.get_sector_data = AsyncMock(return_value=[])

    with patch("app.services.analysis_service.get_market_data_provider", return_value=mock_provider):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stocks/RELIANCE/analysis")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            assert data["data"]["volumeAnalysis"]["volumeRatio"] == 0.0


@pytest.mark.asyncio
async def test_08_stock_analysis_provider_error():
    """Condition 8: Upstream provider failure returns clean 500 error."""
    mock_provider = MagicMock()
    mock_provider.get_quote = AsyncMock(side_effect=RuntimeError("AngelOne connection timeout"))

    with patch("app.services.analysis_service.get_market_data_provider", return_value=mock_provider):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stocks/RELIANCE/analysis")
            assert res.status_code == 500
            data = res.json()
            assert "Failed to generate analysis" in data["detail"]


@pytest.mark.asyncio
async def test_09_stock_analysis_malformed_timestamps():
    """Condition 9: Malformed timestamps in candles are handled gracefully."""
    df_malformed = _create_mock_candles(num_candles=50, base_price=2500.0)
    df_malformed["timestamp"] = df_malformed["timestamp"].astype(object)
    df_malformed.loc[0, "timestamp"] = "INVALID_TIMESTAMP_STRING"
    df_malformed.loc[1, "timestamp"] = None

    mock_provider = MagicMock()
    mock_provider._is_logged_in = True
    mock_provider.get_quote = AsyncMock(return_value={
        "symbol": "RELIANCE",
        "companyName": "Reliance Industries Ltd",
        "exchange": "NSE",
        "currentPrice": 2500.0,
        "ltp": 2500.0,
        "dataStatus": "LIVE",
    })
    mock_provider.get_historical_candles = AsyncMock(return_value=df_malformed)
    mock_provider.get_intraday_candles = AsyncMock(return_value=pd.DataFrame())
    mock_provider.get_all_indices = AsyncMock(return_value={})
    mock_provider.get_market_breadth = AsyncMock(return_value={})
    mock_provider.get_sector_data = AsyncMock(return_value=[])

    with patch("app.services.analysis_service.get_market_data_provider", return_value=mock_provider):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/api/stocks/RELIANCE/analysis")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True


# =========================================================================
# TASK 3: GROUNDED AI EXPLAINER INTEGRITY & SCHEMA AUDIT
# =========================================================================

@pytest.mark.asyncio
async def test_10_grounded_explainer_insufficient_data_headline_and_pillars():
    """Grounded AI Explainer reports Insufficient Data when price or RSI is missing."""
    explanation = await GroundedAIExplainer.explain(
        symbol="RELIANCE",
        company_name="Reliance Industries Ltd",
        current_price=None,
        trend="INSUFFICIENT_DATA",
        score=None,
        technical={"rsi": {"currentValue": None}, "vwap": {"currentValue": None}},
        expected_range={"expectedHigh": {"min": None, "max": None}},
        probabilities={"upside": None, "downside": None},
        market_context={"bias": "NEUTRAL"},
        sector_analysis={"relative_strength": "Neutral"},
        scenarios={},
    )

    assert "insufficient" in explanation["headlineQuestion"].lower()
    assert "incomplete or offline" in explanation["explanation"].lower()
    for pillar in explanation["qualificationPillars"]:
        if pillar["pillar"] in ["Trend Confluence", "Momentum Health"]:
            assert pillar["status"] == "Insufficient Data"


def test_11_grounded_explainer_rejects_unsupported_claims():
    """validate_explanation_schema rejects claims of confirmed momentum when data is missing."""
    fake_explanation = {
        "symbol": "RELIANCE",
        "headlineQuestion": "Why is RELIANCE surging to new highs?",
        "explanation": "Fabricated bullish expansion claim.",
        "qualificationPillars": [
            {"pillar": "Trend Confluence", "status": "Confirmed", "explanation": "Fabricated claim"},
            {"pillar": "Momentum Health", "status": "Positive", "explanation": "Fabricated claim"},
        ],
        "risks": ["General volatility"],
        "invalidationTriggers": ["Support break"],
        "scenarios": [],
        "aiConfidence": {"score": 85, "level": "High", "note": "High confidence"},
    }

    evidence_with_missing_data = {
        "currentPrice": None,
        "technicalIndicators": {"rsi": {"currentValue": None}, "vwap": {"currentValue": None}},
    }

    # Must be rejected because evidence indicates missing data but explanation claims Confirmed/Positive
    is_valid = GroundedAIExplainer.validate_explanation_schema(fake_explanation, evidence_with_missing_data)
    assert is_valid is False


def test_12_grounded_explainer_rejects_malformed_structure():
    """validate_explanation_schema rejects non-dict or incomplete payloads."""
    assert GroundedAIExplainer.validate_explanation_schema("invalid string") is False
    assert GroundedAIExplainer.validate_explanation_schema({"symbol": "RELIANCE"}) is False
    assert GroundedAIExplainer.validate_explanation_schema({
        "symbol": "RELIANCE",
        "headlineQuestion": "Q",
        "explanation": "E",
        "qualificationPillars": "NOT_A_LIST",
        "aiConfidence": {},
    }) is False
