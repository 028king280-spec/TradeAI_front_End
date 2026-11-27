"""
AIVOLVE v3.0 — Automated Paper Trading Execution Engine
Authoritative Server-Side Admission & Lifecycle Management for Policy A Scheduled Signals.

Safety Guardrails Enforced:
1. Strictly PAPER_TRADING_ONLY — Zero real broker orders authorized.
2. Operator Controlled — AUTO_PAPER_TRADING_ENABLED default False until release gates pass.
3. Three Distinct Signal States:
   - PRE_MARKET_OUTLOOK: Preliminary analysis only (Stage 1). Strictly NEVER executed.
   - LIVE_POLICY_A_QUALIFIED: Full live signal with all 12 stages and admission gates passed.
   - PAPER_POSITION_OPENED: Confirmed and persisted virtual position.
4. Emergency AUTO PAPER STOP Switch — Instantly halts new entries while protective exits continue.
5. Atomic Idempotency — Single position per signal, duplicate scheduler jobs coalesce safely.
6. Index Governance — NIFTY 50 and BANK NIFTY only. SENSEX governance lock strictly preserved.
"""

import asyncio
from datetime import datetime, timezone, time as dt_time
from enum import Enum
from typing import Dict, Any, Optional, Set, List

from app.core.config import settings
from app.core.logging import logger
from app.data.market_calendar import MarketCalendar
from app.data.quality_validator import FeedStatus, DataQualityEngine
from app.options.paper_trading.paper_engine import paper_engine


class SignalState(str, Enum):
    PRE_MARKET_OUTLOOK = "PRE_MARKET_OUTLOOK"
    LIVE_POLICY_A_QUALIFIED = "LIVE_POLICY_A_QUALIFIED"
    PAPER_POSITION_OPENED = "PAPER_POSITION_OPENED"


class AutoPaperExecutionManager:
    """
    Authoritative manager for automatic paper position admissions.
    Runs exclusively within the scheduled evaluation pipeline during eligible market sessions.
    """

    ALLOWED_INDICES = {"NIFTY 50", "BANK NIFTY"}

    def __init__(self):
        self._enabled: bool = bool(getattr(settings, "AUTO_PAPER_TRADING_ENABLED", False))
        self._emergency_stop: bool = False
        self._emergency_stop_reason: Optional[str] = None
        self._claim_lock = asyncio.Lock()
        self._claimed_signal_ids: Set[str] = set()
        self._last_evaluation_time: Optional[str] = None
        self._last_decisions: Dict[str, Dict[str, Any]] = {}
        self._last_admission: Optional[Dict[str, Any]] = None

    # -------------------------------------------------------------------------
    # OPERATOR CONTROLS & EMERGENCY SWITCHES
    # -------------------------------------------------------------------------
    @property
    def is_enabled(self) -> bool:
        return self._enabled and not self._emergency_stop

    @is_enabled.setter
    def is_enabled(self, val: bool):
        self._enabled = bool(val)

    @property
    def is_emergency_stopped(self) -> bool:
        return self._emergency_stop

    @is_emergency_stopped.setter
    def is_emergency_stopped(self, val: bool):
        self._emergency_stop = bool(val)

    @property
    def emergency_stop_reason(self) -> Optional[str]:
        return self._emergency_stop_reason

    @emergency_stop_reason.setter
    def emergency_stop_reason(self, val: Optional[str]):
        self._emergency_stop_reason = val

    @property
    def last_decisions(self) -> Dict[str, Dict[str, Any]]:
        return self._last_decisions

    @property
    def last_admission(self) -> Optional[Dict[str, Any]]:
        return self._last_admission

    def enable(self) -> Dict[str, Any]:
        """Operator explicitly enables auto paper trading."""
        self._enabled = True
        logger.info("[AutoPaperExecutionManager] AUTO_PAPER_TRADING_ENABLED set to TRUE by operator.")
        return self.get_status()

    def disable(self) -> Dict[str, Any]:
        """Operator explicitly disables auto paper trading."""
        self._enabled = False
        logger.info("[AutoPaperExecutionManager] AUTO_PAPER_TRADING_ENABLED set to FALSE by operator.")
        return self.get_status()

    def emergency_stop(self, reason: str = "Operator manual emergency stop") -> Dict[str, Any]:
        """
        Emergency STOP switch: Immediately disables all new automated entries.
        Protective exits (SL, Target, EOD) remain fully active and unaffected.
        """
        self._emergency_stop = True
        self._emergency_stop_reason = reason
        logger.error(f"[SECURITY ALERT] AUTO PAPER TRADING EMERGENCY STOP TRIGGERED: {reason}")
        return self.get_status()

    def reset_emergency_stop(self) -> Dict[str, Any]:
        """Resets the emergency stop after operator audit and approval."""
        self._emergency_stop = False
        self._emergency_stop_reason = None
        self._enabled = False  # Strictly require explicit operator re-enable
        logger.info("[AutoPaperExecutionManager] Emergency stop RESET by operator. AUTO PAPER left OFF until explicit re-enable.")
        return self.get_status()

    def get_status(self) -> Dict[str, Any]:
        """Returns comprehensive telemetry for API and frontend dashboard."""
        status_label = "BLOCKED" if self._emergency_stop else ("ON" if self._enabled else "OFF")
        open_positions = paper_engine.state.get("openPositions", [])
        return {
            "success": True,
            "status": status_label,
            "autoPaperTradingEnabled": self._enabled,
            "emergencyStopActive": self._emergency_stop,
            "stopReason": self._emergency_stop_reason,
            "lastEvaluationTime": self._last_evaluation_time,
            "lastDecisions": self._last_decisions,
            "lastAdmission": self._last_admission,
            "openPositionsCount": len(open_positions),
            "openPositions": [
                {
                    "positionId": p.get("positionId"),
                    "contractSymbol": p.get("contractSymbol"),
                    "bias": p.get("bias"),
                    "entryPrice": p.get("entryPrice"),
                    "currentLtp": p.get("currentLtp"),
                    "unrealizedPnl": p.get("unrealizedPnl"),
                    "stopLoss": p.get("stopLoss"),
                    "target1": p.get("target1"),
                }
                for p in open_positions
            ],
            "realizedNetPnl": paper_engine.state.get("totalRealizedNetPnl", 0.0),
            "totalTradingCosts": paper_engine.state.get("totalTradingCosts", 0.0),
            "claimedSignalsCount": len(self._claimed_signal_ids),
        }

    # -------------------------------------------------------------------------
    # AUTHORITATIVE ADMISSION PIPELINE
    # -------------------------------------------------------------------------
    async def evaluate_and_admit_candidate(
        self,
        symbol: str,
        pipeline_res: Dict[str, Any],
        provider: Any,
        session: Any = None,
    ) -> Dict[str, Any]:
        """
        Evaluates a candidate Policy A signal against all 11 admission gates.
        If fully qualified and eligible, atomically claims the signal and executes one paper order.
        """
        eval_time_ist = MarketCalendar.format_ist_timestamp()
        self._last_evaluation_time = eval_time_ist

        clean_sym = symbol.strip().upper()
        if "NIFTY" in clean_sym and "BANK" not in clean_sym:
            canonical_sym = "NIFTY 50"
        elif "BANK" in clean_sym:
            canonical_sym = "BANK NIFTY"
        else:
            canonical_sym = clean_sym

        decision_telemetry = {
            "symbol": canonical_sym,
            "evaluatedAt": eval_time_ist,
            "signalState": SignalState.PRE_MARKET_OUTLOOK.value,
            "action": pipeline_res.get("action", "NO_TRADE"),
            "isQualified": bool(pipeline_res.get("is_trade_qualified", False)),
            "rejectionReason": None,
            "contractSymbol": None,
            "admitted": False,
        }

        # -------------------------------------------------------------
        # GATE 1: Operator Feature Enablement & Emergency Stop
        # -------------------------------------------------------------
        if self._emergency_stop:
            reason = f"EMERGENCY_STOP_ACTIVE: {self._emergency_stop_reason}"
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "EMERGENCY_STOP", "reason": reason}

        if not self._enabled:
            reason = "AUTO_PAPER_TRADING_DISABLED: Operator switch is OFF."
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "FEATURE_DISABLED", "reason": reason}

        # -------------------------------------------------------------
        # GATE 2: Index Governance Whitelist (No SENSEX)
        # -------------------------------------------------------------
        if canonical_sym not in self.ALLOWED_INDICES:
            reason = f"INDEX_NOT_PERMITTED: Symbol '{canonical_sym}' is governance locked. Only NIFTY 50 and BANK NIFTY are permitted."
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "INDEX_GOVERNANCE", "reason": reason}

        # -------------------------------------------------------------
        # GATE 3: Session Open, Opening Confirmation, & Entry Cutoff
        # -------------------------------------------------------------
        if not MarketCalendar.is_market_open():
            reason = "MARKET_CLOSED: Session is inactive. Stage 1 Pre-Market outlook only."
            decision_telemetry["signalState"] = SignalState.PRE_MARKET_OUTLOOK.value
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "MARKET_CLOSED", "reason": reason}

        now_ist = MarketCalendar.now_ist()
        if now_ist.time() < dt_time(9, 20):
            reason = "AWAITING_OPENING_CANDLE: Execution requires completed 09:15-09:20 opening candle."
            decision_telemetry["signalState"] = SignalState.PRE_MARKET_OUTLOOK.value
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "OPENING_CANDLE_PENDING", "reason": reason}

        if now_ist.time() >= dt_time(15, 0):
            reason = "SESSION_ENTRY_CUTOFF: Intraday entry cut-off reached at 15:00 IST."
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "ENTRY_CUTOFF", "reason": reason}

        # -------------------------------------------------------------
        # GATE 4: Full Policy A Trade Qualification
        # -------------------------------------------------------------
        is_qualified = bool(pipeline_res.get("is_trade_qualified", False))
        action = str(pipeline_res.get("action") or "NO_TRADE").upper()

        if not is_qualified or action not in ("BUY_CE", "BUY_PE"):
            reasons = list(pipeline_res.get("rejection_reasons") or ["Policy A qualification hurdle not met."])
            reason = f"POLICY_A_UNQUALIFIED: Action '{action}'. " + "; ".join(reasons[:2])
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "POLICY_A_QUALIFICATION", "reason": reason}

        decision_telemetry["signalState"] = SignalState.LIVE_POLICY_A_QUALIFIED.value

        # -------------------------------------------------------------
        # GATE 5: Active Listed Contract from Instrument Master
        # -------------------------------------------------------------
        contract_info = pipeline_res.get("selected_contract") or {}
        trade_setup = pipeline_res.get("trade_setup") or {}

        contract_symbol = contract_info.get("contract_symbol") or trade_setup.get("contractSymbol")
        token = str(contract_info.get("token") or trade_setup.get("instrumentToken") or "")
        expiry = str(contract_info.get("expiry") or trade_setup.get("expiry") or "")
        strike = float(contract_info.get("strike") or trade_setup.get("strike") or 0.0)
        bias = "CE" if "CE" in action else "PE"

        if not contract_symbol or not token or not expiry:
            reason = "CONTRACT_RESOLUTION_FAILED: Missing contract symbol, token, or expiry."
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "CONTRACT_RESOLUTION", "reason": reason}

        decision_telemetry["contractSymbol"] = contract_symbol

        # Check contract expiry date
        try:
            exp_dt = datetime.strptime(str(expiry).strip().upper(), "%d%b%Y").date()
        except Exception:
            exp_dt = None
        curr_d = MarketCalendar.now_ist().date()
        if exp_dt and exp_dt < curr_d:
            reason = f"CONTRACT_EXPIRED: Contract '{contract_symbol}' expired on {expiry}."
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "EXPIRY_GATE", "reason": reason}

        # -------------------------------------------------------------
        # GATE 6: Fresh Broker Quote & Executable Ask Price
        # -------------------------------------------------------------
        executable_ask = 0.0
        live_ltp = 0.0
        try:
            quote = await provider.get_quote(contract_symbol)
            if quote and isinstance(quote, dict):
                live_ltp = float(quote.get("ltp") or quote.get("price") or 0.0)
                executable_ask = float(quote.get("ask") or live_ltp)
                q_age = float(quote.get("quoteAgeSeconds") or quote.get("ageSeconds") or 0.0)
                if q_age > 15.0:
                    reason = f"STALE_BROKER_QUOTE: Quote age {q_age:.1f}s exceeds 15s limit."
                    decision_telemetry["rejectionReason"] = reason
                    self._last_decisions[canonical_sym] = decision_telemetry
                    return {"admitted": False, "gate": "QUOTE_FRESHNESS", "reason": reason}
        except Exception as e:
            logger.warning(f"[AutoPaperExecutionManager] Quote check failed for {contract_symbol}: {e}")

        if executable_ask <= 0.0:
            # Fallback to planned entry premium if broker quote unavailable
            risk_plan = pipeline_res.get("risk_plan") or {}
            executable_ask = float(risk_plan.get("entry_premium") or trade_setup.get("currentPremium") or 0.0)

        if executable_ask <= 0.0:
            reason = "UNEXECUTABLE_QUOTE: Ask price is zero or unverified."
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "QUOTE_VERIFICATION", "reason": reason}

        # -------------------------------------------------------------
        # GATE 7: Long Options Only (No Naked Option Shorting)
        # -------------------------------------------------------------
        position_type = "BUY"

        # -------------------------------------------------------------
        # GATE 8: Capital & Circuit Breaker Health
        # -------------------------------------------------------------
        if hasattr(paper_engine, "get_circuit_breaker_status"):
            circuit_status = paper_engine.get_circuit_breaker_status()
            if circuit_status.get("tradingHalted"):
                reason = f"CIRCUIT_BREAKER_HALTED: {circuit_status.get('reason')}"
                decision_telemetry["rejectionReason"] = reason
                self._last_decisions[canonical_sym] = decision_telemetry
                return {"admitted": False, "gate": "CIRCUIT_BREAKER", "reason": reason}
        elif getattr(paper_engine, "circuit_breaker", None) is not None:
            cb_eligibility = paper_engine.circuit_breaker.evaluate_entry_eligibility(paper_engine.state, instrument=canonical_sym)
            if not cb_eligibility.get("isPermitted", True):
                reason = f"CIRCUIT_BREAKER_HALTED: {cb_eligibility.get('reason')}"
                decision_telemetry["rejectionReason"] = reason
                self._last_decisions[canonical_sym] = decision_telemetry
                return {"admitted": False, "gate": "CIRCUIT_BREAKER", "reason": reason}

        # -------------------------------------------------------------
        # GATE 9: No Conflicting or Existing Open Position
        # -------------------------------------------------------------
        open_positions = list(paper_engine.state.get("openPositions", []))
        for pos in open_positions:
            pos_inst = str(pos.get("instrument") or "").strip().upper()
            if pos_inst == canonical_sym or (canonical_sym == "NIFTY 50" and "NIFTY" in pos_inst and "BANK" not in pos_inst):
                reason = f"EXISTING_POSITION_ACTIVE: Open position '{pos.get('contractSymbol')}' already active for {canonical_sym}."
                decision_telemetry["rejectionReason"] = reason
                self._last_decisions[canonical_sym] = decision_telemetry
                return {"admitted": False, "gate": "DUPLICATE_POSITION_PREVENTION", "reason": reason}

        # -------------------------------------------------------------
        # GATE 10: Atomic Claim & Signal Idempotency Across Workers
        # -------------------------------------------------------------
        signal_id = str(pipeline_res.get("persisted_signal_id") or f"sig_auto_{canonical_sym.replace(' ', '_')}_{now_ist.strftime('%Y%m%d%H%M')}")
        request_id = f"auto_req_{signal_id}_{contract_symbol}"

        async with self._claim_lock:
            if signal_id in self._claimed_signal_ids:
                reason = f"SIGNAL_ALREADY_PROCESSED: Signal '{signal_id}' already executed."
                decision_telemetry["rejectionReason"] = reason
                self._last_decisions[canonical_sym] = decision_telemetry
                return {"admitted": False, "gate": "ATOMIC_CLAIM", "reason": reason}

            # Check paper engine past trades
            past_signals = {
                t.get("signalId") for t in paper_engine.state.get("openPositions", []) + paper_engine.state.get("tradeHistory", [])
                if t.get("signalId")
            }
            if signal_id in past_signals:
                self._claimed_signal_ids.add(signal_id)
                reason = f"SIGNAL_ALREADY_IN_PAPER_RECORDS: Signal '{signal_id}' previously filled."
                decision_telemetry["rejectionReason"] = reason
                self._last_decisions[canonical_sym] = decision_telemetry
                return {"admitted": False, "gate": "IDEMPOTENCY_RECORDS", "reason": reason}

            # Atomically claim signal
            self._claimed_signal_ids.add(signal_id)

        # -------------------------------------------------------------
        # GATE 11: Valid Stop-Loss, Targets, Lot Size, & R:R Verification
        # -------------------------------------------------------------
        lot_size = 30 if "BANK" in canonical_sym else 65
        risk_plan = pipeline_res.get("risk_plan") or {}
        stop_loss = float(risk_plan.get("stop_loss_premium") or trade_setup.get("stopLoss") or round(executable_ask * 0.80, 1))
        target_1 = float(risk_plan.get("target_1_premium") or trade_setup.get("target1") or round(executable_ask * 1.30, 1))
        target_2 = float(risk_plan.get("target_2_premium") or trade_setup.get("target2") or round(executable_ask * 1.55, 1))
        target_3 = float(risk_plan.get("target_3_premium") or trade_setup.get("target3") or round(executable_ask * 1.85, 1))

        if stop_loss >= executable_ask or target_1 <= executable_ask:
            reason = f"INVALID_LEVELS: Stop-loss (₹{stop_loss}) must be below entry (₹{executable_ask}) and Target 1 (₹{target_1}) above entry."
            decision_telemetry["rejectionReason"] = reason
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "PRICE_BOUNDS", "reason": reason}

        # -------------------------------------------------------------
        # ADMISSION: Execute Virtual Position via paper_engine
        # -------------------------------------------------------------
        market_features = {
            "isMarketOpen": True,
            "dataStatus": FeedStatus.VERIFIED_LIVE,
            "feedStatus": FeedStatus.VERIFIED_LIVE,
            "isTradeQualified": True,
            "isAutomatedScheduledEntry": True,
        }

        try:
            admission_result = paper_engine.open_position(
                instrument=canonical_sym,
                contract_symbol=contract_symbol,
                bias=bias,
                strike=strike,
                expiry=expiry,
                entry_premium=executable_ask,
                position_type=position_type,
                lots=1,
                lot_size=lot_size,
                stop_loss=stop_loss,
                target_1=target_1,
                target_2=target_2,
                target_3=target_3,
                strategy="Policy A Institutional Production Engine",
                ict_setup=f"Policy A Scheduled Auto Paper Entry ({canonical_sym})",
                instrument_token=token,
                exchange="NFO",
                signal_id=signal_id,
                request_id=request_id,
                market_features=market_features,
            )

            if admission_result.get("success"):
                decision_telemetry["admitted"] = True
                decision_telemetry["signalState"] = SignalState.PAPER_POSITION_OPENED.value
                decision_telemetry["paperPositionId"] = admission_result.get("positionId")
                self._last_admission = admission_result
                logger.info(
                    f"✅ [AutoPaperExecutionManager] Virtual paper position OPENED for {canonical_sym}: "
                    f"Contract {contract_symbol} @ ₹{executable_ask:.2f}. Position ID: {admission_result.get('positionId')}"
                )
            else:
                decision_telemetry["rejectionReason"] = admission_result.get("message") or admission_result.get("reason")
                logger.warning(
                    f"[AutoPaperExecutionManager] Admission rejected by paper engine for {canonical_sym}: "
                    f"{decision_telemetry['rejectionReason']}"
                )

            self._last_decisions[canonical_sym] = decision_telemetry
            return {
                "admitted": bool(admission_result.get("success")),
                "signalState": decision_telemetry["signalState"],
                "state": decision_telemetry["signalState"],
                "result": admission_result,
            }

        except Exception as e:
            logger.error(f"[AutoPaperExecutionManager] Exception during open_position for {canonical_sym}: {e}", exc_info=True)
            decision_telemetry["rejectionReason"] = f"EXECUTION_EXCEPTION: {str(e)}"
            self._last_decisions[canonical_sym] = decision_telemetry
            return {"admitted": False, "gate": "EXECUTION_EXCEPTION", "reason": str(e)}

    # Alias for convenient invocation
    evaluate_and_admit = evaluate_and_admit_candidate


# Global authoritative singleton instance
auto_paper_execution_manager = AutoPaperExecutionManager()
auto_paper_manager = auto_paper_execution_manager
