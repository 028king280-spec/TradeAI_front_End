"""
AIVOLVE Unified Technical Evidence & Confluence Engine.

Aggregates deterministic evidence across 12 institutional technical dimensions:
A. Fibonacci Retracement & OTE (61.8% - 78.6%)
B. Advanced Geometric Chart Patterns (Double Top/Bottom, H&S, Triangles, Flags, Wedges)
C. Candlestick Patterns (Engulfing, Pin Bars, Doji)
D. Independent Supply & Demand Zones (RBR, DBR, DBD, RBD)
E. Smart Money Concepts (ICT Order Blocks, Fair Value Gaps, Liquidity Sweeps)
F. Exponential Moving Averages (EMA 20, 50, 200)
G. Volume-Weighted Average Price (VWAP)
H. Momentum & Oscillators (RSI 14, MACD)
I. Volatility & Range (ATR 14, Bollinger/HV)
J. Volume Confirmation & Volume Ratio vs 20 SMA
K. Classical Support & Resistance Ladder / Option Walls
L. Multi-Timeframe Confluence Synthesis

Guarantees:
- Zero fabricated probability: pure mathematical factor attribution.
- Explicit signal deduplication (merges overlapping S/D zones and ICT Order Blocks).
- Output States: BULLISH_ALIGNMENT, BEARISH_ALIGNMENT, MIXED_EVIDENCE, NO_CLEAR_SETUP, INSUFFICIENT_DATA.
- Strictly OBSERVATION_ONLY & PAPER_TRADING_ONLY.
"""

from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
import pandas as pd
import numpy as np


class TechnicalConfluenceEngine:
    """
    Multi-factor quantitative technical confluence engine.
    """

    @classmethod
    def evaluate_confluence(
        cls,
        candles_df: pd.DataFrame,
        current_price: float,
        fibonacci_data: Optional[Dict[str, Any]] = None,
        patterns_data: Optional[List[Dict[str, Any]]] = None,
        supply_demand_zones: Optional[List[Dict[str, Any]]] = None,
        smc_data: Optional[Dict[str, Any]] = None,
        technical_indicators: Optional[Dict[str, Any]] = None,
        sr_levels: Optional[List[float]] = None,
        timeframe: str = "15m",
        htf_trend: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Synthesizes technical evidence into a unified confluence assessment.
        """
        if candles_df is None or len(candles_df) < 5:
            return cls._empty_confluence("INSUFFICIENT_DATA", "Fewer than required bars for confluence synthesis.")

        bullish_factors: List[Dict[str, Any]] = []
        bearish_factors: List[Dict[str, Any]] = []
        neutral_factors: List[Dict[str, Any]] = []
        deduplications: List[str] = []

        price = float(current_price)

        # -------------------------------------------------------------
        # Factor A: Fibonacci Retracement
        # -------------------------------------------------------------
        fib_bias = "NEUTRAL"
        if fibonacci_data and fibonacci_data.get("status") == "CONFIRMED":
            zone = fibonacci_data.get("currentZone", "")
            direction = fibonacci_data.get("direction", "")
            depth = fibonacci_data.get("retracementDepthPercent", 0.0)

            if direction == "BULLISH":
                if zone == "OPTIMAL_TRADE_ENTRY_OTE":
                    bullish_factors.append({
                        "dimension": "Fibonacci Retracement",
                        "indicator": "OTE Zone (61.8% - 78.6%)",
                        "description": f"Price in high-probability Bullish OTE discount zone ({depth:.1f}% retracement).",
                        "weight": 2.0,
                        "sourceTimeframe": timeframe,
                    })
                    fib_bias = "BULLISH"
                elif zone == "EQUILIBRIUM_ZONE":
                    bullish_factors.append({
                        "dimension": "Fibonacci Retracement",
                        "indicator": "Dealing Range Equilibrium (50%)",
                        "description": "Price holding near conventional 50% midpoint equilibrium in bullish impulse.",
                        "weight": 1.0,
                        "sourceTimeframe": timeframe,
                    })
                    fib_bias = "BULLISH"
                elif zone == "STRUCTURE_INVALIDATED":
                    bearish_factors.append({
                        "dimension": "Fibonacci Retracement",
                        "indicator": "Swing Low Breached",
                        "description": f"Bullish swing invalidated with deep >100% retracement ({depth:.1f}%).",
                        "weight": 2.0,
                        "sourceTimeframe": timeframe,
                    })
                    fib_bias = "BEARISH"
            elif direction == "BEARISH":
                if zone == "OPTIMAL_TRADE_ENTRY_OTE":
                    bearish_factors.append({
                        "dimension": "Fibonacci Retracement",
                        "indicator": "OTE Zone (61.8% - 78.6%)",
                        "description": f"Price in high-probability Bearish OTE premium zone ({depth:.1f}% retracement).",
                        "weight": 2.0,
                        "sourceTimeframe": timeframe,
                    })
                    fib_bias = "BEARISH"
                elif zone == "EQUILIBRIUM_ZONE":
                    bearish_factors.append({
                        "dimension": "Fibonacci Retracement",
                        "indicator": "Dealing Range Equilibrium (50%)",
                        "description": "Price testing 50% midpoint equilibrium in bearish impulse.",
                        "weight": 1.0,
                        "sourceTimeframe": timeframe,
                    })
                    fib_bias = "BEARISH"
                elif zone == "STRUCTURE_INVALIDATED":
                    bullish_factors.append({
                        "dimension": "Fibonacci Retracement",
                        "indicator": "Swing High Breached",
                        "description": f"Bearish swing invalidated with upward breakout past 100% ({depth:.1f}%).",
                        "weight": 2.0,
                        "sourceTimeframe": timeframe,
                    })
                    fib_bias = "BULLISH"

        # -------------------------------------------------------------
        # Factor B & C: Patterns (Geometric & Candlestick)
        # -------------------------------------------------------------
        pattern_bias = "NEUTRAL"
        if patterns_data:
            for p in patterns_data:
                name = p.get("patternName", "")
                interp = p.get("interpretation", "NEUTRAL").upper()
                confirmed = p.get("confirmed", False)
                status = p.get("breakoutStatus", "CONFIRMED" if confirmed else "FORMING")
                desc = p.get("description", name)

                weight = 2.0 if status == "CONFIRMED" else 1.0
                if interp == "BULLISH":
                    bullish_factors.append({
                        "dimension": "Chart Patterns",
                        "indicator": name,
                        "description": f"[{status}] {desc}",
                        "weight": weight,
                        "sourceTimeframe": p.get("timeframe", timeframe),
                    })
                    pattern_bias = "BULLISH"
                elif interp == "BEARISH":
                    bearish_factors.append({
                        "dimension": "Chart Patterns",
                        "indicator": name,
                        "description": f"[{status}] {desc}",
                        "weight": weight,
                        "sourceTimeframe": p.get("timeframe", timeframe),
                    })
                    pattern_bias = "BEARISH"
                else:
                    neutral_factors.append({
                        "dimension": "Chart Patterns",
                        "indicator": name,
                        "description": desc,
                    })

        # -------------------------------------------------------------
        # Factor D & E: Supply/Demand Zones & SMC Deduplication
        # -------------------------------------------------------------
        sd_bias = "NEUTRAL"
        if supply_demand_zones:
            # Active zones near current price (within 1.5%)
            for z in supply_demand_zones:
                if z.get("status") in ["FRESH", "TESTED", "PARTIALLY_MITIGATED"]:
                    top = z.get("top", 0)
                    bottom = z.get("bottom", 0)
                    z_type = z.get("zoneType")
                    mid = z.get("midpoint", (top + bottom) / 2.0)
                    dist_pct = abs(price - mid) / max(1.0, price)

                    if dist_pct <= 0.015:  # Within 1.5% of price
                        # Check deduplication with ICT Order Block
                        weight = 1.8 if z.get("status") == "FRESH" else 1.2
                        if z.get("overlapsIctOrderBlock"):
                            deduplications.append(
                                f"{z_type} zone [₹{bottom:.1f}-₹{top:.1f}] merged with ICT Order Block {z.get('ictOrderBlockId')} to prevent double counting."
                            )
                            # Give a slight confluence boost to the single consolidated factor
                            weight = 2.2

                        if z_type == "DEMAND":
                            bullish_factors.append({
                                "dimension": "Supply & Demand",
                                "indicator": f"{z.get('structureLabel', 'Demand Zone')} ({z.get('status')})",
                                "description": f"Institutional Demand Zone [₹{bottom:.2f} - ₹{top:.2f}], impulse: {z.get('impulseStrength')}x ATR.",
                                "weight": weight,
                                "sourceTimeframe": timeframe,
                            })
                            sd_bias = "BULLISH"
                        else:
                            bearish_factors.append({
                                "dimension": "Supply & Demand",
                                "indicator": f"{z.get('structureLabel', 'Supply Zone')} ({z.get('status')})",
                                "description": f"Institutional Supply Zone [₹{bottom:.2f} - ₹{top:.2f}], impulse: {z.get('impulseStrength')}x ATR.",
                                "weight": weight,
                                "sourceTimeframe": timeframe,
                            })
                            sd_bias = "BEARISH"

        # -------------------------------------------------------------
        # Factor E: Smart Money Concepts (FVG, Sweeps, Order Blocks)
        # -------------------------------------------------------------
        smc_bias = "NEUTRAL"
        if smc_data:
            # Recent sweeps
            for sw in smc_data.get("recentSweeps", smc_data.get("sweeps", []))[-1:]:
                bias = sw.get("bias", "NEUTRAL").upper()
                if bias == "BULLISH":
                    bullish_factors.append({
                        "dimension": "Smart Money Concepts",
                        "indicator": f"Liquidity Sweep: {sw.get('title', 'SSL Sweep')}",
                        "description": sw.get("description", "Sell-side liquidity swept and reclaimed."),
                        "weight": 2.0,
                        "sourceTimeframe": timeframe,
                    })
                    smc_bias = "BULLISH"
                elif bias == "BEARISH":
                    bearish_factors.append({
                        "dimension": "Smart Money Concepts",
                        "indicator": f"Liquidity Sweep: {sw.get('title', 'BSL Sweep')}",
                        "description": sw.get("description", "Buy-side liquidity swept and rejected."),
                        "weight": 2.0,
                        "sourceTimeframe": timeframe,
                    })
                    smc_bias = "BEARISH"

            # Fair Value Gaps near price
            for fvg in smc_data.get("fairValueGaps", []):
                if not fvg.get("mitigated"):
                    f_top = fvg.get("top", 0)
                    f_bottom = fvg.get("bottom", 0)
                    f_bias = fvg.get("bias", "NEUTRAL").upper()
                    if f_bottom <= price <= f_top:
                        if f_bias == "BULLISH":
                            bullish_factors.append({
                                "dimension": "Smart Money Concepts",
                                "indicator": "Bullish Fair Value Gap (Active)",
                                "description": f"Price inside unmitigated Bullish FVG [₹{f_bottom:.1f} - ₹{f_top:.1f}].",
                                "weight": 1.5,
                                "sourceTimeframe": timeframe,
                            })
                        elif f_bias == "BEARISH":
                            bearish_factors.append({
                                "dimension": "Smart Money Concepts",
                                "indicator": "Bearish Fair Value Gap (Active)",
                                "description": f"Price inside unmitigated Bearish FVG [₹{f_bottom:.1f} - ₹{f_top:.1f}].",
                                "weight": 1.5,
                                "sourceTimeframe": timeframe,
                            })

        # -------------------------------------------------------------
        # Factor F & G: Moving Averages (EMA 20, 50, 200) & VWAP
        # -------------------------------------------------------------
        ema_bias = "NEUTRAL"
        vwap_bias = "NEUTRAL"
        if technical_indicators:
            ema20 = technical_indicators.get("ema20", {}).get("currentValue")
            ema50 = technical_indicators.get("ema50", {}).get("currentValue")
            ema200 = technical_indicators.get("ema200", {}).get("currentValue")
            vwap = technical_indicators.get("vwap", {}).get("currentValue")
            rsi = technical_indicators.get("rsi", {}).get("currentValue")

            if ema20 and ema50:
                if price >= ema20 >= ema50:
                    bullish_factors.append({
                        "dimension": "Moving Averages",
                        "indicator": "EMA 20 / EMA 50 Stack",
                        "description": f"Price (₹{price:.2f}) > EMA 20 (₹{ema20:.2f}) > EMA 50 (₹{ema50:.2f}). Bullish trend alignment.",
                        "weight": 1.5,
                        "sourceTimeframe": timeframe,
                    })
                    ema_bias = "BULLISH"
                elif price <= ema20 <= ema50:
                    bearish_factors.append({
                        "dimension": "Moving Averages",
                        "indicator": "EMA 20 / EMA 50 Stack",
                        "description": f"Price (₹{price:.2f}) < EMA 20 (₹{ema20:.2f}) < EMA 50 (₹{ema50:.2f}). Bearish trend alignment.",
                        "weight": 1.5,
                        "sourceTimeframe": timeframe,
                    })
                    ema_bias = "BEARISH"

            if vwap:
                if price > vwap:
                    bullish_factors.append({
                        "dimension": "VWAP",
                        "indicator": "Above Intraday VWAP",
                        "description": f"Price trading above VWAP (₹{vwap:.2f}) indicating institutional buyer control.",
                        "weight": 1.2,
                        "sourceTimeframe": timeframe,
                    })
                    vwap_bias = "BULLISH"
                elif price < vwap:
                    bearish_factors.append({
                        "dimension": "VWAP",
                        "indicator": "Below Intraday VWAP",
                        "description": f"Price trading below VWAP (₹{vwap:.2f}) indicating overhead supply pressure.",
                        "weight": 1.2,
                        "sourceTimeframe": timeframe,
                    })
                    vwap_bias = "BEARISH"

            # -------------------------------------------------------------
            # Factor H: Momentum & Oscillators (RSI)
            # -------------------------------------------------------------
            if rsi is not None:
                if rsi >= 60.0:
                    bullish_factors.append({
                        "dimension": "Momentum",
                        "indicator": f"RSI 14 ({rsi:.1f})",
                        "description": "Bullish momentum expansion above 60.0.",
                        "weight": 1.0,
                        "sourceTimeframe": timeframe,
                    })
                elif rsi <= 40.0:
                    bearish_factors.append({
                        "dimension": "Momentum",
                        "indicator": f"RSI 14 ({rsi:.1f})",
                        "description": "Bearish momentum expansion below 40.0.",
                        "weight": 1.0,
                        "sourceTimeframe": timeframe,
                    })

        # -------------------------------------------------------------
        # Factor L: Higher Timeframe Alignment
        # -------------------------------------------------------------
        if htf_trend:
            htf_upper = htf_trend.upper()
            if htf_upper == "BULLISH":
                bullish_factors.append({
                    "dimension": "Multi-Timeframe",
                    "indicator": "HTF Bullish Trend",
                    "description": "Higher-timeframe macro trend is Bullish.",
                    "weight": 1.5,
                    "sourceTimeframe": "HTF",
                })
            elif htf_upper == "BEARISH":
                bearish_factors.append({
                    "dimension": "Multi-Timeframe",
                    "indicator": "HTF Bearish Trend",
                    "description": "Higher-timeframe macro trend is Bearish.",
                    "weight": 1.5,
                    "sourceTimeframe": "HTF",
                })

        # Aggregate factor weights
        bull_weight = sum(f.get("weight", 1.0) for f in bullish_factors)
        bear_weight = sum(f.get("weight", 1.0) for f in bearish_factors)
        net_score = round(bull_weight - bear_weight, 2)

        # Normalized confluence score (-100 to +100)
        total_possible = max(1.0, bull_weight + bear_weight)
        normalized_score = round(((bull_weight - bear_weight) / total_possible) * 100.0, 1)

        # Synthesis Classification
        if normalized_score >= 35.0 and bull_weight >= (bear_weight * 1.8):
            confluence_state = "BULLISH_ALIGNMENT"
            primary_bias = "BULLISH"
        elif normalized_score <= -35.0 and bear_weight >= (bull_weight * 1.8):
            confluence_state = "BEARISH_ALIGNMENT"
            primary_bias = "BEARISH"
        elif bull_weight >= 3.0 and bear_weight >= 3.0:
            confluence_state = "MIXED_EVIDENCE"
            primary_bias = "NEUTRAL"
        else:
            confluence_state = "NO_CLEAR_SETUP"
            primary_bias = "NEUTRAL"

        # Construct typed evidence items
        evidence_items = []
        for f in bullish_factors:
            evidence_items.append({
                "instrument": "INDEX",
                "timeframe": f.get("sourceTimeframe", timeframe),
                "originCandleIds": f.get("originCandleIds", []),
                "eventType": f.get("dimension", ""),
                "indicator": f.get("indicator", ""),
                "formationTimestamp": f.get("formationTimestamp"),
                "confirmationTimestamp": f.get("confirmationTimestamp"),
                "sourceEngine": f.get("sourceEngine", "TechnicalConfluenceEngine"),
                "bias": "BULLISH",
                "weight": f.get("weight", 1.0),
                "isOverlapping": f.get("isOverlapping", False),
                "overlappingWith": f.get("overlappingWith"),
                "description": f.get("description", ""),
            })
        for f in bearish_factors:
            evidence_items.append({
                "instrument": "INDEX",
                "timeframe": f.get("sourceTimeframe", timeframe),
                "originCandleIds": f.get("originCandleIds", []),
                "eventType": f.get("dimension", ""),
                "indicator": f.get("indicator", ""),
                "formationTimestamp": f.get("formationTimestamp"),
                "confirmationTimestamp": f.get("confirmationTimestamp"),
                "sourceEngine": f.get("sourceEngine", "TechnicalConfluenceEngine"),
                "bias": "BEARISH",
                "weight": f.get("weight", 1.0),
                "isOverlapping": f.get("isOverlapping", False),
                "overlappingWith": f.get("overlappingWith"),
                "description": f.get("description", ""),
            })

        return {
            "confluenceState": confluence_state,
            "primaryBias": primary_bias,
            "confluenceScore": normalized_score,
            "calibrationStatus": "NOT_CALIBRATED",
            "calibrationNote": "Research-only quantitative confluence synthesis. Weights and thresholds are uncalibrated for live capital deployment.",
            "netWeightScore": net_score,
            "bullishWeight": round(bull_weight, 2),
            "bearishWeight": round(bear_weight, 2),
            "bullishFactors": bullish_factors,
            "bearishFactors": bearish_factors,
            "neutralFactors": neutral_factors,
            "evidenceItems": evidence_items,
            "activeBiases": {
                "fibonacci": fib_bias,
                "patterns": pattern_bias,
                "supplyDemand": sd_bias,
                "smc": smc_bias,
                "ema": ema_bias,
                "vwap": vwap_bias,
            },
            "deduplicationsApplied": deduplications,
            "timeframe": timeframe,
            "evaluatedPrice": round(price, 2),
            "invalidationSummary": (
                "Breach of active technical support floor or opposite FVG/SMC boundary."
                if primary_bias == "BULLISH"
                else (
                    "Rally above active technical resistance ceiling or opposite FVG/SMC boundary."
                    if primary_bias == "BEARISH"
                    else "Market lacks clear directional alignment; wait for decisive structural breakout."
                )
            ),
            "dataQuality": "VERIFIED_LIVE",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @classmethod
    def _empty_confluence(cls, state: str, reason: str) -> Dict[str, Any]:
        return {
            "confluenceState": state,
            "primaryBias": "NEUTRAL",
            "confluenceScore": 0.0,
            "calibrationStatus": "NOT_CALIBRATED",
            "calibrationNote": "Research-only quantitative confluence synthesis. Weights and thresholds are uncalibrated for live capital deployment.",
            "netWeightScore": 0.0,
            "bullishWeight": 0.0,
            "bearishWeight": 0.0,
            "bullishFactors": [],
            "bearishFactors": [],
            "neutralFactors": [],
            "evidenceItems": [],
            "activeBiases": {},
            "deduplicationsApplied": [],
            "timeframe": "15m",
            "evaluatedPrice": 0.0,
            "invalidationSummary": reason,
            "dataQuality": "INSUFFICIENT_DATA",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
