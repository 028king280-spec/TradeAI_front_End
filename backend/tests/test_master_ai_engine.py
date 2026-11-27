import asyncio
import pytest

from app.options.master_ai_engine import MasterAIEngine


def test_master_ai_isolated_training_and_self_correction(tmp_path):
    state_file = tmp_path / "master_ai_state.json"
    dataset_file = tmp_path / "master_ai_dataset.json"

    engine = MasterAIEngine(state_path=str(state_file), dataset_path=str(dataset_file))
    status = engine.get_status("NIFTY 50")

    assert status["paperTradingOnly"] is True
    assert status["models"]["xgboost"]["samples"] >= 8
    assert status["models"]["xgboost"]["accuracyPct"] is not None
    assert status["models"]["neuralNetwork"]["accuracyPct"] is not None

    initial_threshold = float(status["adaptiveThreshold"])
    initial_sideways_weight = float(status["conditionWeights"]["SIDEWAYS"])

    # Simulate opening and closing a losing trade -> must self-correct & retrain
    dummy_pos = {
        "id": "MAI-TEST1",
        "symbol": "NIFTY 50",
        "contractSymbol": "NIFTY04DEC2625700PE",
        "instrumentToken": "99999",
        "exchange": "NFO",
        "bias": "PE",
        "lotSize": 65,
        "quantity": 65,
        "entryPrice": 120.0,
        "currentLtp": 100.0,
        "stopLoss": 100.0,
        "initialStopLoss": 100.0,
        "target1": 150.0,
        "target2": 175.0,
        "trailingActive": False,
        "regime": "SIDEWAYS",
        "features": [0.15, -0.48, -12.0, 0.002, 1.2, 13.8, 110.0, -0.002, 50.0, 55.0, 0.0, 1.1, 15.0, 1.0],
    }
    engine.state["openPositions"].append(dummy_pos)
    engine._close_and_learn(dummy_pos, exit_price=100.0, exit_reason="STOP_LOSS_HIT")

    after_loss = engine.get_status("NIFTY 50")
    assert after_loss["metrics"]["closedTradesCount"] == 1
    assert after_loss["metrics"]["netPnl"] < 0
    assert after_loss["adaptiveThreshold"] > initial_threshold
    assert after_loss["conditionWeights"]["SIDEWAYS"] < initial_sideways_weight
    assert after_loss["models"]["xgboost"]["samples"] == status["models"]["xgboost"]["samples"] + 1
    assert "STOP_LOSS_HIT" in after_loss["selfCorrectionLog"][0]["trigger"]
    assert after_loss["selfCorrectionLog"][0]["nextAction"] in ("COOLDOWN_15M", "CONTINUE_SCANNING")

    # Simulate a Target 1 win -> must reinforce weight & clear cooldown to CONTINUE_SCANNING
    win_pos = {
        **dummy_pos,
        "id": "MAI-TEST2",
        "regime": "TRENDING_EXPANSION",
        "entryPrice": 100.0,
        "mfePrice": 130.0,
    }
    engine.state["openPositions"].append(win_pos)
    engine._close_and_learn(win_pos, exit_price=125.0, exit_reason="TARGET_1_HIT")
    after_win = engine.get_status("NIFTY 50")
    assert after_win["metrics"]["closedTradesCount"] == 2
    assert after_win["selfCorrectionLog"][0]["nextAction"] == "CONTINUE_SCANNING"


def test_master_ai_sensex_governance_lock(tmp_path):
    engine = MasterAIEngine(
        state_path=str(tmp_path / "s.json"),
        dataset_path=str(tmp_path / "d.json"),
    )
    res = asyncio.run(engine.evaluate_and_trade("SENSEX", provider=None))
    assert res["qualified"] is False
    assert res["action"] == "NO_TRADE"
    assert "SENSEX_GOVERNANCE_LOCK" in res["reason"]
