import asyncio
import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.core.auth import verify_operator_authorization
from app.guardian.auditor import SmartExitAdvisorAgent, TradeForensicAgent
from app.guardian.constituent_impact import compute_constituent_attribution, detect_cross_engine_conflicts
from app.guardian.db import GuardianDatabase
from app.guardian.indicators_kb import IndicatorResearchAgent
from app.guardian.service import SingleInstanceGuard, run_guardian_loop
from app.guardian.supervisor import GuardianArchitectAgent, GuardianSupervisor
from app.main import app


def test_single_instance_lock_prevents_duplicates(tmp_path):
    lock_file = str(tmp_path / "guardian.lock")
    g1 = SingleInstanceGuard(lock_path=lock_file)
    g2 = SingleInstanceGuard(lock_path=lock_file)
    assert g1.acquire() is True
    assert g2.acquire() is False
    g1.release()
    assert g2.acquire() is True
    g2.release()


def test_constituent_attribution_math_and_partial_disclosure():
    now_utc = datetime.now(timezone.utc)
    session = now_utc.date()
    members = [
        {"symbol": "RELIANCE", "companyName": "Reliance", "sector": "Energy", "isin": "INE002A01018"},
        {"symbol": "HDFCBANK", "companyName": "HDFC Bank", "sector": "Financials", "isin": "INE040A01034"},
    ]
    quotes = {
        "RELIANCE": {
            "currentPrice": 2500.0,
            "changePercent": 2.0,
            "dataStatus": "LIVE",
            "timestamp": now_utc.isoformat(),
            "provider": "angelone",
        },
        "HDFCBANK": {
            "currentPrice": 1600.0,
            "changePercent": -1.0,
            "dataStatus": "LIVE",
            "timestamp": now_utc.isoformat(),
            "provider": "angelone",
        },
    }
    weights = {"RELIANCE": 10.0, "HDFCBANK": 12.0}
    res = compute_constituent_attribution(
        index_name="NIFTY50",
        members=members,
        quotes=quotes,
        weights_by_symbol=weights,
        weight_provenance="NSE_TEST_WEIGHTS",
        ref_index_level=25000.0,
        observed_index_change_pct=0.10,
        now_utc=now_utc,
        session_date=session,
    )
    assert res["coverageStatus"] == "FULL_ATTRIBUTION"
    # RELIANCE: +2.0% * 0.10 = +0.20%, HDFCBANK: -1.0% * 0.12 = -0.12% -> net +0.08% (+20.0 pts)
    assert res["modeledNetPct"] == 0.08
    assert res["modeledNetPoints"] == 20.0
    assert res["residualPct"] == 0.02

    # Missing weights must NOT fabricate equal weights
    no_weights = compute_constituent_attribution(
        index_name="NIFTY50",
        members=members,
        quotes=quotes,
        weights_by_symbol=None,
        weight_provenance="UNAVAILABLE",
        ref_index_level=25000.0,
        observed_index_change_pct=0.10,
        now_utc=now_utc,
        session_date=session,
    )
    assert no_weights["coverageStatus"] == "PARTIAL_ATTRIBUTION"
    assert no_weights["weightProvenance"] == "OFFICIAL_WEIGHTS_UNAVAILABLE"
    assert no_weights["modeledNetPct"] is None

    conflicts = detect_cross_engine_conflicts(
        attribution={"modeledNetPct": -0.35, "breadth": {"advancing": 10, "declining": 40}},
        master_eval={"action": "BUY CE"},
        policy_decision={"action": "BUY PE"},
        research_eval={"qualified": True},
        next_session_rec={"hasQualifiedRecommendation": True, "decision": "BUY CE"},
    )
    assert len(conflicts) >= 2
    assert all(c["overrideApplied"] is False for c in conflicts)


def test_trade_autopsy_and_smart_exit_research():
    forensic = TradeForensicAgent()
    advisor = SmartExitAdvisorAgent()

    giveback_trade = {
        "id": "MAI-T1",
        "symbol": "NIFTY 50",
        "contractSymbol": "NIFTY29DEC2625500PE",
        "bias": "PE",
        "regime": "SIDEWAYS",
        "entryPrice": 100.0,
        "mfePrice": 114.0,
        "maePrice": 95.0,
        "exitPrice": 96.0,
        "target1": 112.0,
        "target2": 124.0,
        "quantity": 130,
        "lotSize": 65,
        "netPnl": -580.0,
        "exitReason": "STOP_LOSS_HIT",
    }
    aut = forensic.analyze_trade("MASTER_AI", giveback_trade)
    assert aut["outcomeType"] == "LOSS"
    assert aut["repeatingMistakeCategory"] == "UNPROTECTED_MFE_GIVEBACK"

    ex = advisor.evaluate_closed_trade("MASTER_AI", giveback_trade)
    assert ex["lots"] == 2
    assert ex["decision"] == "PARTIAL_EXIT_WHEN_WHOLE_LOTS_AVAILABLE"
    assert ex["t1Pnl"] == 1560.0


def test_indicator_kb_ablation_and_architect_auth_gates(tmp_path):
    db = GuardianDatabase(db_path=str(tmp_path / "guardian_test.db"))
    ind_agent = IndicatorResearchAgent()
    inds = ind_agent.sync_catalog(db)
    assert len(inds) >= 15

    # Isolated ablation on synthetic dataset
    ds_file = tmp_path / "ds.json"
    rows = []
    for i in range(6):
        rows.append({"features": [0.14, 0.48, -12, 0.002, 1.2, 13.8, 140.0, 0.001, 45.0, 55.0, 0.0, 1.9, 25.0, 0.8], "target": 1})
        rows.append({"features": [0.14, -0.48, -12, 0.002, 1.2, 13.8, 50.0, -0.001, 12.0, 27.0, 1.0, 0.85, 9.0, 0.85], "target": 0})
    ds_file.write_text(json.dumps(rows), encoding="utf-8")
    abl = ind_agent.run_isolated_ablation(str(ds_file))
    assert abl["status"] == "COMPLETED_ISOLATED_RESEARCH"
    assert abl["sampleCount"] == 12

    # Sandbox proposal + unauthorized deploy rejection
    arch = GuardianArchitectAgent(sandbox_dir=str(tmp_path / "patches"))
    arch._create_sandbox_proposal(
        db=db,
        proposal_id="PROP-TEST-1",
        finding_id="ISSUE-TEST",
        engine="NEXT_SESSION",
        title="Test Proposal",
        root_cause="Test",
        suggested_change="Test",
        supporting_evidence="Test",
        expected_improvement="Test",
        regression_risks="Low",
        test_results="Passed",
        backtest_comparison="N/A",
        protected_data_impact="NONE",
        rollback_procedure="Revert",
    )
    assert db.get_proposals()[0]["approval_status"] == "PENDING"

    client = TestClient(app)
    # Without operator auth header -> 401/403 rejected
    unauth = client.post("/api/guardian/architect/deploy/PROP-TEST-1")
    assert unauth.status_code in (401, 403)

    # With operator auth override, deploying an UNAPPROVED proposal on an isolated temp DB must reject 403
    app.dependency_overrides[verify_operator_authorization] = lambda: "test_operator"
    from app.guardian.supervisor import guardian_supervisor
    orig_db = guardian_supervisor.db
    guardian_supervisor.db = db
    try:
        blocked = client.post("/api/guardian/architect/deploy/PROP-TEST-1")
        assert blocked.status_code == 403
        assert "DEPLOYMENT_BLOCKED" in blocked.text
    finally:
        guardian_supervisor.db = orig_db
        app.dependency_overrides.clear()


def test_standalone_guardian_loop_once(tmp_path):
    code = asyncio.run(
        run_guardian_loop(
            interval_seconds=60,
            once=True,
            lock_path=str(tmp_path / "svc.lock"),
            db_path=str(tmp_path / "svc.db"),
        )
    )
    assert code == 0
    db = GuardianDatabase(db_path=str(tmp_path / "svc.db"))
    assert len(db.get_recent_heartbeats()) == 1
    assert len(db.get_latest_scorecards()) == 4
    assert db.get_latest_daily_report() is not None
