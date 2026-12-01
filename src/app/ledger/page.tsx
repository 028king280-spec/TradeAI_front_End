'use client';

import React, { useEffect, useState, useMemo, useCallback } from 'react';
import { PageHeading } from '@/components/shared/PageHeading';
import { RefreshCw, Download, Brain, FlaskConical, ShieldCheck, Layers } from 'lucide-react';

type EngineFilter = 'ALL' | 'MASTER_AI' | 'RESEARCH_60' | 'POLICY_A';
type StatusFilter = 'ALL' | 'OPEN' | 'CLOSED';

interface LedgerTrade {
  engine: 'MASTER_AI' | 'RESEARCH_60' | 'POLICY_A';
  engineLabel: string;
  id: string;
  symbol: string;
  contractSymbol: string;
  bias: string;
  quantity: number;
  entryPrice: number;
  exitPrice: number | null;
  currentLtp: number | null;
  stopLoss: number | null;
  target1: number | null;
  status: 'OPEN' | 'CLOSED';
  exitReason: string;
  entryTimestamp: string | null;
  exitTimestamp: string | null;
  grossPnl: number;
  totalCosts: number;
  netPnl: number;
  aiThinking: string | null;
}

export default function EngineLedgerPage() {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [engineFilter, setEngineFilter] = useState<EngineFilter>('ALL');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('ALL');

  const fetchLedger = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    try {
      const res = await fetch('/api/paper-trading/all-engines-ledger', { cache: 'no-store' });
      if (res.ok) {
        const json = await res.json();
        setData(json);
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    fetchLedger();
    const timer = setInterval(() => fetchLedger(false), 30000);
    return () => clearInterval(timer);
  }, [fetchLedger]);

  const trades: LedgerTrade[] = data?.trades || [];
  const engines = data?.engines || {};

  const filteredTrades = useMemo(() => {
    return trades.filter((t) => {
      if (engineFilter !== 'ALL' && t.engine !== engineFilter) return false;
      if (statusFilter !== 'ALL' && t.status !== statusFilter) return false;
      return true;
    });
  }, [trades, engineFilter, statusFilter]);

  const exportCsv = () => {
    const headers = [
      'Engine', 'Trade ID', 'Index', 'Contract', 'Side', 'Qty',
      'Entry', 'Exit/LTP', 'SL', 'Target', 'Costs', 'Net PnL',
      'Status', 'Exit Reason', 'Entry Time', 'Exit Time',
    ];
    const rows = filteredTrades.map((t) => [
      t.engineLabel,
      t.id,
      t.symbol,
      t.contractSymbol,
      t.bias,
      t.quantity,
      t.entryPrice,
      t.exitPrice ?? t.currentLtp ?? '',
      t.stopLoss ?? '',
      t.target1 ?? '',
      t.totalCosts,
      t.netPnl,
      t.status,
      t.exitReason,
      `"${t.entryTimestamp || ''}"`,
      `"${t.exitTimestamp || ''}"`,
    ]);
    const csv = [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `aivolve-engine-ledger-${engineFilter.toLowerCase()}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const getEngineBadge = (engine: string) => {
    if (engine === 'MASTER_AI') {
      return 'bg-indigo-500/15 text-indigo-500 border-indigo-500/30';
    }
    if (engine === 'RESEARCH_60') {
      return 'bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30';
    }
    return 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30';
  };

  return (
    <div className="space-y-6 pb-12">
      <PageHeading
        title="Engine-Wise Trade Ledger"
        description="Unified paper trading ledger across Master AI, 60-Point Research, and Policy A engines."
        actions={
          <div className="flex items-center gap-2">
            <button
              onClick={() => fetchLedger(true)}
              disabled={refreshing}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-[var(--border-subtle)] bg-[var(--bg-surface-elevated)] text-[var(--text-primary)] flex items-center gap-1.5 hover:bg-[var(--bg-surface)]"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
            <button
              onClick={exportCsv}
              disabled={filteredTrades.length === 0}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 text-white flex items-center gap-1.5 disabled:opacity-50"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Export CSV</span>
            </button>
          </div>
        }
      />

      {/* Engine Summary Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {[
          { key: 'MASTER_AI' as EngineFilter, icon: Brain, accent: 'text-indigo-500', border: 'border-indigo-500/30' },
          { key: 'RESEARCH_60' as EngineFilter, icon: FlaskConical, accent: 'text-amber-500', border: 'border-amber-500/30' },
          { key: 'POLICY_A' as EngineFilter, icon: ShieldCheck, accent: 'text-emerald-500', border: 'border-emerald-500/30' },
        ].map(({ key, icon: Icon, accent, border }) => {
          const info = engines[key] || {};
          const netPnl = Number(info.netPnl || 0);
          return (
            <button
              key={key}
              onClick={() => setEngineFilter(engineFilter === key ? 'ALL' : key)}
              className={`text-left p-4 rounded-2xl border bg-[var(--bg-surface-elevated)] transition-all ${
                engineFilter === key ? `${border} ring-1 ring-indigo-500/40` : 'border-[var(--border-subtle)]'
              }`}
            >
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-2">
                  <Icon className={`w-4 h-4 ${accent}`} />
                  <span className="text-xs font-bold text-[var(--text-primary)]">
                    {info.label || key}
                  </span>
                </div>
                <span className="text-[11px] font-semibold text-[var(--text-muted)] tabular-nums">
                  {info.openCount ?? 0} Open • {info.closedCount ?? 0} Closed
                </span>
              </div>
              <div className="flex items-baseline justify-between">
                <span
                  className={`text-lg font-bold tabular-nums ${
                    netPnl >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'
                  }`}
                >
                  {netPnl >= 0 ? '+' : ''}₹{netPnl.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                </span>
                <span className="text-xs text-[var(--text-secondary)] tabular-nums">
                  Win Rate: <strong>{info.winRate ?? 0}%</strong>
                </span>
              </div>
            </button>
          );
        })}
      </div>

      {/* Filters Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-elevated)]">
        <div className="flex items-center gap-1.5 flex-wrap">
          <Layers className="w-4 h-4 text-[var(--text-muted)] mr-1" />
          {(
            [
              { id: 'ALL', label: `All Engines (${trades.length})` },
              { id: 'MASTER_AI', label: 'Master AI' },
              { id: 'RESEARCH_60', label: '60-Point Research' },
              { id: 'POLICY_A', label: 'Policy A (Original)' },
            ] as { id: EngineFilter; label: string }[]
          ).map((tab) => (
            <button
              key={tab.id}
              onClick={() => setEngineFilter(tab.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                engineFilter === tab.id
                  ? 'bg-indigo-600 text-white'
                  : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-1.5">
          {(['ALL', 'OPEN', 'CLOSED'] as StatusFilter[]).map((st) => (
            <button
              key={st}
              onClick={() => setStatusFilter(st)}
              className={`px-2.5 py-1 rounded-md text-[11px] font-semibold border ${
                statusFilter === st
                  ? 'border-indigo-500 bg-indigo-500/15 text-indigo-500'
                  : 'border-[var(--border-subtle)] text-[var(--text-muted)]'
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      {/* Ledger Table */}
      <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface-elevated)] overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-xs text-[var(--text-muted)]">Loading all-engine ledger...</div>
        ) : filteredTrades.length === 0 ? (
          <div className="p-8 text-center text-xs text-[var(--text-muted)]">
            No trades match the selected filter.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
                  <th className="py-3 px-4">Engine</th>
                  <th className="py-3 px-4">Contract / Time</th>
                  <th className="py-3 px-4">Side</th>
                  <th className="py-3 px-4 text-right">Qty</th>
                  <th className="py-3 px-4 text-right">Entry</th>
                  <th className="py-3 px-4 text-right">Exit / LTP</th>
                  <th className="py-3 px-4 text-right">SL / T1</th>
                  <th className="py-3 px-4 text-right">Net P&amp;L</th>
                  <th className="py-3 px-4">Status / Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {filteredTrades.map((t) => {
                  const pnl = Number(t.netPnl || 0);
                  return (
                    <tr key={`${t.engine}-${t.id}`} className="hover:bg-[var(--bg-surface)]/60">
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span className={`px-2 py-0.5 rounded-md text-[10px] font-bold border ${getEngineBadge(t.engine)}`}>
                          {t.engineLabel}
                        </span>
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-semibold text-[var(--text-primary)]">{t.contractSymbol}</div>
                        <div className="text-[10px] text-[var(--text-muted)]">
                          In: {t.entryTimestamp || '—'}
                          {t.exitTimestamp ? ` • Out: ${t.exitTimestamp}` : ''}
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                            t.bias === 'CE' ? 'bg-emerald-500/20 text-emerald-600' : 'bg-rose-500/20 text-rose-600'
                          }`}
                        >
                          {t.bias}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right tabular-nums">{t.quantity}</td>
                      <td className="py-3 px-4 text-right tabular-nums">₹{Number(t.entryPrice || 0).toFixed(2)}</td>
                      <td className="py-3 px-4 text-right tabular-nums">
                        ₹{Number((t.exitPrice ?? t.currentLtp) || 0).toFixed(2)}
                      </td>
                      <td className="py-3 px-4 text-right tabular-nums text-[11px] text-[var(--text-muted)]">
                        {t.stopLoss ? `₹${t.stopLoss}` : '—'} / {t.target1 ? `₹${t.target1}` : '—'}
                      </td>
                      <td
                        className={`py-3 px-4 text-right tabular-nums font-bold ${
                          pnl >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'
                        }`}
                      >
                        {pnl >= 0 ? '+' : ''}₹{pnl.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </td>
                      <td className="py-3 px-4">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                            t.status === 'OPEN'
                              ? 'bg-indigo-500/15 text-indigo-500'
                              : 'bg-slate-500/15 text-[var(--text-secondary)]'
                          }`}
                        >
                          {t.exitReason || t.status}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
