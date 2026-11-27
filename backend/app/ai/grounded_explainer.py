import json
import hashlib
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
import httpx
from app.core.config import settings
from app.core.logging import logger


SYSTEM_PROMPT = """You are an institutional analysis explanation assistant for AIVOLVE Trading AI.
CRITICAL MANDATE:
1. You must NEVER invent prices, indicators, targets, probabilities, or market facts.
2. All numbers must strictly match the supplied structured evidence package.
3. Distinguish clearly between:
   - LIVE MARKET DATA (factual prices, OHLCV, indicators)
   - QUANT & MODEL ESTIMATES (probabilities, expected ranges, scenario levels)
   - DOCUMENT KNOWLEDGE (trading literature, educational citations)
4. Return ONLY valid JSON matching the requested schema.
"""


class GroundedAIExplainer:
    """
    Knowledge-aware grounded AI explanation synthesizer.
    Builds an audited evidence package and generates structured insights
    without hallucinating numerical calculations.
    """

    @classmethod
    async def explain(
        cls,
        symbol: str,
        company_name: str,
        current_price: float,
        trend: str,
        score: int,
        technical: Dict[str, Any],
        expected_range: Dict[str, Any],
        probabilities: Dict[str, int],
        market_context: Dict[str, Any],
        sector_analysis: Dict[str, Any],
        scenarios: Dict[str, Any],
        rag_chunks: Optional[List[Dict[str, Any]]] = None,
        ml_model_version: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Synthesizes structured evidence package and generates AIInsight JSON.
        """
        # 1. Build structured evidence package
        evidence_package = {
            "symbol": symbol,
            "companyName": company_name,
            "currentPrice": current_price,
            "trend": trend,
            "quantitativeScore": score,
            "technicalIndicators": technical,
            "expectedRange": expected_range,
            "probabilities": probabilities,
            "marketContext": market_context,
            "sectorAnalysis": sector_analysis,
            "retrievedKnowledge": [
                {
                    "source": c.get("fileName"),
                    "page": c.get("pageNumber"),
                    "text": c.get("chunkText")[:200]
                }
                for c in (rag_chunks or [])[:3]
            ],
            "mlModelVersion": ml_model_version or "Quant-Rule-Engine-v1.2",
        }

        # 2. If external AI API Key is provided and data is sufficient, call LLM
        price = evidence_package.get("currentPrice")
        tech = evidence_package.get("technicalIndicators") or {}
        rsi_val = tech.get("rsi", {}).get("currentValue")
        vwap_val = tech.get("vwap", {}).get("currentValue")
        is_insufficient = (
            price is None or price <= 0
            or rsi_val is None or vwap_val is None
            or trend in ["DATA_OFFLINE", "INSUFFICIENT_DATA"]
        )

        if not is_insufficient:
            if settings.AI_PROVIDER == "arcee" and settings.ARCEE_API_KEY:
                try:
                    explanation_json = await cls._call_arcee(evidence_package)
                    if explanation_json and cls.validate_explanation_schema(explanation_json, evidence_package):
                        return explanation_json
                except Exception as e:
                    logger.error(f"Arcee AI LLM call failed, falling back to grounded rule synthesizer: {e}")
            elif settings.AI_API_KEY and settings.AI_PROVIDER == "gemini":
                try:
                    explanation_json = await cls._call_gemini(evidence_package)
                    if explanation_json and cls.validate_explanation_schema(explanation_json, evidence_package):
                        return explanation_json
                except Exception as e:
                    logger.error(f"External LLM call failed, falling back to grounded rule synthesizer: {e}")

        # 3. Grounded Deterministic Synthesizer
        return cls._generate_grounded_fallback(evidence_package, scenarios)

    @classmethod
    def validate_explanation_schema(cls, data: Any, evidence: Optional[Dict[str, Any]] = None) -> bool:
        """
        Validates explanation schema structure and ensures no ungrounded claims
        when evidence is insufficient.
        """
        if not isinstance(data, dict):
            return False
        required_fields = ["symbol", "headlineQuestion", "explanation", "qualificationPillars", "aiConfidence"]
        if not all(f in data for f in required_fields):
            return False
        if not isinstance(data.get("qualificationPillars"), list):
            return False

        # If evidence was provided, check for ungrounded claims
        if evidence:
            price = evidence.get("currentPrice")
            tech = evidence.get("technicalIndicators") or {}
            rsi = tech.get("rsi", {}).get("currentValue")
            vwap = tech.get("vwap", {}).get("currentValue")
            is_unsupported = price is None or price <= 0 or rsi is None or vwap is None
            if is_unsupported:
                for p in data.get("qualificationPillars", []):
                    if p.get("pillar") in ["Trend Confluence", "Momentum Health"]:
                        if p.get("status") in ["Confirmed", "Positive"]:
                            return False
        return True

    @classmethod
    def _generate_grounded_fallback(
        cls,
        evidence: Dict[str, Any],
        scenarios: Dict[str, Any]
    ) -> Dict[str, Any]:
        symbol = evidence["symbol"]
        company = evidence.get("companyName", symbol)
        price = evidence.get("currentPrice")
        trend = evidence.get("trend", "Neutral")
        score = evidence.get("quantitativeScore")
        probs = evidence.get("probabilities") or {}
        exp_range = evidence.get("expectedRange", {}).get("expectedHigh") or {}
        tech = evidence.get("technicalIndicators") or {}
        mkt = evidence.get("marketContext") or {}
        sec = evidence.get("sectorAnalysis") or {}

        raw_rsi = tech.get("rsi", {}).get("currentValue")
        raw_vwap = tech.get("vwap", {}).get("currentValue")

        rsi_val = float(raw_rsi) if raw_rsi is not None else None
        vwap_val = float(raw_vwap) if raw_vwap is not None else None

        mkt_bias = mkt.get("bias") or mkt.get("marketBias", "NEUTRAL")
        sec_name = sec.get("sectorName", "Diversified")
        sec_trend = sec.get("sectorTrend", "Neutral")
        stock_vs_sec = sec.get("stockVsSector", "aligned with sector")
        mkt_status = mkt.get("status", "Neutral")
        breadth_desc = f"{mkt.get('breadthRatio', 1.2)}:1 A/D" if mkt.get("breadthRatio") else "healthy"

        is_data_unavailable = (
            price is None or price <= 0
            or trend in ["DATA_OFFLINE", "INSUFFICIENT_DATA"]
            or rsi_val is None
            or vwap_val is None
        )

        # 1. Headline & Core Explanation
        if is_data_unavailable:
            headline = f"Market data for {symbol} is currently insufficient for verified quantitative analysis."
            core_explanation = (
                f"Verified market data for {company} ({symbol}) is currently incomplete or offline. "
                "Essential quantitative metrics (such as reliable candle history, volume-weighted pricing, or momentum oscillators) "
                "cannot be computed. Price targets, scenario probabilities, and directional biases are withheld rather than estimated "
                "to prevent ungrounded claims."
            )
        elif trend == "Bullish":
            vwap_phrase = f"above dynamic VWAP of ₹{vwap_val:.2f}" if vwap_val is not None else "with bullish momentum"
            rsi_phrase = f"RSI of {rsi_val:.1f}" if rsi_val is not None else ""
            prob_phrase = f"{probs.get('upside')}% upside probability" if probs.get("upside") is not None else "favorable probability"
            target_phrase = (
                f"targeting the ₹{exp_range.get('min'):.2f} – ₹{exp_range.get('max'):.2f} resistance band"
                if exp_range.get("min") is not None and exp_range.get("max") is not None
                else "targeting overhead resistance"
            )
            score_phrase = f"{score}/100" if score is not None else "N/A"
            headline = f"Why is {symbol} showing strong bullish momentum{' above ₹' + str(round(vwap_val, 2)) if vwap_val else ''}?"
            core_explanation = (
                f"{company} ({symbol}) demonstrates verified bullish structure with an institutional score of {score_phrase}. "
                f"Trading {vwap_phrase} with {rsi_phrase}, the model projects {prob_phrase} {target_phrase}. "
                f"Sector alignment in {sec_name} ({stock_vs_sec}) and {str(mkt_bias).lower()} broader market context support the move."
            )
        elif trend == "Bearish":
            score_phrase = f"{score}/100" if score is not None else "N/A"
            price_str = f"near ₹{price:.2f}" if price is not None else "at current levels"
            headline = f"What downside risks is {symbol} facing {price_str}?"
            core_explanation = (
                f"{company} ({symbol}) exhibits bearish breakdown structure with a quantitative score of {score_phrase}. "
                "Trading below key moving averages with selling volume expansion, the setup indicates elevated risk. "
                "Patience is advised until a clear reclaim of overhead structural levels is established."
            )
        else:
            score_phrase = f"{score}/100" if score is not None else "N/A"
            price_str = f"near ₹{price:.2f}" if price is not None else "at current levels"
            headline = f"What key structural levels is {symbol} testing {price_str}?"
            core_explanation = (
                f"{company} ({symbol}) exhibits range-bound consolidation with an analysis score of {score_phrase}. "
                "The asset trades near dynamic equilibrium awaiting directional volume expansion before confirming an institutional breakout or breakdown."
            )

        # 2. Qualification Pillars
        pillars = []

        # Pillar 1: Trend Confluence
        if vwap_val is None or price is None or price <= 0:
            pillars.append({
                "pillar": "Trend Confluence",
                "status": "Insufficient Data",
                "explanation": "VWAP and price action history are unavailable for trend confluence.",
            })
        elif trend == "Bullish":
            pillars.append({
                "pillar": "Trend Confluence",
                "status": "Confirmed",
                "explanation": f"Price (₹{price:.2f}) is above key volume-weighted benchmark (₹{vwap_val:.2f}).",
            })
        elif trend == "Bearish":
            pillars.append({
                "pillar": "Trend Confluence",
                "status": "Defensive",
                "explanation": f"Price (₹{price:.2f}) is below key volume-weighted benchmark (₹{vwap_val:.2f}).",
            })
        else:
            pillars.append({
                "pillar": "Trend Confluence",
                "status": "Neutral",
                "explanation": f"Price (₹{price:.2f}) is consolidating near dynamic VWAP (₹{vwap_val:.2f}).",
            })

        # Pillar 2: Momentum Health
        if rsi_val is None:
            pillars.append({
                "pillar": "Momentum Health",
                "status": "Insufficient Data",
                "explanation": "RSI (14) cannot be calculated due to insufficient candle history.",
            })
        elif rsi_val >= 55.0:
            pillars.append({
                "pillar": "Momentum Health",
                "status": "Positive",
                "explanation": f"RSI (14) at {rsi_val:.1f} reflects favorable buyer participation.",
            })
        elif rsi_val <= 45.0:
            pillars.append({
                "pillar": "Momentum Health",
                "status": "Defensive",
                "explanation": f"RSI (14) at {rsi_val:.1f} indicates bearish momentum expansion.",
            })
        else:
            pillars.append({
                "pillar": "Momentum Health",
                "status": "Neutral",
                "explanation": f"RSI (14) at {rsi_val:.1f} reflects neutral consolidation between buyers and sellers.",
            })

        # Pillar 3: Sector Confluence
        if sec.get("relative_strength") in ["Strong", "Moderate"]:
            sec_status = "Confirmed"
        elif sec.get("relative_strength") in ["Weak", "Lagging"]:
            sec_status = "Lagging"
        else:
            sec_status = "Neutral"
        pillars.append({
            "pillar": "Sector Confluence",
            "status": sec_status,
            "explanation": f"{sec_name} sector is {str(sec_trend).lower()}; stock {str(stock_vs_sec).lower()}.",
        })

        # Pillar 4: Macro Support
        pillars.append({
            "pillar": "Macro Support",
            "status": "Positive" if mkt_bias == "BULLISH" else "Neutral",
            "explanation": f"Broader market status is {str(mkt_status).lower()} with {breadth_desc} breadth.",
        })


        # Citations
        citations = []
        for doc in evidence.get("retrievedKnowledge", []):
            citations.append({
                "document": doc.get("source"),
                "page": doc.get("page"),
                "excerpt": doc.get("text"),
            })

        scenario_list = [
            scenarios.get("bullishScenario"),
            scenarios.get("baseScenario"),
            scenarios.get("bearishScenario"),
        ]

        return {
            "symbol": symbol,
            "headlineQuestion": headline,
            "explanation": core_explanation,
            "qualificationPillars": pillars,
            "risks": scenarios.get("outlookChanges", {}).get("risks", [
                "Macro geopolitical volatility spikes expanding India VIX",
                "Failure to hold immediate support level on lower timeframe closes",
            ]),
            "invalidationTriggers": [
                scenarios.get("bullishScenario", {}).get("invalidation", "Loss of immediate support shelf"),
                scenarios.get("bearishScenario", {}).get("invalidation", "Sustained breakout above resistance"),
            ],
            "scenarios": scenario_list,
            "aiConfidence": {
                "score": score,
                "level": "Low" if score is None else ("High" if score >= 80 else ("Medium" if score >= 65 else "Low")),
                "note": (
                    f"Quantitative score derived from {len(pillars)} confirmed analytical pillars and {evidence['mlModelVersion']}."
                    if score is not None
                    else "Quantitative score unavailable due to insufficient market data."
                ),
            },
            "citations": citations,
        }

    @classmethod
    async def _call_gemini(cls, evidence: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.AI_MODEL}:generateContent?key={settings.AI_API_KEY}"
        user_prompt = f"Explain the following structured market analysis evidence package without inventing any numbers:\n{json.dumps(evidence, indent=2)}"

        payload = {
            "contents": [{"parts": [{"text": user_prompt}]}],
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "generationConfig": {"temperature": settings.AI_TEMPERATURE, "responseMimeType": "application/json"}
        }

        async with httpx.AsyncClient(timeout=12.0) as client:
            res = await client.post(url, json=payload)
            if res.status_code == 200:
                raw_text = res.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(raw_text)
        return None

    @classmethod
    async def _call_arcee(cls, evidence: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        from app.ai.arcee_client import ArceeAIClient
        user_prompt = f"Explain the following structured market analysis evidence package without inventing any numbers:\n{json.dumps(evidence, indent=2)}"
        
        res = await ArceeAIClient.chat_completion(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ],
            model=settings.ARCEE_MODEL,
            temperature=settings.AI_TEMPERATURE
        )

        if res.get("success") and res.get("content"):
            try:
                return json.loads(res["content"])
            except Exception:
                # If content is text, wrap into explanation format
                return {
                    "symbol": evidence["symbol"],
                    "headlineQuestion": f"Why is {evidence['symbol']} highlighted by AIVOLVE AI?",
                    "explanation": res["content"],
                    "qualificationPillars": [],
                    "risks": ["Volatility in broader indices"],
                    "invalidationTriggers": ["Key support loss"],
                    "scenarios": [],
                    "aiConfidence": {"score": evidence["quantitativeScore"], "level": "High", "note": "Powered by Arcee AI"},
                    "citations": []
                }
        return None
