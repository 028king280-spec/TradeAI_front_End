"""FastAPI routes for AIVOLVE Guardian AI Command Center & AI Architect."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.auth import verify_operator_authorization
from app.guardian.supervisor import guardian_supervisor

router = APIRouter(prefix="/guardian", tags=["Guardian AI"])


@router.get("/overview")
async def get_guardian_overview():
    overview = guardian_supervisor.get_overview()
    if not overview.get("scorecards"):
        await guardian_supervisor.run_audit_cycle(include_constituents=False)
        overview = guardian_supervisor.get_overview()
    return overview


@router.get("/health")
async def get_guardian_health():
    return {
        "health": guardian_supervisor.reliability.check_health(guardian_supervisor.db),
        "heartbeats": guardian_supervisor.db.get_recent_heartbeats(limit=15),
    }


@router.get("/engines")
async def get_guardian_engines():
    cards = guardian_supervisor.db.get_latest_scorecards()
    if not cards:
        res = await guardian_supervisor.run_audit_cycle(include_constituents=False)
        cards = res["scorecards"]
    return {"engines": cards}


@router.get("/constituents/{index_name}")
async def get_guardian_constituents(
    index_name: str,
    refresh: bool = Query(False),
):
    key = index_name.upper().replace(" ", "")
    if key not in ("NIFTY50", "BANKNIFTY"):
        raise HTTPException(status_code=400, detail="Supported indices: NIFTY50, BANKNIFTY")
    snap = None if refresh else guardian_supervisor.db.get_latest_constituent_snapshot(key)
    if not snap:
        snap = await guardian_supervisor.constituent_agent.analyze_index(key)
        guardian_supervisor.db.save_constituent_snapshot(key, snap)
    return snap


@router.get("/autopsies")
async def get_guardian_autopsies(limit: int = Query(50, ge=1, le=200)):
    return {"autopsies": guardian_supervisor.db.get_autopsies(limit=limit)}


@router.get("/smart-exit")
async def get_guardian_smart_exit(limit: int = Query(50, ge=1, le=200)):
    return {"exitResearch": guardian_supervisor.db.get_exit_research(limit=limit)}


@router.get("/indicators")
async def get_guardian_indicators():
    inds = guardian_supervisor.db.get_indicators()
    if not inds:
        inds = guardian_supervisor.indicator_agent.sync_catalog(guardian_supervisor.db)
    return {"indicators": inds}


@router.post("/indicators/ablation")
async def run_indicator_ablation():
    import os
    from app.guardian.auditor import DATA_DIR
    return guardian_supervisor.indicator_agent.run_isolated_ablation(
        os.path.join(DATA_DIR, "master_ai_dataset.json")
    )


@router.get("/architect/proposals")
async def get_architect_proposals():
    return {
        "findings": guardian_supervisor.db.get_findings(),
        "proposals": guardian_supervisor.db.get_proposals(),
    }


@router.post("/architect/approve/{proposal_id}")
async def approve_architect_proposal(
    proposal_id: str,
    approved: bool = Query(True),
    auth: str = Depends(verify_operator_authorization),
):
    updated = guardian_supervisor.db.set_proposal_approval(
        proposal_id=proposal_id,
        approved=approved,
        operator=f"operator:{auth[:8]}",
    )
    if not updated:
        raise HTTPException(status_code=404, detail=f"Proposal {proposal_id} not found")
    return {"success": True, "proposal": updated}


@router.post("/architect/deploy/{proposal_id}")
async def deploy_architect_proposal(
    proposal_id: str,
    auth: str = Depends(verify_operator_authorization),
):
    proposals = {p["proposal_id"]: p for p in guardian_supervisor.db.get_proposals()}
    prop = proposals.get(proposal_id)
    if not prop:
        raise HTTPException(status_code=404, detail=f"Proposal {proposal_id} not found")
    if prop.get("approval_status") != "APPROVED":
        raise HTTPException(
            status_code=403,
            detail="DEPLOYMENT_BLOCKED: Proposal requires explicit operator approval before deployment.",
        )
    updated = guardian_supervisor.db.mark_proposal_deployed(proposal_id, "AUTHORIZED_MANUAL_HANDOFF")
    return {"success": True, "proposal": updated}


@router.get("/memory")
async def get_guardian_memory():
    return {"memories": guardian_supervisor.db.get_memories(limit=100)}


@router.get("/daily-report")
async def get_guardian_daily_report():
    rep = guardian_supervisor.db.get_latest_daily_report()
    if not rep:
        res = await guardian_supervisor.run_audit_cycle(include_constituents=False)
        rep = res["dailyReport"]
    return rep


@router.post("/run-cycle")
async def trigger_guardian_cycle(
    include_constituents: bool = Query(True),
    auth: str = Depends(verify_operator_authorization),
):
    res = await guardian_supervisor.run_audit_cycle(include_constituents=include_constituents)
    return {"success": True, **res}
