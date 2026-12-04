'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { PageHeading } from '@/components/shared/PageHeading';
import {
  Activity, AlertTriangle, Brain, CheckCircle2, Cpu, Database,
  FileCode2, FlaskConical, RefreshCw, ShieldCheck, TrendingDown, TrendingUp,
} from 'lucide-react';

type TabKey =
  | 'HEALTH'
  | 'ENGINES'
  | 'CONSTITUENTS'
  | 'AUTOPSY'
  | 'INDICATORS'
  | 'SMART_EXIT'
  | 'ARCHITECT'
  | 'MEMORY'
  | 'DAILY_REPORT';

const TABS: { key: TabKey; label: string }[] = [
  { key: 'HEALTH', label: '1. System Health' },
  { key: 'ENGINES', label: '2. Four Engines' },
  { key: 'CONSTITUENTS', label: '3. NIFTY Stock Impact' },
  { key: 'AUTOPSY', label: '4. Trade Intelligence' },
  { key: 'INDICATORS', label: '5. Indicator Intelligence' },
  { key: 'SMART_EXIT', label: '6. Smart Exit Research' },
  { key: 'ARCHITECT', label: '7. AI Architect' },
  { key: 'MEMORY', label: '8. Guardian Memory' },
  { key: 'DAILY_REPORT', label: '9. Daily AI Report' },
];

export default function GuardianCommandCenterPage() {
  const [tab, setTab] = useState<TabKey>('HEALTH');
  const [data, setData] = useState<any>(null);
  const [ablation, setAblation] = useState<any>(null);
  const [constituentIdx, setConstituentIdx] = useState<'NIFTY50' | 'BANKNIFTY'>('NIFTY50');
  const [constituentSnap, setConstituentSnap] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const loadOverview = useCallback(async () => {
    setBusy(true);
    try {
      const res = await fetch('/api/guardian/overview', { cache: 'no-store' });
      if (res.ok) {
        const json = await res.json();
        setData(json);
        if (json?.constituents?.[constituentIdx]) {
          setConstituentSnap(json.constituents[constituentIdx]);
        }
      }
    } finally {
      setLoading(false);
      setBusy(false);
    }
  }, [constituentIdx]);

  const loadConstituents = useCallback(async (idx: 'NIFTY50' | 'BANKNIFTY', refresh = false) => {
    setBusy(true);
    try {
      const res = await fetch(`/api/guardian/constituents/${idx}?refresh=${refresh}`, { cache: 'no-store' });
      if (res.ok) {
        setConstituentSnap(await res.json());
      }
    } finally {
      setBusy(false);
    }
  }, []);

  const runAblation = useCallback(async () => {
    setBusy(true);
    try {
      const res = await fetch('/api/guardian/indicators/ablation', { method: 'POST' });
      if (res.ok) setAblation(await res.json());
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const health = data?.health || {};
  const scorecards = data?.scorecards || [];
  const findings = data?.findings || [];
  const proposals = data?.proposals || [];
  const autopsies = data?.autopsies || [];
  const exitResearch = data?.exitResearch || [];
  const indicators = data?.indicators || [];
  const memories = data?.memories || [];
  const dailyReport = data?.dailyReport || null;
  const activeConstituent = constituentSnap || data?.constituents?.[constituentIdx];

  return (
    <div className="space-y-6 p-4 md:p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <PageHeading
          title="AIVOLVE Guardian AI Command Center"
          description="Autonomous local supervisory intelligence, 4-engine auditing, constituent attribution, trade autopsy, indicator research & AI Architect (PAPER_TRADING_ONLY)"
        />
        <button
          onClick={loadOverview}
          disabled={busy}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
          Refresh Snapshot
        </button>
      </div>

      {/* Section Navigation */}
      <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
              tab === t.key
                ? 'bg-emerald-600/20 text-emerald-300 ring-1 ring-emerald-500/40'
                : 'bg-slate-900/70 text-slate-400 hover:bg-slate-800 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {loading && !data ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
          Loading Guardian AI telemetry...
        </div>
      ) : null}

      {/* 1. SYSTEM HEALTH */}
      {tab === 'HEALTH' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <ShieldCheck className="h-4 w-4 text-emerald-400" /> Overall Status
              </div>
              <div className="mt-2 text-xl font-bold text-emerald-400">{health.overallStatus || 'UNKNOWN'}</div>
              <div className="mt-1 text-xs text-slate-500">PID: {health.guardianPid ?? '-'}</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <Database className="h-4 w-4 text-sky-400" /> SQLite & Instrument Master
              </div>
              <div className="mt-2 text-sm font-semibold text-slate-100">
                SQLite: {health.sqliteHealthy ? 'HEALTHY' : 'ERROR'} | Master: {health.instrumentMasterLoaded ? 'LOADED' : 'MISSING'}
              </div>
              <div className="mt-1 text-xs text-slate-500">Disk Free: {health.diskFreeGb ?? '-'} GB / {health.diskTotalGb ?? '-'} GB</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <Cpu className="h-4 w-4 text-amber-400" /> Frontend & Recovery Policy
              </div>
              <div className="mt-2 text-sm font-semibold text-slate-100">
                Frontend :3000: {health.frontendAvailable ? 'ONLINE' : 'OFFLINE'}
              </div>
              <div className="mt-1 text-xs text-slate-500">{health.recoveryPolicy || '-'}</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <Activity className="h-4 w-4 text-violet-400" /> Recent Heartbeats
              </div>
              <div className="mt-2 text-xl font-bold text-slate-100">{(data?.heartbeats || []).length}</div>
              <div className="mt-1 text-xs text-slate-500">Checked: {health.checkedAt || '-'}</div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <h3 className="mb-3 text-sm font-semibold text-slate-200">Protected Historical JSON SHA-256 Integrity</h3>
            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
              {Object.entries(health.protectedFileHashes || {}).map(([file, hash]) => (
                <div key={file} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs">
                  <span className="font-mono text-slate-300">{file}</span>
                  <span className="font-mono text-emerald-400">{String(hash).slice(0, 16)}...</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* 2. FOUR ENGINE MONITOR */}
      {tab === 'ENGINES' && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {scorecards.map((c: any) => (
            <div key={c.engine_id || c.engineId} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-slate-100">{c.engine_id || c.engineId}</h3>
                  <p className="text-xs text-slate-400">
                    Data: {c.data_availability || c.dataAvailability} | Latency: {c.latency_ms ?? c.latencyMs}ms
                  </p>
                </div>
                <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
                  c.health === 'HEALTHY' ? 'bg-emerald-500/20 text-emerald-300' : 'bg-amber-500/20 text-amber-300'
                }`}>
                  {c.health}
                </span>
              </div>
              <div className="grid grid-cols-4 gap-2 text-xs">
                <div className="rounded bg-slate-950/60 p-2"><div className="text-slate-500">Open</div><div className="font-semibold text-slate-200">{c.open_count ?? c.openCount}</div></div>
                <div className="rounded bg-slate-950/60 p-2"><div className="text-slate-500">Closed</div><div className="font-semibold text-slate-200">{c.closed_count ?? c.closedCount}</div></div>
                <div className="rounded bg-slate-950/60 p-2"><div className="text-slate-500">Win Rate</div><div className="font-semibold text-slate-200">{c.win_rate ?? c.winRate}%</div></div>
                <div className="rounded bg-slate-950/60 p-2"><div className="text-slate-500">Net PnL</div><div className={`font-semibold ${(c.net_pnl ?? c.netPnl) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>₹{Number(c.net_pnl ?? c.netPnl ?? 0).toFixed(2)}</div></div>
              </div>
              <div className="text-xs text-slate-400">
                <span className="text-slate-300 font-medium">First Blocking Gate:</span> {c.first_blocking_gate || c.firstBlockingGate || 'NONE'}
              </div>
              <div className="text-xs text-slate-500">Last Scan: {c.last_scan || c.lastScan || '-'}</div>
            </div>
          ))}
        </div>
      )}

      {/* 3. NIFTY 50 & BANKNIFTY STOCK IMPACT */}
      {tab === 'CONSTITUENTS' && (
        <div className="space-y-4">
          <div className="flex items-center gap-2">
            {(['NIFTY50', 'BANKNIFTY'] as const).map((idx) => (
              <button
                key={idx}
                onClick={() => { setConstituentIdx(idx); loadConstituents(idx, false); }}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                  constituentIdx === idx ? 'bg-sky-600 text-white' : 'bg-slate-800 text-slate-300'
                }`}
              >
                {idx}
              </button>
            ))}
            <button
              onClick={() => loadConstituents(constituentIdx, true)}
              disabled={busy}
              className="ml-auto rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
            >
              Recompute Live Attribution
            </button>
          </div>

          {!activeConstituent ? (
            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-sm text-slate-400">
              No constituent snapshot persisted yet. Click &quot;Recompute Live Attribution&quot; to fetch official members & weights.
            </div>
          ) : (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
                <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-xs">
                  <div className="text-slate-400">Coverage & Provenance</div>
                  <div className="mt-1 font-bold text-slate-100">{activeConstituent.coverageStatus || activeConstituent.coverage_status}</div>
                  <div className="text-slate-500">{activeConstituent.weightProvenance || activeConstituent.weight_provenance}</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-xs">
                  <div className="text-slate-400">Breadth (ADV / DEC)</div>
                  <div className="mt-1 font-bold text-slate-100">
                    {activeConstituent.breadth?.advancing ?? 0} ADV / {activeConstituent.breadth?.declining ?? 0} DEC
                  </div>
                  <div className="text-slate-500">Quoted: {activeConstituent.breadth?.quotedMembers ?? 0} / {activeConstituent.breadth?.totalMembers ?? 0}</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-xs">
                  <div className="text-slate-400">Modeled Net Attribution</div>
                  <div className="mt-1 font-bold text-slate-100">
                    {activeConstituent.modeledNetPct ?? activeConstituent.modeled_net_pct ?? 'UNAVAILABLE'}%
                    {(activeConstituent.modeledNetPoints ?? activeConstituent.modeled_net_points) != null
                      ? ` (${activeConstituent.modeledNetPoints ?? activeConstituent.modeled_net_points} pts)`
                      : ''}
                  </div>
                  <div className="text-slate-500">Residual: {activeConstituent.residualPct ?? activeConstituent.residual_pct ?? '-'}%</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-xs">
                  <div className="text-slate-400">Cross-Engine Conflicts</div>
                  <div className="mt-1 font-bold text-amber-300">{(activeConstituent.crossEngineConflicts || []).length}</div>
                  <div className="text-slate-500">Observation-only (no overrides)</div>
                </div>
              </div>

              {(activeConstituent.alerts || []).length > 0 && (
                <div className="rounded-xl border border-amber-500/30 bg-amber-950/20 p-4 space-y-2">
                  <div className="text-xs font-semibold text-amber-300">Heavyweight Stock Alerts</div>
                  {activeConstituent.alerts.map((a: any, i: number) => (
                    <div key={i} className="text-xs text-slate-200">
                      <span className="font-semibold">{a.headline}:</span> {a.topContributor} ({a.estimatedIndexPts ?? a.estimatedPctPts ?? '-'}) — {a.breadth}
                    </div>
                  ))}
                </div>
              )}

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
                  <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-emerald-400">
                    <TrendingUp className="h-3.5 w-3.5" /> Top Positive Contributors
                  </h4>
                  {(activeConstituent.topPositive || []).length === 0 ? (
                    <p className="text-xs text-slate-500">Weighted attribution unavailable or none positive.</p>
                  ) : (
                    <div className="space-y-1 text-xs">
                      {activeConstituent.topPositive.map((r: any) => (
                        <div key={r.symbol} className="flex justify-between border-b border-slate-800/60 py-1">
                          <span className="text-slate-200">{r.symbol} ({r.weightPct}%)</span>
                          <span className="text-emerald-400">{Number(r.changePercent ?? 0).toFixed(2)}% | {r.estimatedIndexPts ?? r.estimatedPctPts}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
                  <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-rose-400">
                    <TrendingDown className="h-3.5 w-3.5" /> Top Negative Contributors
                  </h4>
                  {(activeConstituent.topNegative || []).length === 0 ? (
                    <p className="text-xs text-slate-500">Weighted attribution unavailable or none negative.</p>
                  ) : (
                    <div className="space-y-1 text-xs">
                      {activeConstituent.topNegative.map((r: any) => (
                        <div key={r.symbol} className="flex justify-between border-b border-slate-800/60 py-1">
                          <span className="text-slate-200">{r.symbol} ({r.weightPct}%)</span>
                          <span className="text-rose-400">{Number(r.changePercent ?? 0).toFixed(2)}% | {r.estimatedIndexPts ?? r.estimatedPctPts}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 4. TRADE INTELLIGENCE (AUTOPSIES) */}
      {tab === 'AUTOPSY' && (
        <div className="space-y-3">
          {autopsies.map((a: any) => (
            <div key={a.trade_id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-bold text-slate-100">{a.trade_id} — {a.contract_symbol || a.symbol} ({a.engine_id})</span>
                <span className={`font-semibold ${a.net_pnl > 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                  Net ₹{Number(a.net_pnl).toFixed(2)} | MFE {a.mfe_pct}% | MAE {a.mae_pct}%
                </span>
              </div>
              <div className="text-slate-300">{(a.primaryHypotheses || [])[0]}</div>
              <div className="text-slate-400">
                Category: <span className="text-amber-300">{a.repeating_mistake_category}</span> | Exit: {a.exit_reason} | Regime: {a.regime}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 5. INDICATOR INTELLIGENCE */}
      {tab === 'INDICATORS' && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200">Universal Indicator Knowledge Base ({indicators.length})</h3>
            <button
              onClick={runAblation}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600/20 px-3 py-1.5 text-xs font-medium text-violet-300 ring-1 ring-violet-500/40 hover:bg-violet-600/30"
            >
              <FlaskConical className="h-3.5 w-3.5" /> Run Isolated Ablation Study
            </button>
          </div>

          {ablation && (
            <div className="rounded-xl border border-violet-500/30 bg-violet-950/20 p-4 text-xs space-y-2">
              <div className="font-semibold text-violet-300">
                Isolated Ablation ({ablation.status}) — Samples: {ablation.sampleCount} ({ablation.wins} wins / {ablation.losses} losses)
              </div>
              <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
                {(ablation.comparisons || []).map((c: any) => (
                  <div key={c.indicator} className="rounded bg-slate-950/60 p-2">
                    <div className="font-semibold text-slate-200">{c.indicator}</div>
                    <div className="text-slate-400">Win avg: {c.winsAvg} | Loss avg: {c.lossesAvg}</div>
                    <div className="text-violet-300">{c.classification}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {indicators.map((ind: any) => (
              <div key={ind.indicator_id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-100">{ind.name}</span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-sky-300">{ind.validation_status}</span>
                </div>
                <div className="text-slate-400">{ind.definition}</div>
                <div className="text-slate-500">Timeframe: {ind.timeframe} | Samples: {ind.forward_samples} | Safety Gate: {ind.isSafetyGate ? 'YES' : 'NO'}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 6. SMART EXIT RESEARCH */}
      {tab === 'SMART_EXIT' && (
        <div className="space-y-3">
          {exitResearch.map((e: any) => (
            <div key={e.trade_id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-bold text-slate-100">{e.trade_id} ({e.symbol}, {e.lots} lot)</span>
                <span className="rounded bg-sky-500/20 px-2 py-0.5 font-semibold text-sky-300">{e.decision}</span>
              </div>
              <div className="text-slate-400">
                Entry ₹{e.entry_price} | T1 ₹{e.t1_price} | MFE ₹{e.mfe_price} | Actual Exit ₹{e.actual_exit_price} | Giveback {e.giveback_pct}%
              </div>
              <div className="text-slate-300">{e.rationale}</div>
            </div>
          ))}
        </div>
      )}

      {/* 7. AI ARCHITECT */}
      {tab === 'ARCHITECT' && (
        <div className="space-y-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-2">
            <h3 className="text-sm font-semibold text-slate-200">Verified System Findings ({findings.length})</h3>
            {findings.map((f: any) => (
              <div key={f.finding_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/60 py-2 text-xs">
                <div>
                  <span className="font-semibold text-slate-100">{f.title}</span>
                  <span className="ml-2 text-slate-500">({f.engine})</span>
                </div>
                <span className={`rounded px-2 py-0.5 font-semibold ${
                  f.status === 'FIXED' ? 'bg-emerald-500/20 text-emerald-300' : 'bg-amber-500/20 text-amber-300'
                }`}>{f.status}</span>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-200">
              <FileCode2 className="h-4 w-4 text-sky-400" /> AI Architect Change Proposals ({proposals.length})
            </h3>
            {proposals.map((p: any) => (
              <div key={p.proposal_id} className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-100">{p.title}</span>
                  <span className="rounded bg-amber-500/20 px-2 py-0.5 text-amber-300">
                    {p.approval_status} | {p.deployment_status}
                  </span>
                </div>
                <div className="text-slate-300"><span className="text-slate-500">Root Cause:</span> {p.root_cause}</div>
                <div className="text-slate-300"><span className="text-slate-500">Suggested Change:</span> {p.suggested_change}</div>
                <div className="text-slate-400"><span className="text-slate-500">Rollback:</span> {p.rollback_procedure}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 8. GUARDIAN MEMORY */}
      {tab === 'MEMORY' && (
        <div className="space-y-3">
          {memories.map((m: any) => (
            <div key={m.memory_id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs space-y-1">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 font-bold text-slate-100">
                  <Brain className="h-3.5 w-3.5 text-violet-400" /> {m.memory_id} ({m.category})
                </span>
                <span className="text-slate-400">Samples: {m.sample_count} | Confidence: {m.confidence}</span>
              </div>
              <div className="text-slate-300">{m.observation}</div>
            </div>
          ))}
        </div>
      )}

      {/* 9. DAILY AI REPORT */}
      {tab === 'DAILY_REPORT' && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-3">
          {!dailyReport ? (
            <div className="text-slate-400">No daily report generated yet.</div>
          ) : (
            <>
              <div className="flex items-center justify-between">
                <h3 className="text-base font-bold text-slate-100">Daily AI Report — {dailyReport.reportDate}</h3>
                <span className="inline-flex items-center gap-1 text-emerald-400">
                  <CheckCircle2 className="h-4 w-4" /> {dailyReport.systemHealth}
                </span>
              </div>
              <div className="text-slate-400">Cycle: {dailyReport.cycleId} | Generated: {dailyReport.generatedAt}</div>
              <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                {(dailyReport.enginesSummary || []).map((e: any) => (
                  <div key={e.engineId} className="rounded border border-slate-800 bg-slate-950/60 p-3">
                    <div className="font-semibold text-slate-200">{e.engineId} ({e.health})</div>
                    <div className="text-slate-400">Open: {e.openCount} | Closed: {e.closedCount} | WinRate: {e.winRate}% | Net: ₹{e.netPnl}</div>
                  </div>
                ))}
              </div>
              <div className="flex items-center gap-2 text-amber-300">
                <AlertTriangle className="h-4 w-4" /> Open Findings: {dailyReport.openFindingsCount} | Pending Architect Proposals: {dailyReport.pendingProposalsCount}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
