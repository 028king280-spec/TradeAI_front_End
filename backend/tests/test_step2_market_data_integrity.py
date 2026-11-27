import pytest
import numpy as np
import pandas as pd
from unittest.mock import AsyncMock, patch, MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.quant.indicators import TechnicalIndicators
from app.analysis.technical import TechnicalAnalysisEngine
from app.services.stock_service import StockService, INDIAN_STOCKS_DIRECTORY
from app.services.analysis_service import AnalysisService
from app.backtesting.configuration import EXECUTION_MODE
from app.data.market_calendar import MarketCalendar
from app.api.routes.stocks import _normalize_api_data_status


client = TestClient(app)


def test_1_empty_signals_stay_empty():
    """Requirement 1: Empty signals must stay empty without mock candidate injection."""
    with patch("app.services.signal_service.SignalService.get_top_call_candidates", new_callable=AsyncMock) as mock_calls:
        mock_calls.return_value = []
        response = client.get("/api/signals/calls")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["data"] == []


def test_2_failed_apis_do_not_produce_mock_opportunities():
    """Requirement 2: Failed APIs must return explicit error / unavailable status, not mock setups."""
    with patch("app.api.routes.stocks.get_market_data_provider") as mock_prov_factory:
        mock_prov = MagicMock()
        mock_prov.get_quote = AsyncMock(side_effect=RuntimeError("Provider connection timeout"))
        mock_prov.get_historical_candles = AsyncMock(return_value=pd.DataFrame())
        mock_prov_factory.return_value = mock_prov

        response = client.get("/api/stocks/INFY/quote")
        assert response.status_code in (404, 500)
        body = response.json()
        assert "detail" in body or "error" in body


def test_3_unavailable_broker_quotes_remain_unavailable():
    """Requirement 3: Unavailable broker quotes must return DATA_UNAVAILABLE, not invented prices."""
    with patch("app.api.routes.stocks.get_market_data_provider") as mock_prov_factory:
        mock_prov = MagicMock()
        mock_prov.get_provider_name.return_value = "angelone"
        mock_prov.is_authenticated = False
        mock_prov.get_quote = AsyncMock(return_value={
            "symbol": "INFY",
            "companyName": "Infosys Ltd",
            "exchange": "NSE",
            "currentPrice": 0.0,
            "change": 0.0,
            "changePercent": 0.0,
            "openPrice": 0.0,
            "dayHigh": 0.0,
            "dayLow": 0.0,
            "previousClose": 0.0,
            "volume": 0.0,
            "dataStatus": "DATA_UNAVAILABLE",
            "is_mock": False
        })
        mock_prov_factory.return_value = mock_prov

        response = client.get("/api/stocks/INFY/quote")
        assert response.status_code == 200
        data = response.json()
        assert data["dataStatus"] in ("DATA_UNAVAILABLE", "UNAVAILABLE")


def test_4_market_closed_views_do_not_claim_live():
    """Requirement 4: Market-closed views must never claim LIVE or VERIFIED_LIVE."""
    status_closed = _normalize_api_data_status("MARKET_CLOSED")
    assert status_closed == "MARKET_CLOSED"
    assert status_closed != "LIVE"

    status_eod = _normalize_api_data_status("VERIFIED_EOD")
    assert status_eod == "MARKET_CLOSED"
    assert status_eod != "LIVE"

    status_mock = _normalize_api_data_status("LIVE", is_mock=True)
    assert status_mock == "MOCK"
    assert status_mock != "LIVE"


def test_5_stock_analyses_do_not_contain_fabricated_prices():
    """Requirement 5: Stock analyses chart data does not inject fabricated R1/S1 levels."""
    current_price = 1500.0
    expected_range = {
        "expectedHigh": {"min": 1520.0, "max": 1540.0},
        "expectedLow": {"min": 1470.0, "max": 1490.0},
    }
    empty_sr_levels = []

    dates = pd.date_range("2026-01-01", periods=10, freq="D")
    df_daily = pd.DataFrame({
        "timestamp": dates,
        "open": np.linspace(1480, 1500, 10),
        "high": np.linspace(1490, 1510, 10),
        "low": np.linspace(1470, 1490, 10),
        "close": np.linspace(1485, 1500, 10),
        "volume": [10000] * 10,
    })

    chart_data = AnalysisService._generate_chart_data(
        df_intraday=pd.DataFrame(),
        df_daily=df_daily,
        current_price=current_price,
        expected_range=expected_range,
        sr_levels=empty_sr_levels
    )

    points_5d = chart_data.get("5D", [])
    assert len(points_5d) > 0
    for pt in points_5d:
        assert pt["support"] is None, f"Expected None support, got {pt['support']}"
        assert pt["resistance"] is None, f"Expected None resistance, got {pt['resistance']}"


def test_6_technical_calculations_do_not_use_future_candles():
    """Requirement 6: Technical indicator calculations have zero lookahead bias."""
    np.random.seed(42)
    n = 60
    closes = pd.Series(100.0 + np.cumsum(np.random.randn(n)), name="close")

    rsi_full = TechnicalIndicators.calculate_rsi(closes, period=14)
    rsi_slice = TechnicalIndicators.calculate_rsi(closes.iloc[:41], period=14)

    assert round(rsi_full.iloc[40], 6) == round(rsi_slice.iloc[40], 6), (
        "Lookahead bias detected! Future candles altered past RSI values."
    )

    ema_full = TechnicalIndicators.calculate_ema(closes, span=20)
    ema_slice = TechnicalIndicators.calculate_ema(closes.iloc[:41], span=20)
    assert round(ema_full.iloc[40], 6) == round(ema_slice.iloc[40], 6), (
        "Lookahead bias detected! Future candles altered past EMA values."
    )


def test_7_missing_volume_does_not_create_invented_vwap():
    """Requirement 7: Zero or missing volume produces NaN / None VWAP, never invented prices."""
    dates = pd.date_range("2026-01-01", periods=10, freq="15min")
    df_zero_vol = pd.DataFrame({
        "timestamp": dates,
        "high": [105.0] * 10,
        "low": [95.0] * 10,
        "close": [100.0] * 10,
        "volume": [0.0] * 10,
    })

    vwap_quant = TechnicalIndicators.calculate_vwap(df_zero_vol)
    assert vwap_quant.isna().all(), "TechnicalIndicators.calculate_vwap did not return NaN on zero volume!"

    vwap_tech = TechnicalAnalysisEngine.calculate_vwap(df_zero_vol)
    assert vwap_tech.isna().all(), "TechnicalAnalysisEngine.calculate_vwap did not return NaN on zero volume!"

    indicators = TechnicalIndicators.compute_all_indicators(df_zero_vol)
    assert indicators["vwap"]["currentValue"] is None
    assert indicators["vwap"]["signal"] == "Neutral"


def test_8_data_provenance_is_preserved_through_api():
    """Requirement 8: API response envelopes preserve and normalize provenance dataStatus."""
    response = client.get("/api/stocks/search?q=RELIANCE")
    assert response.status_code == 200
    res_json = response.json()
    assert "success" in res_json
    assert res_json["success"] is True

    items = res_json.get("data", [])
    assert len(items) > 0
    for item in items:
        assert "dataStatus" in item
        assert item["dataStatus"] in ("LIVE", "MOCK", "DATA_UNAVAILABLE", "MARKET_CLOSED")


def test_9_unsupported_ai_scores_are_not_displayed():
    """Requirement 9: Master directory does not hardcode static AI scores for unanalyzed stocks."""
    for stock in INDIAN_STOCKS_DIRECTORY:
        assert stock.get("analysisScore") is None, (
            f"Stock {stock['symbol']} has static hardcoded analysisScore: {stock.get('analysisScore')}"
        )
        assert stock.get("currentPrice") is None, (
            f"Stock {stock['symbol']} has static hardcoded currentPrice: {stock.get('currentPrice')}"
        )


def test_10_existing_p0_trading_safety_remains_intact():
    """Requirement 10: P0 trading safety and paper authority invariants remain 100% active."""
    # 1. Backtesting and trading execution mode invariant
    assert EXECUTION_MODE == "PAPER_TRADING_ONLY"

    # 2. Direct mutation without operator authorization fails closed (HTTP 401/403)
    open_payload = {
        "requestId": "unauth-safety-check",
        "symbol": "NIFTY26NOV24800CE",
        "optionType": "CE",
        "strike": 24800,
        "entryPrice": 125.0,
        "quantity": 50,
        "stopLoss": 95.0,
        "target": 180.0
    }
    res_unauth = client.post("/api/paper-trading/open", json=open_payload)
    assert res_unauth.status_code in (401, 403), f"Expected 401/403 unauth, got {res_unauth.status_code}"
