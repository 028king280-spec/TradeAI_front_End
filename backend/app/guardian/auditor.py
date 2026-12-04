"""Agents 5, 6, 7: Four-Engine Auditor, Trade Forensic Analyst & Smart Exit Advisor."""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from app.data.market_calendar import MarketCalendar

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def _safe_read_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


class EngineAuditorAgent:
    """Agent 5: Independently audits Policy A, Master AI, Research 60, and Next-Session."""

    def __init__(self, data_dir: str = DATA_DIR) -> None:
        self.data_dir = data_dir

    async def audit_all_engines(self) -> Dict[str, Any]:
        scorecards: List[Dict[str, Any]] = []
        raw_context: Dict[str, Any] = {}

        adapters = [
            ("POLICY_A", self._audit_policy_a),
            ("MASTER_AI", self._audit_master_ai),
            ("RESEARCH_60", self._audit_research_60),
            ("NEXT_SESSION", self._audit_next_session),
        ]
        for eng_id, fn in adapters:
            t0 = time.perf_counter()
            try:
                card, ctx = await fn()
                card["latencyMs"] = round((time.perf_counter() - t0) * 1000, 2)
                scorecards.append(card)
                raw_context[eng_id] = ctx
            except Exception as e:
                scorecards.append(
                    {
                        "engineId": eng_id,
                        "health": "ERROR",
                        "evaluationsCompleted": 0,
                        "qualifiedDecisions": 0,
                        "rejectedDecisions": 0,
                        "firstBlockingGate": f"ADAPTER_EXCEPTION: {e}",
                        "dataAvailability": "ERROR",
                        "openCount": 0,
                        "closedCount": 0,
                        "grossPnl": 0.0,
                        "costs": 0.0,
                        "netPnl": 0.0,
                        "unrealizedPnl": 0.0,
                        "cash": 0.0,
                        "equity": 0.0,
                        "drawdownPct": 0.0,
                        "riskUsagePct": 0.0,
                        "winRate": 0.0,
                        "expectancyR": 0.0,
                        "lastScan": None,
                        "latencyMs": round((time.perf_counter() - t0) * 1000, 2),
                        "telemetry": {"error": str(e)},
                        "strengths": [],
                        "weaknesses": [f"Audit adapter failure: {e}"],
                        "priorityImprovements": ["Inspect isolated engine adapter exception."],
                    }
                )
        return {"scorecards": scorecards, "context": raw_context}

    async def _audit_policy_a(self) -> tuple[Dict[str, Any], Dict[str, Any]]:
        records = _safe_read_json(os.path.join(self.data_dir, "paper_trading_records.json"), {})
        closed = list(records.get("closedTrades") or [])
        open_pos = list(records.get("openPositions") or [])
        cash = float(records.get("virtualBalance") or 100000.0)
        starting = float(records.get("startingBalance") or 100000.0)

        gross_pnl = round(sum(float(t.get("grossPnl") or 0.0) for t in closed), 2)
        costs = round(sum(float(t.get("totalCosts") or 0.0) for t in closed), 2)
        net_pnl = round(sum(float(t.get("netPnl") or 0.0) for t in closed), 2)
        unrealized = round(sum(float(p.get("unrealizedPnl") or 0.0) for p in open_pos), 2)
        wins = sum(1 for t in closed if float(t.get("netPnl") or 0.0) > 0)
        win_rate = round((wins / len(closed)) * 100.0, 1) if closed else 0.0

        auto_enabled = False
        last_scan = None
        first_gate = None
        last_decisions = {}
        try:
            from app.options.auto_execution import auto_execution_engine
            st = auto_execution_engine.get_status()
            auto_enabled = bool(st.get("autoPaperTradingEnabled"))
            last_scan = st.get("lastEvaluationTime")
            last_decisions = st.get("lastDecisions") or {}
            for dec in last_decisions.values():
                if not dec.get("isQualified") and dec.get("rejectionReason"):
                    first_gate = dec.get("rejectionReason")
                    break
        except Exception as e:
            first_gate = f"AUTO_EXEC_UNAVAILABLE: {e}"

        cash_reconcile_diff = round((starting + net_pnl) - cash, 2)
        card = {
            "engineId": "POLICY_A",
            "health": "HEALTHY" if abs(cash_reconcile_diff) <= 1.0 else "WARNING",
            "evaluationsCompleted": len(last_decisions),
            "qualifiedDecisions": sum(1 for d in last_decisions.values() if d.get("isQualified")),
            "rejectedDecisions": sum(1 for d in last_decisions.values() if not d.get("isQualified")),
            "firstBlockingGate": first_gate or ("AUTO_PAPER_OFF" if not auto_enabled else "NONE"),
            "dataAvailability": "VERIFIED_READ_ONLY",
            "openCount": len(open_pos),
            "closedCount": len(closed),
            "grossPnl": gross_pnl,
            "costs": costs,
            "netPnl": net_pnl,
            "unrealizedPnl": unrealized,
            "cash": round(cash, 2),
            "equity": round(cash + unrealized, 2),
            "drawdownPct": round(max(0.0, (starting - (cash + unrealized)) / max(1.0, starting) * 100.0), 2),
            "riskUsagePct": round(min(100.0, len(open_pos) * 10.0), 1),
            "winRate": win_rate,
            "expectancyR": round(net_pnl / max(1.0, len(closed) * 1500.0), 2) if closed else 0.0,
            "lastScan": last_scan,
            "telemetry": {
                "autoPaperEnabled": auto_enabled,
                "cashReconciliationDiff": cash_reconcile_diff,
                "lastDecisions": last_decisions,
            },
            "strengths": ["Deterministic confluence + strict capital/cost accounting", "Net profitable historical ledger"],
            "weaknesses": [
                "Auto-Paper switch defaults OFF after backend restart" if not auto_enabled else "Low trade frequency on strict confluence",
            ],
            "priorityImprovements": [
                "Verify cash reconciliation diff (starting + netPnl vs cash)" if abs(cash_reconcile_diff) > 1.0 else "Keep Policy A conservative gates untouched",
            ],
        }
        return card, {"closed": closed, "open": open_pos, "lastDecisions": last_decisions, "cashDiff": cash_reconcile_diff}

    async def _audit_master_ai(self) -> tuple[Dict[str, Any], Dict[str, Any]]:
        state = _safe_read_json(os.path.join(self.data_dir, "master_ai_state.json"), {})
        dataset = _safe_read_json(os.path.join(self.data_dir, "master_ai_dataset.json"), [])
        closed = list(state.get("closedTrades") or [])
        open_pos = list(state.get("openPositions") or [])
        starting = float(state.get("startingBalance") or 100000.0)
        cash = float(state.get("virtualBalance") or starting)

        gross_pnl = round(sum(float(t.get("grossPnl") or 0.0) for t in closed), 2)
        costs = round(sum(float(t.get("totalCosts") or 0.0) for t in closed), 2)
        net_pnl = round(sum(float(t.get("netPnl") or 0.0) for t in closed), 2)
        unrealized = round(sum(float(p.get("unrealizedPnl") or 0.0) for p in open_pos), 2)
        wins = sum(1 for t in closed if float(t.get("netPnl") or 0.0) > 0)
        win_rate = round((wins / len(closed)) * 100.0, 1) if closed else 0.0

        last_evals = state.get("lastEvaluations") or {}
        last_scan = None
        first_gate = None
        for ev in last_evals.values():
            if ev.get("evaluatedAt"):
                last_scan = ev.get("evaluatedAt")
            if not ev.get("qualified") and not first_gate:
                first_gate = ev.get("reason")

        forward_live_samples = sum(
            1
            for r in dataset
            if isinstance(r, dict)
            and not str(r.get("tag", "")).startswith("DAILY-")
            and str(r.get("strategy", "")).startswith("MasterAI")
        )
        hindsight_samples = sum(1 for r in dataset if isinstance(r, dict) and str(r.get("tag", "")).startswith("DAILY-"))
        seed_template_samples = len(dataset) - forward_live_samples - hindsight_samples

        card = {
            "engineId": "MASTER_AI",
            "health": "HEALTHY" if state.get("enabled", True) else "PAUSED",
            "evaluationsCompleted": len(last_evals),
            "qualifiedDecisions": sum(1 for ev in last_evals.values() if ev.get("qualified")),
            "rejectedDecisions": sum(1 for ev in last_evals.values() if not ev.get("qualified")),
            "firstBlockingGate": first_gate or "NONE",
            "dataAvailability": "VERIFIED_READ_ONLY",
            "openCount": len(open_pos),
            "closedCount": len(closed),
            "grossPnl": gross_pnl,
            "costs": costs,
            "netPnl": net_pnl,
            "unrealizedPnl": unrealized,
            "cash": round(cash, 2),
            "equity": round(cash + unrealized, 2),
            "drawdownPct": round(max(0.0, (starting - (cash + unrealized)) / max(1.0, starting) * 100.0), 2),
            "riskUsagePct": round(min(100.0, len(open_pos) * 5.0), 1),
            "winRate": win_rate,
            "expectancyR": round(net_pnl / max(1.0, len(closed) * 2000.0), 2) if closed else 0.0,
            "lastScan": last_scan,
            "telemetry": {
                "adaptiveThreshold": state.get("adaptiveThreshold"),
                "adaptiveSlPct": state.get("adaptiveSlPct"),
                "datasetTotalSamples": len(dataset),
                "forwardLiveSamples": forward_live_samples,
                "hindsightReplaySamples": hindsight_samples,
                "seedTemplateSamples": seed_template_samples,
                "mlPromotionEligible": forward_live_samples >= 500,
                "lastEvaluations": last_evals,
            },
            "strengths": ["Active forward paper sampling", "Smart Hold-vs-Leave profit-lock ladder & VWAP/ADX fixes"],
            "weaknesses": [
                f"Forward matured samples ({forward_live_samples}/500) below promotion gate",
                f"Negative cumulative expectancy ({net_pnl:+.2f})",
            ],
            "priorityImprovements": [
                "Accumulate >= 500 genuinely independent forward samples before promoting ML weights",
                "Evaluate PE vs CE regime asymmetry via Guardian Trade Autopsy",
            ],
        }
        return card, {"closed": closed, "open": open_pos, "lastEvaluations": last_evals, "dataset": dataset}

    async def _audit_research_60(self) -> tuple[Dict[str, Any], Dict[str, Any]]:
        evals: List[Dict[str, Any]] = []
        paper: Dict[str, Any] = {}
        try:
            from app.quant.research_paper_store import research_paper_store
            evals = list(research_paper_store.get_recent_evaluations(limit=20) or [])
            paper = dict(research_paper_store.get_paper_summary() or {})
        except Exception:
            pass

        trades = list(paper.get("trades") or [])
        open_trades = [t for t in trades if str(t.get("status", "")).upper() == "OPEN"]
        closed_trades = [t for t in trades if str(t.get("status", "")).upper() == "CLOSED"]
        net_pnl = round(sum(float(t.get("netPnl") or 0.0) for t in closed_trades), 2)
        wins = sum(1 for t in closed_trades if float(t.get("netPnl") or 0.0) > 0)
        win_rate = round((wins / len(closed_trades)) * 100.0, 1) if closed_trades else 0.0

        first_gate = None
        last_scan = None
        if evals:
            last_scan = evals[0].get("timestamp")
            for ev in evals:
                if not ev.get("qualified") and ev.get("reasons"):
                    first_gate = str(ev["reasons"][0])
                    break

        card = {
            "engineId": "RESEARCH_60",
            "health": "HEALTHY" if evals else "IDLE",
            "evaluationsCompleted": len(evals),
            "qualifiedDecisions": sum(1 for e in evals if e.get("qualified")),
            "rejectedDecisions": sum(1 for e in evals if not e.get("qualified")),
            "firstBlockingGate": first_gate or "NONE",
            "dataAvailability": "RESEARCH_SEPARATED",
            "openCount": len(open_trades),
            "closedCount": len(closed_trades),
            "grossPnl": net_pnl,
            "costs": 0.0,
            "netPnl": net_pnl,
            "unrealizedPnl": 0.0,
            "cash": 100000.0,
            "equity": round(100000.0 + net_pnl, 2),
            "drawdownPct": 0.0,
            "riskUsagePct": 0.0,
            "winRate": win_rate,
            "expectancyR": 0.0,
            "lastScan": last_scan,
            "telemetry": {"mode": "RESEARCH_ONLY_SEPARATED", "latestEvaluations": evals[:4]},
            "strengths": ["Strict 12-stage confluence & sideways lock"],
            "weaknesses": ["1M_CONSOLIDATING LTF trigger often blocks 60+ HTF setups"],
            "priorityImprovements": ["Keep research outcomes strictly separate from paper ledger"],
        }
        return card, {"evals": evals, "latest": evals[0] if evals else None}

    async def _audit_next_session(self) -> tuple[Dict[str, Any], Dict[str, Any]]:
        from app.data.instrument_master import get_instrument_master

        master = get_instrument_master()
        nifty_exp = master.get_expiries("NIFTY")
        bn_exp = master.get_expiries("BANKNIFTY")
        recs: Dict[str, Any] = {}
        try:
            from app.options.next_session_service import get_next_session_recommendation
            for sym in ("NIFTY", "BANKNIFTY"):
                try:
                    recs[sym] = await get_next_session_recommendation(sym)
                except Exception as e:
                    recs[sym] = {"symbol": sym, "decision": "ERROR", "reasonsForNoTrade": [str(e)]}
        except Exception:
            pass

        first_gate = None
        qual_cnt = 0
        rej_cnt = 0
        for r in recs.values():
            if r.get("hasQualifiedRecommendation"):
                qual_cnt += 1
            else:
                rej_cnt += 1
                if not first_gate and r.get("reasonsForNoTrade"):
                    first_gate = str(r["reasonsForNoTrade"][0])

        card = {
            "engineId": "NEXT_SESSION",
            "health": "HEALTHY" if (nifty_exp and bn_exp) else "WARNING",
            "evaluationsCompleted": len(recs),
            "qualifiedDecisions": qual_cnt,
            "rejectedDecisions": rej_cnt,
            "firstBlockingGate": first_gate or "NONE",
            "dataAvailability": "INSTRUMENT_MASTER_VERIFIED" if nifty_exp else "MISSING_EXPIRY",
            "openCount": 0,
            "closedCount": 0,
            "grossPnl": 0.0,
            "costs": 0.0,
            "netPnl": 0.0,
            "unrealizedPnl": 0.0,
            "cash": 0.0,
            "equity": 0.0,
            "drawdownPct": 0.0,
            "riskUsagePct": 0.0,
            "winRate": 0.0,
            "expectancyR": 0.0,
            "lastScan": MarketCalendar.format_ist_timestamp(),
            "telemetry": {
                "niftyExpiriesCount": len(nifty_exp),
                "bankniftyExpiriesCount": len(bn_exp),
                "recommendations": {
                    k: {
                        "stage": v.get("stage"),
                        "decision": v.get("decision"),
                        "contractStatus": v.get("contractStatus"),
                        "contractSymbol": (v.get("recommendation") or {}).get("contractSymbol"),
                    }
                    for k, v in recs.items()
                },
            },
            "strengths": ["Clear Stage 1 preliminary vs Stage 2 live opening-candle separation"],
            "weaknesses": ["Exact-strike lookup can report CONTRACT_UNAVAILABLE when monthly 500-step chain is active"],
            "priorityImprovements": ["Log CONTRACT_UNAVAILABLE strike gaps for Architect review"],
        }
        return card, {"recs": recs}


class TradeForensicAgent:
    """Agent 6: Generates Trade Autopsy Reports for completed trades without conflating correlation with causation."""

    def analyze_trade(self, engine_id: str, trade: Dict[str, Any]) -> Dict[str, Any]:
        entry = float(trade.get("entryPrice") or 0.0)
        exit_p = float(trade.get("exitPrice") or entry)
        mfe = float(trade.get("mfePrice") or max(entry, exit_p))
        mae = float(trade.get("maePrice") or min(entry, exit_p))
        net_pnl = float(trade.get("netPnl") or 0.0)
        gross_pnl = float(trade.get("grossPnl") or (exit_p - entry) * int(trade.get("quantity") or 1))
        mfe_pct = round(((mfe - entry) / max(1.0, entry)) * 100.0, 2) if entry > 0 else 0.0
        mae_pct = round(((mae - entry) / max(1.0, entry)) * 100.0, 2) if entry > 0 else 0.0

        regime = str(trade.get("regime") or "UNKNOWN")
        exit_reason = str(trade.get("exitReason") or "UNKNOWN")
        bias = str(trade.get("bias") or trade.get("optionType") or "")
        mom = trade.get("momentumScore")
        score = trade.get("masterAiScore") or trade.get("confluenceScore")

        supporting: List[str] = []
        contradictory: List[str] = []
        hypotheses: List[str] = []

        if net_pnl > 0:
            outcome = "WIN"
            hypotheses.append(f"Favorable option move (+{mfe_pct:.1f}% MFE) in {regime} captured via {exit_reason}.")
            if mfe_pct >= 5.0:
                supporting.append(f"Strong MFE +{mfe_pct:.1f}% confirms directional follow-through.")
            if score is not None:
                supporting.append(f"Setup qualification score was {score}.")
            mistake_cat = "NONE"
            suggestion = "Preserve entry/trailing pattern; gather additional forward samples."
        else:
            outcome = "LOSS"
            if mfe_pct >= 4.0:
                hypotheses.append(
                    f"Trade moved +{mfe_pct:.1f}% in favor before reversing to {exit_reason} (profit giveback)."
                )
                supporting.append(f"MFE reached +{mfe_pct:.1f}%, showing initial directional thesis had partial validity.")
                contradictory.append("Exit rules failed to lock peak gain prior to reversal.")
                mistake_cat = "UNPROTECTED_MFE_GIVEBACK"
                suggestion = "Study earlier profit-lock / structure-weakening exit via Smart Exit Advisor."
            elif "SIDEWAYS" in regime.upper():
                hypotheses.append(f"Sideways/choppy regime ({regime}) caused option premium decay or whipsaw.")
                supporting.append(f"MAE reached {mae_pct:.1f}% in {regime}.")
                mistake_cat = "SIDEWAYS_CHOP_ENTRY"
                suggestion = "Compare ADX & breadth confirmation in sideways regimes."
            elif exit_reason == "STOP_LOSS_HIT":
                hypotheses.append("Valid stop-loss execution after adverse directional move; not necessarily an engine defect.")
                supporting.append(f"Stop-loss protected capital at {mae_pct:.1f}% MAE.")
                mistake_cat = "NORMAL_VALID_STOP_OUT"
                suggestion = "Check whether underlying reversed or theta/IV compressed option."
            else:
                hypotheses.append(f"Adverse or stagnant drift until {exit_reason} (MFE {mfe_pct:+.1f}%, MAE {mae_pct:+.1f}%).")
                supporting.append(f"Closed via {exit_reason} at net PnL Rs.{net_pnl:+.2f}.")
                mistake_cat = "STAGNANT_EOD_BLEED" if "EOD" in exit_reason else "ADVERSE_DIRECTIONAL_THESIS"
                suggestion = "Evaluate time-decay exit and trend-flip rules in isolated research."

        if mom is not None:
            supporting.append(f"Entry momentum score={mom}.")

        return {
            "tradeId": str(trade.get("id") or trade.get("tradeId") or "UNKNOWN"),
            "engineId": engine_id,
            "symbol": str(trade.get("symbol") or "UNKNOWN"),
            "contractSymbol": trade.get("contractSymbol"),
            "setupStrategy": f"{engine_id}_{bias or 'OPT'}",
            "regime": regime,
            "grossPnl": round(gross_pnl, 2),
            "netPnl": round(net_pnl, 2),
            "mfePct": mfe_pct,
            "maePct": mae_pct,
            "exitReason": exit_reason,
            "outcomeType": outcome,
            "primaryHypotheses": hypotheses,
            "supportingEvidence": supporting,
            "contradictoryEvidence": contradictory,
            "uncertainty": "MODERATE (spot vs option repricing attribution requires tick-level IV series)",
            "repeatingMistakeCategory": mistake_cat,
            "suggestedImprovement": suggestion,
        }


class SmartExitAdvisorAgent:
    """Agent 7: Comparative T1/T2/T3 research advisor (research-only; preserves active stops)."""

    def evaluate_closed_trade(self, engine_id: str, trade: Dict[str, Any]) -> Dict[str, Any]:
        entry = float(trade.get("entryPrice") or 0.0)
        exit_p = float(trade.get("exitPrice") or entry)
        mfe = float(trade.get("mfePrice") or max(entry, exit_p))
        t1 = float(trade.get("target1") or (entry * 1.12 if entry > 0 else 0.0))
        qty = int(trade.get("quantity") or 1)
        lot_size = int(trade.get("lotSize") or qty or 1)
        lots = max(1, qty // max(1, lot_size))
        actual_pnl = float(trade.get("netPnl") or 0.0)

        if entry <= 0:
            return {
                "tradeId": str(trade.get("id") or "UNKNOWN"),
                "engineId": engine_id,
                "symbol": str(trade.get("symbol") or "UNKNOWN"),
                "decision": "DATA_INSUFFICIENT",
                "lots": lots,
                "entryPrice": entry,
                "t1Price": t1,
                "mfePrice": mfe,
                "actualExitPrice": exit_p,
                "t1Pnl": None,
                "holdT2Pnl": None,
                "actualPnl": actual_pnl,
                "givebackPct": 0.0,
                "rationale": "Missing valid entryPrice for T1/T2/T3 exit simulation.",
            }

        mfe_pct = ((mfe - entry) / entry) * 100.0
        exit_pct = ((exit_p - entry) / entry) * 100.0
        giveback_pct = round(max(0.0, mfe_pct - exit_pct), 2)

        t1_pnl = round((t1 - entry) * qty, 2) if mfe >= t1 else None
        t2_est = float(trade.get("target2") or entry * 1.22)
        hold_t2_pnl = round((t2_est - entry) * qty, 2) if mfe >= t2_est else None

        if mfe >= t2_est:
            decision = "PROTECT_AND_HOLD_T2"
            rationale = f"HYPOTHETICAL_MFE_BOUND: MFE ({mfe:.2f}) reached T2 ({t2_est:.2f}); post-exit tick quotes unavailable for live T3 confirmation."
        elif mfe >= t1:
            decision = "PARTIAL_EXIT_WHEN_WHOLE_LOTS_AVAILABLE" if lots >= 2 else "EXIT_T1"
            rationale = (
                f"HYPOTHETICAL_MFE_BOUND: Multi-lot ({lots} lots) reached T1 ({t1:.2f}); post-exit tick quotes unavailable."
            )
        elif mfe_pct >= 6.0 and exit_pct < 2.0:
            decision = "EXIT_DUE_TO_WEAKENING_STRUCTURE"
            rationale = f"Reached +{mfe_pct:.1f}% MFE before giving back {giveback_pct:.1f}%; profit-lock exit advised."
        else:
            decision = "EXIT_T1" if actual_pnl > 0 else "DATA_INSUFFICIENT"
            rationale = f"MFE +{mfe_pct:.1f}% remained below T1 ({t1:.2f}); actual exit {exit_pct:+.1f}%."

        return {
            "tradeId": str(trade.get("id") or "UNKNOWN"),
            "engineId": engine_id,
            "symbol": str(trade.get("symbol") or "UNKNOWN"),
            "decision": decision,
            "lots": lots,
            "entryPrice": round(entry, 2),
            "t1Price": round(t1, 2),
            "mfePrice": round(mfe, 2),
            "actualExitPrice": round(exit_p, 2),
            "t1Pnl": t1_pnl,
            "holdT2Pnl": hold_t2_pnl,
            "actualPnl": round(actual_pnl, 2),
            "givebackPct": giveback_pct,
            "rationale": rationale,
        }
