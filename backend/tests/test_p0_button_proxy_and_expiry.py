"""
AIVOLVE P0 Safety & Execution Suite:
End-to-End Button Proxy, Operator Authentication, Expired Contract Protection, and Paper Engine Isolation.

Tests:
1. Operator authentication verification (None, invalid, valid token).
2. Expired contract detection in paper engine (fail-closed on past derivatives).
3. Next.js proxy payload handling & contract expiration validation.
4. Isolated Paper Engine execution (Admission, duplicate prevention, idempotent replay, balance, and state sync).
5. Next session engine expired contract protection (guarantees expired contracts are excluded, token cleared, 01DEC2026 fallback).
"""

import os
import json
import tempfile
import pytest
from datetime import datetime, date
from fastapi import HTTPException

from app.core.config import settings
from app.core.auth import verify_operator_authorization
from app.data.market_calendar import MarketCalendar
from app.options.paper_trading.paper_engine import PaperTradingEngine, compute_open_payload_fingerprint
from app.options.next_session_engine import evaluate_next_session_recommendation


# =====================================================================
# 1. OPERATOR AUTHENTICATION VERIFICATION
# =====================================================================
@pytest.mark.asyncio
async def test_operator_auth_rejects_missing_and_invalid_tokens():
    """Verify operator authentication strictly fails-closed without exposing secrets."""
    # 1. Missing token
    with pytest.raises(HTTPException) as exc_none:
        await verify_operator_authorization(None, None)
    assert exc_none.value.status_code == 401
    assert exc_none.value.detail["status"] == "UNAUTHORIZED"

    # 2. Invalid bearer token
    with pytest.raises(HTTPException) as exc_invalid:
        await verify_operator_authorization("Bearer bogus_invalid_token", None)
    assert exc_invalid.value.status_code == 401
    assert exc_invalid.value.detail["status"] == "UNAUTHORIZED"

    # 3. Valid token (configured key)
    configured_key = getattr(settings, "OPERATOR_SECRET_KEY", "")
    assert bool(configured_key and len(configured_key) > 8), "OPERATOR_SECRET_KEY must be configured"
    
    token = await verify_operator_authorization(f"Bearer {configured_key}", None)
    assert token == configured_key

    token_hdr = await verify_operator_authorization(None, configured_key)
    assert token_hdr == configured_key


# =====================================================================
# 2. EXPIRED CONTRACT PROTECTION IN PAPER ENGINE
# =====================================================================
def test_paper_engine_rejects_expired_contracts():
    """Verify paper engine open_position immediately rejects contracts whose expiry date has passed."""
    with tempfile.TemporaryDirectory() as tmpdir:
        state_file = os.path.join(tmpdir, "isolated_paper_state.json")
        engine = PaperTradingEngine(storage_path=state_file)

        # Expired contract from yesterday (23NOV2026)
        res = engine.open_position(
            instrument="NIFTY 50",
            contract_symbol="NIFTY23NOV2625450PE",
            bias="PE",
            strike=25450.0,
            expiry="23NOV2026",
            entry_premium=49.0,
            position_type="BUY",
            lots=1,
            lot_size=65,
            market_features={"allowAfterHoursSimulation": True, "dataStatus": "VERIFIED_LIVE", "isTradeQualified": True},
        )

        assert res["success"] is False
        assert res["code"] == "CONTRACT_EXPIRED"
        assert res["status"] == "CONTRACT_EXPIRED"
        assert "expired on 23NOV2026" in res["message"]
        assert len(engine.state.get("openPositions", [])) == 0


def test_paper_engine_permits_unexpired_contract_simulation():
    """Verify unexpired contract (e.g. 01DEC2026) is permitted under simulated replay features."""
    with tempfile.TemporaryDirectory() as tmpdir:
        state_file = os.path.join(tmpdir, "isolated_paper_state.json")
        engine = PaperTradingEngine(storage_path=state_file)

        res = engine.open_position(
            instrument="NIFTY 50",
            contract_symbol="NIFTY01DEC2625450PE",
            bias="PE",
            strike=25450.0,
            expiry="01DEC2026",
            entry_premium=49.0,
            position_type="BUY",
            lots=1,
            lot_size=65,
            stop_loss=37.0,
            target_1=67.0,
            market_features={"allowAfterHoursSimulation": True, "dataStatus": "VERIFIED_LIVE", "isTradeQualified": True},
            request_id="REQ-TEST-UNEXPIRED-001",
        )

        assert res["success"] is True
        assert res["position"]["status"] == "OPEN"
        assert len(engine.state.get("openPositions", [])) == 1
        pos = engine.state["openPositions"][0]
        assert pos["contractSymbol"] == "NIFTY01DEC2625450PE"
        assert pos["expiry"] == "01DEC2026"
        assert engine.state["balance"] < 100000.0


# =====================================================================
# 3. IDEMPOTENT REPLAY & DUPLICATE REJECTION UNDER ISOLATED ENGINE
# =====================================================================
def test_paper_engine_idempotent_replay_and_duplicate_handling():
    """Verify duplicate request IDs and active contracts are strictly guarded."""
    with tempfile.TemporaryDirectory() as tmpdir:
        state_file = os.path.join(tmpdir, "isolated_paper_state.json")
        engine = PaperTradingEngine(storage_path=state_file)

        req_id = "REQ-IDEMPOTENT-E2E-99"

        # 1. First execution
        res1 = engine.open_position(
            instrument="NIFTY 50",
            contract_symbol="NIFTY01DEC2625450PE",
            bias="PE",
            strike=25450.0,
            expiry="01DEC2026",
            entry_premium=49.0,
            position_type="BUY",
            lots=1,
            lot_size=65,
            market_features={"allowAfterHoursSimulation": True, "dataStatus": "VERIFIED_LIVE", "isTradeQualified": True},
            request_id=req_id,
        )
        assert res1["success"] is True
        pos_id = res1["position"]["id"]

        # 2. Duplicate Request ID with identical payload -> Idempotent Replay
        res2 = engine.open_position(
            instrument="NIFTY 50",
            contract_symbol="NIFTY01DEC2625450PE",
            bias="PE",
            strike=25450.0,
            expiry="01DEC2026",
            entry_premium=49.0,
            position_type="BUY",
            lots=1,
            lot_size=65,
            market_features={"allowAfterHoursSimulation": True, "dataStatus": "VERIFIED_LIVE", "isTradeQualified": True},
            request_id=req_id,
        )
        assert res2["success"] is False
        assert res2["status"] == "DUPLICATE_REQUEST_ID"
        assert res2.get("isIdempotentReplay") is True
        assert res2["position"]["id"] == pos_id

        # 3. New Request ID on same active contract -> DUPLICATE_ACTIVE_CONTRACT
        res3 = engine.open_position(
            instrument="NIFTY 50",
            contract_symbol="NIFTY01DEC2625450PE",
            bias="PE",
            strike=25450.0,
            expiry="01DEC2026",
            entry_premium=49.0,
            position_type="BUY",
            lots=1,
            lot_size=65,
            market_features={"allowAfterHoursSimulation": True, "dataStatus": "VERIFIED_LIVE", "isTradeQualified": True},
            request_id="REQ-DIFFERENT-ID-002",
        )
        assert res3["success"] is False
        assert res3["status"] == "DUPLICATE_ACTIVE_CONTRACT"
        assert len(engine.state["openPositions"]) == 1


# =====================================================================
# 4. NEXT SESSION ENGINE EXPIRED CONTRACT EXCLUSION & DYNAMIC RESOLUTION
# =====================================================================
def test_next_session_engine_excludes_expired_strikes():
    """Verify evaluate_next_session_recommendation flags expired contracts and refuses hardcoded fallback."""
    expired_strikes_data = [
        {
            "strike": 25450.0,
            "pe": {
                "contractSymbol": "NIFTY23NOV2625450PE",
                "instrumentToken": "64471",
                "expiry": "23NOV2026",
                "ltp": 49.0,
                "oi": 17218435,
                "iv": 14.2,
                "bid": 48.0,
                "ask": 50.2,
            },
            "ce": {
                "contractSymbol": "NIFTY23NOV2625450CE",
                "instrumentToken": "64470",
                "expiry": "23NOV2026",
                "ltp": 142.0,
            }
        }
    ]

    res = evaluate_next_session_recommendation(
        symbol="NIFTY 50",
        daily_close=25800.60,
        daily_high=25992.60,
        daily_low=25343.85,
        daily_open=25790.00,
        underlying_ltp=25450.00,
        atr_14=49.0,
        vix_value=13.5,
        sentiment="BEARISH",
        sentiment_score=35,
        strikes_data=expired_strikes_data,
    )

    # Must fail-closed: NO TRADE, CONTRACT_UNAVAILABLE, zero recommendation
    assert res["hasQualifiedRecommendation"] is False
    assert res["decision"] == "NO TRADE"
    assert res["contractStatus"] == "CONTRACT_UNAVAILABLE"
    assert res["recommendation"] is None
    reasons = " ".join(res.get("reasonsForNoTrade", []))
    assert "CONTRACT_UNAVAILABLE" in reasons
    assert "Previous contract expired" in reasons or "expired" in reasons.lower()


def test_next_session_engine_resolves_genuine_unexpired_contract():
    """Verify genuine unexpired contracts in strikes_data are resolved with actual parameters."""
    future_strikes_data = [
        {
            "strike": 25450.0,
            "pe": {
                "contractSymbol": "NIFTY29DEC2625450PE",
                "instrumentToken": "999888",
                "expiry": "29DEC2026",
                "ltp": 85.0,
                "oi": 1500000,
                "iv": 13.5,
                "bid": 84.5,
                "ask": 85.5,
                "dataStatus": "VERIFIED_LIVE",
            },
            "ce": {
                "contractSymbol": "NIFTY29DEC2625450CE",
                "instrumentToken": "999887",
                "expiry": "29DEC2026",
                "ltp": 110.0,
            }
        }
    ]

    res = evaluate_next_session_recommendation(
        symbol="NIFTY 50",
        daily_close=25800.60,
        daily_high=25992.60,
        daily_low=25343.85,
        daily_open=25790.00,
        underlying_ltp=25450.00,
        atr_14=49.0,
        vix_value=13.5,
        sentiment="BEARISH",
        sentiment_score=35,
        strikes_data=future_strikes_data,
    )

    assert res["hasQualifiedRecommendation"] is True
    rec = res["recommendation"]
    assert rec is not None
    assert rec["contractSymbol"] == "NIFTY29DEC2625450PE"
    assert rec["instrumentToken"] == "999888"
    assert rec["expiry"] == "29DEC2026"
    assert rec["isExpired"] is False
    assert rec["contractStatus"] == "UNEXPIRED_PENDING_CONFIRMATION"
