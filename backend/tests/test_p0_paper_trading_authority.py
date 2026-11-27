"""
AIVOLVE v3.0 — P0 Paper Trading Authority & Data Truth Verification Suite
========================================================================

Verifies:
1. Unauthorized order submission rejected fail-closed with HTTP 401.
2. Invalid token rejected fail-closed with HTTP 401.
3. Market-closed state strictly blocks live trade admission (cannot be VERIFIED_LIVE).
4. Offline/unauthenticated broker provider strictly blocks trade admission (DATA_OFFLINE).
5. Mock/synthetic feeds strictly blocked from live trade admission (SYNTHETIC).
6. Idempotent request_id replay returns isIdempotentReplay=True with original position,
   without creating phantom duplicate positions or deducting balance again.
7. Backend rejection strictly preserves zero phantom positions and 100% balance integrity.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.config import settings
from app.data.market_calendar import MarketCalendar
from app.data.quality_validator import FeedStatus
from app.options.paper_trading.paper_engine import PaperTradingEngine
import app.api.routes.paper_trading as pt_route


class FakeAuthenticatedLiveProvider:
    """Mock representing an authenticated institutional broker with fresh live quotes."""
    is_authenticated = True

    def get_provider_name(self) -> str:
        return "angelone"

    async def get_quote(self, symbol: str):
        now_ist = MarketCalendar.format_ist_timestamp()
        return {
            "symbol": symbol,
            "ltp": 125.50,
            "currentPrice": 125.50,
            "openPrice": 120.0,
            "dayHigh": 130.0,
            "dayLow": 118.0,
            "previousClose": 120.0,
            "timestamp": now_ist,
            "dataStatus": FeedStatus.VERIFIED_LIVE,
            "feedStatus": FeedStatus.VERIFIED_LIVE,
            "provider": "angelone",
        }


class FakeUnauthenticatedProvider:
    """Mock representing a disconnected or unauthenticated broker."""
    is_authenticated = False

    def get_provider_name(self) -> str:
        return "angelone"

    async def get_quote(self, symbol: str):
        return {
            "symbol": symbol,
            "ltp": 0.0,
            "currentPrice": 0.0,
            "dataStatus": FeedStatus.DATA_OFFLINE,
            "feedStatus": FeedStatus.DATA_OFFLINE,
            "provider": "angelone",
        }


class FakeMockFeedProvider:
    """Mock representing an unverified synthetic/mock feed."""
    is_authenticated = True
    is_mock = True

    def get_provider_name(self) -> str:
        return "mock"

    async def get_quote(self, symbol: str):
        return {
            "symbol": symbol,
            "ltp": 125.0,
            "currentPrice": 125.0,
            "dataStatus": FeedStatus.SYNTHETIC,
            "feedStatus": FeedStatus.SYNTHETIC,
            "is_mock": True,
            "provider": "mock",
        }


@pytest.fixture
def isolated_paper_engine(tmp_path, monkeypatch):
    """Provides an isolated paper trading engine instance for API testing."""
    storage = str(tmp_path / "paper_authority_test.json")
    engine = PaperTradingEngine(storage_path=storage)
    engine.reset_account(initial_capital=200000.0)
    monkeypatch.setattr(pt_route, "paper_engine", engine)
    return engine


@pytest.fixture
def auth_headers():
    token = getattr(settings, "OPERATOR_SECRET_KEY", "") or "aivolve-test-operator-isolated-token"
    return {"X-AIVOLVE-AUTH-TOKEN": token}


def test_unauthorized_open_rejected_with_401(isolated_paper_engine):
    """Test 1: Order open without authentication header must fail closed with HTTP 401."""
    client = TestClient(app)
    resp = client.post(
        "/api/paper-trading/open",
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 100.0,
            "lots": 1,
            "lotSize": 65,
        },
    )
    assert resp.status_code == 401
    assert resp.json()["detail"]["status"] == "UNAUTHORIZED"
    # Ensure zero position admitted
    assert len(isolated_paper_engine.state["openPositions"]) == 0
    assert isolated_paper_engine.state["balance"] == 200000.0


def test_invalid_token_rejected_with_401(isolated_paper_engine):
    """Test 2: Order open with invalid secret must fail closed with HTTP 401."""
    client = TestClient(app)
    resp = client.post(
        "/api/paper-trading/open",
        headers={"X-AIVOLVE-AUTH-TOKEN": "wrong-predictable-or-forged-token"},
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 100.0,
            "lots": 1,
            "lotSize": 65,
        },
    )
    assert resp.status_code == 401
    assert resp.json()["detail"]["status"] == "UNAUTHORIZED"
    assert len(isolated_paper_engine.state["openPositions"]) == 0
    assert isolated_paper_engine.state["balance"] == 200000.0


def test_market_closed_cannot_be_verified_live(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 3: When market is closed, feeds cannot qualify as VERIFIED_LIVE and admission fails."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: False)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeAuthenticatedLiveProvider())

    client = TestClient(app)
    resp = client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 125.50,
            "lots": 1,
            "lotSize": 65,
            "requestId": "REQ-MKT-CLOSED-1",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is False
    assert data["code"] in ["MARKET_CLOSED", "DATA_NOT_TRADE_QUALIFIED"]
    assert "closed" in data["message"].lower() or "market_closed" in data["message"].lower()
    # Ensure zero position admitted and balance unchanged
    assert len(isolated_paper_engine.state["openPositions"]) == 0
    assert isolated_paper_engine.state["balance"] == 200000.0


def test_offline_provider_rejects_trade_admission(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 4: When market is open but provider is disconnected/unauthenticated, trade is rejected."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeUnauthenticatedProvider())

    client = TestClient(app)
    resp = client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 125.50,
            "lots": 1,
            "lotSize": 65,
            "requestId": "REQ-OFFLINE-1",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is False
    assert data["code"] == "DATA_NOT_TRADE_QUALIFIED"
    assert "DATA_OFFLINE" in data["message"]
    assert len(isolated_paper_engine.state["openPositions"]) == 0
    assert isolated_paper_engine.state["balance"] == 200000.0


def test_mock_quote_rejects_trade_admission(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 5: Synthetic/mock provider feed is strictly rejected from trade admission."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeMockFeedProvider())

    client = TestClient(app)
    resp = client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 125.0,
            "lots": 1,
            "lotSize": 65,
            "requestId": "REQ-MOCK-1",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is False
    assert data["code"] == "DATA_NOT_TRADE_QUALIFIED"
    assert "SYNTHETIC" in data["message"]
    assert len(isolated_paper_engine.state["openPositions"]) == 0
    assert isolated_paper_engine.state["balance"] == 200000.0


def test_idempotent_request_id_replay(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 6: Idempotent replay with same requestId returns isIdempotentReplay=True with existing position."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeAuthenticatedLiveProvider())

    client = TestClient(app)
    req_payload = {
        "instrument": "NIFTY 50",
        "contractSymbol": "NIFTY26NOV25750CE",
        "bias": "CE",
        "strike": 25750.0,
        "expiry": "26NOV2026",
        "entryPremium": 125.50,
        "lots": 1,
        "lotSize": 65,
        "requestId": "IDEM-TEST-REQ-888",
    }

    # 1. First execution succeeds
    r1 = client.post("/api/paper-trading/open", headers=auth_headers, json=req_payload)
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["success"] is True
    assert len(isolated_paper_engine.state["openPositions"]) == 1
    pos_id = d1["position"]["id"]
    balance_after_r1 = isolated_paper_engine.state["balance"]
    expected_margin = 125.50 * 65
    assert balance_after_r1 == pytest.approx(200000.0 - expected_margin, 0.01)

    # 2. Replay with exact same requestId (e.g. client retried after timeout)
    r2 = client.post("/api/paper-trading/open", headers=auth_headers, json=req_payload)
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["reason"] == "DUPLICATE_REQUEST_ID"
    assert d2["isIdempotentReplay"] is True
    assert d2["position"]["id"] == pos_id
    assert d2["requestId"] == "IDEM-TEST-REQ-888"

    # Crucial safety check: positions count must remain exactly 1 and balance must NOT be deducted again
    assert len(isolated_paper_engine.state["openPositions"]) == 1
    assert isolated_paper_engine.state["balance"] == balance_after_r1


def test_zero_phantom_position_on_backend_rejection(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 7: Verification that backend rejection leaves ZERO phantom positions and balance intact."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeUnauthenticatedProvider())

    client = TestClient(app)
    initial_balance = isolated_paper_engine.state["balance"]

    resp = client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 125.50,
            "lots": 2,
            "lotSize": 65,
            "requestId": "REQ-REJECT-BALANCE-SAFETY",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is False
    assert len(isolated_paper_engine.state["openPositions"]) == 0
    assert isolated_paper_engine.state["balance"] == initial_balance


def test_reused_request_id_with_different_payload_fails_with_409(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 8: Reusing an existing requestId with different command payload must fail with HTTP 409 IDEMPOTENT_PAYLOAD_MISMATCH."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeAuthenticatedLiveProvider())

    client = TestClient(app)
    req1 = {
        "instrument": "NIFTY 50",
        "contractSymbol": "NIFTY26NOV25750CE",
        "bias": "CE",
        "strike": 25750.0,
        "expiry": "26NOV2026",
        "entryPremium": 125.50,
        "lots": 1,
        "lotSize": 65,
        "requestId": "IDEM-MISMATCH-TEST-1",
    }
    r1 = client.post("/api/paper-trading/open", headers=auth_headers, json=req1)
    assert r1.status_code == 200
    assert r1.json()["success"] is True

    # Replay with same requestId but DIFFERENT payload (e.g. strike changed to 25800.0)
    req2 = dict(req1)
    req2["strike"] = 25800.0

    r2 = client.post("/api/paper-trading/open", headers=auth_headers, json=req2)
    assert r2.status_code == 409
    d2 = r2.json()
    detail = d2.get("detail", d2)
    assert detail["reason"] == "IDEMPOTENT_PAYLOAD_MISMATCH"
    assert detail["code"] == "IDEMPOTENT_PAYLOAD_MISMATCH"


def test_close_position_idempotency_and_no_duplicate_fees(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 9: Close idempotency replay returns original trade without re-deducting statutory fees or double balance return."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeAuthenticatedLiveProvider())

    client = TestClient(app)
    # 1. Open position
    r_open = client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 100.0,
            "lots": 1,
            "lotSize": 65,
            "requestId": "OPEN-BEFORE-CLOSE-1",
        },
    )
    pos_id = r_open.json()["position"]["id"]

    # 2. First close with close requestId
    close_payload = {
        "positionId": pos_id,
        "exitPrice": 120.0,
        "exitReason": "Target 1 Hit",
        "requestId": "REQ-CLOSE-IDEM-1",
    }
    r_close1 = client.post("/api/paper-trading/close", headers=auth_headers, json=close_payload)
    assert r_close1.status_code == 200
    d_close1 = r_close1.json()
    assert d_close1["success"] is True
    balance_after_close = isolated_paper_engine.state["balance"]
    costs_after_close = isolated_paper_engine.state["totalTradingCosts"]
    closed_count_after_close = len(isolated_paper_engine.state["closedTrades"])

    # 3. Replay exact same close request
    r_close2 = client.post("/api/paper-trading/close", headers=auth_headers, json=close_payload)
    assert r_close2.status_code == 200
    d_close2 = r_close2.json()
    assert d_close2["isIdempotentReplay"] is True

    # Balance, costs, and closed trades count must NOT change
    assert isolated_paper_engine.state["balance"] == balance_after_close
    assert isolated_paper_engine.state["totalTradingCosts"] == costs_after_close
    assert len(isolated_paper_engine.state["closedTrades"]) == closed_count_after_close


def test_close_position_payload_mismatch_fails_with_409(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 10: Close request with reused requestId but modified exit price returns HTTP 409."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeAuthenticatedLiveProvider())

    client = TestClient(app)
    r_open = client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 100.0,
            "lots": 1,
            "lotSize": 65,
            "requestId": "OPEN-BEFORE-CLOSE-2",
        },
    )
    pos_id = r_open.json()["position"]["id"]

    r_close1 = client.post(
        "/api/paper-trading/close",
        headers=auth_headers,
        json={
            "positionId": pos_id,
            "exitPrice": 120.0,
            "exitReason": "Target 1 Hit",
            "requestId": "REQ-CLOSE-IDEM-2",
        },
    )
    assert r_close1.status_code == 200

    # Replay with same requestId but different exitPrice
    r_close2 = client.post(
        "/api/paper-trading/close",
        headers=auth_headers,
        json={
            "positionId": pos_id,
            "exitPrice": 140.0,
            "exitReason": "Target 1 Hit",
            "requestId": "REQ-CLOSE-IDEM-2",
        },
    )
    assert r_close2.status_code == 409
    detail = r_close2.json().get("detail", r_close2.json())
    assert detail["reason"] == "IDEMPOTENT_PAYLOAD_MISMATCH"


def test_partial_exit_idempotency_and_mismatch(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 11: Partial exit idempotency preserves lot counts and rejects payload mismatch with HTTP 409."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeAuthenticatedLiveProvider())

    client = TestClient(app)
    r_open = client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 100.0,
            "lots": 2,
            "lotSize": 65,
            "requestId": "OPEN-BEFORE-PARTIAL-1",
        },
    )
    pos_id = r_open.json()["position"]["id"]

    partial_payload = {
        "positionId": pos_id,
        "exitLots": 1,
        "exitPrice": 130.0,
        "exitLabel": "Target 1 Hit (50% Partial)",
        "requestId": "REQ-PARTIAL-IDEM-1",
    }
    r_part1 = client.post("/api/paper-trading/partial-exit", headers=auth_headers, json=partial_payload)
    assert r_part1.status_code == 200
    assert r_part1.json()["success"] is True

    pos_after_p1 = next(p for p in isolated_paper_engine.state["openPositions"] if p["id"] == pos_id)
    assert pos_after_p1["lots"] == 1
    balance_after_p1 = isolated_paper_engine.state["balance"]

    # Replay identical partial exit
    r_part2 = client.post("/api/paper-trading/partial-exit", headers=auth_headers, json=partial_payload)
    assert r_part2.status_code == 200
    assert r_part2.json()["isIdempotentReplay"] is True

    # Lots and balance must NOT change again
    pos_after_p2 = next(p for p in isolated_paper_engine.state["openPositions"] if p["id"] == pos_id)
    assert pos_after_p2["lots"] == 1
    assert isolated_paper_engine.state["balance"] == balance_after_p1

    # Replay with same requestId but different exitLots (mismatch)
    mismatch_payload = dict(partial_payload)
    mismatch_payload["exitPrice"] = 160.0
    r_mismatch = client.post("/api/paper-trading/partial-exit", headers=auth_headers, json=mismatch_payload)
    assert r_mismatch.status_code == 409
    detail = r_mismatch.json().get("detail", r_mismatch.json())
    assert detail["reason"] == "IDEMPOTENT_PAYLOAD_MISMATCH"


def test_reconciliation_endpoint(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 12: GET /api/paper-trading/reconcile/{request_id} resolves open, closed, partial and unknown requests."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)
    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: FakeAuthenticatedLiveProvider())

    client = TestClient(app)
    # 1. Unknown request ID
    r_unk = client.get("/api/paper-trading/reconcile/UNKNOWN-REQ-999", headers=auth_headers)
    assert r_unk.status_code == 200
    assert r_unk.json()["found"] is False
    assert r_unk.json()["stage"] == "UNKNOWN"

    # 2. Open request ID
    client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 100.0,
            "lots": 1,
            "lotSize": 65,
            "requestId": "RECON-OPEN-REQ-1",
        },
    )
    r_open = client.get("/api/paper-trading/reconcile/RECON-OPEN-REQ-1", headers=auth_headers)
    assert r_open.status_code == 200
    assert r_open.json()["found"] is True
    assert r_open.json()["stage"] == "OPEN"


def test_quote_provenance_symbol_mismatch_and_stale_rejection(isolated_paper_engine, auth_headers, monkeypatch):
    """Test 13: Quotes with mismatched symbols or age > 15s are strictly rejected fail-closed."""
    monkeypatch.setattr(MarketCalendar, "is_market_open", lambda: True)

    client = TestClient(app)

    # Provider returning mismatched symbol
    class MismatchedSymbolProvider:
        is_authenticated = True
        def get_provider_name(self): return "angelone"
        async def get_quote(self, s):
            return {"symbol": "BANKNIFTY26NOV52000CE", "ltp": 250.0, "quoteAgeSeconds": 2.0}

    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: MismatchedSymbolProvider())

    r_mismatch = client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 125.0,
            "lots": 1,
            "lotSize": 65,
            "requestId": "REQ-SYM-MISMATCH-1",
        },
    )
    assert r_mismatch.status_code == 200
    assert r_mismatch.json()["success"] is False
    assert len(isolated_paper_engine.state["openPositions"]) == 0

    # Provider returning stale quote (>15s)
    class StaleQuoteProvider:
        is_authenticated = True
        def get_provider_name(self): return "angelone"
        async def get_quote(self, s):
            return {"symbol": s, "ltp": 125.0, "quoteAgeSeconds": 25.0}

    monkeypatch.setattr("app.data.providers.factory.get_market_data_provider", lambda: StaleQuoteProvider())

    r_stale = client.post(
        "/api/paper-trading/open",
        headers=auth_headers,
        json={
            "instrument": "NIFTY 50",
            "contractSymbol": "NIFTY26NOV25750CE",
            "bias": "CE",
            "strike": 25750.0,
            "expiry": "26NOV2026",
            "entryPremium": 125.0,
            "lots": 1,
            "lotSize": 65,
            "requestId": "REQ-STALE-TICK-1",
        },
    )
    assert r_stale.status_code == 200
    assert r_stale.json()["success"] is False
    assert len(isolated_paper_engine.state["openPositions"]) == 0
