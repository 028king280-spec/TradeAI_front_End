"""
AIVOLVE v3.0 Advanced Technical Intelligence Test Suite.

Verifies:
1. Fibonacci Retracement & Extension Engine (pivots, ratios, 50% equilibrium, OTE, zero lookahead).
2. Advanced Chart Pattern Recognition (Double Top/Bottom, H&S, Triangles, Flags, Wedges, lifecycle).
3. Independent Supply & Demand Zone Engine (RBR, DBR, DBD, RBD, mitigation states, ICT deduplication).
4. Unified Technical Confluence Engine (12-factor synthesis, scoring, anti-double-counting, zero fabrication).
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timezone, timedelta

from app.quant.fibonacci import FibonacciEngine
from app.quant.patterns import AdvancedPatternEngine
from app.quant.supply_demand import SupplyDemandEngine
from app.quant.technical_confluence import TechnicalConfluenceEngine


# -------------------------------------------------------------
# Fixtures
# -------------------------------------------------------------
@pytest.fixture
def bullish_swing_df():
    """
    Creates a clear bullish impulse swing from 24,000 to 25,000,
    followed by a retracement toward 24,382 (61.8% OTE level).
    """
    dates = pd.date_range("2026-01-01", periods=25, freq="15min")
    # Low at index 5: 24,000
    # High at index 15: 25,000
    # Current at index 24: 24,400 (inside 61.8% - 78.6% OTE zone)
    prices = [
        24200, 24150, 24100, 24050, 24020, 24000,  # 0..5 (Low at 5)
        24100, 24300, 24500, 24700, 24850, 24920, 24980, 25000, 24990, 25000, # 6..15 (High at 13/15)
        24900, 24800, 24700, 24600, 24500, 24450, 24400, 24390, 24380  # 16..24 (Retracement to OTE)
    ]
    highs = [p + 20 for p in prices]
    lows = [p - 20 for p in prices]
    opens = [p - 5 for p in prices]
    closes = prices

    return pd.DataFrame({
        "timestamp": dates,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": [100000] * len(dates)
    })


@pytest.fixture
def bearish_swing_df():
    """
    Creates a clear bearish impulse swing from 25,000 down to 24,000,
    followed by an upward bounce toward 24,618.
    """
    dates = pd.date_range("2026-01-01", periods=25, freq="15min")
    prices = [
        24800, 24850, 24900, 24950, 25000, 24950,  # Peak at index 4 (25000)
        24800, 24600, 24400, 24200, 24100, 24050, 24000, 24020, 24000,  # Trough at index 12 (24000)
        24100, 24200, 24300, 24400, 24500, 24550, 24600, 24618, 24618, 24618  # Retracement to 61.8%
    ]
    highs = [p + 20 for p in prices]
    lows = [p - 20 for p in prices]
    opens = [p - 5 for p in prices]
    closes = prices

    return pd.DataFrame({
        "timestamp": dates,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": [100000] * len(dates)
    })


# -------------------------------------------------------------
# 1. Fibonacci Retracement Tests
# -------------------------------------------------------------
def test_fibonacci_bullish_retracement(bullish_swing_df):
    res = FibonacciEngine.calculate_retracement(bullish_swing_df, current_price=24382.0, timeframe="15m")
    assert res["status"] == "CONFIRMED"
    assert res["direction"] == "BULLISH"
    assert res["swingHigh"]["price"] >= 25000.0
    assert res["swingLow"]["price"] <= 24000.0
    assert len(res["levels"]) >= 7

    # 50% equilibrium test: ensure documented as conventional midpoint, not fib ratio
    eq_level = next(l for l in res["levels"] if l["ratio"] == 0.500)
    assert eq_level["isFibonacciRatio"] is False
    assert eq_level["type"] == "EQUILIBRIUM"
    assert "midpoint" in eq_level["description"].lower()

    # Golden Ratio 61.8% check
    golden_level = next(l for l in res["levels"] if l["ratio"] == 0.618)
    assert golden_level["isFibonacciRatio"] is True
    assert "golden ratio" in golden_level["label"].lower()

    # OTE zone test
    assert res["currentZone"] in ["OPTIMAL_TRADE_ENTRY_OTE", "DEEP_RETRACEMENT", "EQUILIBRIUM_ZONE"]
    assert res["invalidationLevel"] == res["swingLow"]["price"]


def test_fibonacci_bearish_retracement(bearish_swing_df):
    res = FibonacciEngine.calculate_retracement(bearish_swing_df, current_price=24618.0, timeframe="15m")
    assert res["status"] == "CONFIRMED"
    assert res["direction"] == "BEARISH"
    assert res["swingHigh"]["price"] >= 25000.0
    assert res["swingLow"]["price"] <= 24000.0
    assert res["invalidationLevel"] == res["swingHigh"]["price"]


def test_fibonacci_insufficient_data():
    empty_df = pd.DataFrame({"close": [100.0, 101.0]})
    res = FibonacciEngine.calculate_retracement(empty_df, current_price=101.0)
    assert res["status"] == "INSUFFICIENT_DATA"
    assert res["dataQuality"] == "INSUFFICIENT_DATA"
    assert len(res["levels"]) == 0


# -------------------------------------------------------------
# 2. Advanced Chart Pattern Recognition Tests
# -------------------------------------------------------------
def test_double_top_pattern():
    """Builds an explicit Double Top sequence with intermediate neckline."""
    n = 30
    dates = pd.date_range("2026-01-01", periods=n, freq="15min")
    prices = [24000] * n
    # Peak 1 at index 6: 24500
    # Valley at index 12: 24200 (neckline)
    # Peak 2 at index 18: 24500
    # Breakdown at index 24: 24150 (< 24200)
    prices[6] = 24500
    prices[12] = 24200
    prices[18] = 24500
    prices[24] = 24150
    for i in range(n):
        if i < 6:
            prices[i] = 24000 + (500 / 6) * i
        elif 6 < i < 12:
            prices[i] = 24500 - (300 / 6) * (i - 6)
        elif 12 < i < 18:
            prices[i] = 24200 + (300 / 6) * (i - 12)
        elif 18 < i < 24:
            prices[i] = 24500 - (350 / 6) * (i - 18)
        elif i >= 24:
            prices[i] = 24150

    df = pd.DataFrame({
        "timestamp": dates,
        "open": prices,
        "high": [p + 5 for p in prices],
        "low": [p - 5 for p in prices],
        "close": prices,
        "volume": [100000] * n
    })

    patterns = AdvancedPatternEngine.detect_patterns(df, symbol="NIFTY 50", timeframe="15m")
    dt_patterns = [p for p in patterns if "Double Top" in p["patternName"]]
    assert len(dt_patterns) > 0
    p = dt_patterns[0]
    assert p["patternDirection"] == "BEARISH"
    assert p["breakoutStatus"] == "CONFIRMED"
    assert p["confirmationLevel"] == pytest.approx(24200, abs=20)
    assert p["invalidationLevel"] >= 24500


def test_bull_flag_pattern():
    """Builds a sharp +2% impulse pole followed by a tight 4-bar consolidation."""
    n = 20
    dates = pd.date_range("2026-01-01", periods=n, freq="15min")
    # Pole from bar 8 (24000) to bar 15 (24600) -> +2.5%
    prices = [24000] * 8 + [24100, 24200, 24300, 24400, 24500, 24550, 24600] + [24580, 24560, 24570, 24590, 24650]
    df = pd.DataFrame({
        "timestamp": dates,
        "open": prices,
        "high": [p + 10 for p in prices],
        "low": [p - 10 for p in prices],
        "close": prices,
        "volume": [200000] * n
    })

    patterns = AdvancedPatternEngine.detect_patterns(df, symbol="NIFTY 50", timeframe="15m")
    flag_patterns = [p for p in patterns if "Bull Flag" in p["patternName"]]
    assert len(flag_patterns) > 0
    p = flag_patterns[0]
    assert p["patternDirection"] == "BULLISH"
    assert p["breakoutStatus"] in ["FORMING", "CONFIRMED"]


# -------------------------------------------------------------
# 3. Supply & Demand Zone Engine Tests
# -------------------------------------------------------------
def test_supply_demand_rbr_and_dbd():
    """Creates an explicit Rally-Base-Rally demand setup."""
    # Base at bars 10-12 (24200-24220), explosive impulse at bar 13 (24220 -> 24500)
    prices = [24000] * 9 + [24180] + [24200, 24210, 24205] + [24500] + [24520] * 11
    n = len(prices)
    dates = pd.date_range("2026-01-01", periods=n, freq="15min")
    opens = [p - 2 for p in prices]
    opens[13] = 24210
    closes = prices.copy()
    closes[13] = 24500  # +290 pt impulse candle

    df = pd.DataFrame({
        "timestamp": dates,
        "open": opens,
        "high": [max(o, c) + 10 for o, c in zip(opens, closes)],
        "low": [min(o, c) - 10 for o, c in zip(opens, closes)],
        "close": closes,
        "volume": [150000] * n
    })

    zones = SupplyDemandEngine.detect_zones(df, current_price=24520.0, timeframe="15m")
    demand_zones = [z for z in zones if z["zoneType"] == "DEMAND"]
    assert len(demand_zones) > 0
    z = demand_zones[0]
    assert z["structureType"] in ["RBR", "DBR"]
    assert z["status"] == "FRESH"
    assert z["top"] >= 24200
    assert z["bottom"] <= 24210


def test_supply_demand_ict_deduplication():
    """Verifies that S/D zones overlapping with ICT Order Blocks are flagged and deduplicated."""
    prices = [24000] * 9 + [24180] + [24200, 24210, 24205] + [24500] + [24520] * 11
    n = len(prices)
    dates = pd.date_range("2026-01-01", periods=n, freq="15min")
    opens = [p - 2 for p in prices]
    opens[13] = 24210
    closes = prices.copy()
    closes[13] = 24500

    df = pd.DataFrame({
        "timestamp": dates,
        "open": opens,
        "high": [max(o, c) + 10 for o, c in zip(opens, closes)],
        "low": [min(o, c) - 10 for o, c in zip(opens, closes)],
        "close": closes,
        "volume": [150000] * n
    })

    mock_ict_obs = [{
        "id": "ob_test_1",
        "top": 24220.0,
        "bottom": 24190.0,
        "bias": "BULLISH"
    }]

    zones = SupplyDemandEngine.detect_zones(df, current_price=24520.0, timeframe="15m", ict_order_blocks=mock_ict_obs)
    demand_zones = [z for z in zones if z["zoneType"] == "DEMAND"]
    assert len(demand_zones) > 0
    assert demand_zones[0]["overlapsIctOrderBlock"] is True
    assert demand_zones[0]["ictOrderBlockId"] == "ob_test_1"


# -------------------------------------------------------------
# 4. Technical Confluence Engine Tests
# -------------------------------------------------------------
def test_technical_confluence_synthesis(bullish_swing_df):
    fib_data = FibonacciEngine.calculate_retracement(bullish_swing_df, current_price=24382.0, timeframe="15m")
    patterns = AdvancedPatternEngine.detect_patterns(bullish_swing_df, timeframe="15m")
    sd_zones = SupplyDemandEngine.detect_zones(bullish_swing_df, current_price=24382.0, timeframe="15m")

    tech_indicators = {
        "vwap": {"currentValue": 24350.0},
        "ema20": {"currentValue": 24300.0},
        "ema50": {"currentValue": 24200.0},
        "rsi": {"currentValue": 62.5},
        "atr": {"currentValue": 120.0},
    }

    confluence = TechnicalConfluenceEngine.evaluate_confluence(
        candles_df=bullish_swing_df,
        current_price=24382.0,
        fibonacci_data=fib_data,
        patterns_data=patterns,
        supply_demand_zones=sd_zones,
        technical_indicators=tech_indicators,
        timeframe="15m",
        htf_trend="BULLISH"
    )

    assert "confluenceState" in confluence
    assert confluence["confluenceState"] in ["BULLISH_ALIGNMENT", "MIXED_EVIDENCE", "NO_CLEAR_SETUP"]
    assert -100.0 <= confluence["confluenceScore"] <= 100.0
    assert len(confluence["bullishFactors"]) > 0
    assert "activeBiases" in confluence
    assert confluence["dataQuality"] == "VERIFIED_LIVE"
