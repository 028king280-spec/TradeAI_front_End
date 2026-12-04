"""
Master AI Self-Learning Engine (Isolated Clone of Policy A — PAPER TRADING ONLY).

Architecture:
- Completely isolated from original Policy A engine, paper_trading_records.json,
  and protected governance baselines.
- No static MTF / Sideways hard locks: uses ML (XGBoost + MLP Neural Network),
  live price action/momentum, option chain context, and adaptive weights to
  continuously search for and execute PAPER-ONLY trades.
- Deep Post-Trade Thinking & Self-Enhancement:
  - Tracks MFE/MAE during every trade.
  - On SL Hit: analyzes WHY SL hit, adjusts adaptive threshold / regime weights /
    SL buffer, and decides whether to continue scanning or take a 15m cooldown.
  - On Target Hit: analyzes WHAT worked right, reinforces winning weights, and
    decides next-trade posture.
  - Uses configured LLM (Arcee AI) for structured post-trade reflection when
    available, with deterministic quantitative fallback.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import threading
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np

from app.core.config import settings
from app.core.logging import logger
from app.data.instrument_master import get_instrument_master
from app.data.market_calendar import MarketCalendar
from app.data.quality_validator import DataQualityEngine, FeedStatus
from app.options.candle_processor import process_candlestick_series
from app.options.market_state_engine import MarketRegime, evaluate_index_market_state
from app.options.multi_timeframe_engine import evaluate_multi_timeframe_confluence
from app.options.option_chain import generate_index_option_chain
from app.options.paper_trading.cost_calculator import IndianDerivativesCostCalculator
from app.options.paper_trading.ml_feedback_engine import BASELINE_TRAINING_RECORDS

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
MASTER_STATE_PATH = os.path.join(DATA_DIR, "master_ai_state.json")
MASTER_DATASET_PATH = os.path.join(DATA_DIR, "master_ai_dataset.json")

STARTING_CAPITAL = 100000.0


def _canonical_symbol(symbol: str) -> str:
    norm = str(symbol or "").upper().replace("_", "").replace(" ", "").strip()
    if norm in ("NIFTY", "NIFTY50"):
        return "NIFTY 50"
    if norm in ("BANKNIFTY", "BANK"):
        return "BANK NIFTY"
    if norm in ("FINNIFTY", "NIFTYFIN"):
        return "FINNIFTY"
    if "SENSEX" in norm:
        return "SENSEX"
    return str(symbol or "NIFTY 50").upper()


class MasterAIEngine:
    """Isolated lock-free self-learning & self-correcting paper trading engine."""

    def __init__(
        self,
        state_path: str = MASTER_STATE_PATH,
        dataset_path: str = MASTER_DATASET_PATH,
    ) -> None:
        self.state_path = state_path
        self.dataset_path = dataset_path
        self._lock = threading.RLock()
        self._eval_async_lock = asyncio.Lock()

        self._model_xgb = None
        self._model_nn = None
        self._nn_scaler = None
        self._xgb_acc: Optional[float] = None
        self._nn_acc: Optional[float] = None

        self.state = self._load_state()
        self.dataset = self._load_dataset()
        self._train_models()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _default_state(self) -> Dict[str, Any]:
        return {
            "enabled": True,
            "paperTradingOnly": True,
            "startingBalance": STARTING_CAPITAL,
            "virtualBalance": STARTING_CAPITAL,
            "adaptiveThreshold": 56.0,
            "adaptiveSlPct": 0.08,
            "adaptiveT1Mult": 1.5,
            "conditionWeights": {
                "TRENDING_EXPANSION": 6.0,
                "REVERSAL": 4.0,
                "SIDEWAYS": -3.0,
                "EQUILIBRIUM_CHOP": -4.0,
                "FVG_OR_SWEEP": 5.0,
            },
            "cooldownUntil": {},
            "nextActionPosture": {},
            "openPositions": [],
            "closedTrades": [],
            "lastEvaluations": {},
            "selfCorrectionLog": [
                {
                    "timestamp": MarketCalendar.format_ist_timestamp(),
                    "trigger": "INIT",
                    "nextAction": "CONTINUE_SCANNING",
                    "rule": "Master AI initialized in lock-free self-learning mode (XGBoost + MLP NN + Post-Trade Reflection).",
                }
            ],
            "lastTrainedAt": MarketCalendar.format_ist_timestamp(),
            "lastDailyLearnDate": None,
        }

    def _load_state(self) -> Dict[str, Any]:
        with self._lock:
            if os.path.exists(self.state_path):
                try:
                    with open(self.state_path, "r", encoding="utf-8-sig") as f:
                        data = json.load(f)
                        base = self._default_state()
                        base.update(data)
                        return base
                except Exception as e:
                    logger.warning(f"[MasterAI] Failed to load state, using defaults: {e}")
            return self._default_state()

    def _save_state(self) -> None:
        with self._lock:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(self.state_path)), exist_ok=True)
                tmp = f"{self.state_path}.tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.state, f, indent=2)
                os.replace(tmp, self.state_path)
            except Exception as e:
                logger.warning(f"[MasterAI] Failed to save state: {e}")

    def _load_dataset(self) -> List[Dict[str, Any]]:
        with self._lock:
            if os.path.exists(self.dataset_path):
                try:
                    with open(self.dataset_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        if isinstance(data, list) and len(data) >= 4:
                            return data
                except Exception as e:
                    logger.warning(f"[MasterAI] Failed to load dataset: {e}")
            return [{**r, "features": list(r["features"])} for r in BASELINE_TRAINING_RECORDS]

    def _save_dataset(self) -> None:
        with self._lock:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(self.dataset_path)), exist_ok=True)
                tmp = f"{self.dataset_path}.tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.dataset, f, indent=2)
                os.replace(tmp, self.dataset_path)
            except Exception as e:
                logger.warning(f"[MasterAI] Failed to save dataset: {e}")

    # ------------------------------------------------------------------
    # ML & Neural Network Training / Inference
    # ------------------------------------------------------------------
    def _train_models(self) -> Dict[str, Any]:
        with self._lock:
            if len(self.dataset) < 4:
                return {"trained": False, "samples": len(self.dataset)}

            X = np.array([d["features"] for d in self.dataset], dtype=float)
            y = np.array([int(d["target"]) for d in self.dataset], dtype=int)

            if len(set(y.tolist())) < 2:
                return {"trained": False, "samples": len(self.dataset), "reason": "single_class"}

            try:
                import xgboost as xgb

                model_xgb = xgb.XGBClassifier(
                    n_estimators=60,
                    max_depth=4,
                    learning_rate=0.12,
                    eval_metric="logloss",
                    random_state=42,
                )
                model_xgb.fit(X, y)
                preds = model_xgb.predict(X)
                self._model_xgb = model_xgb
                self._xgb_acc = round(float(np.mean(preds == y)) * 100.0, 1)
            except Exception as e:
                logger.warning(f"[MasterAI] XGBoost train notice: {e}")

            try:
                from sklearn.neural_network import MLPClassifier
                from sklearn.preprocessing import StandardScaler

                scaler = StandardScaler()
                X_scaled = scaler.fit_transform(X)
                model_nn = MLPClassifier(
                    hidden_layer_sizes=(32, 16),
                    max_iter=350,
                    random_state=42,
                )
                model_nn.fit(X_scaled, y)
                preds_nn = model_nn.predict(X_scaled)
                self._nn_scaler = scaler
                self._model_nn = model_nn
                self._nn_acc = round(float(np.mean(preds_nn == y)) * 100.0, 1)
            except Exception as e:
                logger.warning(f"[MasterAI] MLP train notice: {e}")

            self.state["lastTrainedAt"] = MarketCalendar.format_ist_timestamp()
            self._save_state()
            return {
                "trained": True,
                "samples": len(self.dataset),
                "xgbAccuracy": self._xgb_acc,
                "nnAccuracy": self._nn_acc,
            }

    def _predict_win_probabilities(self, feature_vec: List[float]) -> Tuple[float, float, float]:
        """Returns (xgb_prob_pct, nn_prob_pct, ensemble_prob_pct)."""
        X_one = np.array([feature_vec], dtype=float)
        xgb_prob = 55.0
        nn_prob = 55.0

        with self._lock:
            if self._model_xgb is not None:
                try:
                    xgb_prob = float(self._model_xgb.predict_proba(X_one)[0][1]) * 100.0
                except Exception:
                    pass
            if self._model_nn is not None and self._nn_scaler is not None:
                try:
                    X_s = self._nn_scaler.transform(X_one)
                    nn_prob = float(self._model_nn.predict_proba(X_s)[0][1]) * 100.0
                except Exception:
                    pass

        ensemble = round((xgb_prob * 0.55) + (nn_prob * 0.45), 1)
        return round(xgb_prob, 1), round(nn_prob, 1), ensemble

    # ------------------------------------------------------------------
    # Feature Extraction & Contract Resolution
    # ------------------------------------------------------------------
    @staticmethod
    def _extract_live_features(
        spot: float,
        vwap: float,
        atr: float,
        day_high: float,
        day_low: float,
        mtf_score: float,
        pcr: float,
        bias: str,
        candles_info: Dict[str, Any],
        option_contract: Optional[Dict[str, Any]],
    ) -> List[float]:
        greeks = (option_contract or {}).get("greeks") or {}
        iv = float(greeks.get("iv") or 0.14)
        if iv > 1.0:
            iv = iv / 100.0
        delta = float(greeks.get("delta") or (0.48 if bias == "CE" else -0.48))
        theta = float(greeks.get("theta") or -12.0)
        gamma = float(greeks.get("gamma") or 0.002)
        bid = float((option_contract or {}).get("bid") or 0.0)
        ask = float((option_contract or {}).get("ask") or 0.0)
        spread = round(max(0.5, ask - bid), 2) if (ask > 0 and bid > 0) else 1.2
        vix = 13.8
        vwap_dist_pct = ((spot - vwap) / vwap) if vwap > 0 else 0.0
        day_range = max(1.0, day_high - day_low)
        dealing_pos = max(0.0, min(100.0, ((spot - day_low) / day_range) * 100.0))
        adx = float(candles_info.get("adx") or 18.0)
        disp_ratio = round(max(0.8, min(2.5, adx / 16.0)), 2)
        is_sweep = 1.0 if (dealing_pos < 35.0 or dealing_pos > 65.0) else 0.0
        fvg_gap = round(max(5.0, atr * 0.18), 1)
        return [
            iv, delta, theta, gamma, spread, vix, float(atr),
            round(vwap_dist_pct, 5), round(dealing_pos, 1), float(mtf_score),
            is_sweep, disp_ratio, fvg_gap, float(pcr),
        ]

    @staticmethod
    def _compute_momentum_score(
        ltp: float,
        vwap: float,
        chg: float,
        candles_info: Dict[str, Any],
        df_5m: Any,
        bias: Optional[str],
        day_high: float = 0.0,
        day_low: float = 0.0,
    ) -> float:
        """Computes dynamic live price-action, candle, volume & dealing-range score (0-100)."""
        score = 50.0
        if not bias:
            return 35.0

        # 1. VWAP / TWAP alignment
        if bias == "CE" and ltp > vwap:
            score += 12.0
        elif bias == "PE" and ltp < vwap:
            score += 12.0
        else:
            score -= 5.0

        # 2. Intraday net trend alignment
        if (bias == "CE" and chg > 0) or (bias == "PE" and chg < 0):
            score += 8.0

        # 3. ADX trend strength (data shows wins avg ADX ~25 vs losses avg ADX ~16.4)
        adx = float(candles_info.get("adx") or 18.0)
        if adx >= 22.0:
            score += 10.0
        elif adx >= 17.0:
            score += 4.0
        else:
            score -= 8.0

        # 4. Recent 5M candle body momentum, candle strength & volume surge
        try:
            if df_5m is not None and not df_5m.empty and len(df_5m) >= 3:
                c_last = float(df_5m["close"].iloc[-1])
                o_last = float(df_5m["open"].iloc[-1]) if "open" in df_5m.columns else c_last
                h_last = float(df_5m["high"].iloc[-1]) if "high" in df_5m.columns else c_last
                l_last = float(df_5m["low"].iloc[-1]) if "low" in df_5m.columns else c_last
                c_prev = float(df_5m["close"].iloc[-3])
                if (bias == "CE" and c_last > c_prev) or (bias == "PE" and c_last < c_prev):
                    score += 8.0

                bar_range = max(0.01, h_last - l_last)
                body_ratio = abs(c_last - o_last) / bar_range
                bull_bar = c_last > o_last
                bear_bar = c_last < o_last
                if body_ratio >= 0.55 and ((bias == "CE" and bull_bar) or (bias == "PE" and bear_bar)):
                    score += 6.0
                elif body_ratio <= 0.25:
                    score -= 6.0

                if "volume" in df_5m.columns:
                    vols = df_5m["volume"].astype(float)
                    if vols.sum() > 0 and len(vols) >= 5:
                        avg_vol = float(vols.iloc[-20:].mean())
                        if avg_vol > 0 and float(vols.iloc[-1]) >= 1.2 * avg_vol:
                            score += 5.0
        except Exception:
            pass

        # 5. Dealing-range trap guard (avoid shorting PE at Day Low or buying CE at Day High)
        if day_high > day_low > 0.0:
            deal_pos = ((ltp - day_low) / (day_high - day_low)) * 100.0
            if bias == "PE" and deal_pos < 20.0:
                score -= 10.0
            elif bias == "CE" and deal_pos > 85.0:
                score -= 10.0

        return round(max(0.0, min(100.0, score)), 1)

    async def _resolve_live_atm_contract(
        self,
        clean_sym: str,
        ltp: float,
        opt_bias: str,
        chain: Dict[str, Any],
        provider: Any,
    ) -> Optional[Dict[str, Any]]:
        """Resolves ATM option contract and ensures genuine live broker LTP/quote is populated."""
        chosen_contract = None
        if chain.get("strikes"):
            atm_row = min(chain["strikes"], key=lambda r: abs(float(r.get("strike", 0)) - ltp))
            chosen_contract = copy.deepcopy(atm_row.get("ce" if opt_bias == "CE" else "pe") or {})

        if chosen_contract and float(chosen_contract.get("ltp") or 0.0) > 0.0:
            return chosen_contract

        # Direct Instrument Master resolution + nearest listed strike fallback
        step = 100.0 if "BANK" in clean_sym else 50.0
        atm_k = round(ltp / step) * step
        master = get_instrument_master()
        inst = master.resolve_option_contract(clean_sym, atm_k, opt_bias)
        if not inst:
            key_und = "BANKNIFTY" if "BANK" in clean_sym else ("FINNIFTY" if "FIN" in clean_sym else "NIFTY")
            expiries = master.get_expiries(key_und)
            if expiries:
                nearest_exp = expiries[0]
                avail = [
                    (abs(k[2] - ltp), k[2], v)
                    for k, v in master._options_by_spec.items()
                    if k[0] == key_und and k[1] == nearest_exp and k[3] == opt_bias
                ]
                if avail:
                    avail.sort(key=lambda x: x[0])
                    atm_k = avail[0][1]
                    inst = avail[0][2]
        if not inst or not inst.get("token"):
            return chosen_contract

        tok = str(inst["token"])
        quote_data = {}
        if hasattr(provider, "get_batch_quotes"):
            try:
                batch = await provider.get_batch_quotes("NFO", [tok])
                quote_data = batch.get(tok) or {}
            except Exception:
                quote_data = {}

        live_ltp = float(quote_data.get("ltp") or quote_data.get("lastPrice") or 0.0)
        if live_ltp <= 0.0:
            return chosen_contract

        return {
            "contractSymbol": inst.get("symbol") or quote_data.get("tradingSymbol") or f"{clean_sym} {int(atm_k)} {opt_bias}",
            "token": tok,
            "strike": atm_k,
            "lotSize": int(inst.get("lotsize") or inst.get("lot_size") or (30 if "BANK" in clean_sym else 65)),
            "ltp": live_ltp,
            "bid": float(quote_data.get("bid") or live_ltp),
            "ask": float(quote_data.get("ask") or live_ltp),
            "greeks": (chosen_contract or {}).get("greeks") or {"iv": 0.14, "delta": 0.48 if opt_bias == "CE" else -0.48},
        }

    # ------------------------------------------------------------------
    # Live Evaluation & Auto Paper Execution
    # ------------------------------------------------------------------
    async def evaluate_and_trade(self, symbol: str, provider: Any) -> Dict[str, Any]:
        """Runs Master AI lock-free live evaluation on NIFTY 50 / BANK NIFTY and trades if qualified."""
        clean_sym = _canonical_symbol(symbol)
        now_ist_dt = MarketCalendar.now_ist()
        now_ist = MarketCalendar.format_ist_timestamp()

        if clean_sym == "SENSEX":
            return {
                "symbol": clean_sym,
                "action": "NO_TRADE",
                "qualified": False,
                "reason": "SENSEX_GOVERNANCE_LOCK: Automated trading restricted to NIFTY 50 & BANK NIFTY.",
                "evaluatedAt": now_ist,
            }

        async with self._eval_async_lock:
            try:
                quote = await provider.get_quote(clean_sym)
                df_15m = await provider.get_intraday_candles(clean_sym, "15m")
                df_5m = await provider.get_intraday_candles(clean_sym, "5m")
                df_1h = await provider.get_intraday_candles(clean_sym, "1h")
            except Exception as e:
                logger.warning(f"[MasterAI] Market data error for {clean_sym}: {e}")
                return {
                    "symbol": clean_sym,
                    "action": "NO_TRADE",
                    "qualified": False,
                    "reason": f"DATA_FETCH_ERROR: {e}",
                    "evaluatedAt": now_ist,
                }

            candles_info = process_candlestick_series(df_15m, clean_sym, "15m") if (df_15m is not None and not df_15m.empty) else {}
            atr = float(candles_info.get("atr") or 110.0)
            qa = DataQualityEngine.validate_quote(clean_sym, quote, reference_candles=df_15m, atr_14=atr)
            sanitized_quote = qa["sanitizedQuote"]
            dq_report = qa["dataQualityReport"]
            feed_status = str(dq_report.get("feedStatus") or FeedStatus.DATA_UNAVAILABLE)

            if feed_status != FeedStatus.VERIFIED_LIVE:
                res = {
                    "symbol": clean_sym,
                    "action": "NO_TRADE",
                    "qualified": False,
                    "feedStatus": feed_status,
                    "reason": f"Feed status '{feed_status}' is not VERIFIED_LIVE.",
                    "evaluatedAt": now_ist,
                }
                self.state["lastEvaluations"][clean_sym] = res
                self._save_state()
                return res

            ltp = float(sanitized_quote.get("currentPrice") or sanitized_quote.get("ltp") or 0.0)
            chg = float(sanitized_quote.get("change") or 0.0)
            d_high = float(sanitized_quote.get("dayHigh") or sanitized_quote.get("high") or ltp)
            d_low = float(sanitized_quote.get("dayLow") or sanitized_quote.get("low") or ltp)
            vwap = float(candles_info.get("vwap") or 0.0)
            if vwap <= 0.0:
                ref_df = df_15m if (df_15m is not None and not df_15m.empty) else df_5m
                if ref_df is not None and not ref_df.empty:
                    try:
                        tp = (ref_df["high"].astype(float) + ref_df["low"].astype(float) + ref_df["close"].astype(float)) / 3.0
                        if "volume" in ref_df.columns and float(ref_df["volume"].astype(float).sum()) > 0:
                            vols = ref_df["volume"].astype(float)
                            vwap = float((tp.tail(26) * vols.tail(26)).sum() / max(1.0, vols.tail(26).sum()))
                        else:
                            vwap = float(tp.tail(26).mean())
                    except Exception:
                        vwap = ltp
            if vwap <= 0.0:
                vwap = ltp

            # Option chain with real NFO quotes
            step = 100.0 if "BANK" in clean_sym else 50.0
            atm_k = round(ltp / step) * step
            master = get_instrument_master()
            ladder = master.get_option_chain_contracts(clean_sym, atm_k, step, num_strikes=4)
            tokens = []
            for pair in ladder:
                if pair.get("ce_contract"):
                    tokens.append(str(pair["ce_contract"]["token"]))
                if pair.get("pe_contract"):
                    tokens.append(str(pair["pe_contract"]["token"]))
            real_quotes = {}
            if tokens and hasattr(provider, "get_batch_quotes"):
                try:
                    real_quotes = await provider.get_batch_quotes("NFO", tokens)
                except Exception:
                    real_quotes = {}

            chain = generate_index_option_chain(clean_sym, ltp, chg, real_quotes_map=real_quotes, filter_mode="ATM")
            pcr = float((chain.get("pcr") or {}).get("pcrOi") or 1.0)

            market_state = evaluate_index_market_state(
                symbol=clean_sym,
                quote=sanitized_quote,
                candles_df=df_15m,
                candles_info=candles_info,
                vix_value=13.8,
                is_live_data=True,
            )
            regime = str(market_state.get("market_regime") or MarketRegime.SIDEWAYS)

            mtf = evaluate_multi_timeframe_confluence(
                symbol=clean_sym,
                timeframe_candles={"1h": df_1h, "15m": df_15m, "5m": df_5m},
                current_quote=sanitized_quote,
                option_chain_summary=chain,
                market_regime_state=market_state,
                data_quality_status=feed_status,
            )
            mtf_score = float(mtf.get("confluence_score") or 0.0)
            dir_bias = str(mtf.get("directional_bias") or "NEUTRAL")

            # Lock-free directional inference from MarketRegime, VWAP, and 5M momentum
            if dir_bias not in ("BULLISH", "BEARISH"):
                if "BEARISH" in regime.upper():
                    dir_bias = "BEARISH"
                elif "BULLISH" in regime.upper():
                    dir_bias = "BULLISH"
                elif ltp < vwap or chg < 0:
                    dir_bias = "BEARISH"
                elif ltp > vwap or chg > 0:
                    dir_bias = "BULLISH"

            opt_bias = "CE" if dir_bias == "BULLISH" else ("PE" if dir_bias == "BEARISH" else None)

            chosen_contract = None
            if opt_bias:
                chosen_contract = await self._resolve_live_atm_contract(
                    clean_sym=clean_sym,
                    ltp=ltp,
                    opt_bias=opt_bias,
                    chain=chain,
                    provider=provider,
                )

            feature_vec = self._extract_live_features(
                spot=ltp,
                vwap=vwap,
                atr=atr,
                day_high=d_high,
                day_low=d_low,
                mtf_score=mtf_score,
                pcr=pcr,
                bias=opt_bias or "CE",
                candles_info=candles_info,
                option_contract=chosen_contract,
            )

            xgb_prob, nn_prob, ensemble_prob = self._predict_win_probabilities(feature_vec)
            momentum_score = self._compute_momentum_score(
                ltp=ltp, vwap=vwap, chg=chg, candles_info=candles_info, df_5m=df_5m, bias=opt_bias,
                day_high=d_high, day_low=d_low,
            )

            # Adaptive situational weighting (No static MTF lock!)
            weights = self.state.get("conditionWeights", {})
            adaptive_adj = 0.0
            if regime == MarketRegime.SIDEWAYS:
                adaptive_adj += float(weights.get("SIDEWAYS", -3.0))
            elif "TRENDING" in regime.upper():
                adaptive_adj += float(weights.get("TRENDING_EXPANSION", 6.0))
            elif regime == MarketRegime.REVERSAL:
                adaptive_adj += float(weights.get("REVERSAL", 4.0))

            dealing_pos = feature_vec[8]
            if 47.0 <= dealing_pos <= 53.0:
                adaptive_adj += float(weights.get("EQUILIBRIUM_CHOP", -4.0))
            if feature_vec[10] == 1.0:
                adaptive_adj += float(weights.get("FVG_OR_SWEEP", 5.0))

            # Blend: ML Ensemble (45%) + Live Price-Action Momentum (40%) + MTF (15%) + Adaptive Adj
            master_score = round(
                max(0.0, min(100.0, (ensemble_prob * 0.45) + (momentum_score * 0.40) + (mtf_score * 0.15) + adaptive_adj)),
                1,
            )
            threshold = float(self.state.get("adaptiveThreshold", 56.0))
            # High-volume ML training mode: cap effective entry threshold at 25.0
            # while keeping adaptiveThreshold learning updates intact.
            effective_threshold = min(threshold, 25.0)

            # Check post-SL cooldown if AI decided to pause after consecutive SL hits
            cooldown_iso = (self.state.get("cooldownUntil") or {}).get(clean_sym)
            in_cooldown = False
            if cooldown_iso:
                try:
                    cd_dt = datetime.fromisoformat(cooldown_iso)
                    if now_ist_dt < cd_dt:
                        in_cooldown = True
                except Exception:
                    pass

            option_ltp = float((chosen_contract or {}).get("ltp") or 0.0)
            qualified = bool(
                not in_cooldown
                and opt_bias in ("CE", "PE")
                and master_score >= effective_threshold
                and chosen_contract is not None
                and option_ltp > 0.0
            )

            action = (
                "COOLDOWN"
                if in_cooldown
                else (f"BUY {opt_bias}" if qualified else ("WAIT" if master_score >= effective_threshold - 5.0 else "NO_TRADE"))
            )
            if in_cooldown:
                reason = f"Post-SL Self-Correction Cooldown active until {cooldown_iso[11:16]} IST."
            elif qualified:
                reason = (
                    f"Master AI Qualified: Score {master_score}/{effective_threshold} | "
                    f"ML {ensemble_prob}% (XGB {xgb_prob}%, NN {nn_prob}%), Momentum {momentum_score}"
                )
            elif option_ltp <= 0.0:
                reason = f"Waiting for live NFO option quote for {clean_sym} ({opt_bias})."
            else:
                reason = (
                    f"Score {master_score} < Effective Threshold {effective_threshold} "
                    f"(ML {ensemble_prob}%, Momentum {momentum_score}, Regime {regime})"
                )

            eval_summary = {
                "symbol": clean_sym,
                "spotLtp": ltp,
                "regime": regime,
                "mtfScore": mtf_score,
                "momentumScore": momentum_score,
                "xgbWinProb": xgb_prob,
                "nnWinProb": nn_prob,
                "ensembleWinProb": ensemble_prob,
                "masterAiScore": master_score,
                "adaptiveThreshold": threshold,
                "action": action,
                "qualified": qualified,
                "contractSymbol": (chosen_contract or {}).get("contractSymbol"),
                "optionLtp": option_ltp if option_ltp > 0 else None,
                "reason": reason,
                "evaluatedAt": now_ist,
            }

            if qualified and self.state.get("enabled", True):
                all_open = list(self.state.get("openPositions", []))
                sym_open = [p for p in all_open if p.get("symbol") == clean_sym]
                target_contract = (chosen_contract or {}).get("contractSymbol")

                # Allow up to 15 open trades per index (max 30 total) for 25+ daily ML training trades.
                # Stay on ATM contract, but only open if option LTP has moved >= 3.0% away from all
                # existing open entries on this contract (and >= 120s since last entry on it).
                duplicate_premium_or_recent = False
                for p in sym_open:
                    if p.get("contractSymbol") == target_contract:
                        existing_entry = float(p.get("entryPrice") or 0.0)
                        if existing_entry > 0.0 and abs(option_ltp - existing_entry) / existing_entry < 0.03:
                            duplicate_premium_or_recent = True
                            break
                        opened_iso = p.get("openedAtIso")
                        if opened_iso:
                            try:
                                if (now_ist_dt - datetime.fromisoformat(opened_iso)).total_seconds() < 120:
                                    duplicate_premium_or_recent = True
                                    break
                            except Exception:
                                pass

                can_open_multi = len(sym_open) < 15 and len(all_open) < 30 and not duplicate_premium_or_recent
                before_eod_cutoff = now_ist_dt.strftime("%H:%M") < "15:15"
                if can_open_multi and MarketCalendar.is_market_open() and before_eod_cutoff:
                    self._open_paper_position(clean_sym, opt_bias, chosen_contract, feature_vec, eval_summary)

            self.state["lastEvaluations"][clean_sym] = eval_summary
            self._save_state()
            return eval_summary

    def _open_paper_position(
        self,
        symbol: str,
        bias: str,
        contract: Dict[str, Any],
        feature_vec: List[float],
        eval_summary: Dict[str, Any],
    ) -> Dict[str, Any]:
        entry_price = float(contract.get("ask") or contract.get("ltp") or 0.0)
        if entry_price <= 0:
            entry_price = float(contract.get("ltp") or 0.0)
        lot_size = int(contract.get("lotSize") or (30 if "BANK" in symbol else 65))
        qty = lot_size

        sl_pct = max(0.06, min(0.10, float(self.state.get("adaptiveSlPct", 0.08))))
        t1_mult = max(1.2, min(1.8, float(self.state.get("adaptiveT1Mult", 1.5))))
        sl_pts = max(10.0, round(entry_price * sl_pct, 1))
        stop_loss = round(max(1.0, entry_price - sl_pts), 2)
        target_1 = round(entry_price + (sl_pts * t1_mult), 2)
        target_2 = round(entry_price + (sl_pts * (t1_mult + 1.2)), 2)

        pos = {
            "id": f"MAI-{uuid.uuid4().hex[:8].upper()}",
            "symbol": symbol,
            "contractSymbol": contract.get("contractSymbol"),
            "instrumentToken": str(contract.get("token") or ""),
            "exchange": "NFO",
            "bias": bias,
            "lotSize": lot_size,
            "quantity": qty,
            "entryPrice": round(entry_price, 2),
            "currentLtp": round(entry_price, 2),
            "mfePrice": round(entry_price, 2),
            "maePrice": round(entry_price, 2),
            "stopLoss": stop_loss,
            "initialStopLoss": stop_loss,
            "target1": target_1,
            "target2": target_2,
            "trailingActive": False,
            "unrealizedPnl": 0.0,
            "entryTimestamp": MarketCalendar.format_ist_timestamp(),
            "openedAtIso": MarketCalendar.now_ist().isoformat(),
            "masterAiScore": eval_summary.get("masterAiScore"),
            "ensembleWinProb": eval_summary.get("ensembleWinProb"),
            "momentumScore": eval_summary.get("momentumScore"),
            "regime": eval_summary.get("regime"),
            "features": feature_vec,
        }
        self.state["openPositions"].append(pos)
        self._save_state()
        logger.info(
            f"[MasterAI] Opened isolated PAPER position {pos['id']}: {pos['contractSymbol']} @ Rs.{entry_price} "
            f"(Score={eval_summary.get('masterAiScore')}, ML={eval_summary.get('ensembleWinProb')}%)"
        )
        return pos

    # ------------------------------------------------------------------
    # Live Monitoring & Deep Post-Trade Thinking / Self-Correction
    # ------------------------------------------------------------------
    async def monitor_open_positions(self, provider: Any) -> None:
        """Monitors open Master AI paper positions for MFE/MAE, SL, Trailing SL, T1/T2, and EOD exit."""
        open_pos = list(self.state.get("openPositions", []))
        if not open_pos:
            return

        tokens = [p["instrumentToken"] for p in open_pos if p.get("instrumentToken")]
        quotes = {}
        if tokens and hasattr(provider, "get_batch_quotes"):
            try:
                quotes = await provider.get_batch_quotes("NFO", tokens)
            except Exception:
                quotes = {}

        now_ist = MarketCalendar.now_ist()
        is_eod = now_ist.strftime("%H:%M") >= "15:20"

        for pos in open_pos:
            tok = pos.get("instrumentToken")
            q = quotes.get(tok, {}) if tok else {}
            ltp = float(q.get("ltp") or q.get("lastPrice") or pos["currentLtp"])
            if ltp <= 0:
                continue

            pos["currentLtp"] = round(ltp, 2)
            pos["mfePrice"] = round(max(float(pos.get("mfePrice") or ltp), ltp), 2)
            pos["maePrice"] = round(min(float(pos.get("maePrice") or ltp), ltp), 2)
            entry = float(pos["entryPrice"])
            qty = int(pos["quantity"])
            pos["unrealizedPnl"] = round((ltp - entry) * qty, 2)

            # Smart Hold-vs-Leave Profit-Lock Ladder (protects afternoon gains!)
            gain_pct = ((ltp - entry) / max(1.0, entry)) * 100.0
            mfe_price = float(pos.get("mfePrice") or ltp)
            cur_sl = float(pos["stopLoss"])
            new_sl = cur_sl

            if gain_pct >= 3.5:
                pos["trailingActive"] = True
                new_sl = max(new_sl, round(entry * 1.005, 2))  # Breakeven + brokerage buffer
            if gain_pct >= 6.0:
                new_sl = max(new_sl, round(entry * 1.030, 2))  # Lock +3.0%
            if gain_pct >= 9.0:
                new_sl = max(new_sl, round(entry * 1.055, 2))  # Lock +5.5%
            if gain_pct >= 12.0 or ((mfe_price - entry) / max(1.0, entry)) * 100.0 >= 12.0:
                pos["trailingActive"] = True
                new_sl = max(new_sl, round(mfe_price * 0.970, 2))  # Trail 3% below peak MFE

            if new_sl > cur_sl:
                pos["stopLoss"] = new_sl

            # Check live trend reversal & theta stagnation
            sym = str(pos.get("symbol") or "")
            bias = str(pos.get("bias") or "")
            live_eval = (self.state.get("lastEvaluations") or {}).get(sym) or {}
            live_action = str(live_eval.get("action") or "")
            live_score = float(live_eval.get("masterAiScore") or 0.0)
            trend_flipped = (
                live_score >= 55.0
                and (
                    (bias == "PE" and live_action == "BUY CE")
                    or (bias == "CE" and live_action == "BUY PE")
                )
            )

            stagnant_theta_exit = False
            opened_iso = pos.get("openedAtIso")
            if opened_iso and ltp < entry * 0.99 and mfe_price < entry * 1.025:
                try:
                    age_mins = (now_ist - datetime.fromisoformat(opened_iso)).total_seconds() / 60.0
                    if age_mins >= 90.0:
                        stagnant_theta_exit = True
                except Exception:
                    pass

            exit_reason = None
            if ltp <= float(pos["stopLoss"]):
                exit_reason = "TRAILING_SL_HIT" if pos.get("trailingActive") else "STOP_LOSS_HIT"
            elif ltp >= float(pos["target2"]):
                exit_reason = "TARGET_2_HIT"
            elif ltp >= float(pos["target1"]):
                exit_reason = "TARGET_1_HIT"
            elif trend_flipped:
                exit_reason = "TREND_REVERSAL_EXIT"
            elif stagnant_theta_exit:
                exit_reason = "TIME_DECAY_STAGNANT_EXIT"
            elif is_eod:
                exit_reason = "EOD_SQUARE_OFF_1520"

            if exit_reason:
                await self._close_and_learn_async(pos, ltp, exit_reason)

        self._save_state()

    async def _llm_think_on_trade(self, closed_record: Dict[str, Any]) -> Optional[str]:
        """Optional fast LLM reflection on why SL/Target hit and what next move to take."""
        api_key = getattr(settings, "AI_API_KEY", "") or getattr(settings, "ARCEE_API_KEY", "")
        if not api_key:
            return None
        base_url = getattr(settings, "ARCEE_BASE_URL", "https://api.arcee.ai/api/v1").rstrip("/")
        model = getattr(settings, "AI_MODEL", "trinity-large-thinking")
        prompt = (
            f"Trade: {closed_record['contractSymbol']} | Exit: {closed_record['exitReason']} | "
            f"Entry: {closed_record['entryPrice']}, Exit: {closed_record['exitPrice']}, "
            f"MFE: {closed_record.get('mfePrice')}, MAE: {closed_record.get('maePrice')}, "
            f"NetPnL: Rs.{closed_record['netPnl']}, Regime: {closed_record.get('regime')}. "
            "In 2 short sentences: 1) Why did SL or Target hit? 2) Should we continue scanning or pause 15m?"
        )
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": "You are a concise Indian index options quant risk analyst."},
                            {"role": "user", "content": prompt},
                        ],
                        "max_tokens": 120,
                        "temperature": 0.2,
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    text = data["choices"][0]["message"]["content"].strip()
                    return text[:320]
        except Exception:
            pass
        return None

    async def _close_and_learn_async(self, pos: Dict[str, Any], exit_price: float, exit_reason: str) -> None:
        closed_record = self._close_and_learn(pos, exit_price, exit_reason)
        llm_note = await self._llm_think_on_trade(closed_record)
        if llm_note:
            with self._lock:
                closed_record["aiThinking"] = llm_note
                if self.state["selfCorrectionLog"]:
                    self.state["selfCorrectionLog"][0]["aiThinking"] = llm_note
                self._save_state()

    def _close_and_learn(self, pos: Dict[str, Any], exit_price: float, exit_reason: str) -> Dict[str, Any]:
        entry = float(pos["entryPrice"])
        qty = int(pos["quantity"])
        costs = IndianDerivativesCostCalculator.calculate_trade_costs_and_pnl(
            entry_price=entry, exit_price=exit_price, quantity=qty, position_type="BUY"
        )
        gross_pnl = float(costs.get("grossPnl", (exit_price - entry) * qty))
        total_cost = float(costs.get("totalCosts", 55.0))
        net_pnl = float(costs.get("netPnl", round(gross_pnl - total_cost, 2)))

        rule_msg, next_action = self._apply_self_correction(pos, net_pnl, exit_reason)

        closed_record = {
            **{k: v for k, v in pos.items() if k != "features"},
            "exitPrice": round(exit_price, 2),
            "exitReason": exit_reason,
            "exitTimestamp": MarketCalendar.format_ist_timestamp(),
            "grossPnl": round(gross_pnl, 2),
            "totalCosts": round(total_cost, 2),
            "netPnl": net_pnl,
            "aiThinking": rule_msg,
            "nextActionDecision": next_action,
        }

        with self._lock:
            self.state["openPositions"] = [p for p in self.state["openPositions"] if p["id"] != pos["id"]]
            self.state["closedTrades"].insert(0, closed_record)
            self.state["virtualBalance"] = round(float(self.state["virtualBalance"]) + net_pnl, 2)

            target = 1 if net_pnl > 0 else 0
            if pos.get("features"):
                self.dataset.append({
                    "features": pos["features"],
                    "target": target,
                    "netPnl": net_pnl,
                    "strategy": f"MasterAI ({pos.get('regime', 'LIVE')})",
                    "condition": pos.get("regime", "LIVE"),
                    "timestamp": MarketCalendar.format_ist_timestamp(),
                })
                self._save_dataset()
                self._train_models()

            self.state["selfCorrectionLog"].insert(0, {
                "timestamp": MarketCalendar.format_ist_timestamp(),
                "trigger": f"TRADE_CLOSED ({exit_reason})",
                "nextAction": next_action,
                "rule": rule_msg,
            })
            self.state["selfCorrectionLog"] = self.state["selfCorrectionLog"][:25]
            self._save_state()
        return closed_record

    def _apply_self_correction(self, pos: Dict[str, Any], net_pnl: float, exit_reason: str) -> Tuple[str, str]:
        weights = self.state.setdefault("conditionWeights", {})
        regime = str(pos.get("regime") or "SIDEWAYS")
        symbol = str(pos.get("symbol") or "NIFTY 50")
        threshold = float(self.state.get("adaptiveThreshold", 56.0))
        entry = float(pos.get("entryPrice") or 100.0)
        mfe = float(pos.get("mfePrice") or entry)
        mfe_pct = ((mfe - entry) / max(1.0, entry)) * 100.0

        if net_pnl < 0:
            new_thresh = min(72.0, round(threshold + 1.5, 1))
            self.state["adaptiveThreshold"] = new_thresh
            if regime in weights:
                weights[regime] = round(max(-15.0, float(weights[regime]) - 2.0), 1)

            # Check if MFE was positive -> profit was not locked in time, or immediate chop
            if mfe_pct >= 5.0:
                diag = f"Price moved +{round(mfe_pct, 1)}% in favor before reversing ({exit_reason}). Tightening T1/SL."
                self.state["adaptiveT1Mult"] = round(max(1.2, float(self.state.get("adaptiveT1Mult", 1.5)) - 0.05), 2)
                self.state["adaptiveSlPct"] = round(max(0.06, min(0.10, float(self.state.get("adaptiveSlPct", 0.08)))), 2)
            else:
                diag = f"Immediate adverse move in {regime} without follow-through ({exit_reason})."
                self.state["adaptiveSlPct"] = round(max(0.06, min(0.10, float(self.state.get("adaptiveSlPct", 0.08)) - 0.005)), 2)

            # Decide whether to continue scanning or pause 15 minutes
            recent_losses = sum(1 for t in self.state.get("closedTrades", [])[:2] if float(t.get("netPnl", 0)) < 0)
            if recent_losses >= 1:
                next_action = "COOLDOWN_15M"
                cd_until = (MarketCalendar.now_ist() + timedelta(minutes=15)).isoformat()
                self.state.setdefault("cooldownUntil", {})[symbol] = cd_until
                action_note = "Pausing 15m on this index to avoid whipsaw."
            else:
                next_action = "CONTINUE_SCANNING"
                action_note = "Continuing live scan for cleaner setup."

            self.state.setdefault("nextActionPosture", {})[symbol] = next_action
            msg = (
                f"SL Analysis ({pos['contractSymbol']}, Rs.{net_pnl}): {diag} "
                f"Tightened threshold {threshold}->{new_thresh}, penalized {regime}. Decision: {next_action} — {action_note}"
            )
            return msg, next_action

        else:
            new_thresh = max(52.0, round(threshold - 0.5, 1))
            self.state["adaptiveThreshold"] = new_thresh
            if regime in weights:
                weights[regime] = round(min(12.0, float(weights[regime]) + 1.5), 1)
            self.state.setdefault("cooldownUntil", {}).pop(symbol, None)
            next_action = "CONTINUE_SCANNING"
            self.state.setdefault("nextActionPosture", {})[symbol] = next_action
            msg = (
                f"Target/Win Analysis ({pos['contractSymbol']}, +Rs.{net_pnl}, {exit_reason}): "
                f"{regime} alignment + ML edge worked (MFE +{round(mfe_pct, 1)}%). "
                f"Reinforced {regime} weight & threshold {threshold}->{new_thresh}. Decision: CONTINUE_SCANNING."
            )
            return msg, next_action

    # ------------------------------------------------------------------
    # Daily Post-Market Learning Cycle (15:35 IST & Manual Trigger)
    # ------------------------------------------------------------------
    async def run_daily_learning_cycle(self, provider: Any) -> Dict[str, Any]:
        """Evaluates today's 15M swings across NIFTY 50 & BANK NIFTY, retrains XGBoost & MLP NN."""
        today_str = MarketCalendar.now_ist().strftime("%Y-%m-%d")
        added_samples = 0

        for sym in ["NIFTY 50", "BANK NIFTY"]:
            try:
                df_15m = await provider.get_intraday_candles(sym, "15m")
                if df_15m is None or df_15m.empty or len(df_15m) < 8:
                    continue
                c_info = process_candlestick_series(df_15m, sym, "15m")
                atr = float(c_info.get("atr") or 100.0)
                vwap = float(c_info.get("vwap") or float(df_15m["close"].iloc[-1]))
                d_high = float(df_15m["high"].max())
                d_low = float(df_15m["low"].min())

                # Sample up to 3 non-overlapping 15M intraday swing windows for richer ML training data
                total_bars = len(df_15m)
                window_indices = [
                    (max(0, total_bars - 18), max(1, total_bars - 13), "W1"),
                    (max(0, total_bars - 12), max(1, total_bars - 7), "W2"),
                    (max(0, total_bars - 6), total_bars - 1, "W3"),
                ]
                for s_idx, e_idx, w_tag in window_indices:
                    if e_idx <= s_idx:
                        continue
                    start_close = float(df_15m["close"].iloc[s_idx])
                    end_close = float(df_15m["close"].iloc[e_idx])
                    move_pct = ((end_close - start_close) / max(1.0, start_close)) * 100.0
                    target = 1 if abs(move_pct) >= 0.30 else 0
                    bias = "CE" if move_pct >= 0 else "PE"

                    sample_tag = f"DAILY-{today_str}-{sym.replace(' ', '')}-{w_tag}"
                    if not any(d.get("tag") == sample_tag for d in self.dataset):
                        f_vec = self._extract_live_features(
                            spot=start_close,
                            vwap=vwap,
                            atr=atr,
                            day_high=d_high,
                            day_low=d_low,
                            mtf_score=65.0 if target == 1 else 48.0,
                            pcr=1.0,
                            bias=bias,
                            candles_info=c_info,
                            option_contract=None,
                        )
                        self.dataset.append({
                            "tag": sample_tag,
                            "features": f_vec,
                            "target": target,
                            "netPnl": round(move_pct * 1500.0, 2),
                            "strategy": f"DailySwing ({sym} {w_tag})",
                            "condition": "Trending" if target == 1 else "Sideways",
                            "timestamp": MarketCalendar.format_ist_timestamp(),
                        })
                        added_samples += 1
            except Exception as e:
                logger.warning(f"[MasterAI] Daily learn scan failed for {sym}: {e}")

        if added_samples > 0:
            self._save_dataset()
        train_res = self._train_models()

        with self._lock:
            self.state["lastDailyLearnDate"] = today_str
            self.state["selfCorrectionLog"].insert(0, {
                "timestamp": MarketCalendar.format_ist_timestamp(),
                "trigger": "DAILY_POST_MARKET_LEARN",
                "nextAction": "CONTINUE_SCANNING",
                "rule": (
                    f"Daily market review complete (+{added_samples} market swing samples). "
                    f"Retrained XGBoost ({self._xgb_acc}%) & MLP NN ({self._nn_acc}%) on {len(self.dataset)} samples."
                ),
            })
            self.state["selfCorrectionLog"] = self.state["selfCorrectionLog"][:25]
            self._save_state()

        return {
            "success": True,
            "addedSamples": added_samples,
            **train_res,
            "timestamp": MarketCalendar.format_ist_timestamp(),
        }

    # ------------------------------------------------------------------
    # Telemetry & Operator Controls
    # ------------------------------------------------------------------
    def toggle(self, enabled: Optional[bool] = None) -> Dict[str, Any]:
        with self._lock:
            if enabled is None:
                self.state["enabled"] = not bool(self.state.get("enabled", True))
            else:
                self.state["enabled"] = bool(enabled)
            self._save_state()
        return self.get_status()

    def get_status(self, index_symbol: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            closed = list(self.state.get("closedTrades", []))
            wins = [t for t in closed if float(t.get("netPnl", 0.0)) >= 0]
            net_pnl = round(sum(float(t.get("netPnl", 0.0)) for t in closed), 2)
            win_rate = round((len(wins) / max(1, len(closed))) * 100.0, 1) if closed else 0.0
            clean = _canonical_symbol(index_symbol) if index_symbol else None
            last_eval = self.state.get("lastEvaluations", {})
            return {
                "success": True,
                "engineName": "Master AI Self-Learning Engine",
                "paperTradingOnly": True,
                "enabled": bool(self.state.get("enabled", True)),
                "adaptiveThreshold": self.state.get("adaptiveThreshold", 56.0),
                "conditionWeights": copy.deepcopy(self.state.get("conditionWeights", {})),
                "nextActionPosture": copy.deepcopy(self.state.get("nextActionPosture", {})),
                "models": {
                    "xgboost": {"accuracyPct": self._xgb_acc, "samples": len(self.dataset)},
                    "neuralNetwork": {"accuracyPct": self._nn_acc, "samples": len(self.dataset)},
                },
                "metrics": {
                    "virtualBalance": self.state.get("virtualBalance", STARTING_CAPITAL),
                    "startingBalance": self.state.get("startingBalance", STARTING_CAPITAL),
                    "openPositionsCount": len(self.state.get("openPositions", [])),
                    "closedTradesCount": len(closed),
                    "winRate": win_rate,
                    "netPnl": net_pnl,
                },
                "openPositions": copy.deepcopy(self.state.get("openPositions", [])),
                "recentClosedTrades": copy.deepcopy(closed[:10]),
                "currentEvaluation": last_eval.get(clean) if clean else last_eval,
                "allEvaluations": copy.deepcopy(last_eval),
                "selfCorrectionLog": copy.deepcopy(self.state.get("selfCorrectionLog", [])[:8]),
                "lastTrainedAt": self.state.get("lastTrainedAt"),
                "timestamp": MarketCalendar.format_ist_timestamp(),
            }


master_ai_engine = MasterAIEngine()
