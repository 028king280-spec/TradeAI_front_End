"""Agent 2 (Market Intelligence AI) & Agent 3 (NIFTY 50 / BANKNIFTY Constituent Impact AI)."""
from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from app.core.cache import CacheService
from app.data.market_calendar import MarketCalendar
from app.data.providers.factory import get_market_data_provider
from app.services.index_stock_focus import SOURCES, parse_members, valid_quote

NSE_INDEX_API = {
    "NIFTY50": "https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%2050",
    "BANKNIFTY": "https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%20BANK",
}


def compute_constituent_attribution(
    index_name: str,
    members: List[Dict[str, Any]],
    quotes: Dict[str, Any],
    weights_by_symbol: Optional[Dict[str, float]],
    weight_provenance: str,
    ref_index_level: Optional[float],
    observed_index_change_pct: Optional[float],
    now_utc: datetime,
    session_date: Any,
) -> Dict[str, Any]:
    """Computes signed constituent index contribution using real weights and verified quotes only."""
    items: List[Dict[str, Any]] = []
    weights_map = weights_by_symbol or {}
    has_weights = bool(weights_map)

    for m in members:
        sym = m["symbol"]
        vq = valid_quote(quotes.get(sym), now_utc, session_date)
        w_pct = weights_map.get(sym)
        w_frac = (float(w_pct) / 100.0) if (w_pct is not None and float(w_pct) > 0) else None

        est_pct_pts = None
        est_idx_pts = None
        if vq is not None and w_frac is not None:
            ret_pct = float(vq["changePercent"])
            est_pct_pts = round(ret_pct * w_frac, 5)
            if ref_index_level and ref_index_level > 0:
                est_idx_pts = round(ref_index_level * (ret_pct / 100.0) * w_frac, 3)

        items.append(
            {
                "symbol": sym,
                "companyName": m.get("companyName"),
                "sector": m.get("sector") or "UNCLASSIFIED",
                "isin": m.get("isin"),
                "weightPct": round(float(w_pct), 4) if w_pct is not None else None,
                "currentPrice": vq["currentPrice"] if vq else None,
                "changePercent": vq["changePercent"] if vq else None,
                "quoteTimestamp": vq["sourceTimestamp"] if vq else None,
                "source": vq["source"] if vq else None,
                "dataStatus": vq["dataStatus"] if vq else "DATA_UNAVAILABLE",
                "estimatedPctPts": est_pct_pts,
                "estimatedIndexPts": est_idx_pts,
                "available": vq is not None,
            }
        )

    avail_items = [x for x in items if x["available"]]
    weighted_items = [x for x in avail_items if x["estimatedPctPts"] is not None]

    advancing = sum(1 for x in avail_items if x["changePercent"] > 0)
    declining = sum(1 for x in avail_items if x["changePercent"] < 0)
    unchanged = sum(1 for x in avail_items if x["changePercent"] == 0)

    breadth = {
        "totalMembers": len(members),
        "quotedMembers": len(avail_items),
        "weightedMembers": len(weighted_items),
        "advancing": advancing,
        "declining": declining,
        "unchanged": unchanged,
        "adRatio": round(advancing / max(1, declining), 2) if avail_items else None,
    }

    if len(weighted_items) == len(members) and len(members) > 0:
        coverage_status = "FULL_ATTRIBUTION"
    elif weighted_items or avail_items:
        coverage_status = "PARTIAL_ATTRIBUTION"
    else:
        coverage_status = "DATA_UNAVAILABLE"

    pos_sorted = sorted([x for x in weighted_items if x["estimatedPctPts"] > 0], key=lambda x: -x["estimatedPctPts"])
    neg_sorted = sorted([x for x in weighted_items if x["estimatedPctPts"] < 0], key=lambda x: x["estimatedPctPts"])

    total_pos_pct = round(sum(x["estimatedPctPts"] for x in pos_sorted), 4) if weighted_items else None
    total_neg_pct = round(sum(x["estimatedPctPts"] for x in neg_sorted), 4) if weighted_items else None
    modeled_net_pct = round((total_pos_pct or 0.0) + (total_neg_pct or 0.0), 4) if weighted_items else None
    modeled_net_pts = (
        round(sum(x["estimatedIndexPts"] for x in weighted_items if x["estimatedIndexPts"] is not None), 2)
        if (weighted_items and ref_index_level)
        else None
    )
    residual_pct = (
        round(float(observed_index_change_pct) - modeled_net_pct, 4)
        if (observed_index_change_pct is not None and modeled_net_pct is not None)
        else None
    )

    sector_map: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"sector": "", "members": 0, "avgChangePct": 0.0, "estPctPts": 0.0, "estIndexPts": 0.0})
    for x in avail_items:
        sec = x["sector"]
        sector_map[sec]["sector"] = sec
        sector_map[sec]["members"] += 1
        sector_map[sec]["avgChangePct"] += float(x["changePercent"])
        if x["estimatedPctPts"] is not None:
            sector_map[sec]["estPctPts"] += float(x["estimatedPctPts"])
        if x["estimatedIndexPts"] is not None:
            sector_map[sec]["estIndexPts"] += float(x["estimatedIndexPts"])

    sector_list = []
    for sec, d in sector_map.items():
        cnt = max(1, d["members"])
        sector_list.append(
            {
                "sector": sec,
                "members": d["members"],
                "avgChangePct": round(d["avgChangePct"] / cnt, 3),
                "estimatedPctPts": round(d["estPctPts"], 4) if has_weights else None,
                "estimatedIndexPts": round(d["estIndexPts"], 2) if (has_weights and ref_index_level) else None,
            }
        )
    sector_list.sort(key=lambda s: abs(s["estimatedPctPts"] if s["estimatedPctPts"] is not None else s["avgChangePct"]), reverse=True)

    # Heavyweight alerts
    alerts: List[Dict[str, Any]] = []
    if neg_sorted and abs(neg_sorted[0]["estimatedPctPts"]) >= 0.08:
        top_n = neg_sorted[0]
        alerts.append(
            {
                "headline": f"{index_name} — NEGATIVE CONTRIBUTION ALERT",
                "topContributor": top_n["symbol"],
                "estimatedPctPts": top_n["estimatedPctPts"],
                "estimatedIndexPts": top_n["estimatedIndexPts"],
                "indexDirection": f"{observed_index_change_pct:+.2f}%" if observed_index_change_pct is not None else "UNAVAILABLE",
                "breadth": f"{advancing} ADV / {declining} DEC",
                "confidence": "HIGH" if coverage_status == "FULL_ATTRIBUTION" else "PARTIAL_EVIDENCE",
                "missingEvidence": None if coverage_status == "FULL_ATTRIBUTION" else f"Coverage={coverage_status}, weights={weight_provenance}",
            }
        )
    if observed_index_change_pct is not None and observed_index_change_pct > 0.2 and declining > advancing * 1.4 and avail_items:
        alerts.append(
            {
                "headline": f"{index_name} — HIGH INDEX PRICE DESPITE WEAK BREADTH",
                "topContributor": pos_sorted[0]["symbol"] if pos_sorted else "HEAVYWEIGHT_CONCENTRATION",
                "breadth": f"{advancing} ADV / {declining} DEC",
                "confidence": "EVIDENCE_BASED",
                "missingEvidence": None if has_weights else "Official constituent weights unavailable",
            }
        )

    # Concentration (Top 3 absolute share)
    top3_abs = sum(abs(x["estimatedPctPts"]) for x in sorted(weighted_items, key=lambda r: -abs(r["estimatedPctPts"]))[:3])
    total_abs = sum(abs(x["estimatedPctPts"]) for x in weighted_items)
    concentration_pct = round((top3_abs / total_abs) * 100.0, 1) if total_abs > 0 else None

    return {
        "indexName": index_name,
        "attributionMode": "ESTIMATED_MODELED_ATTRIBUTION",
        "coverageStatus": coverage_status,
        "weightProvenance": weight_provenance if has_weights else "OFFICIAL_WEIGHTS_UNAVAILABLE",
        "observedIndexLevel": ref_index_level,
        "observedIndexChangePct": observed_index_change_pct,
        "totalPositivePct": total_pos_pct,
        "totalNegativePct": total_neg_pct,
        "modeledNetPct": modeled_net_pct,
        "modeledNetPoints": modeled_net_pts,
        "residualPct": residual_pct,
        "top3ConcentrationPct": concentration_pct,
        "breadth": breadth,
        "topPositive": pos_sorted[:10],
        "topNegative": neg_sorted[:10],
        "sectorContribution": sector_list,
        "alerts": alerts,
        "items": items,
        "crossEngineConflicts": [],
    }


def detect_cross_engine_conflicts(
    attribution: Dict[str, Any],
    master_eval: Optional[Dict[str, Any]],
    policy_decision: Optional[Dict[str, Any]],
    research_eval: Optional[Dict[str, Any]],
    next_session_rec: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Reports cross-engine vs breadth/heavyweight disagreements without overriding any engine."""
    conflicts: List[Dict[str, Any]] = []
    modeled = attribution.get("modeledNetPct")
    breadth = attribution.get("breadth") or {}
    adv = int(breadth.get("advancing") or 0)
    dec = int(breadth.get("declining") or 0)

    if master_eval:
        act = str(master_eval.get("action") or "")
        if "BUY CE" in act and modeled is not None and modeled < -0.15:
            conflicts.append(
                {
                    "engine": "MASTER_AI",
                    "type": "BULLISH_VS_NEGATIVE_HEAVYWEIGHTS",
                    "detail": f"Master AI is {act}, but modeled heavyweight contribution is {modeled:+.3f}%.",
                    "overrideApplied": False,
                }
            )
    if policy_decision:
        act = str(policy_decision.get("action") or "")
        if "PE" in act and adv > dec * 1.5 and adv + dec >= 10:
            conflicts.append(
                {
                    "engine": "POLICY_A",
                    "type": "BEARISH_VS_IMPROVING_BREADTH",
                    "detail": f"Policy A signals {act} while breadth is positive ({adv} ADV / {dec} DEC).",
                    "overrideApplied": False,
                }
            )
    if research_eval and research_eval.get("qualified") and dec > adv * 1.5 and adv + dec >= 10:
        conflicts.append(
            {
                "engine": "RESEARCH_60",
                "type": "BREAKOUT_WITH_POOR_BREADTH",
                "detail": f"Research 60 qualified setup while breadth is weak ({adv} ADV / {dec} DEC).",
                "overrideApplied": False,
            }
        )
    if next_session_rec and next_session_rec.get("hasQualifiedRecommendation"):
        ns_dec = str(next_session_rec.get("decision") or "")
        if "BUY CE" in ns_dec and modeled is not None and modeled < -0.15:
            conflicts.append(
                {
                    "engine": "NEXT_SESSION",
                    "type": "OUTLOOK_CONFLICTS_WITH_CLOSING_WEIGHTS",
                    "detail": f"Next-Session {ns_dec} conflicts with negative constituent attribution ({modeled:+.3f}%).",
                    "overrideApplied": False,
                }
            )
    return conflicts


class ConstituentImpactAgent:
    """Agent 3: Monitors NIFTY 50 & BANKNIFTY constituents with real provenance."""

    async def _fetch_official_weights(self, index_name: str) -> tuple[Dict[str, float], str]:
        """Attempts official NSE index constituent free-float weight retrieval; never fabricates weights."""
        url = NSE_INDEX_API.get(index_name)
        if not url:
            return {}, "UNSUPPORTED_INDEX"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json,text/plain,*/*",
            "Referer": "https://www.nseindia.com/",
        }
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                await client.get("https://www.nseindia.com/", headers=headers)
                resp = await client.get(url, headers=headers)
                if resp.status_code == 200:
                    data = resp.json().get("data") or []
                    weights: Dict[str, float] = {}
                    for row in data:
                        sym = str(row.get("symbol") or "").strip()
                        ffmc = row.get("ffmc")
                        if sym and sym not in ("NIFTY 50", "NIFTY BANK") and ffmc is not None:
                            try:
                                val = float(ffmc)
                                if val > 0:
                                    weights[sym] = val
                            except (TypeError, ValueError):
                                pass
                    total_ffmc = sum(weights.values())
                    if total_ffmc > 0 and len(weights) >= 10:
                        pct_weights = {k: round((v / total_ffmc) * 100.0, 4) for k, v in weights.items()}
                        return pct_weights, f"NSE_OFFICIAL_FFMC ({len(pct_weights)} members)"
        except Exception:
            pass
        return {}, "OFFICIAL_WEIGHTS_UNAVAILABLE"

    async def analyze_index(
        self,
        index_name: str,
        engine_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if index_name not in SOURCES:
            raise ValueError(f"Unsupported index for constituent analysis: {index_name}")

        now_utc = datetime.now(timezone.utc)
        session = MarketCalendar.get_current_trading_session() or MarketCalendar.get_previous_trading_sessions(1)[0]
        provider = get_market_data_provider()

        # 1. Official membership list
        members: List[Dict[str, Any]] = []
        try:
            cache_key = f"guardian-members:{index_name}:{now_utc.date()}"
            cached = await CacheService.get(cache_key)
            if cached:
                members = cached
            else:
                async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
                    resp = await client.get(SOURCES[index_name])
                    resp.raise_for_status()
                    members = parse_members(resp.text, index_name)
                await CacheService.set(cache_key, members, ttl_seconds=3600)
        except Exception:
            return {
                "indexName": index_name,
                "coverageStatus": "DATA_UNAVAILABLE",
                "weightProvenance": "OFFICIAL_MEMBERSHIP_UNAVAILABLE",
                "observedIndexLevel": None,
                "observedIndexChangePct": None,
                "breadth": {"totalMembers": 0, "quotedMembers": 0, "weightedMembers": 0, "advancing": 0, "declining": 0, "unchanged": 0},
                "topPositive": [],
                "topNegative": [],
                "sectorContribution": [],
                "alerts": [],
                "crossEngineConflicts": [],
                "items": [],
            }

        # 2. Official weights (never fabricated)
        weights_map, weight_prov = await self._fetch_official_weights(index_name)

        # 3. Reference index quote
        idx_sym = "NIFTY 50" if index_name == "NIFTY50" else "BANK NIFTY"
        ref_level = None
        obs_chg = None
        try:
            idx_q = await asyncio.wait_for(provider.get_quote(idx_sym), timeout=5.0)
            if isinstance(idx_q, dict) and float(idx_q.get("currentPrice") or 0) > 0:
                ref_level = float(idx_q["currentPrice"])
                obs_chg = float(idx_q.get("changePercent") or 0.0)
        except Exception:
            pass

        # 4. Constituent quotes (cache-first, bounded concurrency)
        sem = asyncio.Semaphore(4)

        async def _q(sym: str):
            cq = await CacheService.get(f"live_quote:{sym}")
            if cq:
                return sym, cq
            async with sem:
                try:
                    return sym, await asyncio.wait_for(provider.get_quote(sym), timeout=4.0)
                except Exception:
                    return sym, None

        tasks = [asyncio.create_task(_q(m["symbol"])) for m in members]
        quotes: Dict[str, Any] = {}
        try:
            done, _ = await asyncio.wait(tasks, timeout=12.0)
            for t in done:
                try:
                    s, v = t.result()
                    quotes[s] = v
                except Exception:
                    pass
        finally:
            for t in tasks:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        attribution = compute_constituent_attribution(
            index_name=index_name,
            members=members,
            quotes=quotes,
            weights_by_symbol=weights_map,
            weight_provenance=weight_prov,
            ref_index_level=ref_level,
            observed_index_change_pct=obs_chg,
            now_utc=now_utc,
            session_date=session,
        )
        ctx = engine_context or {}
        attribution["crossEngineConflicts"] = detect_cross_engine_conflicts(
            attribution=attribution,
            master_eval=ctx.get("masterEval"),
            policy_decision=ctx.get("policyDecision"),
            research_eval=ctx.get("researchEval"),
            next_session_rec=ctx.get("nextSessionRec"),
        )
        return attribution


class MarketIntelligenceAgent:
    """Agent 2: Synthesizes index price, breadth, volatility, and attribution cause classification."""

    def classify_move(
        self,
        index_name: str,
        attribution: Dict[str, Any],
        master_eval: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        obs_chg = attribution.get("observedIndexChangePct")
        breadth = attribution.get("breadth") or {}
        adv = int(breadth.get("advancing") or 0)
        dec = int(breadth.get("declining") or 0)
        conc = attribution.get("top3ConcentrationPct")
        regime = (master_eval or {}).get("regime") or "UNKNOWN"

        cause = "UNEXPLAINED_OR_INSUFFICIENT_EVIDENCE"
        evidence: List[str] = []

        if obs_chg is not None and (adv + dec) >= 8:
            if abs(obs_chg) >= 0.4 and ((obs_chg > 0 and adv >= dec * 1.6) or (obs_chg < 0 and dec >= adv * 1.6)):
                cause = "BROAD_MARKET_PARTICIPATION"
                evidence.append(f"Index {obs_chg:+.2f}% aligns with broad advance/decline ({adv} ADV / {dec} DEC).")
            elif conc is not None and conc >= 55.0:
                cause = "CONCENTRATED_IN_HEAVYWEIGHTS"
                evidence.append(f"Top 3 constituents account for {conc}% of modeled attribution.")
            elif "TRENDING" in str(regime).upper():
                cause = "MOMENTUM_DRIVEN"
                evidence.append(f"Index regime classified as {regime}.")
            elif attribution.get("sectorContribution"):
                top_sec = attribution["sectorContribution"][0]
                cause = "SECTOR_DRIVEN"
                evidence.append(f"Lead sector: {top_sec['sector']} (avg {top_sec['avgChangePct']:+.2f}%).")

        return {
            "indexName": index_name,
            "observedChangePct": obs_chg,
            "regime": regime,
            "causeClassification": cause,
            "supportingEvidence": evidence,
            "coverageStatus": attribution.get("coverageStatus"),
            "timestamp": MarketCalendar.format_ist_timestamp(),
        }
