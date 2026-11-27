"""
AIVOLVE v3.0 — STEP 3.1: Multiprocess Paper Trading Safety & Concurrency Audit
Verifies:
1. Concurrent distinct admissions across independent OS processes
2. Duplicate request IDs handled idempotently across processes
3. Conflicting payload with identical request ID rejected with IDEMPOTENT_PAYLOAD_MISMATCH
4. Account balance consistency under concurrent mutations (no lost updates)
5. Zero missing acknowledged positions
6. Lock timeout behavior under sustained lock contention
7. Persistence failure recovery from corrupted disk states
8. Engine restart and idempotency cache rehydration across lifecycles
9. Partial exit and full close contention atomicity
10. Windows MSVCRT file-locking acquisition and release semantics
"""

import os
import json
import time
import pytest
from multiprocessing import get_context


# =========================================================================
# TOP-LEVEL PICKLEABLE WORKERS (REQUIRED FOR WINDOWS SPAWN CONTEXT)
# =========================================================================

def _worker_open_distinct(storage_path: str, proc_idx: int, strike: float, result_queue):
    """Worker opening a unique contract in a dedicated OS process."""
    try:
        from app.data.market_calendar import MarketCalendar
        MarketCalendar.is_market_open = lambda: True
        from app.options.paper_trading.paper_engine import PaperTradingEngine
        engine = PaperTradingEngine(storage_path=storage_path)
        contract = f"NIFTY26NOV{int(strike)}CE"
        res = engine.open_position(
            instrument="NIFTY 50",
            contract_symbol=contract,
            bias="CE",
            strike=strike,
            expiry="26NOV2026",
            entry_premium=100.0,
            lots=1,
            lot_size=65,
            signal_id=f"SIG-PROC-{proc_idx}",
            request_id=f"REQ-DISTINCT-{proc_idx}",
        )
        result_queue.put((proc_idx, res))
    except Exception as e:
        result_queue.put((proc_idx, {"success": False, "error": str(e)}))


def _worker_open_same_request_id(storage_path: str, proc_idx: int, request_id: str, result_queue):
    """Worker submitting an identical order with duplicate request_id."""
    try:
        from app.data.market_calendar import MarketCalendar
        MarketCalendar.is_market_open = lambda: True
        from app.options.paper_trading.paper_engine import PaperTradingEngine
        engine = PaperTradingEngine(storage_path=storage_path)
        res = engine.open_position(
            instrument="NIFTY 50",
            contract_symbol="NIFTY26NOV25000CE",
            bias="CE",
            strike=25000.0,
            expiry="26NOV2026",
            entry_premium=100.0,
            lots=1,
            lot_size=65,
            signal_id=f"SIG-REQ-{proc_idx}",
            request_id=request_id,
        )
        result_queue.put((proc_idx, res))
    except Exception as e:
        result_queue.put((proc_idx, {"success": False, "error": str(e)}))


def _worker_open_conflicting_payload(storage_path: str, proc_idx: int, request_id: str, strike: float, result_queue):
    """Worker submitting conflicting payload for existing request_id."""
    try:
        from app.data.market_calendar import MarketCalendar
        MarketCalendar.is_market_open = lambda: True
        from app.options.paper_trading.paper_engine import PaperTradingEngine
        engine = PaperTradingEngine(storage_path=storage_path)
        res = engine.open_position(
            instrument="NIFTY 50",
            contract_symbol=f"NIFTY26NOV{int(strike)}CE",
            bias="CE",
            strike=strike,
            expiry="26NOV2026",
            entry_premium=100.0,
            lots=1,
            lot_size=65,
            signal_id=f"SIG-CONF-{proc_idx}",
            request_id=request_id,
        )
        result_queue.put((proc_idx, res))
    except Exception as e:
        result_queue.put((proc_idx, {"success": False, "error": str(e)}))


def _worker_partial_exit_run(storage_path: str, proc_idx: int, position_id: str, lots: int, request_id: str, result_queue):
    """Worker attempting partial exit on shared position."""
    try:
        from app.data.market_calendar import MarketCalendar
        MarketCalendar.is_market_open = lambda: True
        from app.options.paper_trading.paper_engine import PaperTradingEngine
        engine = PaperTradingEngine(storage_path=storage_path)
        res = engine.execute_partial_exit(
            position_id=position_id,
            exit_lots=lots,
            exit_price=120.0,
            exit_label="PROFIT_TARGET_1",
            request_id=request_id,
        )
        result_queue.put((proc_idx, res))
    except Exception as e:
        result_queue.put((proc_idx, {"success": False, "error": str(e)}))


def _worker_hold_file_lock(storage_path: str, hold_duration: float, started_queue, result_queue):
    """Worker acquiring interprocess lock and holding it intentionally."""
    try:
        from app.options.paper_trading.paper_engine import PaperTradingEngine
        engine = PaperTradingEngine(storage_path=storage_path)
        with engine._interprocess_lock(timeout=2.0):
            started_queue.put(True)
            time.sleep(hold_duration)
        result_queue.put(True)
    except Exception as e:
        result_queue.put(str(e))


# =========================================================================
# TEST CASES
# =========================================================================

def test_01_multiprocess_concurrent_distinct_admissions(tmp_path):
    """1. Concurrent distinct admissions across independent OS processes succeed without corruption."""
    storage = str(tmp_path / "paper_distinct.json")
    from app.options.paper_trading.paper_engine import PaperTradingEngine
    engine = PaperTradingEngine(storage_path=storage)
    engine.reset_account(initial_capital=500000.0)

    ctx = get_context("spawn")
    queue = ctx.Queue()

    num_processes = 4
    strikes = [25100.0, 25200.0, 25300.0, 25400.0]
    processes = []
    for i in range(num_processes):
        p = ctx.Process(target=_worker_open_distinct, args=(storage, i, strikes[i], queue))
        processes.append(p)

    for p in processes:
        p.start()
    for p in processes:
        p.join(timeout=10)

    results = []
    while not queue.empty():
        results.append(queue.get())

    assert len(results) == num_processes
    successes = [r for idx, r in results if r.get("success") is True]
    assert len(successes) == num_processes

    # Disk state verification
    reloaded = PaperTradingEngine(storage_path=storage)
    assert len(reloaded.state["openPositions"]) == num_processes
    expected_balance = 500000.0 - (num_processes * 100.0 * 65)
    assert reloaded.state["balance"] == expected_balance


def test_02_multiprocess_duplicate_request_id_concurrency(tmp_path):
    """2. Concurrent duplicate request IDs return idempotent replay for redundant processes."""
    storage = str(tmp_path / "paper_dup_req.json")
    from app.options.paper_trading.paper_engine import PaperTradingEngine
    engine = PaperTradingEngine(storage_path=storage)
    engine.reset_account(initial_capital=500000.0)

    ctx = get_context("spawn")
    queue = ctx.Queue()

    num_processes = 4
    dup_req_id = "REQ-IDEMPOTENT-SHARED"
    processes = []
    for i in range(num_processes):
        p = ctx.Process(target=_worker_open_same_request_id, args=(storage, i, dup_req_id, queue))
        processes.append(p)

    for p in processes:
        p.start()
    for p in processes:
        p.join(timeout=10)

    results = []
    while not queue.empty():
        results.append(queue.get())

    assert len(results) == num_processes
    successes = [r for idx, r in results if r.get("success") is True]
    idempotent_replays = [r for idx, r in results if r.get("reason") in ["DUPLICATE_REQUEST_ID", "DUPLICATE_ACTIVE_CONTRACT"]]

    # Exactly 1 process opened the position; remaining 3 got idempotent/duplicate rejection
    assert len(successes) == 1
    assert len(idempotent_replays) == (num_processes - 1)

    # Disk state has exactly 1 position and balance deducted only once
    reloaded = PaperTradingEngine(storage_path=storage)
    assert len(reloaded.state["openPositions"]) == 1
    assert reloaded.state["balance"] == 500000.0 - (100.0 * 65)


def test_03_multiprocess_conflicting_payload_rejection(tmp_path):
    """3. Same request ID with conflicting payload is strictly rejected across processes."""
    storage = str(tmp_path / "paper_conflict.json")
    from app.data.market_calendar import MarketCalendar
    MarketCalendar.is_market_open = lambda: True
    from app.options.paper_trading.paper_engine import PaperTradingEngine
    engine = PaperTradingEngine(storage_path=storage)
    engine.reset_account(initial_capital=500000.0)

    # Process 1 opens with strike 25000
    res1 = engine.open_position(
        instrument="NIFTY 50",
        contract_symbol="NIFTY26NOV25000CE",
        bias="CE",
        strike=25000.0,
        expiry="26NOV2026",
        entry_premium=100.0,
        lots=1,
        lot_size=65,
        signal_id="SIG-1",
        request_id="REQ-SAME-ID",
    )
    assert res1["success"] is True

    # Process 2 attempts with same request_id but strike 25500
    ctx = get_context("spawn")
    queue = ctx.Queue()
    p = ctx.Process(target=_worker_open_conflicting_payload, args=(storage, 2, "REQ-SAME-ID", 25500.0, queue))
    p.start()
    p.join(timeout=10)

    _, res2 = queue.get()
    assert res2["success"] is False
    assert res2.get("reason") == "IDEMPOTENT_PAYLOAD_MISMATCH"


def test_04_multiprocess_account_balance_consistency(tmp_path):
    """4. Account balance is perfectly consistent with zero lost updates across concurrent workers."""
    storage = str(tmp_path / "paper_balance.json")
    from app.options.paper_trading.paper_engine import PaperTradingEngine
    engine = PaperTradingEngine(storage_path=storage)
    engine.reset_account(initial_capital=500000.0)

    ctx = get_context("spawn")
    queue = ctx.Queue()

    num_processes = 3
    strikes = [25100.0, 25200.0, 25300.0]
    processes = [ctx.Process(target=_worker_open_distinct, args=(storage, i, strikes[i], queue)) for i in range(num_processes)]
    for p in processes:
        p.start()
    for p in processes:
        p.join(timeout=10)

    reloaded = PaperTradingEngine(storage_path=storage)
    total_cost = sum(100.0 * 65 for _ in range(num_processes))
    assert reloaded.state["balance"] == 500000.0 - total_cost


def test_05_multiprocess_no_missing_acknowledged_position(tmp_path):
    """5. Every position acknowledged with success=True exists on disk."""
    storage = str(tmp_path / "paper_ack.json")
    from app.options.paper_trading.paper_engine import PaperTradingEngine
    engine = PaperTradingEngine(storage_path=storage)
    engine.reset_account(initial_capital=500000.0)

    ctx = get_context("spawn")
    queue = ctx.Queue()

    num_processes = 3
    strikes = [25100.0, 25200.0, 25300.0]
    processes = [ctx.Process(target=_worker_open_distinct, args=(storage, i, strikes[i], queue)) for i in range(num_processes)]
    for p in processes:
        p.start()
    for p in processes:
        p.join(timeout=10)

    results = [queue.get() for _ in range(num_processes)]
    acknowledged_ids = [r["position"]["id"] for idx, r in results if r.get("success") is True]

    reloaded = PaperTradingEngine(storage_path=storage)
    disk_ids = [p["id"] for p in reloaded.state["openPositions"]]
    for ack_id in acknowledged_ids:
        assert ack_id in disk_ids


def test_06_multiprocess_lock_timeout_handling(tmp_path):
    """6. Lock acquisition times out cleanly when another process holds lock past timeout limit."""
    storage = str(tmp_path / "paper_lock_timeout.json")
    from app.options.paper_trading.paper_engine import PaperTradingEngine
    engine = PaperTradingEngine(storage_path=storage)
    engine.reset_account(initial_capital=500000.0)

    ctx = get_context("spawn")
    started_queue = ctx.Queue()
    holder_res_queue = ctx.Queue()

    # Worker holds lock for 1.5 seconds
    holder_proc = ctx.Process(target=_worker_hold_file_lock, args=(storage, 1.5, started_queue, holder_res_queue))
    holder_proc.start()

    # Wait until holder confirms lock acquired (10s on Windows)
    assert started_queue.get(timeout=10) is True

    # Main process attempts to acquire lock with short timeout 0.2s -> must raise TimeoutError
    with pytest.raises(TimeoutError) as exc_info:
        with engine._interprocess_lock(timeout=0.2):
            pass
    assert "timeout" in str(exc_info.value).lower()

    holder_proc.join(timeout=5)


def test_07_multiprocess_persistence_failure_recovery(tmp_path):
    """7. Engine handles corrupted state file by backing up and restoring default state cleanly."""
    storage = str(tmp_path / "paper_corrupted.json")
    # Write invalid JSON
    with open(storage, "w", encoding="utf-8") as f:
        f.write('{"openPositions": [{"id": "corrupted", "unterminated')

    from app.options.paper_trading.paper_engine import PaperTradingEngine
    engine = PaperTradingEngine(storage_path=storage)

    # Must initialize default state without crashing
    assert "openPositions" in engine.state
    assert engine.state["openPositions"] == []
    assert engine.state["balance"] >= 0.0


def test_08_multiprocess_restart_and_state_recovery(tmp_path):
    """8. New engine instance rehydrates state, closed trades, and idempotency caches correctly."""
    storage = str(tmp_path / "paper_restart.json")
    from app.data.market_calendar import MarketCalendar
    MarketCalendar.is_market_open = lambda: True
    from app.options.paper_trading.paper_engine import PaperTradingEngine

    # Instance 1 opens position
    engine1 = PaperTradingEngine(storage_path=storage)
    engine1.reset_account(initial_capital=500000.0)
    res = engine1.open_position(
        instrument="NIFTY 50",
        contract_symbol="NIFTY26NOV25000CE",
        bias="CE",
        strike=25000.0,
        expiry="26NOV2026",
        entry_premium=100.0,
        lots=1,
        lot_size=65,
        signal_id="SIG-PERSIST-1",
        request_id="REQ-PERSIST-1",
    )
    assert res["success"] is True

    # Instance 2 starts from scratch
    engine2 = PaperTradingEngine(storage_path=storage)
    assert len(engine2.state["openPositions"]) == 1
    assert "REQ-PERSIST-1" in engine2._processed_request_ids

    # Instance 2 rejects reused request_id
    res_dup = engine2.open_position(
        instrument="NIFTY 50",
        contract_symbol="NIFTY26NOV25000CE",
        bias="CE",
        strike=25000.0,
        expiry="26NOV2026",
        entry_premium=100.0,
        lots=1,
        lot_size=65,
        signal_id="SIG-PERSIST-2",
        request_id="REQ-PERSIST-1",
    )
    assert res_dup["success"] is False
    assert res_dup.get("reason") in ["DUPLICATE_REQUEST_ID", "DUPLICATE_ACTIVE_CONTRACT"]


def test_09_multiprocess_partial_exit_and_close_contention(tmp_path):
    """9. Concurrent partial exits on same position execute atomically without lot overselling."""
    storage = str(tmp_path / "paper_partial.json")
    from app.data.market_calendar import MarketCalendar
    MarketCalendar.is_market_open = lambda: True
    from app.options.paper_trading.paper_engine import PaperTradingEngine

    engine = PaperTradingEngine(storage_path=storage)
    engine.reset_account(initial_capital=500000.0)
    open_res = engine.open_position(
        instrument="NIFTY 50",
        contract_symbol="NIFTY26NOV25000CE",
        bias="CE",
        strike=25000.0,
        expiry="26NOV2026",
        entry_premium=100.0,
        lots=4,
        lot_size=65,
        signal_id="SIG-PARTIAL-BASE",
        request_id="REQ-PARTIAL-BASE",
    )
    assert open_res["success"] is True
    pos_id = open_res["position"]["id"]

    # 2 concurrent processes each partial exit 2 lots
    ctx = get_context("spawn")
    queue = ctx.Queue()
    p1 = ctx.Process(target=_worker_partial_exit_run, args=(storage, 1, pos_id, 2, "REQ-PART-1", queue))
    p2 = ctx.Process(target=_worker_partial_exit_run, args=(storage, 2, pos_id, 2, "REQ-PART-2", queue))

    p1.start()
    p2.start()
    p1.join(timeout=10)
    p2.join(timeout=10)

    res1 = queue.get()
    res2 = queue.get()
    results = [res1[1], res2[1]]

    # Both must succeed
    assert all(r.get("success") is True for r in results)

    # Total remaining lots on disk must be 0 (position moved to closedTrades)
    reloaded = PaperTradingEngine(storage_path=storage)
    assert len(reloaded.state["openPositions"]) == 0
    assert len(reloaded.state["closedTrades"]) == 1
    closed = reloaded.state["closedTrades"][0]
    assert closed["quantity"] == 4 * 65
    assert len(closed.get("partialExits", [])) == 1


def test_10_multiprocess_windows_lock_acquisition_unlock(tmp_path):
    """10. Windows MSVCRT locking acquisition, unlock, and non-blocking semantics operate cleanly."""
    storage = str(tmp_path / "paper_msvcrt.json")
    from app.options.paper_trading.paper_engine import PaperTradingEngine
    engine = PaperTradingEngine(storage_path=storage)

    # 1. Verify lock file created and contains initial byte on Windows
    with engine._interprocess_lock(timeout=1.0):
        lock_path = f"{storage}.lock"
        assert os.path.exists(lock_path)
        assert os.path.getsize(lock_path) >= 1

    # 2. Verify lock releases cleanly and subsequent lock can be acquired immediately
    with engine._interprocess_lock(timeout=1.0):
        pass
