"""Independent SQLite persistence and singleton lock for AIVOLVE Guardian AI."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from app.data.market_calendar import MarketCalendar

DEFAULT_GUARDIAN_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "guardian_ai.db",
)


class GuardianDatabase:
    """Thread-safe SQLite store isolated from active trading engine state files."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db_path = db_path or DEFAULT_GUARDIAN_DB_PATH
        self._lock = threading.RLock()
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterable[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(self.db_path, timeout=15.0)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            cur = conn.cursor()
            cur.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS guardian_heartbeats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pid INTEGER NOT NULL,
                    cycle_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    latency_ms REAL NOT NULL DEFAULT 0.0,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_findings (
                    finding_id TEXT PRIMARY KEY,
                    agent TEXT NOT NULL,
                    title TEXT NOT NULL,
                    engine TEXT NOT NULL,
                    status TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_engine_scorecards (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cycle_id TEXT NOT NULL,
                    engine_id TEXT NOT NULL,
                    health TEXT NOT NULL,
                    evaluations_completed INTEGER NOT NULL DEFAULT 0,
                    qualified_decisions INTEGER NOT NULL DEFAULT 0,
                    rejected_decisions INTEGER NOT NULL DEFAULT 0,
                    first_blocking_gate TEXT,
                    data_availability TEXT NOT NULL,
                    open_count INTEGER NOT NULL DEFAULT 0,
                    closed_count INTEGER NOT NULL DEFAULT 0,
                    gross_pnl REAL NOT NULL DEFAULT 0.0,
                    costs REAL NOT NULL DEFAULT 0.0,
                    net_pnl REAL NOT NULL DEFAULT 0.0,
                    unrealized_pnl REAL NOT NULL DEFAULT 0.0,
                    cash REAL NOT NULL DEFAULT 0.0,
                    equity REAL NOT NULL DEFAULT 0.0,
                    drawdown_pct REAL NOT NULL DEFAULT 0.0,
                    risk_usage_pct REAL NOT NULL DEFAULT 0.0,
                    win_rate REAL NOT NULL DEFAULT 0.0,
                    expectancy_r REAL NOT NULL DEFAULT 0.0,
                    last_scan TEXT,
                    latency_ms REAL NOT NULL DEFAULT 0.0,
                    telemetry_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_constituent_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    index_name TEXT NOT NULL,
                    coverage_status TEXT NOT NULL,
                    weight_provenance TEXT NOT NULL,
                    observed_index_change_pct REAL,
                    modeled_net_pct REAL,
                    modeled_net_points REAL,
                    residual_pct REAL,
                    breadth_json TEXT NOT NULL,
                    top_pos_json TEXT NOT NULL,
                    top_neg_json TEXT NOT NULL,
                    sector_json TEXT NOT NULL,
                    alerts_json TEXT NOT NULL,
                    cross_engine_conflicts_json TEXT NOT NULL,
                    items_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_trade_autopsies (
                    trade_id TEXT PRIMARY KEY,
                    engine_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    contract_symbol TEXT,
                    setup_strategy TEXT,
                    regime TEXT,
                    gross_pnl REAL NOT NULL DEFAULT 0.0,
                    net_pnl REAL NOT NULL DEFAULT 0.0,
                    mfe_pct REAL NOT NULL DEFAULT 0.0,
                    mae_pct REAL NOT NULL DEFAULT 0.0,
                    exit_reason TEXT,
                    outcome_type TEXT NOT NULL,
                    primary_hypotheses_json TEXT NOT NULL,
                    supporting_evidence_json TEXT NOT NULL,
                    contradictory_evidence_json TEXT NOT NULL,
                    uncertainty TEXT NOT NULL,
                    repeating_mistake_category TEXT NOT NULL,
                    suggested_improvement TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_exit_research (
                    trade_id TEXT PRIMARY KEY,
                    engine_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    lots INTEGER NOT NULL DEFAULT 1,
                    entry_price REAL NOT NULL,
                    t1_price REAL NOT NULL,
                    mfe_price REAL NOT NULL,
                    actual_exit_price REAL NOT NULL,
                    t1_pnl REAL,
                    hold_t2_pnl REAL,
                    actual_pnl REAL NOT NULL,
                    giveback_pct REAL NOT NULL DEFAULT 0.0,
                    rationale TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_indicators (
                    indicator_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    definition TEXT NOT NULL,
                    required_data TEXT NOT NULL,
                    sample_history TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    measures TEXT NOT NULL,
                    useful_when TEXT NOT NULL,
                    limitations TEXT NOT NULL,
                    false_signals TEXT NOT NULL,
                    overlaps_json TEXT NOT NULL,
                    setup_strategies_json TEXT NOT NULL,
                    performance_evidence TEXT NOT NULL,
                    forward_samples INTEGER NOT NULL DEFAULT 0,
                    validation_status TEXT NOT NULL,
                    is_safety_gate INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_proposals (
                    proposal_id TEXT PRIMARY KEY,
                    finding_id TEXT NOT NULL,
                    engine TEXT NOT NULL,
                    title TEXT NOT NULL,
                    root_cause TEXT NOT NULL,
                    suggested_change TEXT NOT NULL,
                    supporting_evidence TEXT NOT NULL,
                    expected_improvement TEXT NOT NULL,
                    regression_risks TEXT NOT NULL,
                    test_results TEXT NOT NULL,
                    backtest_comparison TEXT NOT NULL,
                    protected_data_impact TEXT NOT NULL,
                    rollback_procedure TEXT NOT NULL,
                    approval_required INTEGER NOT NULL DEFAULT 1,
                    approval_status TEXT NOT NULL DEFAULT 'PENDING',
                    deployment_status TEXT NOT NULL DEFAULT 'PROPOSED',
                    sandbox_patch_path TEXT,
                    approved_by TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_memory (
                    memory_id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    source TEXT NOT NULL,
                    affected_engine TEXT NOT NULL,
                    regime TEXT NOT NULL,
                    sample_count INTEGER NOT NULL DEFAULT 0,
                    confidence TEXT NOT NULL,
                    status TEXT NOT NULL,
                    version TEXT NOT NULL,
                    observation TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_daily_reports (
                    report_date TEXT PRIMARY KEY,
                    summary_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_policy_permissions (
                    policy_id TEXT PRIMARY KEY,
                    allowed_files_json TEXT NOT NULL,
                    permitted_action TEXT NOT NULL,
                    required_tests TEXT NOT NULL,
                    max_retries INTEGER NOT NULL DEFAULT 2,
                    expiry_iso TEXT NOT NULL,
                    audit_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_chat_sessions (
                    session_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guardian_chat_messages (
                    message_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    status TEXT NOT NULL,
                    citations_json TEXT NOT NULL DEFAULT '[]',
                    model_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES guardian_chat_sessions(session_id)
                );
                CREATE INDEX IF NOT EXISTS idx_guardian_chat_messages_session
                    ON guardian_chat_messages(session_id, created_at);
                """
            )

    def now_iso(self) -> str:
        return MarketCalendar.now_ist().isoformat()

    def create_chat_session(self, created_by: str, title: str = "New Guardian chat") -> Dict[str, Any]:
        now = self.now_iso()
        session_id = f"GCHAT-{uuid.uuid4().hex[:12].upper()}"
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO guardian_chat_sessions (session_id, title, created_by, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, title[:120], created_by, now, now),
            )
        return self.get_chat_session(session_id) or {}

    def get_chat_sessions(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT s.*, COUNT(m.message_id) AS message_count
                   FROM guardian_chat_sessions s LEFT JOIN guardian_chat_messages m ON m.session_id=s.session_id
                   GROUP BY s.session_id ORDER BY s.updated_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_chat_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM guardian_chat_sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not row:
                return None
            session = dict(row)
            messages = conn.execute(
                "SELECT * FROM guardian_chat_messages WHERE session_id = ? ORDER BY created_at, rowid",
                (session_id,),
            ).fetchall()
            session["messages"] = []
            for message in messages:
                item = dict(message)
                item["citations"] = json.loads(item.pop("citations_json") or "[]")
                item["model"] = json.loads(item.pop("model_json") or "{}")
                session["messages"].append(item)
            return session

    def add_chat_message(
        self, session_id: str, role: str, content: str, status: str = "COMPLETE",
        citations: Optional[List[Dict[str, Any]]] = None, model: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if role not in ("user", "assistant"):
            raise ValueError("Unsupported chat role")
        now = self.now_iso()
        message_id = f"GMSG-{uuid.uuid4().hex[:16].upper()}"
        with self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM guardian_chat_sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not exists:
                raise KeyError(session_id)
            conn.execute(
                """INSERT INTO guardian_chat_messages
                   (message_id, session_id, role, content, status, citations_json, model_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (message_id, session_id, role, content, status, json.dumps(citations or []), json.dumps(model or {}), now),
            )
            conn.execute("UPDATE guardian_chat_sessions SET updated_at = ? WHERE session_id = ?", (now, session_id))
            if role == "user":
                conn.execute(
                    "UPDATE guardian_chat_sessions SET title = ? WHERE session_id = ? AND title = 'New Guardian chat'",
                    (content.strip().replace("\n", " ")[:80] or "Guardian chat", session_id),
                )
        return {"message_id": message_id, "session_id": session_id, "role": role, "content": content,
                "status": status, "citations": citations or [], "model": model or {}, "created_at": now}

    def delete_chat_session(self, session_id: str) -> bool:
        with self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM guardian_chat_sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not exists:
                return False
            conn.execute("DELETE FROM guardian_chat_messages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM guardian_chat_sessions WHERE session_id = ?", (session_id,))
            return True

    def record_heartbeat(self, pid: int, cycle_id: str, status: str, latency_ms: float, details: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guardian_heartbeats (pid, cycle_id, status, latency_ms, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (pid, cycle_id, status, round(latency_ms, 2), json.dumps(details), self.now_iso()),
            )

    def get_recent_heartbeats(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM guardian_heartbeats ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["details"] = json.loads(d.pop("details_json") or "{}")
                out.append(d)
            return out

    def upsert_finding(
        self,
        finding_id: str,
        agent: str,
        title: str,
        engine: str,
        status: str,
        severity: str,
        evidence: Dict[str, Any],
    ) -> None:
        now = self.now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT first_seen FROM guardian_findings WHERE finding_id = ?", (finding_id,)
            ).fetchone()
            first_seen = existing["first_seen"] if existing else now
            conn.execute(
                """
                INSERT INTO guardian_findings (
                    finding_id, agent, title, engine, status, severity, evidence_json, first_seen, last_seen
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(finding_id) DO UPDATE SET
                    agent=excluded.agent,
                    title=excluded.title,
                    engine=excluded.engine,
                    status=excluded.status,
                    severity=excluded.severity,
                    evidence_json=excluded.evidence_json,
                    last_seen=excluded.last_seen
                """,
                (finding_id, agent, title, engine, status, severity, json.dumps(evidence), first_seen, now),
            )

    def get_findings(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM guardian_findings ORDER BY last_seen DESC"
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["evidence"] = json.loads(d.pop("evidence_json") or "{}")
                out.append(d)
            return out

    def save_engine_scorecard(self, cycle_id: str, card: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guardian_engine_scorecards (
                    cycle_id, engine_id, health, evaluations_completed, qualified_decisions,
                    rejected_decisions, first_blocking_gate, data_availability, open_count,
                    closed_count, gross_pnl, costs, net_pnl, unrealized_pnl, cash, equity,
                    drawdown_pct, risk_usage_pct, win_rate, expectancy_r, last_scan,
                    latency_ms, telemetry_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cycle_id,
                    card["engineId"],
                    card["health"],
                    int(card.get("evaluationsCompleted", 0)),
                    int(card.get("qualifiedDecisions", 0)),
                    int(card.get("rejectedDecisions", 0)),
                    card.get("firstBlockingGate"),
                    card.get("dataAvailability", "UNKNOWN"),
                    int(card.get("openCount", 0)),
                    int(card.get("closedCount", 0)),
                    float(card.get("grossPnl", 0.0)),
                    float(card.get("costs", 0.0)),
                    float(card.get("netPnl", 0.0)),
                    float(card.get("unrealizedPnl", 0.0)),
                    float(card.get("cash", 0.0)),
                    float(card.get("equity", 0.0)),
                    float(card.get("drawdownPct", 0.0)),
                    float(card.get("riskUsagePct", 0.0)),
                    float(card.get("winRate", 0.0)),
                    float(card.get("expectancyR", 0.0)),
                    card.get("lastScan"),
                    float(card.get("latencyMs", 0.0)),
                    json.dumps(card.get("telemetry", {})),
                    self.now_iso(),
                ),
            )

    def get_latest_scorecards(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT s.* FROM guardian_engine_scorecards s
                INNER JOIN (
                    SELECT engine_id, MAX(id) AS max_id
                    FROM guardian_engine_scorecards
                    GROUP BY engine_id
                ) latest ON s.id = latest.max_id
                ORDER BY s.engine_id
                """
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["telemetry"] = json.loads(d.pop("telemetry_json") or "{}")
                out.append(d)
            return out

    def save_constituent_snapshot(self, index_name: str, snap: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guardian_constituent_snapshots (
                    index_name, coverage_status, weight_provenance, observed_index_change_pct,
                    modeled_net_pct, modeled_net_points, residual_pct, breadth_json,
                    top_pos_json, top_neg_json, sector_json, alerts_json,
                    cross_engine_conflicts_json, items_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    index_name,
                    snap.get("coverageStatus", "DATA_UNAVAILABLE"),
                    snap.get("weightProvenance", "UNAVAILABLE"),
                    snap.get("observedIndexChangePct"),
                    snap.get("modeledNetPct"),
                    snap.get("modeledNetPoints"),
                    snap.get("residualPct"),
                    json.dumps(snap.get("breadth", {})),
                    json.dumps(snap.get("topPositive", [])),
                    json.dumps(snap.get("topNegative", [])),
                    json.dumps(snap.get("sectorContribution", [])),
                    json.dumps(snap.get("alerts", [])),
                    json.dumps(snap.get("crossEngineConflicts", [])),
                    json.dumps(snap.get("items", [])),
                    self.now_iso(),
                ),
            )

    def get_latest_constituent_snapshot(self, index_name: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM guardian_constituent_snapshots WHERE index_name = ? ORDER BY id DESC LIMIT 1",
                (index_name,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["breadth"] = json.loads(d.pop("breadth_json") or "{}")
            d["topPositive"] = json.loads(d.pop("top_pos_json") or "[]")
            d["topNegative"] = json.loads(d.pop("top_neg_json") or "[]")
            d["sectorContribution"] = json.loads(d.pop("sector_json") or "[]")
            d["alerts"] = json.loads(d.pop("alerts_json") or "[]")
            d["crossEngineConflicts"] = json.loads(d.pop("cross_engine_conflicts_json") or "[]")
            d["items"] = json.loads(d.pop("items_json") or "[]")
            return d

    def upsert_autopsy(self, autopsy: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guardian_trade_autopsies (
                    trade_id, engine_id, symbol, contract_symbol, setup_strategy, regime,
                    gross_pnl, net_pnl, mfe_pct, mae_pct, exit_reason, outcome_type,
                    primary_hypotheses_json, supporting_evidence_json, contradictory_evidence_json,
                    uncertainty, repeating_mistake_category, suggested_improvement, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trade_id) DO UPDATE SET
                    outcome_type=excluded.outcome_type,
                    primary_hypotheses_json=excluded.primary_hypotheses_json,
                    supporting_evidence_json=excluded.supporting_evidence_json,
                    contradictory_evidence_json=excluded.contradictory_evidence_json,
                    repeating_mistake_category=excluded.repeating_mistake_category,
                    suggested_improvement=excluded.suggested_improvement
                """,
                (
                    autopsy["tradeId"],
                    autopsy["engineId"],
                    autopsy["symbol"],
                    autopsy.get("contractSymbol"),
                    autopsy.get("setupStrategy"),
                    autopsy.get("regime"),
                    float(autopsy.get("grossPnl", 0.0)),
                    float(autopsy.get("netPnl", 0.0)),
                    float(autopsy.get("mfePct", 0.0)),
                    float(autopsy.get("maePct", 0.0)),
                    autopsy.get("exitReason"),
                    autopsy["outcomeType"],
                    json.dumps(autopsy.get("primaryHypotheses", [])),
                    json.dumps(autopsy.get("supportingEvidence", [])),
                    json.dumps(autopsy.get("contradictoryEvidence", [])),
                    autopsy.get("uncertainty", "MODERATE"),
                    autopsy.get("repeatingMistakeCategory", "NONE"),
                    autopsy.get("suggestedImprovement", ""),
                    self.now_iso(),
                ),
            )

    def get_autopsies(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM guardian_trade_autopsies ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["primaryHypotheses"] = json.loads(d.pop("primary_hypotheses_json") or "[]")
                d["supportingEvidence"] = json.loads(d.pop("supporting_evidence_json") or "[]")
                d["contradictoryEvidence"] = json.loads(d.pop("contradictory_evidence_json") or "[]")
                out.append(d)
            return out

    def upsert_exit_research(self, item: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guardian_exit_research (
                    trade_id, engine_id, symbol, decision, lots, entry_price, t1_price,
                    mfe_price, actual_exit_price, t1_pnl, hold_t2_pnl, actual_pnl,
                    giveback_pct, rationale, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trade_id) DO UPDATE SET
                    decision=excluded.decision,
                    t1_pnl=excluded.t1_pnl,
                    hold_t2_pnl=excluded.hold_t2_pnl,
                    giveback_pct=excluded.giveback_pct,
                    rationale=excluded.rationale
                """,
                (
                    item["tradeId"],
                    item["engineId"],
                    item["symbol"],
                    item["decision"],
                    int(item.get("lots", 1)),
                    float(item["entryPrice"]),
                    float(item["t1Price"]),
                    float(item["mfePrice"]),
                    float(item["actualExitPrice"]),
                    item.get("t1Pnl"),
                    item.get("holdT2Pnl"),
                    float(item["actualPnl"]),
                    float(item.get("givebackPct", 0.0)),
                    item["rationale"],
                    self.now_iso(),
                ),
            )

    def get_exit_research(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM guardian_exit_research ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_indicator(self, ind: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guardian_indicators (
                    indicator_id, name, category, definition, required_data, sample_history,
                    timeframe, measures, useful_when, limitations, false_signals,
                    overlaps_json, setup_strategies_json, performance_evidence,
                    forward_samples, validation_status, is_safety_gate, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(indicator_id) DO UPDATE SET
                    performance_evidence=excluded.performance_evidence,
                    forward_samples=excluded.forward_samples,
                    validation_status=excluded.validation_status,
                    updated_at=excluded.updated_at
                """,
                (
                    ind["indicatorId"],
                    ind["name"],
                    ind["category"],
                    ind["definition"],
                    ind["requiredData"],
                    ind["sampleHistory"],
                    ind["timeframe"],
                    ind["measures"],
                    ind["usefulWhen"],
                    ind["limitations"],
                    ind["falseSignals"],
                    json.dumps(ind.get("overlaps", [])),
                    json.dumps(ind.get("setupStrategies", [])),
                    ind.get("performanceEvidence", "UNMEASURED"),
                    int(ind.get("forwardSamples", 0)),
                    ind["validationStatus"],
                    1 if ind.get("isSafetyGate") else 0,
                    self.now_iso(),
                ),
            )

    def get_indicators(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM guardian_indicators ORDER BY category, name").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["overlaps"] = json.loads(d.pop("overlaps_json") or "[]")
                d["setupStrategies"] = json.loads(d.pop("setup_strategies_json") or "[]")
                d["isSafetyGate"] = bool(d["is_safety_gate"])
                out.append(d)
            return out

    def upsert_proposal(self, prop: Dict[str, Any]) -> None:
        now = self.now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT created_at, approval_status, deployment_status, approved_by FROM guardian_proposals WHERE proposal_id = ?",
                (prop["proposalId"],),
            ).fetchone()
            created_at = existing["created_at"] if existing else now
            approval_status = existing["approval_status"] if existing else prop.get("approvalStatus", "PENDING")
            deployment_status = existing["deployment_status"] if existing else prop.get("deploymentStatus", "PROPOSED")
            approved_by = existing["approved_by"] if existing else prop.get("approvedBy")
            conn.execute(
                """
                INSERT INTO guardian_proposals (
                    proposal_id, finding_id, engine, title, root_cause, suggested_change,
                    supporting_evidence, expected_improvement, regression_risks, test_results,
                    backtest_comparison, protected_data_impact, rollback_procedure,
                    approval_required, approval_status, deployment_status, sandbox_patch_path,
                    approved_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(proposal_id) DO UPDATE SET
                    root_cause=excluded.root_cause,
                    suggested_change=excluded.suggested_change,
                    supporting_evidence=excluded.supporting_evidence,
                    test_results=excluded.test_results,
                    sandbox_patch_path=excluded.sandbox_patch_path,
                    updated_at=excluded.updated_at
                """,
                (
                    prop["proposalId"],
                    prop["findingId"],
                    prop["engine"],
                    prop["title"],
                    prop["rootCause"],
                    prop["suggestedChange"],
                    prop["supportingEvidence"],
                    prop["expectedImprovement"],
                    prop["regressionRisks"],
                    prop["testResults"],
                    prop["backtestComparison"],
                    prop["protectedDataImpact"],
                    prop["rollbackProcedure"],
                    1 if prop.get("approvalRequired", True) else 0,
                    approval_status,
                    deployment_status,
                    prop.get("sandboxPatchPath"),
                    approved_by,
                    created_at,
                    now,
                ),
            )

    def get_proposals(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM guardian_proposals ORDER BY updated_at DESC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["approvalRequired"] = bool(d["approval_required"])
                out.append(d)
            return out

    def set_proposal_approval(self, proposal_id: str, approved: bool, operator: str) -> Optional[Dict[str, Any]]:
        status_val = "APPROVED" if approved else "REJECTED"
        deploy_val = "AUTHORIZED_READY" if approved else "REJECTED"
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE guardian_proposals
                SET approval_status = ?, deployment_status = ?, approved_by = ?, updated_at = ?
                WHERE proposal_id = ?
                """,
                (status_val, deploy_val, operator, self.now_iso(), proposal_id),
            )
            row = conn.execute("SELECT * FROM guardian_proposals WHERE proposal_id = ?", (proposal_id,)).fetchone()
            return dict(row) if row else None

    def mark_proposal_deployed(self, proposal_id: str, deploy_status: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            conn.execute(
                "UPDATE guardian_proposals SET deployment_status = ?, updated_at = ? WHERE proposal_id = ?",
                (deploy_status, self.now_iso(), proposal_id),
            )
            row = conn.execute("SELECT * FROM guardian_proposals WHERE proposal_id = ?", (proposal_id,)).fetchone()
            return dict(row) if row else None

    def upsert_memory(self, mem: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guardian_memory (
                    memory_id, category, source, affected_engine, regime, sample_count,
                    confidence, status, version, observation, evidence_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(memory_id) DO UPDATE SET
                    sample_count=excluded.sample_count,
                    confidence=excluded.confidence,
                    status=excluded.status,
                    observation=excluded.observation,
                    evidence_json=excluded.evidence_json
                """,
                (
                    mem["memoryId"],
                    mem["category"],
                    mem["source"],
                    mem["affectedEngine"],
                    mem.get("regime", "ALL"),
                    int(mem.get("sampleCount", 0)),
                    mem.get("confidence", "MODERATE"),
                    mem.get("status", "ACTIVE"),
                    mem.get("version", "v3.0"),
                    mem["observation"],
                    json.dumps(mem.get("evidence", {})),
                    self.now_iso(),
                ),
            )

    def get_memories(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM guardian_memory ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["evidence"] = json.loads(d.pop("evidence_json") or "{}")
                out.append(d)
            return out

    def save_daily_report(self, report_date: str, summary: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guardian_daily_reports (report_date, summary_json, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(report_date) DO UPDATE SET
                    summary_json=excluded.summary_json,
                    created_at=excluded.created_at
                """,
                (report_date, json.dumps(summary), self.now_iso()),
            )

    def get_latest_daily_report(self) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM guardian_daily_reports ORDER BY report_date DESC LIMIT 1"
            ).fetchone()
            if not row:
                return None
            return json.loads(row["summary_json"])
