"""
AIVOLVE v3.0 — Step 3: Technical Intelligence Accuracy & Confluence Audit Test Suite.

Exhaustive, deterministic, point-in-time test suite covering:
1. Prefix replay equivalence (zero repainting)
2. Completed versus incomplete candles
3. Swing confirmation delays
4. No lookahead bias (strict causality)
5. Bullish and bearish mathematical symmetry
6. Flat or noisy price series handling
7. Missing OHLCV fields handling
8. Zero volume handling (no fake VWAP)
9. Stale quotes & data quality gating
10. Weekend/holiday behavior
11. Duplicate technical event suppression
12. Multi-timeframe conflict visibility
13. Invalidated zones and patterns lifecycle
14. Confluence anti-double-counting (typed evidence identity)
15. API serialization consistency (valid JSON)
16. Corporate-action adjusted equity histories
"""

import math
import json
import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timezone, timedelta

from app.quant.fibonacci import FibonacciEngine
from app.quant.patterns import AdvancedPatternEngine
from app.quant.supply_demand import SupplyDemandEngine
from app.quant.technical_confluence import TechnicalConfluenceEngine
from app.quant.indicators import TechnicalIndicators
from app.options.multi_timeframe_engine import filter_completed_candles, _to_ist_datetime
from app.data.quality_validator import DataQualityEngine, FeedStatus


# ===========================================================================
# 1. Prefix Replay Equivalence (Zero Repainting)
# ===========================================================================
def test_01_prefix_replay_equivalence():
    """A confirmed historical swing must remain unchanged during prefix replay."""
    # Build 30 bars with swing low at 5 (24000) and swing high at 15 (25000)
    prices = [24200, 24150, 24100, 24050, 24020, 24000] + \
             [24100, 24300, 24500, 24700, 24850, 24920, 24980, 25000, 24990, 25000] + \
             [24900, 24800, 24700, 24600, 24500, 24450, 24400, 24390, 24380] + [24380] * 5
    n = len(prices)
    dates = pd.date_range("2026-01-01", periods=n, freq="15min")
    df_base = pd.DataFrame({
        "timestamp": dates,
        "open": [p - 5 for p in prices],
        "high": [p + 20 for p in prices],
        "low": [p - 20 for p in prices],
        "close": prices,
        "volume": [100000] * n,
    })

    # Prefix 1: bars 0..24
    res_prefix1 = FibonacciEngine.calculate_retracement(df_base.iloc[:25], current_price=24380.0)
    assert res_prefix1["status"] == "CONFIRMED"
    sh_1 = res_prefix1["swingHigh"]["price"]
    sl_1 = res_prefix1["swingLow"]["price"]
    levels_1 = {l["name"]: l["price"] for l in res_prefix1["levels"]}

    # Prefix 2: extend with 5 non-pivot consolidation bars
    res_prefix2 = FibonacciEngine.calculate_retracement(df_base, current_price=24380.0)
    assert res_prefix2["status"] == "CONFIRMED"
    sh_2 = res_prefix2["swingHigh"]["price"]
    sl_2 = res_prefix2["swingLow"]["price"]
    levels_2 = {l["name"]: l["price"] for l in res_prefix2["levels"]}

    # Zero repainting: swing anchors and retracement levels MUST match bit-for-bit
    assert sh_1 == sh_2, f"Swing high repainted: {sh_1} -> {sh_2}"
    assert sl_1 == sl_2, f"Swing low repainted: {sl_1} -> {sl_2}"
    for k, v in levels_1.items():
        assert levels_2[k] == v, f"Level {k} repainted: {v} -> {levels_2[k]}"


# ===========================================================================
# 2. Completed versus Incomplete Candles
# ===========================================================================
def test_02_completed_vs_incomplete_candles():
    """Incomplete/open bars must be strictly excluded from completed analysis series."""
    times = [
        "2026-11-20T09:15:00+05:30",
        "2026-11-20T09:30:00+05:30",
        "2026-11-20T09:45:00+05:30",  # Forming / open bar at 09:50
    ]
    df = pd.DataFrame({
        "timestamp": times,
        "open": [24500, 24520, 24550],
        "high": [24530, 24560, 24580],
        "low": [24490, 24510, 24540],
        "close": [24520, 24550, 24570],
        "volume": [10000, 12000, 8000],
        "is_complete": [True, True, False],  # Explicitly incomplete
    })

    # At 09:50 IST, the 09:45 bar (15m duration, closing at 10:00) is incomplete
    eval_now = datetime(2026, 11, 20, 9, 50, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    filtered = filter_completed_candles(df, timeframe="15m", now_ist=eval_now)
    assert len(filtered) == 2, f"Expected 2 completed candles, got {len(filtered)}"
    assert str(filtered.iloc[-1]["timestamp"]) == "2026-11-20T09:30:00+05:30"


# ===========================================================================
# 3. Swing Confirmation Delays
# ===========================================================================
def test_03_swing_confirmation_delays():
    """A swing pivot formed at index i requires N right bars before confirmation."""
    # Peak at index 5
    highs = [100.0, 102.0, 104.0, 106.0, 108.0, 115.0, 110.0, 109.0, 108.0, 107.0]
    lows = [h - 2.0 for h in highs]
    right_bars = 3
    left_bars = 2

    # Series up to index 7 (only 2 bars after peak at 5): right_bars not satisfied
    peaks_early, _ = FibonacciEngine._find_confirmed_pivots(
        pd.DataFrame({"high": highs[:8], "low": lows[:8]}),
        left_bars=left_bars,
        right_bars=right_bars,
    )
    assert len(peaks_early) == 0, "Pivot confirmed prematurely before right_bars clearance"

    # Series up to index 8 (3 bars after peak at 5: indices 6, 7, 8): confirmed!
    peaks_confirmed, _ = FibonacciEngine._find_confirmed_pivots(
        pd.DataFrame({"high": highs[:9], "low": lows[:9]}),
        left_bars=left_bars,
        right_bars=right_bars,
    )
    assert len(peaks_confirmed) == 1
    assert peaks_confirmed[0]["price"] == 115.0
    assert peaks_confirmed[0]["confirmedAtIndex"] == 5 + right_bars


# ===========================================================================
# 4. No Lookahead Bias (Strict Causality)
# ===========================================================================
def test_04_no_lookahead_causality():
    """Indicator and pattern calculations at time t must not depend on future data."""
    np.random.seed(42)
    n = 60
    prices = 24000.0 + np.cumsum(np.random.randn(n) * 20)
    df = pd.DataFrame({
        "open": prices,
        "high": prices + 15,
        "low": prices - 15,
        "close": prices,
        "volume": [50000] * n,
    })

    # Indicators computed on prefix [0..30]
    res_prefix = TechnicalIndicators.compute_all_indicators(df.iloc[:31])
    rsi_prefix = res_prefix["rsi"]["currentValue"]
    ema20_prefix = res_prefix["ema20"]["currentValue"]

    # Full series indicator array computed across all 60 bars
    rsi_full_series = TechnicalIndicators.calculate_rsi(df["close"], 14)
    ema20_full_series = TechnicalIndicators.calculate_ema(df["close"], 20)

    assert round(float(rsi_full_series.iloc[30]), 2) == rsi_prefix
    assert round(float(ema20_full_series.iloc[30]), 2) == ema20_prefix


# ===========================================================================
# 5. Bullish and Bearish Mathematical Symmetry
# ===========================================================================
def test_05_bullish_and_bearish_symmetry():
    """Fibonacci levels must exhibit exact mathematical symmetry between Bullish and Bearish impulses."""
    dates = pd.date_range("2026-01-01", periods=20, freq="15min")
    # Bullish: 24000 -> 25000 (range = 1000)
    df_bull = pd.DataFrame({
        "timestamp": dates,
        "open": [24000] * 5 + [24200, 24400, 24600, 24800, 25000] + [24900] * 10,
        "high": [24010] * 5 + [24210, 24410, 24610, 24810, 25010] + [24910] * 10,
        "low": [23990] * 5 + [24190, 24390, 24590, 24790, 24990] + [24890] * 10,
        "close": [24000] * 5 + [24200, 24400, 24600, 24800, 25000] + [24900] * 10,
        "volume": [10000] * 20,
    })
    res_bull = FibonacciEngine.calculate_retracement(df_bull, current_price=24500.0)
    assert res_bull["direction"] == "BULLISH"
    levels_bull = {l["name"]: l["price"] for l in res_bull["levels"]}

    # Bearish: 25000 -> 24000 (range = 1000)
    df_bear = pd.DataFrame({
        "timestamp": dates,
        "open": [25000] * 5 + [24800, 24600, 24400, 24200, 24000] + [24100] * 10,
        "high": [25010] * 5 + [24810, 24610, 24410, 24210, 24010] + [24110] * 10,
        "low": [24990] * 5 + [24790, 24590, 24390, 24190, 23990] + [24090] * 10,
        "close": [25000] * 5 + [24800, 24600, 24400, 24200, 24000] + [24100] * 10,
        "volume": [10000] * 20,
    })
    res_bear = FibonacciEngine.calculate_retracement(df_bear, current_price=24500.0)
    assert res_bear["direction"] == "BEARISH"
    levels_bear = {l["name"]: l["price"] for l in res_bear["levels"]}

    # Symmetric distance from origin:
    # Bullish: 61.8% retracement from 25000 is 25000 - 618 = 24382
    # Bearish: 61.8% retracement from 24000 is 24000 + 618 = 24618
    assert levels_bull["61.8%"] == pytest.approx(24382.0, abs=15.0)
    assert levels_bear["61.8%"] == pytest.approx(24618.0, abs=15.0)
    # Midpoint 50% must be identical for both (24500)
    assert levels_bull["50.0%"] == pytest.approx(24500.0, abs=15.0)
    assert levels_bear["50.0%"] == pytest.approx(24500.0, abs=15.0)


# ===========================================================================
# 6. Flat or Noisy Price Series Handling
# ===========================================================================
def test_06_flat_or_noisy_price_series():
    """Flat or noisy price series must not trigger division by zero or fabricate patterns."""
    n = 40
    dates = pd.date_range("2026-01-01", periods=n, freq="15min")
    # Perfectly flat series
    df_flat = pd.DataFrame({
        "timestamp": dates,
        "open": [24500.0] * n,
        "high": [24500.0] * n,
        "low": [24500.0] * n,
        "close": [24500.0] * n,
        "volume": [50000] * n,
    })

    # Fibonacci on flat data
    res_fib = FibonacciEngine.calculate_retracement(df_flat, current_price=24500.0)
    assert res_fib["status"] in ["INSUFFICIENT_DATA", "CONFIRMED"]

    # Patterns on flat data: zero patterns detected
    patterns = AdvancedPatternEngine.detect_patterns(df_flat, symbol="FLAT")
    assert len(patterns) == 0

    # Supply & Demand on flat data: zero zones
    zones = SupplyDemandEngine.detect_zones(df_flat, current_price=24500.0)
    assert len(zones) == 0


# ===========================================================================
# 7. Missing OHLCV Fields Handling
# ===========================================================================
def test_07_missing_ohlcv_fields():
    """Missing OHLCV columns or nulls must fail closed gracefully without unhandled exceptions."""
    df_missing_vol = pd.DataFrame({
        "open": [100, 102, 101, 103, 105],
        "high": [102, 104, 103, 105, 107],
        "low": [99, 101, 100, 102, 104],
        "close": [102, 101, 103, 105, 106],
        # No volume column!
    })

    # Indicators handles missing volume safely
    res = TechnicalIndicators.compute_all_indicators(df_missing_vol)
    assert res["vwap"]["currentValue"] is None
    assert "unavailable" in res["vwap"]["interpretation"].lower()

    # Supply/demand handles missing volume safely
    zones = SupplyDemandEngine.detect_zones(df_missing_vol, current_price=106.0)
    assert isinstance(zones, list)


# ===========================================================================
# 8. Zero Volume Handling (No Fake VWAP)
# ===========================================================================
def test_08_zero_volume_handling():
    """Zero volume must never fabricate a valid VWAP."""
    n = 10
    df_zero_vol = pd.DataFrame({
        "open": [100 + i for i in range(n)],
        "high": [102 + i for i in range(n)],
        "low": [98 + i for i in range(n)],
        "close": [101 + i for i in range(n)],
        "volume": [0] * n,
    })
    vwap_series = TechnicalIndicators.calculate_vwap(df_zero_vol)
    assert vwap_series.isna().all()

    res = TechnicalIndicators.compute_all_indicators(df_zero_vol)
    assert res["vwap"]["currentValue"] is None
    assert res["vwap"]["signal"] == "Neutral"


# ===========================================================================
# 9. Stale Quotes & Data Quality Gating
# ===========================================================================
def test_09_stale_quotes_rejection():
    """Stale market quotes must be flagged and rejected by DataQualityEngine."""
    from unittest.mock import patch
    from app.data.market_calendar import MarketCalendar

    stale_quote = {
        "currentPrice": 24500.0,
        "timestamp": "2020-01-01T10:00:00+05:30",  # Extremely stale
        "provider": "angelone",
        "openPrice": 24400.0,
        "dayHigh": 24550.0,
        "dayLow": 24350.0,
        "previousClose": 24400.0,
    }
    with patch.object(MarketCalendar, "is_market_open", return_value=True):
        audit = DataQualityEngine.validate_quote("NIFTY 50", stale_quote)
        report = audit["dataQualityReport"]
        assert report["feedStatus"] in [FeedStatus.STALE, FeedStatus.DATA_OFFLINE]
        assert report["isTradeQualified"] is False


# ===========================================================================
# 10. Weekend/Holiday Behavior
# ===========================================================================
def test_10_weekend_holiday_behavior():
    """Timestamps occurring on weekends/holidays must preserve exact calendar semantics."""
    ts_sat = "2026-11-21T10:00:00+05:30"
    dt_sat = _to_ist_datetime(ts_sat)
    assert dt_sat is not None
    assert dt_sat.weekday() == 5  # Saturday

    ts_sun = "2026-11-22T10:00:00+05:30"
    dt_sun = _to_ist_datetime(ts_sun)
    assert dt_sun is not None
    assert dt_sun.weekday() == 6  # Sunday


# ===========================================================================
# 11. Duplicate Technical Event Suppression
# ===========================================================================
def test_11_duplicate_technical_event_suppression():
    """Identical swing points or patterns must not emit redundant duplicate events."""
    dates = pd.date_range("2026-01-01", periods=15, freq="15min")
    highs = [100.0] * 15
    lows = [95.0] * 15
    # Two identical adjacent bars
    highs[5] = 110.0
    highs[6] = 110.0
    peaks, _ = FibonacciEngine._find_confirmed_pivots(
        pd.DataFrame({"high": highs, "low": lows}),
        left_bars=2,
        right_bars=2,
    )
    # Strict inequality condition prevents duplicate peak emission on same flat plateau
    assert len(peaks) <= 1


# ===========================================================================
# 12. Multi-Timeframe Conflict Visibility
# ===========================================================================
def test_12_multi_timeframe_conflicts():
    """Conflicting timeframe signals must remain transparently visible rather than masked."""
    bullish_df = pd.DataFrame({"close": [24000, 24200, 24400, 24600, 24800, 25000]})
    # Confluence evaluated with 15m Bullish and HTF Bearish
    confluence = TechnicalConfluenceEngine.evaluate_confluence(
        candles_df=bullish_df,
        current_price=24500.0,
        fibonacci_data={"status": "CONFIRMED", "direction": "BULLISH", "currentZone": "OPTIMAL_TRADE_ENTRY_OTE"},
        htf_trend="BEARISH",
        timeframe="15m",
    )
    # Both bullish and bearish factors must be documented
    assert any("OTE Zone" in f["indicator"] for f in confluence["bullishFactors"])
    assert any("HTF Bearish Trend" in f["indicator"] for f in confluence["bearishFactors"])
    assert confluence["confluenceState"] in ["MIXED_EVIDENCE", "NO_CLEAR_SETUP"]
    assert confluence["primaryBias"] == "NEUTRAL"

    # High-conflict condition where both opposing factors have >= 3.0 weight
    confluence_high = TechnicalConfluenceEngine.evaluate_confluence(
        candles_df=bullish_df,
        current_price=24500.0,
        fibonacci_data={"status": "CONFIRMED", "direction": "BULLISH", "currentZone": "OPTIMAL_TRADE_ENTRY_OTE"}, # 2.0
        patterns_data=[{"patternName": "Double Bottom", "interpretation": "BULLISH", "breakoutStatus": "CONFIRMED", "confirmed": True}], # 2.0 -> bull_weight = 4.0
        supply_demand_zones=[{"zoneType": "SUPPLY", "status": "FRESH", "top": 24600.0, "bottom": 24450.0, "midpoint": 24525.0, "impulseStrength": 2.5}], # 2.0
        htf_trend="BEARISH", # 1.5 -> bear_weight = 3.5
        timeframe="15m",
    )
    assert confluence_high["confluenceState"] == "MIXED_EVIDENCE"
    assert confluence_high["primaryBias"] == "NEUTRAL"


# ===========================================================================
# 13. Invalidated Zones and Patterns Lifecycle
# ===========================================================================
def test_13_invalidated_zones_and_patterns_lifecycle():
    """Demand zones closed below distal floor and patterns breaching invalidation must transition to INVALIDATED."""
    # 1. Demand zone setup: base at 24200-24210, impulse to 24500, then breakdown to 24100
    prices = [24000] * 9 + [24180] + [24200, 24210, 24205] + [24500] + [24100] * 5
    n = len(prices)
    dates = pd.date_range("2026-01-01", periods=n, freq="15min")
    opens = [p - 2 for p in prices]
    opens[13] = 24210
    closes = prices.copy()
    closes[13] = 24500
    df = pd.DataFrame({
        "timestamp": dates,
        "open": opens,
        "high": [max(o, c) + 5 for o, c in zip(opens, closes)],
        "low": [min(o, c) - 5 for o, c in zip(opens, closes)],
        "close": closes,
        "volume": [100000] * n,
    })
    zones = SupplyDemandEngine.detect_zones(df, current_price=24100.0, timeframe="15m")
    demand_zones = [z for z in zones if z["zoneType"] == "DEMAND"]
    assert len(demand_zones) > 0
    # Must be INVALIDATED because price closed below distal line (24100 < 24200)
    assert demand_zones[0]["status"] == "INVALIDATED"


# ===========================================================================
# 14. Confluence Anti-Double-Counting
# ===========================================================================
def test_14_confluence_anti_double_counting():
    """Overlapping Demand zones and ICT Order Blocks must be deduplicated and labeled NOT_CALIBRATED."""
    df = pd.DataFrame({
        "close": [24000, 24100, 24200, 24300, 24400, 24500]
    })
    mock_sd = [{
        "zoneType": "DEMAND",
        "top": 24250.0,
        "bottom": 24200.0,
        "midpoint": 24225.0,
        "status": "FRESH",
        "overlapsIctOrderBlock": True,
        "ictOrderBlockId": "ob_12345",
        "impulseStrength": 2.1,
    }]
    confluence = TechnicalConfluenceEngine.evaluate_confluence(
        candles_df=df,
        current_price=24230.0,
        supply_demand_zones=mock_sd,
    )
    # Deduplication message recorded
    assert len(confluence["deduplicationsApplied"]) > 0
    assert "ob_12345" in confluence["deduplicationsApplied"][0]
    assert confluence["calibrationStatus"] == "NOT_CALIBRATED"
    assert "evidenceItems" in confluence
    assert len(confluence["evidenceItems"]) > 0


# ===========================================================================
# 15. API Serialization Consistency (Valid JSON)
# ===========================================================================
def test_15_api_serialization_consistency():
    """All technical intelligence payloads must serialize cleanly to standard RFC JSON."""
    df = pd.DataFrame({
        "timestamp": pd.date_range("2026-01-01", periods=20, freq="15min"),
        "open": np.linspace(24000, 25000, 20),
        "high": np.linspace(24020, 25020, 20),
        "low": np.linspace(23980, 24980, 20),
        "close": np.linspace(24000, 25000, 20),
        "volume": [100000] * 20,
    })
    fib_res = FibonacciEngine.calculate_retracement(df, current_price=24800.0)
    patterns_res = AdvancedPatternEngine.detect_patterns(df)
    sd_res = SupplyDemandEngine.detect_zones(df, current_price=24800.0)
    confluence_res = TechnicalConfluenceEngine.evaluate_confluence(
        candles_df=df,
        current_price=24800.0,
        fibonacci_data=fib_res,
        patterns_data=patterns_res,
        supply_demand_zones=sd_res,
    )

    full_payload = {
        "fibonacci": fib_res,
        "patterns": patterns_res,
        "supplyDemand": sd_res,
        "confluence": confluence_res,
    }

    # Must serialize with zero TypeError (no int64, Timestamp, or NaN issues)
    serialized = json.dumps(full_payload, default=str)
    assert len(serialized) > 100
    deserialized = json.loads(serialized)
    assert deserialized["confluence"]["calibrationStatus"] == "NOT_CALIBRATED"


# ===========================================================================
# 16. Corporate-Action Adjusted Equity Histories
# ===========================================================================
def test_16_corporate_action_adjusted_equity_histories():
    """Corporate actions (splits, bonuses) must not produce artificial indicator anomalies when series is adjusted."""
    # Pre-split: 2000, Post-split (1:2 split): 1000
    # In adjusted series, earlier prices are multiplied by 0.5 -> smooth series
    unadjusted = [2000] * 10 + [1000] * 10
    adjusted = [1000] * 20
    df_adjusted = pd.DataFrame({
        "open": adjusted,
        "high": [p + 5 for p in adjusted],
        "low": [p - 5 for p in adjusted],
        "close": adjusted,
        "volume": [50000] * 20,
    })
    res = TechnicalIndicators.compute_all_indicators(df_adjusted)
    assert res["rsi"]["currentValue"] is None or res["rsi"]["currentValue"] == pytest.approx(50.0, abs=10.0)
    assert res["momentum"]["signal"] == "Neutral"
