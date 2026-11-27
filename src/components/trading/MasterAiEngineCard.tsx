'use client';

import React, { useEffect, useState, useCallback } from 'react';
import {
  Brain,
  RefreshCw,
  Sparkles,
  TrendingUp,
  TrendingDown,
  ShieldCheck,
  Activity,
  Power,
} from 'lucide-react';

interface MasterAiEngineCardProps {
  indexSymbol: string;
}

export function MasterAiEngineCard({ indexSymbol }: MasterAiEngineCardProps) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [scanning, setScanning] = useState<boolean>(false);
  const [learning, setLearning] = useState<boolean>(false);
  const [toggling, setToggling] = useState<boolean>(false);

  const fetchStatus = useCallback(async () => {
    try {
      const res = await fetch(
        `/api/master-ai/status?index=${encodeURIComponent(indexSymbol)}`,
        { cache: 'no-store' }
      );
      if (res.ok) {
        const json = await res.json();
        setData(json);
      }
    } catch {
      // ignore transient network errors
    } finally {
      setLoading(false);
    }
  }, [indexSymbol]);

  useEffect(() => {
    fetchStatus();
    const timer = setInterval(fetchStatus, 30000);
    return () => clearInterval(timer);
  }, [fetchStatus]);

  const handleScanNow = async () => {
    setScanning(true);
    try {
      const res = await fetch(
        `/api/master-ai/evaluate?index=${encodeURIComponent(indexSymbol)}`,
        { method: 'POST' }
      );
      if (res.ok) {
        const json = await res.json();
        setData(json);
      }
    } finally {
      setScanning(false);
    }
  };

  const handleLearnNow = async () => {
    setLearning(true);
    try {
      const res = await fetch('/api/master-ai/learn', { method: 'POST' });
      if (res.ok) {
        await fetchStatus();
      }
    } finally {
      setLearning(false);
    }
  };

  const handleToggle = async () => {
    setToggling(true);
    try {
      const res = await fetch('/api/master-ai/toggle', { method: 'POST' });
      if (res.ok) {
        await fetchStatus();
      }
    } finally {
      setToggling(false);
    }
  };

  const evalData = data?.currentEvaluation || null;
  const metrics = data?.metrics || {};
  const openPositions: any[] = data?.openPositions || [];
  const closedTrades: any[] = data?.recentClosedTrades || [];
  const selfCorrectionLog: any[] = data?.selfCorrectionLog || [];
  const models = data?.models || {};
  const isEnabled = data?.enabled ?? true;
  const isQualified = Boolean(evalData?.qualified);
  const action = evalData?.action || 'OBSERVING';

  return (
    <div className="rounded-2xl border border-indigo-500/30 bg-[var(--bg-surface-elevated)] p-5 shadow-sm space-y-4">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-500">
            <Brain className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="text-sm font-bold text-[var(--text-primary)] tracking-tight">
                Master AI Engine
              </h3>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-indigo-500/15 text-indigo-500 border border-indigo-500/30">
                Self-Learning • ML + NN
              </span>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                Paper Only
              </span>
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              Adaptive XGBoost + MLP Neural Network clone — learns from every trade &amp; daily market close
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            onClick={handleToggle}
            disabled={toggling}
            className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 border transition-colors ${
              isEnabled
                ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30'
                : 'bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30'
            }`}
          >
            <Power className="w-3.5 h-3.5" />
            <span>{isEnabled ? 'AUTO: ON' : 'AUTO: OFF'}</span>
          </button>

          <button
            onClick={handleScanNow}
            disabled={scanning}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 text-white flex items-center gap-1.5 transition-colors disabled:opacity-60"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${scanning ? 'animate-spin' : ''}`} />
            <span>{scanning ? 'Scanning...' : 'Scan Now'}</span>
          </button>

          <button
            onClick={handleLearnNow}
            disabled={learning}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-indigo-500/30 bg-indigo-500/10 hover:bg-indigo-500/20 text-indigo-600 dark:text-indigo-300 flex items-center gap-1.5 transition-colors disabled:opacity-60"
          >
            <Sparkles className={`w-3.5 h-3.5 ${learning ? 'animate-spin' : ''}`} />
            <span>{learning ? 'Training...' : 'Learn & Retrain'}</span>
          </button>
        </div>
      </div>

      {loading && !data ? (
        <div className="text-xs text-[var(--text-muted)] py-4">
          Loading Master AI Engine telemetry...
        </div>
      ) : (
        <>
          {/* Live Evaluation + ML Stats Grid */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {/* Signal Status */}
            <div className="p-3.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  {indexSymbol} Live Signal
                </span>
                <span
                  className={`px-2 py-0.5 rounded text-[11px] font-bold flex items-center gap-1 ${
                    isQualified
                      ? action.includes('CE')
                        ? 'bg-emerald-500/20 text-emerald-600 dark:text-emerald-400'
                        : 'bg-rose-500/20 text-rose-600 dark:text-rose-400'
                      : 'bg-amber-500/15 text-amber-600 dark:text-amber-400'
                  }`}
                >
                  {action.includes('CE') ? (
                    <TrendingUp className="w-3 h-3" />
                  ) : action.includes('PE') ? (
                    <TrendingDown className="w-3 h-3" />
                  ) : (
                    <Activity className="w-3 h-3" />
                  )}
                  {action}
                </span>
              </div>
              <div className="flex items-baseline gap-2">
                <span className="text-lg font-bold tabular-nums text-[var(--text-primary)]">
                  {evalData?.masterAiScore ?? '—'}
                </span>
                <span className="text-xs text-[var(--text-muted)] tabular-nums">
                  / {data?.adaptiveThreshold ?? 56} Adaptive Hurdle
                </span>
              </div>
              {evalData?.contractSymbol && (
                <div className="text-[11px] font-medium text-indigo-500 tabular-nums">
                  {evalData.contractSymbol} {evalData.optionLtp ? `@ ₹${evalData.optionLtp}` : ''}
                </div>
              )}
              <p className="text-[11px] text-[var(--text-secondary)] line-clamp-2">
                {evalData?.reason || 'Waiting for next scheduled scan or click Scan Now.'}
              </p>
            </div>

            {/* ML + NN Ensemble */}
            <div className="p-3.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] space-y-1.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)] block">
                ML &amp; Neural Net Brain
              </span>
              <div className="flex items-center justify-between text-xs">
                <span className="text-[var(--text-secondary)]">Ensemble Win Prob:</span>
                <span className="font-bold tabular-nums text-indigo-500">
                  {evalData?.ensembleWinProb != null ? `${evalData.ensembleWinProb}%` : '—'}
                </span>
              </div>
              <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                <span>XGBoost ({models?.xgboost?.samples || 0} samples):</span>
                <span className="tabular-nums font-medium">{models?.xgboost?.accuracyPct ?? '—'}% acc</span>
              </div>
              <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                <span>MLP Neural Net:</span>
                <span className="tabular-nums font-medium">{models?.neuralNetwork?.accuracyPct ?? '—'}% acc</span>
              </div>
            </div>

            {/* Isolated Paper Portfolio */}
            <div className="p-3.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] space-y-1.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)] block">
                Master AI Paper Ledger
              </span>
              <div className="flex items-center justify-between text-xs">
                <span className="text-[var(--text-secondary)]">Net Realized P&amp;L:</span>
                <span
                  className={`font-bold tabular-nums ${
                    (metrics.netPnl || 0) >= 0
                      ? 'text-emerald-600 dark:text-emerald-400'
                      : 'text-rose-600 dark:text-rose-400'
                  }`}
                >
                  ₹{(metrics.netPnl || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                </span>
              </div>
              <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                <span>Open / Closed Trades:</span>
                <span className="tabular-nums font-medium">
                  {metrics.openPositionsCount ?? 0} Open • {metrics.closedTradesCount ?? 0} Closed
                </span>
              </div>
              <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                <span>Win Rate:</span>
                <span className="tabular-nums font-medium">{metrics.winRate ?? 0}%</span>
              </div>
            </div>
          </div>

          {/* Open Positions */}
          {openPositions.length > 0 && (
            <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/5 p-3 space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-600 dark:text-emerald-400">
                <ShieldCheck className="w-4 h-4" />
                <span>Active Master AI Paper Position(s)</span>
              </div>
              <div className="space-y-1.5">
                {openPositions.map((pos) => (
                  <div
                    key={pos.id}
                    className="flex flex-wrap items-center justify-between gap-2 text-xs bg-[var(--bg-surface)] px-3 py-2 rounded-lg border border-[var(--border-subtle)]"
                  >
                    <div className="font-semibold text-[var(--text-primary)]">
                      {pos.contractSymbol}{' '}
                      <span className="text-[10px] text-[var(--text-muted)] font-normal">
                        (Qty {pos.quantity} • Score {pos.masterAiScore})
                      </span>
                    </div>
                    <div className="flex items-center gap-3 tabular-nums text-[11px]">
                      <span>Entry: ₹{pos.entryPrice}</span>
                      <span>LTP: ₹{pos.currentLtp}</span>
                      <span>SL: ₹{pos.stopLoss}</span>
                      <span>T1: ₹{pos.target1}</span>
                      <span
                        className={`font-bold ${
                          (pos.unrealizedPnl || 0) >= 0 ? 'text-emerald-600' : 'text-rose-600'
                        }`}
                      >
                        {(pos.unrealizedPnl || 0) >= 0 ? '+' : ''}₹{pos.unrealizedPnl}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Recent Closed Trades (if any) */}
          {closedTrades.length > 0 && (
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-1.5">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] block">
                Recent Master AI Closed Trades
              </span>
              <div className="space-y-1">
                {closedTrades.slice(0, 3).map((t) => (
                  <div
                    key={t.id}
                    className="flex items-center justify-between text-xs py-1 border-b last:border-b-0 border-[var(--border-subtle)]"
                  >
                    <span className="font-medium text-[var(--text-primary)]">
                      {t.contractSymbol}{' '}
                      <span className="text-[10px] text-[var(--text-muted)]">({t.exitReason})</span>
                    </span>
                    <span
                      className={`font-bold tabular-nums ${
                        (t.netPnl || 0) >= 0 ? 'text-emerald-600' : 'text-rose-600'
                      }`}
                    >
                      {(t.netPnl || 0) >= 0 ? '+' : ''}₹{t.netPnl}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Self-Correction & Learning Log */}
          {selfCorrectionLog.length > 0 && (
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                  Self-Correction &amp; Learning Feed
                </span>
                <span className="text-[10px] text-[var(--text-muted)]">
                  Last Trained: {data?.lastTrainedAt || '—'}
                </span>
              </div>
              <div className="space-y-1.5">
                {selfCorrectionLog.slice(0, 4).map((item, idx) => (
                  <div key={idx} className="text-[11px] text-[var(--text-secondary)] space-y-0.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-indigo-500 font-semibold shrink-0">[{item.trigger}]</span>
                      {item.nextAction && (
                        <span className="px-1.5 py-0.5 rounded bg-indigo-500/10 text-indigo-500 text-[10px] font-semibold">
                          Next: {item.nextAction}
                        </span>
                      )}
                      <span>{item.rule}</span>
                    </div>
                    {item.aiThinking && (
                      <div className="pl-2 border-l-2 border-indigo-500/40 text-[10px] text-[var(--text-muted)] italic">
                        AI Reflection: {item.aiThinking}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
