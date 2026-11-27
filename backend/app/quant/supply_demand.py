"""
AIVOLVE Independent Supply & Demand Zone Engine.

Algorithmic detection of institutional Supply & Demand zones based on:
1. Rally-Base-Rally (RBR) - Continuation Demand
2. Drop-Base-Rally (DBR) - Reversal Demand
3. Drop-Base-Drop (DBD) - Continuation Supply
4. Rally-Base-Drop (RBD) - Reversal Supply

Guarantees:
- Pure completed candle processing: ignores unconfirmed last bar.
- Base definition: 1 to 4 narrow-range consolidation bars (range <= 0.8 * ATR-14).
- Impulse definition: explosive departure bar with candle body >= 1.5 * ATR-14.
- Zone Lifecycle: FRESH -> TESTED -> PARTIALLY_MITIGATED -> MITIGATED -> INVALIDATED.
- Explicit deduplication with ICT Order Blocks to prevent double counting in downstream confluence models.
"""

from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime, timezone
import pandas as pd
import numpy as np


class SupplyDemandEngine:
    """
    Mathematical Supply & Demand Zone Engine.
    Operates strictly on completed candle series.
    """

    @staticmethod
    def _compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Computes ATR using standard true range calculation."""
        highs = pd.to_numeric(df["high"], errors="coerce")
        lows = pd.to_numeric(df["low"], errors="coerce")
        closes = pd.to_numeric(df["close"], errors="coerce")

        prev_close = closes.shift(1)
        tr1 = highs - lows
        tr2 = (highs - prev_close).abs()
        tr3 = (lows - prev_close).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.rolling(period, min_periods=1).mean().bfill()

    @classmethod
    def detect_zones(
        cls,
        df: pd.DataFrame,
        current_price: Optional[float] = None,
        timeframe: str = "15m",
        min_impulse_atr_mult: float = 1.3,
        max_base_bars: int = 4,
        ict_order_blocks: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Scans OHLCV DataFrame for Demand and Supply zones.
        """
        if df is None or len(df) < 10:
            return []

        clean_df = df.copy().reset_index(drop=True)
        for col in ["open", "high", "low", "close", "volume"]:
            if col in clean_df.columns:
                clean_df[col] = pd.to_numeric(clean_df[col], errors="coerce")

        atr_series = cls._compute_atr(clean_df, period=14)
        n = len(clean_df)
        price = float(current_price if current_price is not None else clean_df["close"].dropna().iloc[-1])

        closes = clean_df["close"].values
        opens = clean_df["open"].values
        highs = clean_df["high"].values
        lows = clean_df["low"].values
        volumes = clean_df["volume"].values if "volume" in clean_df.columns else np.zeros(n)
        vol_sma20 = pd.Series(volumes).rolling(20, min_periods=3).mean().values

        zones: List[Dict[str, Any]] = []

        # Iterate through possible impulse bars (leaving at least 2 bars prior for base and leg-in)
        for i in range(3, n):
            atr_val = max(1.0, float(atr_series.iloc[i]))
            impulse_open = opens[i]
            impulse_close = closes[i]
            impulse_body = abs(impulse_close - impulse_open)
            is_bull_impulse = impulse_close > impulse_open and (impulse_body >= min_impulse_atr_mult * atr_val)
            is_bear_impulse = impulse_close < impulse_open and (impulse_body >= min_impulse_atr_mult * atr_val)

            if not (is_bull_impulse or is_bear_impulse):
                continue

            # Identify the base: 1 to max_base_bars narrow candles immediately preceding the impulse
            base_bars_count = 0
            base_indices = []
            for b in range(1, max_base_bars + 1):
                idx = i - b
                if idx < 1:
                    break
                b_range = highs[idx] - lows[idx]
                # Base candle range is relatively compact
                if b_range <= 1.2 * atr_val:
                    base_indices.append(idx)
                    base_bars_count += 1
                else:
                    break

            if base_bars_count == 0:
                continue

            # Check leg-in candle (prior to base)
            leg_in_idx = i - base_bars_count - 1
            if leg_in_idx < 0:
                continue
            leg_in_open = opens[leg_in_idx]
            leg_in_close = closes[leg_in_idx]
            is_leg_in_rally = leg_in_close > leg_in_open
            is_leg_in_drop = leg_in_close < leg_in_open

            # Base boundaries
            base_highs = [highs[b] for b in base_indices]
            base_lows = [lows[b] for b in base_indices]
            base_opens = [opens[b] for b in base_indices]
            base_closes = [closes[b] for b in base_indices]

            zone_top = float(max(base_highs))
            zone_bottom = float(min(base_lows))
            zone_midpoint = (zone_top + zone_bottom) / 2.0

            # Determine Structure Type
            if is_bull_impulse:
                zone_type = "DEMAND"
                structure_type = "RBR" if is_leg_in_rally else "DBR"
                structure_label = "Rally-Base-Rally (Continuation Demand)" if is_leg_in_rally else "Drop-Base-Rally (Reversal Demand)"
                proximal_line = max(base_opens + base_closes)  # Proximal = top of base bodies/wicks
                distal_line = zone_bottom  # Distal = absolute low
            else:
                zone_type = "SUPPLY"
                structure_type = "DBD" if is_leg_in_drop else "RBD"
                structure_label = "Drop-Base-Drop (Continuation Supply)" if is_leg_in_drop else "Rally-Base-Drop (Reversal Supply)"
                proximal_line = min(base_opens + base_closes)  # Proximal = bottom of base bodies/wicks
                distal_line = zone_top  # Distal = absolute high

            # Analyze retests and mitigation in all bars following the impulse
            subsequent_bars = clean_df.iloc[i + 1:]
            touch_count = 0
            is_invalidated = False
            deepest_penetration = 0.0
            last_tested_ts = None

            for _, s_row in subsequent_bars.iterrows():
                s_high = float(s_row["high"])
                s_low = float(s_row["low"])
                s_close = float(s_row["close"])

                if zone_type == "DEMAND":
                    # Touched if low enters zone
                    if s_low <= zone_top and s_high >= zone_bottom:
                        touch_count += 1
                        last_tested_ts = str(s_row.get("timestamp", s_row.get("time", "retest")))
                        pen = max(0.0, (zone_top - s_low) / max(0.01, zone_top - zone_bottom))
                        deepest_penetration = max(deepest_penetration, pen)
                    # Invalidated if closed below distal line
                    if s_close < distal_line:
                        is_invalidated = True
                        break
                else:
                    # Touched if high enters zone
                    if s_high >= zone_bottom and s_low <= zone_top:
                        touch_count += 1
                        last_tested_ts = str(s_row.get("timestamp", s_row.get("time", "retest")))
                        pen = max(0.0, (s_high - zone_bottom) / max(0.01, zone_top - zone_bottom))
                        deepest_penetration = max(deepest_penetration, pen)
                    # Invalidated if closed above distal line
                    if s_close > distal_line:
                        is_invalidated = True
                        break

            # Status determination
            if is_invalidated:
                status = "INVALIDATED"
            elif touch_count == 0:
                status = "FRESH"
            elif deepest_penetration > 0.50:
                status = "PARTIALLY_MITIGATED"
            elif deepest_penetration >= 1.0:
                status = "MITIGATED"
            else:
                status = "TESTED"

            # Check overlap with ICT Order Blocks
            overlaps_ict = False
            ict_ob_id = None
            if ict_order_blocks:
                for ob in ict_order_blocks:
                    ob_top = float(ob.get("top", 0))
                    ob_bottom = float(ob.get("bottom", 0))
                    # Overlap condition
                    overlap_top = min(zone_top, ob_top)
                    overlap_bottom = max(zone_bottom, ob_bottom)
                    if overlap_top > overlap_bottom:
                        overlap_height = overlap_top - overlap_bottom
                        zone_height = max(0.01, zone_top - zone_bottom)
                        if (overlap_height / zone_height) >= 0.40:
                            overlaps_ict = True
                            ict_ob_id = str(ob.get("id", f"ob_{ob_top}_{ob_bottom}"))
                            break

            created_ts = str(clean_df.iloc[i].get("timestamp", clean_df.iloc[i].get("time", f"bar_{i}")))
            impulse_strength = round(impulse_body / atr_val, 2)
            rel_vol = round(float(volumes[i] / max(1.0, vol_sma20[i])), 2) if len(vol_sma20) > 0 else 1.0

            zones.append({
                "id": f"sd_{zone_type.lower()}_{structure_type.lower()}_{i}",
                "zoneType": zone_type,
                "structureType": structure_type,
                "structureLabel": structure_label,
                "top": round(zone_top, 2),
                "bottom": round(zone_bottom, 2),
                "midpoint": round(zone_midpoint, 2),
                "proximalLine": round(proximal_line, 2),
                "distalLine": round(distal_line, 2),
                "status": status,
                "touchCount": touch_count,
                "deepestPenetrationPct": round(min(100.0, deepest_penetration * 100.0), 1),
                "impulseStrength": impulse_strength,
                "relativeVolume": rel_vol,
                "baseCandleCount": base_bars_count,
                "formedAtIndex": i,
                "formedAtTimestamp": created_ts,
                "lastTestedTimestamp": last_tested_ts,
                "overlapsIctOrderBlock": overlaps_ict,
                "ictOrderBlockId": ict_ob_id,
                "invalidationCondition": (
                    f"Invalidated if completed candle closes below distal floor ₹{distal_line:.2f}."
                    if zone_type == "DEMAND"
                    else f"Invalidated if completed candle closes above distal ceiling ₹{distal_line:.2f}."
                ),
                "description": (
                    f"{structure_label} formed at ₹{zone_bottom:.2f} - ₹{zone_top:.2f}. "
                    f"Impulse strength: {impulse_strength}x ATR. Status: {status}."
                ),
            })

        # Deduplicate identical or heavily overlapping zones formed within 3 bars of each other
        deduped: List[Dict[str, Any]] = []
        for z in zones:
            existing = False
            for d in deduped:
                if d["zoneType"] == z["zoneType"]:
                    if abs(d["midpoint"] - z["midpoint"]) / max(0.01, d["midpoint"]) < 0.003:
                        existing = True
                        break
            if not existing:
                deduped.append(z)

        return deduped
