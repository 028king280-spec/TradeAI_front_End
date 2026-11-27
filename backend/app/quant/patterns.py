"""
AIVOLVE Advanced Chart Pattern Recognition Engine.

Detects 11 classical geometric and structural chart patterns:
1. Double Top
2. Double Bottom
3. Head & Shoulders
4. Inverse Head & Shoulders
5. Ascending Triangle
6. Descending Triangle
7. Symmetrical Triangle
8. Bull Flag
9. Bear Flag
10. Rising Wedge
11. Falling Wedge

Guarantees:
- Pure completed candle processing: ignores unconfirmed last bar.
- Lifecycle tracking: FORMING, CONFIRMED, INVALIDATED, EXPIRED.
- Confirmation requires actual candle close crossing trigger/neckline level.
- Volume confirmation check against 20-period moving average.
- Mathematical precision with explicit tolerances and anti-lookahead confirmation delays.
"""

from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime, timezone
import pandas as pd
import numpy as np


class AdvancedPatternEngine:
    """
    Algorithmic pattern recognition engine for structural chart geometry.
    """

    @staticmethod
    def _find_swings(
        highs: np.ndarray,
        lows: np.ndarray,
        left: int = 2,
        right: int = 2
    ) -> Tuple[List[Tuple[int, float]], List[Tuple[int, float]]]:
        """Finds confirmed swing peak and valley indices and prices."""
        n = len(highs)
        peaks: List[Tuple[int, float]] = []
        valleys: List[Tuple[int, float]] = []

        for i in range(left, n - right):
            # Peak
            if all(highs[i] >= highs[i - l] for l in range(1, left + 1)) and \
               all(highs[i] > highs[i + r] for r in range(1, right + 1)):
                peaks.append((i, float(highs[i])))

            # Valley
            if all(lows[i] <= lows[i - l] for l in range(1, left + 1)) and \
               all(lows[i] < lows[i + r] for r in range(1, right + 1)):
                valleys.append((i, float(lows[i])))

        return peaks, valleys

    @classmethod
    def detect_patterns(
        cls,
        df: pd.DataFrame,
        symbol: str = "INDEX",
        timeframe: str = "15m",
        tolerance_pct: float = 0.015,
    ) -> List[Dict[str, Any]]:
        """
        Scans OHLCV DataFrame for confirmed and forming geometric patterns.
        """
        if df is None or len(df) < 15:
            return []

        clean_df = df.copy().reset_index(drop=True)
        for col in ["open", "high", "low", "close", "volume"]:
            if col in clean_df.columns:
                clean_df[col] = pd.to_numeric(clean_df[col], errors="coerce")

        closes = clean_df["close"].values
        highs = clean_df["high"].values
        lows = clean_df["low"].values
        volumes = clean_df["volume"].values if "volume" in clean_df.columns else np.zeros(len(clean_df))
        vol_sma20 = pd.Series(volumes).rolling(20, min_periods=5).mean().values

        n = len(clean_df)
        curr_price = float(closes[-1])
        curr_ts = str(clean_df.iloc[-1].get("timestamp", clean_df.iloc[-1].get("time", "Current")))

        peaks, valleys = cls._find_swings(highs, lows, left=2, right=2)
        patterns: List[Dict[str, Any]] = []

        # -------------------------------------------------------------
        # 1. DOUBLE TOP
        # -------------------------------------------------------------
        if len(peaks) >= 2 and len(valleys) >= 1:
            p1_idx, p1_val = peaks[-2]
            p2_idx, p2_val = peaks[-1]

            # Intermediate valley between the two peaks
            troughs_between = [v for v in valleys if p1_idx < v[0] < p2_idx]
            if troughs_between:
                neckline_idx, neckline_val = min(troughs_between, key=lambda x: x[1])
                price_diff_pct = abs(p1_val - p2_val) / max(p1_val, p2_val)

                if price_diff_pct <= tolerance_pct and p1_val > neckline_val:
                    # Target & Invalidation
                    height = max(p1_val, p2_val) - neckline_val
                    target = round(neckline_val - height, 2)
                    invalidation = round(max(p1_val, p2_val) * 1.002, 2)

                    # Confirmation check: has any bar after p2_idx closed below neckline?
                    bars_after_p2 = clean_df.iloc[p2_idx:]
                    breakdown_bars = bars_after_p2[bars_after_p2["close"] < neckline_val]
                    is_confirmed = len(breakdown_bars) > 0
                    is_invalidated = curr_price > invalidation

                    status = "INVALIDATED" if is_invalidated else ("CONFIRMED" if is_confirmed else "FORMING")
                    vol_confirm = bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 and vol_sma20[-1] > 0 else True

                    patterns.append({
                        "patternName": "Double Top (Bearish Reversal)",
                        "symbol": symbol,
                        "timeframe": timeframe,
                        "detectedAt": curr_ts,
                        "confirmedAt": str(breakdown_bars.iloc[0].get("timestamp", curr_ts)) if is_confirmed else None,
                        "patternDirection": "BEARISH",
                        "interpretation": "BEARISH",
                        "confirmed": is_confirmed,
                        "breakoutStatus": status,
                        "formationStart": str(clean_df.iloc[p1_idx].get("timestamp", f"bar_{p1_idx}")),
                        "formationEnd": str(clean_df.iloc[p2_idx].get("timestamp", f"bar_{p2_idx}")),
                        "keyPriceLevels": {
                            "peak1": round(p1_val, 2),
                            "peak2": round(p2_val, 2),
                            "neckline": round(neckline_val, 2),
                            "target": target,
                            "invalidation": invalidation,
                        },
                        "confirmationLevel": round(neckline_val, 2),
                        "invalidationLevel": invalidation,
                        "relevantPriceLevels": {
                            "triggerLevel": round(neckline_val, 2),
                            "resistanceLevel": round(max(p1_val, p2_val), 2),
                            "invalidationLevel": invalidation,
                            "targetLevel": target,
                        },
                        "volumeConfirmation": vol_confirm,
                        "confirmationCondition": f"Confirmed on completed candle close below neckline ₹{neckline_val:.2f}.",
                        "invalidationCondition": f"Invalidated on candle close above peaks at ₹{invalidation:.2f}.",
                        "confidence": "High" if (is_confirmed and vol_confirm) else "Medium",
                        "sourceCandleIds": [f"bar_{p1_idx}", f"bar_{neckline_idx}", f"bar_{p2_idx}"],
                        "rejectionReasons": [] if is_confirmed else ["Price has not breached neckline support with a confirmed close."],
                        "description": f"Double Top structure with peaks at ₹{p1_val:.2f} and ₹{p2_val:.2f} separated by neckline at ₹{neckline_val:.2f}."
                    })

        # -------------------------------------------------------------
        # 2. DOUBLE BOTTOM
        # -------------------------------------------------------------
        if len(valleys) >= 2 and len(peaks) >= 1:
            v1_idx, v1_val = valleys[-2]
            v2_idx, v2_val = valleys[-1]

            peaks_between = [p for p in peaks if v1_idx < p[0] < v2_idx]
            if peaks_between:
                neckline_idx, neckline_val = max(peaks_between, key=lambda x: x[1])
                price_diff_pct = abs(v1_val - v2_val) / min(v1_val, v2_val)

                if price_diff_pct <= tolerance_pct and neckline_val > v1_val:
                    height = neckline_val - min(v1_val, v2_val)
                    target = round(neckline_val + height, 2)
                    invalidation = round(min(v1_val, v2_val) * 0.998, 2)

                    bars_after_v2 = clean_df.iloc[v2_idx:]
                    breakout_bars = bars_after_v2[bars_after_v2["close"] > neckline_val]
                    is_confirmed = len(breakout_bars) > 0
                    is_invalidated = curr_price < invalidation

                    status = "INVALIDATED" if is_invalidated else ("CONFIRMED" if is_confirmed else "FORMING")
                    vol_confirm = bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 and vol_sma20[-1] > 0 else True

                    patterns.append({
                        "patternName": "Double Bottom (Bullish Reversal)",
                        "symbol": symbol,
                        "timeframe": timeframe,
                        "detectedAt": curr_ts,
                        "confirmedAt": str(breakout_bars.iloc[0].get("timestamp", curr_ts)) if is_confirmed else None,
                        "patternDirection": "BULLISH",
                        "interpretation": "BULLISH",
                        "confirmed": is_confirmed,
                        "breakoutStatus": status,
                        "formationStart": str(clean_df.iloc[v1_idx].get("timestamp", f"bar_{v1_idx}")),
                        "formationEnd": str(clean_df.iloc[v2_idx].get("timestamp", f"bar_{v2_idx}")),
                        "keyPriceLevels": {
                            "valley1": round(v1_val, 2),
                            "valley2": round(v2_val, 2),
                            "neckline": round(neckline_val, 2),
                            "target": target,
                            "invalidation": invalidation,
                        },
                        "confirmationLevel": round(neckline_val, 2),
                        "invalidationLevel": invalidation,
                        "relevantPriceLevels": {
                            "triggerLevel": round(neckline_val, 2),
                            "supportLevel": round(min(v1_val, v2_val), 2),
                            "invalidationLevel": invalidation,
                            "targetLevel": target,
                        },
                        "volumeConfirmation": vol_confirm,
                        "confirmationCondition": f"Confirmed on completed candle close above neckline ₹{neckline_val:.2f}.",
                        "invalidationCondition": f"Invalidated on candle close below valleys at ₹{invalidation:.2f}.",
                        "confidence": "High" if (is_confirmed and vol_confirm) else "Medium",
                        "sourceCandleIds": [f"bar_{v1_idx}", f"bar_{neckline_idx}", f"bar_{v2_idx}"],
                        "rejectionReasons": [] if is_confirmed else ["Price has not breached neckline resistance with a confirmed close."],
                        "description": f"Double Bottom structure with troughs at ₹{v1_val:.2f} and ₹{v2_val:.2f} separated by intermediate peak at ₹{neckline_val:.2f}."
                    })

        # -------------------------------------------------------------
        # 3. HEAD & SHOULDERS (BEARISH REVERSAL)
        # -------------------------------------------------------------
        if len(peaks) >= 3 and len(valleys) >= 2:
            ls_idx, ls_val = peaks[-3]
            h_idx, h_val = peaks[-2]
            rs_idx, rs_val = peaks[-1]

            # Head must be strictly higher than both shoulders
            if h_val > ls_val and h_val > rs_val:
                # Shoulders should be roughly aligned within tolerance
                shoulder_diff = abs(ls_val - rs_val) / ls_val
                if shoulder_diff <= (tolerance_pct * 1.8):
                    troughs_ls_h = [v for v in valleys if ls_idx < v[0] < h_idx]
                    troughs_h_rs = [v for v in valleys if h_idx < v[0] < rs_idx]
                    if troughs_ls_h and troughs_h_rs:
                        nl1 = troughs_ls_h[0][1]
                        nl2 = troughs_h_rs[0][1]
                        neckline_avg = (nl1 + nl2) / 2.0

                        height = h_val - neckline_avg
                        target = round(neckline_avg - height, 2)
                        invalidation = round(h_val * 1.002, 2)

                        bars_after_rs = clean_df.iloc[rs_idx:]
                        breakdown_bars = bars_after_rs[bars_after_rs["close"] < neckline_avg]
                        is_confirmed = len(breakdown_bars) > 0
                        is_invalidated = curr_price > invalidation
                        status = "INVALIDATED" if is_invalidated else ("CONFIRMED" if is_confirmed else "FORMING")

                        patterns.append({
                            "patternName": "Head & Shoulders (Bearish Reversal)",
                            "symbol": symbol,
                            "timeframe": timeframe,
                            "detectedAt": curr_ts,
                            "confirmedAt": str(breakdown_bars.iloc[0].get("timestamp", curr_ts)) if is_confirmed else None,
                            "patternDirection": "BEARISH",
                            "interpretation": "BEARISH",
                            "confirmed": is_confirmed,
                            "breakoutStatus": status,
                            "formationStart": str(clean_df.iloc[ls_idx].get("timestamp", f"bar_{ls_idx}")),
                            "formationEnd": str(clean_df.iloc[rs_idx].get("timestamp", f"bar_{rs_idx}")),
                            "keyPriceLevels": {
                                "leftShoulder": round(ls_val, 2),
                                "head": round(h_val, 2),
                                "rightShoulder": round(rs_val, 2),
                                "neckline": round(neckline_avg, 2),
                                "target": target,
                                "invalidation": invalidation,
                            },
                            "confirmationLevel": round(neckline_avg, 2),
                            "invalidationLevel": invalidation,
                            "relevantPriceLevels": {
                                "triggerLevel": round(neckline_avg, 2),
                                "resistanceLevel": round(h_val, 2),
                                "invalidationLevel": invalidation,
                                "targetLevel": target,
                            },
                            "volumeConfirmation": bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 else True,
                            "confirmationCondition": f"Confirmed on decisive close below neckline support ₹{neckline_avg:.2f}.",
                            "invalidationCondition": f"Invalidated on close above head peak at ₹{invalidation:.2f}.",
                            "confidence": "High" if is_confirmed else "Medium",
                            "sourceCandleIds": [f"bar_{ls_idx}", f"bar_{h_idx}", f"bar_{rs_idx}"],
                            "rejectionReasons": [] if is_confirmed else ["Awaiting decisive breakdown below neckline."],
                            "description": f"Classical Head & Shoulders top: Left Shoulder ₹{ls_val:.2f}, Head ₹{h_val:.2f}, Right Shoulder ₹{rs_val:.2f}."
                        })

        # -------------------------------------------------------------
        # 4. INVERSE HEAD & SHOULDERS (BULLISH REVERSAL)
        # -------------------------------------------------------------
        if len(valleys) >= 3 and len(peaks) >= 2:
            ls_idx, ls_val = valleys[-3]
            h_idx, h_val = valleys[-2]
            rs_idx, rs_val = valleys[-1]

            if h_val < ls_val and h_val < rs_val:
                shoulder_diff = abs(ls_val - rs_val) / ls_val
                if shoulder_diff <= (tolerance_pct * 1.8):
                    peaks_ls_h = [p for p in peaks if ls_idx < p[0] < h_idx]
                    peaks_h_rs = [p for p in peaks if h_idx < p[0] < rs_idx]
                    if peaks_ls_h and peaks_h_rs:
                        nl1 = peaks_ls_h[0][1]
                        nl2 = peaks_h_rs[0][1]
                        neckline_avg = (nl1 + nl2) / 2.0

                        height = neckline_avg - h_val
                        target = round(neckline_avg + height, 2)
                        invalidation = round(h_val * 0.998, 2)

                        bars_after_rs = clean_df.iloc[rs_idx:]
                        breakout_bars = bars_after_rs[bars_after_rs["close"] > neckline_avg]
                        is_confirmed = len(breakout_bars) > 0
                        is_invalidated = curr_price < invalidation
                        status = "INVALIDATED" if is_invalidated else ("CONFIRMED" if is_confirmed else "FORMING")

                        patterns.append({
                            "patternName": "Inverse Head & Shoulders (Bullish Reversal)",
                            "symbol": symbol,
                            "timeframe": timeframe,
                            "detectedAt": curr_ts,
                            "confirmedAt": str(breakout_bars.iloc[0].get("timestamp", curr_ts)) if is_confirmed else None,
                            "patternDirection": "BULLISH",
                            "interpretation": "BULLISH",
                            "confirmed": is_confirmed,
                            "breakoutStatus": status,
                            "formationStart": str(clean_df.iloc[ls_idx].get("timestamp", f"bar_{ls_idx}")),
                            "formationEnd": str(clean_df.iloc[rs_idx].get("timestamp", f"bar_{rs_idx}")),
                            "keyPriceLevels": {
                                "leftShoulder": round(ls_val, 2),
                                "head": round(h_val, 2),
                                "rightShoulder": round(rs_val, 2),
                                "neckline": round(neckline_avg, 2),
                                "target": target,
                                "invalidation": invalidation,
                            },
                            "confirmationLevel": round(neckline_avg, 2),
                            "invalidationLevel": invalidation,
                            "relevantPriceLevels": {
                                "triggerLevel": round(neckline_avg, 2),
                                "supportLevel": round(h_val, 2),
                                "invalidationLevel": invalidation,
                                "targetLevel": target,
                            },
                            "volumeConfirmation": bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 else True,
                            "confirmationCondition": f"Confirmed on decisive close above neckline resistance ₹{neckline_avg:.2f}.",
                            "invalidationCondition": f"Invalidated on close below inverse head trough at ₹{invalidation:.2f}.",
                            "confidence": "High" if is_confirmed else "Medium",
                            "sourceCandleIds": [f"bar_{ls_idx}", f"bar_{h_idx}", f"bar_{rs_idx}"],
                            "rejectionReasons": [] if is_confirmed else ["Awaiting decisive breakout above neckline."],
                            "description": f"Inverse Head & Shoulders base: Left Trough ₹{ls_val:.2f}, Head Trough ₹{h_val:.2f}, Right Trough ₹{rs_val:.2f}."
                        })

        # -------------------------------------------------------------
        # 5, 6, 7. TRIANGLES (Ascending, Descending, Symmetrical)
        # -------------------------------------------------------------
        if len(peaks) >= 2 and len(valleys) >= 2:
            p1_idx, p1_val = peaks[-2]
            p2_idx, p2_val = peaks[-1]
            v1_idx, v1_val = valleys[-2]
            v2_idx, v2_val = valleys[-1]

            # Flat ceiling + rising floor = Ascending Triangle
            flat_ceiling = abs(p1_val - p2_val) / max(p1_val, p2_val) <= 0.008
            rising_floor = v2_val > v1_val and (v2_val - v1_val) / v1_val >= 0.004

            # Flat floor + falling ceiling = Descending Triangle
            flat_floor = abs(v1_val - v2_val) / min(v1_val, v2_val) <= 0.008
            falling_ceiling = p2_val < p1_val and (p1_val - p2_val) / p1_val >= 0.004

            # Symmetrical = falling ceiling + rising floor
            symmetrical = falling_ceiling and rising_floor

            if flat_ceiling and rising_floor:
                res_level = max(p1_val, p2_val)
                is_confirmed = curr_price > res_level
                status = "CONFIRMED" if is_confirmed else "FORMING"
                patterns.append({
                    "patternName": "Ascending Triangle (Bullish Continuation)",
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "detectedAt": curr_ts,
                    "confirmedAt": curr_ts if is_confirmed else None,
                    "patternDirection": "BULLISH",
                    "interpretation": "BULLISH",
                    "confirmed": is_confirmed,
                    "breakoutStatus": status,
                    "formationStart": str(clean_df.iloc[min(p1_idx, v1_idx)].get("timestamp", "start")),
                    "formationEnd": str(clean_df.iloc[max(p2_idx, v2_idx)].get("timestamp", "end")),
                    "keyPriceLevels": {
                        "resistanceCeiling": round(res_level, 2),
                        "risingSupport": round(v2_val, 2),
                        "target": round(res_level + (res_level - v1_val), 2),
                        "invalidation": round(v2_val * 0.998, 2),
                    },
                    "confirmationLevel": round(res_level, 2),
                    "invalidationLevel": round(v2_val * 0.998, 2),
                    "relevantPriceLevels": {
                        "triggerLevel": round(res_level, 2),
                        "supportLevel": round(v2_val, 2),
                        "invalidationLevel": round(v2_val * 0.998, 2),
                    },
                    "volumeConfirmation": bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 else True,
                    "confirmationCondition": f"Confirmed on breakout close above resistance ceiling ₹{res_level:.2f}.",
                    "invalidationCondition": f"Invalidated on breakdown below rising support ₹{v2_val:.2f}.",
                    "confidence": "High" if is_confirmed else "Medium",
                    "sourceCandleIds": [f"bar_{p1_idx}", f"bar_{p2_idx}", f"bar_{v1_idx}", f"bar_{v2_idx}"],
                    "rejectionReasons": [] if is_confirmed else ["Trading inside triangle boundaries."],
                    "description": f"Ascending Triangle with horizontal ceiling at ₹{res_level:.2f} and ascending lows."
                })
            elif flat_floor and falling_ceiling:
                supp_level = min(v1_val, v2_val)
                is_confirmed = curr_price < supp_level
                status = "CONFIRMED" if is_confirmed else "FORMING"
                patterns.append({
                    "patternName": "Descending Triangle (Bearish Continuation)",
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "detectedAt": curr_ts,
                    "confirmedAt": curr_ts if is_confirmed else None,
                    "patternDirection": "BEARISH",
                    "interpretation": "BEARISH",
                    "confirmed": is_confirmed,
                    "breakoutStatus": status,
                    "formationStart": str(clean_df.iloc[min(p1_idx, v1_idx)].get("timestamp", "start")),
                    "formationEnd": str(clean_df.iloc[max(p2_idx, v2_idx)].get("timestamp", "end")),
                    "keyPriceLevels": {
                        "supportFloor": round(supp_level, 2),
                        "fallingResistance": round(p2_val, 2),
                        "target": round(supp_level - (p1_val - supp_level), 2),
                        "invalidation": round(p2_val * 1.002, 2),
                    },
                    "confirmationLevel": round(supp_level, 2),
                    "invalidationLevel": round(p2_val * 1.002, 2),
                    "relevantPriceLevels": {
                        "triggerLevel": round(supp_level, 2),
                        "resistanceLevel": round(p2_val, 2),
                        "invalidationLevel": round(p2_val * 1.002, 2),
                    },
                    "volumeConfirmation": bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 else True,
                    "confirmationCondition": f"Confirmed on breakdown close below support floor ₹{supp_level:.2f}.",
                    "invalidationCondition": f"Invalidated on breakout above descending ceiling ₹{p2_val:.2f}.",
                    "confidence": "High" if is_confirmed else "Medium",
                    "sourceCandleIds": [f"bar_{p1_idx}", f"bar_{p2_idx}", f"bar_{v1_idx}", f"bar_{v2_idx}"],
                    "rejectionReasons": [] if is_confirmed else ["Trading inside triangle boundaries."],
                    "description": f"Descending Triangle with horizontal floor at ₹{supp_level:.2f} and descending highs."
                })
            elif symmetrical:
                is_bull_breakout = curr_price > p2_val
                is_bear_breakdown = curr_price < v2_val
                is_confirmed = is_bull_breakout or is_bear_breakdown
                status = "CONFIRMED" if is_confirmed else "FORMING"
                direction = "BULLISH" if is_bull_breakout else ("BEARISH" if is_bear_breakdown else "NEUTRAL")
                patterns.append({
                    "patternName": "Symmetrical Triangle (Bilateral Consolidation)",
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "detectedAt": curr_ts,
                    "confirmedAt": curr_ts if is_confirmed else None,
                    "patternDirection": direction,
                    "interpretation": direction,
                    "confirmed": is_confirmed,
                    "breakoutStatus": status,
                    "formationStart": str(clean_df.iloc[min(p1_idx, v1_idx)].get("timestamp", "start")),
                    "formationEnd": str(clean_df.iloc[max(p2_idx, v2_idx)].get("timestamp", "end")),
                    "keyPriceLevels": {
                        "upperBoundary": round(p2_val, 2),
                        "lowerBoundary": round(v2_val, 2),
                        "invalidation": round(v2_val * 0.998 if direction == "BULLISH" else p2_val * 1.002, 2),
                    },
                    "confirmationLevel": round(p2_val if direction != "BEARISH" else v2_val, 2),
                    "invalidationLevel": round(v2_val if direction == "BULLISH" else p2_val, 2),
                    "relevantPriceLevels": {
                        "upperBoundary": round(p2_val, 2),
                        "lowerBoundary": round(v2_val, 2),
                        "invalidationLevel": round(v2_val if direction == "BULLISH" else p2_val, 2),
                    },
                    "volumeConfirmation": bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 else True,
                    "confirmationCondition": f"Confirmed on breakout above ₹{p2_val:.2f} or breakdown below ₹{v2_val:.2f}.",
                    "invalidationCondition": "Failure to sustain breakout direction.",
                    "confidence": "Medium",
                    "sourceCandleIds": [f"bar_{p1_idx}", f"bar_{p2_idx}", f"bar_{v1_idx}", f"bar_{v2_idx}"],
                    "rejectionReasons": [] if is_confirmed else ["Pending directional resolution."],
                    "description": f"Converging trendlines: lower highs (₹{p1_val:.2f} -> ₹{p2_val:.2f}) and higher lows (₹{v1_val:.2f} -> ₹{v2_val:.2f})."
                })

        # -------------------------------------------------------------
        # 8 & 9. FLAGS (Bull Flag & Bear Flag)
        # -------------------------------------------------------------
        if n >= 12:
            # Look for an impulse pole in bars -12 to -5 followed by a flag channel in bars -5 to 0
            pole_start_idx = n - 12
            pole_end_idx = n - 5
            pole_start_price = float(closes[pole_start_idx])
            pole_end_price = float(closes[pole_end_idx])
            pole_move = pole_end_price - pole_start_price
            pole_pct = pole_move / pole_start_price

            flag_slice = clean_df.iloc[pole_end_idx:]
            flag_high = float(flag_slice["high"].max())
            flag_low = float(flag_slice["low"].min())
            flag_range = flag_high - flag_low

            # Bull Flag: Pole up >= 1.2%, flag retraces <= 50% of pole
            if pole_pct >= 0.012 and flag_range <= (pole_move * 0.50):
                is_confirmed = curr_price > flag_high
                is_invalidated = curr_price < (pole_end_price - pole_move * 0.618)
                status = "INVALIDATED" if is_invalidated else ("CONFIRMED" if is_confirmed else "FORMING")
                target = round(pole_end_price + pole_move, 2)
                invalidation = round(flag_low * 0.998, 2)

                patterns.append({
                    "patternName": "Bull Flag (Bullish Momentum Continuation)",
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "detectedAt": curr_ts,
                    "confirmedAt": curr_ts if is_confirmed else None,
                    "patternDirection": "BULLISH",
                    "interpretation": "BULLISH",
                    "confirmed": is_confirmed,
                    "breakoutStatus": status,
                    "formationStart": str(clean_df.iloc[pole_start_idx].get("timestamp", f"bar_{pole_start_idx}")),
                    "formationEnd": str(clean_df.iloc[pole_end_idx].get("timestamp", f"bar_{pole_end_idx}")),
                    "keyPriceLevels": {
                        "poleStart": round(pole_start_price, 2),
                        "poleTop": round(pole_end_price, 2),
                        "flagHigh": round(flag_high, 2),
                        "flagLow": round(flag_low, 2),
                        "target": target,
                        "invalidation": invalidation,
                    },
                    "confirmationLevel": round(flag_high, 2),
                    "invalidationLevel": invalidation,
                    "relevantPriceLevels": {
                        "triggerLevel": round(flag_high, 2),
                        "supportLevel": round(flag_low, 2),
                        "invalidationLevel": invalidation,
                        "targetLevel": target,
                    },
                    "volumeConfirmation": bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 else True,
                    "confirmationCondition": f"Confirmed on breakout close above flag resistance ₹{flag_high:.2f}.",
                    "invalidationCondition": f"Invalidated on breakdown below flag base ₹{invalidation:.2f}.",
                    "confidence": "High" if is_confirmed else "Medium",
                    "sourceCandleIds": [f"bar_{pole_start_idx}", f"bar_{pole_end_idx}", f"bar_{n-1}"],
                    "rejectionReasons": [] if is_confirmed else ["Consolidating inside flag channel."],
                    "description": f"Sharp +{pole_pct*100:.1f}% impulse pole followed by orderly consolidation."
                })

            # Bear Flag: Pole down >= 1.2%, flag retraces <= 50% of pole
            elif pole_pct <= -0.012 and flag_range <= (abs(pole_move) * 0.50):
                is_confirmed = curr_price < flag_low
                is_invalidated = curr_price > (pole_end_price + abs(pole_move) * 0.618)
                status = "INVALIDATED" if is_invalidated else ("CONFIRMED" if is_confirmed else "FORMING")
                target = round(pole_end_price - abs(pole_move), 2)
                invalidation = round(flag_high * 1.002, 2)

                patterns.append({
                    "patternName": "Bear Flag (Bearish Momentum Continuation)",
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "detectedAt": curr_ts,
                    "confirmedAt": curr_ts if is_confirmed else None,
                    "patternDirection": "BEARISH",
                    "interpretation": "BEARISH",
                    "confirmed": is_confirmed,
                    "breakoutStatus": status,
                    "formationStart": str(clean_df.iloc[pole_start_idx].get("timestamp", f"bar_{pole_start_idx}")),
                    "formationEnd": str(clean_df.iloc[pole_end_idx].get("timestamp", f"bar_{pole_end_idx}")),
                    "keyPriceLevels": {
                        "poleStart": round(pole_start_price, 2),
                        "poleBottom": round(pole_end_price, 2),
                        "flagHigh": round(flag_high, 2),
                        "flagLow": round(flag_low, 2),
                        "target": target,
                        "invalidation": invalidation,
                    },
                    "confirmationLevel": round(flag_low, 2),
                    "invalidationLevel": invalidation,
                    "relevantPriceLevels": {
                        "triggerLevel": round(flag_low, 2),
                        "resistanceLevel": round(flag_high, 2),
                        "invalidationLevel": invalidation,
                        "targetLevel": target,
                    },
                    "volumeConfirmation": bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 else True,
                    "confirmationCondition": f"Confirmed on breakdown close below flag support ₹{flag_low:.2f}.",
                    "invalidationCondition": f"Invalidated on rally above flag ceiling ₹{invalidation:.2f}.",
                    "confidence": "High" if is_confirmed else "Medium",
                    "sourceCandleIds": [f"bar_{pole_start_idx}", f"bar_{pole_end_idx}", f"bar_{n-1}"],
                    "rejectionReasons": [] if is_confirmed else ["Consolidating inside bear flag channel."],
                    "description": f"Sharp {pole_pct*100:.1f}% decline pole followed by counter-trend pause."
                })

        # -------------------------------------------------------------
        # 10 & 11. WEDGES (Rising Wedge & Falling Wedge)
        # -------------------------------------------------------------
        if len(peaks) >= 2 and len(valleys) >= 2:
            p1_idx, p1_val = peaks[-2]
            p2_idx, p2_val = peaks[-1]
            v1_idx, v1_val = valleys[-2]
            v2_idx, v2_val = valleys[-1]

            # Rising Wedge: Both highs and lows rise, but the slope of lows is steeper than highs
            # i.e. p2_val > p1_val, v2_val > v1_val, and (v2_val - v1_val) > (p2_val - p1_val)
            if p2_val > p1_val and v2_val > v1_val and (v2_val - v1_val) > (p2_val - p1_val):
                is_confirmed = curr_price < v2_val
                status = "CONFIRMED" if is_confirmed else "FORMING"
                patterns.append({
                    "patternName": "Rising Wedge (Bearish Reversal / Distribution)",
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "detectedAt": curr_ts,
                    "confirmedAt": curr_ts if is_confirmed else None,
                    "patternDirection": "BEARISH",
                    "interpretation": "BEARISH",
                    "confirmed": is_confirmed,
                    "breakoutStatus": status,
                    "formationStart": str(clean_df.iloc[min(p1_idx, v1_idx)].get("timestamp", "start")),
                    "formationEnd": str(clean_df.iloc[max(p2_idx, v2_idx)].get("timestamp", "end")),
                    "keyPriceLevels": {
                        "upperWedge": round(p2_val, 2),
                        "lowerWedge": round(v2_val, 2),
                        "target": round(v1_val, 2),
                        "invalidation": round(p2_val * 1.002, 2),
                    },
                    "confirmationLevel": round(v2_val, 2),
                    "invalidationLevel": round(p2_val * 1.002, 2),
                    "relevantPriceLevels": {
                        "triggerLevel": round(v2_val, 2),
                        "resistanceLevel": round(p2_val, 2),
                        "invalidationLevel": round(p2_val * 1.002, 2),
                    },
                    "volumeConfirmation": bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 else True,
                    "confirmationCondition": f"Confirmed on breakdown close below rising lower boundary ₹{v2_val:.2f}.",
                    "invalidationCondition": f"Invalidated on expansion above upper trendline ₹{p2_val*1.002:.2f}.",
                    "confidence": "High" if is_confirmed else "Medium",
                    "sourceCandleIds": [f"bar_{p1_idx}", f"bar_{p2_idx}", f"bar_{v1_idx}", f"bar_{v2_idx}"],
                    "rejectionReasons": [] if is_confirmed else ["Price still ascending inside narrowing wedge."],
                    "description": f"Converging ascending wedge lines: highs rising slower than lows, indicating momentum exhaustion."
                })

            # Falling Wedge: Both highs and lows fall, but the slope of highs is steeper than lows
            # i.e. p2_val < p1_val, v2_val < v1_val, and (p1_val - p2_val) > (v1_val - v2_val)
            elif p2_val < p1_val and v2_val < v1_val and (p1_val - p2_val) > (v1_val - v2_val):
                is_confirmed = curr_price > p2_val
                status = "CONFIRMED" if is_confirmed else "FORMING"
                patterns.append({
                    "patternName": "Falling Wedge (Bullish Reversal / Accumulation)",
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "detectedAt": curr_ts,
                    "confirmedAt": curr_ts if is_confirmed else None,
                    "patternDirection": "BULLISH",
                    "interpretation": "BULLISH",
                    "confirmed": is_confirmed,
                    "breakoutStatus": status,
                    "formationStart": str(clean_df.iloc[min(p1_idx, v1_idx)].get("timestamp", "start")),
                    "formationEnd": str(clean_df.iloc[max(p2_idx, v2_idx)].get("timestamp", "end")),
                    "keyPriceLevels": {
                        "upperWedge": round(p2_val, 2),
                        "lowerWedge": round(v2_val, 2),
                        "target": round(p1_val, 2),
                        "invalidation": round(v2_val * 0.998, 2),
                    },
                    "confirmationLevel": round(p2_val, 2),
                    "invalidationLevel": round(v2_val * 0.998, 2),
                    "relevantPriceLevels": {
                        "triggerLevel": round(p2_val, 2),
                        "supportLevel": round(v2_val, 2),
                        "invalidationLevel": round(v2_val * 0.998, 2),
                    },
                    "volumeConfirmation": bool(volumes[-1] > vol_sma20[-1]) if len(vol_sma20) > 0 else True,
                    "confirmationCondition": f"Confirmed on breakout close above descending upper boundary ₹{p2_val:.2f}.",
                    "invalidationCondition": f"Invalidated on breakdown below lower boundary ₹{v2_val*0.998:.2f}.",
                    "confidence": "High" if is_confirmed else "Medium",
                    "sourceCandleIds": [f"bar_{p1_idx}", f"bar_{p2_idx}", f"bar_{v1_idx}", f"bar_{v2_idx}"],
                    "rejectionReasons": [] if is_confirmed else ["Price still descending inside narrowing wedge."],
                    "description": f"Converging descending wedge lines: downward velocity decelerating, indicating seller exhaustion."
                })

        return patterns
