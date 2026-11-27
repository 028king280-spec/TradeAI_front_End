'use client';

import React, { useState } from 'react';
import { NextSessionRecommendation, QualifiedNextSessionSetup, OptionTradeSetup } from '@/types/options';
import { ShieldAlert, ShieldCheck, Zap, AlertOctagon, Info, CheckCircle, Activity, BarChart3, Gamepad2, CheckCircle2 } from 'lucide-react';
import { paperTradingManager } from '@/services/paperTradingService';

interface NextSessionRecommendationCardProps {
  data: NextSessionRecommendation;
  onOpenBacktest?: () => void;
}

function isContractExpired(expiryStr?: string | null): boolean {
  if (!expiryStr) return false;
  const match = expiryStr.trim().match(/^(\d{1,2})([A-Za-z]{3})(\d{4})$/);
  if (!match) return false;
  const day = parseInt(match[1], 10);
  const monthStr = match[2].toUpperCase();
  const year = parseInt(match[3], 10);
  const months: Record<string, number> = {
    JAN: 0, FEB: 1, MAR: 2, APR: 3, MAY: 4, JUN: 5,
    JUL: 6, AUG: 7, SEP: 8, OCT: 9, NOV: 10, DEC: 11,
  };
  const month = months[monthStr];
  if (month === undefined) return false;
  const expDate = new Date(year, month, day, 15, 30, 0);
  return new Date() > expDate;
}

export const NextSessionRecommendationCard: React.FC<NextSessionRecommendationCardProps> = ({
  data,
  onOpenBacktest,
}) => {
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  if (!data) return null;

  const isLiveStage = data.stage === 'STAGE_2_LIVE_CONFIRMED';
  const hasQualified = data.hasQualifiedRecommendation && data.recommendation !== null;
  const rec: QualifiedNextSessionSetup | null = data.recommendation;
  const isExpired = rec ? Boolean((rec as any).isExpired) || isContractExpired(rec.expiry) : false;

  const handleExecutePaperTrade = async () => {
    if (!rec) return;

    if (isExpired) {
      setToastMessage(
        `Order Blocked: Contract '${rec.contractSymbol}' expired on ${rec.expiry}. Revalidation required for unexpired contract.`
      );
      setTimeout(() => setToastMessage(null), 6000);
      return;
    }

    if (!isLiveStage) {
      setToastMessage(
        `Pre-Market Stage: Market is closed. Execution requires live market open (09:15 AM IST) on ${data.targetSessionDate || 'next trading session'} and completed 5-minute confirmation candle. Never force an unconfirmed trade.`
      );
      setTimeout(() => setToastMessage(null), 6000);
      return;
    }

    const lotSize = rec.financialImpact?.lotSize || (data.symbol.includes('BANK') ? 30 : data.symbol.includes('SENSEX') ? 10 : 65);
    const entryPrice = rec.lastVerifiedPremium || 120.0;

    const setup: OptionTradeSetup = {
      index: data.symbol,
      bias: rec.optionType,
      biasLabel: `${data.symbol} ${rec.strike} ${rec.optionType}`,
      contractSymbol: rec.contractSymbol,
      strike: rec.strike,
      expiry: rec.expiry,
      currentPremium: entryPrice,
      entryRange: rec.suggestedEntryRange,
      stopLoss: rec.stopLossPremium,
      target1: rec.target1Premium,
      target2: rec.target2Premium,
      target3: rec.target3Premium,
      riskRewardRatio: rec.riskRewardRatio,
      maxRiskPerLot: rec.financialImpact?.maxRiskINR || Math.round((entryPrice - rec.stopLossPremium) * lotSize),
      potentialGainPerLot: rec.financialImpact?.potentialRewardINR || Math.round((rec.target2Premium - entryPrice) * lotSize),
      greeks: {
        delta: rec.greeks?.delta || (rec.optionType === 'CE' ? 0.45 : -0.45),
        gamma: 0.001,
        thetaPerDay: rec.greeks?.thetaPerDay || -15,
        vega: 1.0,
      },
      iv: rec.greeks?.ivPercent || 14,
      liquidity: rec.liquidityAssessment,
      openInterest: rec.contractOpenInterest,
      changeInOi: 0,
      underlyingTrigger: rec.entryConfirmationCondition || rec.underlyingTrigger,
      invalidationCondition: rec.invalidationCondition,
      supportingReasons: rec.reasonsForSelection || [],
      disclaimer: 'Institutional Next-Session Setup',
      smcModel: 'Next-Session Institutional Setup',
    };

    setToastMessage(`Submitting paper order for ${setup.contractSymbol} to backend risk engine...`);
    const res = await paperTradingManager.openPositionBackend({
      instrument: setup.index,
      contractSymbol: setup.contractSymbol,
      bias: setup.bias as 'CE' | 'PE',
      strike: setup.strike,
      expiry: setup.expiry,
      entryPremium: entryPrice,
      lots: 1,
      lotSize: lotSize,
      stopLoss: setup.stopLoss,
      target1: setup.target1,
      target2: setup.target2,
      target3: setup.target3,
      strategy: (setup as any).smcModel || 'Next-Session Institutional Setup',
    });

    setToastMessage(res.message);
    setTimeout(() => setToastMessage(null), 6000);
  };

  return (
    <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 sm:p-6 space-y-4 shadow-sm">
      {/* Toast Notification */}
      {toastMessage && (
        <div className="p-3 rounded-xl bg-[var(--accent-blue)] text-[var(--accent-on)] text-xs font-semibold flex items-center justify-between shadow-lg animate-in fade-in slide-in-from-top-2">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-300" />
            <span>{toastMessage}</span>
          </div>
          <button onClick={() => setToastMessage(null)} className="text-[var(--text-primary)]/80 hover:text-[var(--text-primary)] text-xs">
            ✕
          </button>
        </div>
      )}

      {/* Header with Stage Indicator & Action Button */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[var(--border-subtle)]">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-200 dark:border-emerald-500/20 flex items-center justify-center text-emerald-600 dark:text-emerald-400">
            <Zap className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="text-sm font-semibold text-[var(--text-primary)] tracking-tight">
                NEXT-SESSION OPTIONS RECOMMENDATION
              </h3>
              <span
                className={`text-[10px] px-2 py-0.5 rounded-md font-semibold border ${
                  isExpired
                    ? 'bg-rose-50 dark:bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-200 dark:border-rose-500/20'
                    : hasQualified
                    ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-200 dark:border-emerald-500/20'
                    : 'bg-amber-50 dark:bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-200 dark:border-amber-500/20'
                }`}
              >
                {isExpired
                  ? 'EXPIRED / REVALIDATION REQUIRED'
                  : data.decisionBadge || (hasQualified ? 'QUALIFIED SETUP' : 'NO TRADE — PRESERVE CAPITAL')}
              </span>
            </div>
            <div className="text-xs text-[var(--text-muted)] mt-0.5">
              Target Session: {data.targetSessionDate} • {data.symbol}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {hasQualified && rec && (
            <button
              onClick={handleExecutePaperTrade}
              disabled={isExpired}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-all shadow-sm ${
                isExpired
                  ? 'bg-slate-400 dark:bg-slate-700 text-slate-100 cursor-not-allowed opacity-75'
                  : rec.optionType === 'CE'
                  ? 'bg-emerald-600 hover:bg-emerald-700 text-white cursor-pointer'
                  : 'bg-rose-600 hover:bg-rose-700 text-white cursor-pointer'
              }`}
              title={isExpired ? 'Contract has expired. Revalidation required.' : 'Execute 1 Lot Simulated Paper Trade'}
            >
              <Gamepad2 className="w-3.5 h-3.5" />
              <span>{isExpired ? 'Revalidation Required' : '1-Click Paper Trade'}</span>
            </button>
          )}

          {onOpenBacktest && (
            <button
              onClick={onOpenBacktest}
              className="px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-elevated)] hover:bg-[var(--bg-surface-hover)] text-xs font-semibold text-[var(--text-primary)] flex items-center gap-1.5 transition-colors shadow-sm"
            >
              <BarChart3 className="w-3.5 h-3.5 text-[var(--accent-blue)]" />
              <span>Historical Backtest</span>
            </button>
          )}

          {/* Two-Stage Confirmation Badge */}
          <div
            className={`px-2.5 py-1 rounded-lg border text-[11px] font-semibold flex items-center gap-1.5 ${
              isLiveStage
                ? 'bg-[var(--accent-blue-bg)] dark:bg-[var(--accent-blue)]/10 border-[var(--accent-blue)] dark:border-[var(--accent-blue)]/20 text-[var(--accent-blue)] dark:text-[var(--accent-blue)]'
                : 'bg-[var(--accent-blue-bg)] dark:bg-[var(--accent-blue)]/10 border-[var(--accent-blue)] dark:border-[var(--accent-blue)]/20 text-[var(--accent-blue)] dark:text-[var(--accent-blue)]'
            }`}
          >
            <Activity className="w-3 h-3 shrink-0" />
            <span>{isLiveStage ? 'STAGE 2: LIVE CONFIRMED' : 'STAGE 1: PRE-MARKET OUTLOOK'}</span>
          </div>
        </div>
      </div>

      {/* Expired Contract Warning Banner */}
      {isExpired && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs text-rose-700 dark:text-rose-300 flex items-start gap-2.5">
          <AlertOctagon className="w-4 h-4 shrink-0 mt-0.5" />
          <div className="leading-relaxed">
            <strong className="font-semibold">Contract Expired (Revalidation Required):</strong>{' '}
            The recommended contract <code className="bg-rose-500/20 px-1 py-0.5 rounded font-mono font-semibold">{rec?.contractSymbol}</code> reached terminal expiry on {rec?.expiry}.
            Placing orders on expired derivative contracts is strictly barred. A genuinely listed unexpired contract (e.g. 01DEC2026 weekly expiry) and fresh quotes will be resolved from Angel One instrument master before market open.
          </div>
        </div>
      )}

      {/* STAGE DESCRIPTION BANNER */}
      <div className="rounded-xl bg-[var(--bg-surface-elevated)] border border-[var(--border-subtle)] p-3 text-xs text-[var(--text-secondary)] flex items-start gap-2.5">
        <Info className="w-4 h-4 text-[var(--accent-blue)] shrink-0 mt-0.5" />
        <div className="leading-relaxed">
          {isLiveStage ? (
            <span>
              <strong className="text-[var(--text-primary)]">STAGE 2 (Live Confirmation):</strong> Active post-09:15 AM IST.
              Signals are verified against opening auction price, live 5m candles, VWAP, opening range hold, and real-time option spread.
            </span>
          ) : (
            <span>
              <strong className="text-[var(--text-primary)]">STAGE 1 (Pre-Market Preliminary):</strong> Computed using overnight cues,
              GIFT Nifty drift, and previous close. Levels must be confirmed at market open (09:15-09:20 AM IST) before execution.
            </span>
          )}
        </div>
      </div>

      {/* CASE 1: NO TRADE (MANDATORY ENFORCEMENT) */}
      {!hasQualified || !rec ? (
        <div className="rounded-2xl border border-amber-200 dark:border-amber-500/20 bg-amber-50/40 dark:bg-amber-500/5 p-5 space-y-4">
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-xl bg-amber-100 dark:bg-amber-500/15 border border-amber-200 dark:border-amber-500/30 flex items-center justify-center shrink-0">
              <ShieldAlert className="w-5 h-5 text-amber-600 dark:text-amber-400" />
            </div>
            <div className="space-y-1">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-sm font-semibold text-amber-800 dark:text-amber-300">
                  NO TRADE — PRESERVE CAPITAL
                </span>
                <span className="text-[10px] px-2 py-0.5 rounded-md bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-300 font-semibold border border-amber-200 dark:border-amber-500/30">
                  Capital Protection Gate Active
                </span>
              </div>
              <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                The institutional recommendation engine evaluated next-session setups for {data.symbol} and determined that
                market conditions do not qualify for directional option buying. Never force a trade.
              </p>
            </div>
          </div>

          {/* List of reasons */}
          <div className="rounded-xl bg-[var(--bg-surface)] border border-amber-200/80 dark:border-amber-500/20 p-4 space-y-2.5">
            <span className="text-xs font-semibold text-[var(--text-primary)] flex items-center gap-1.5">
              <AlertOctagon className="w-3.5 h-3.5 text-amber-500" />
              Technical Reasons Behind NO-TRADE Decision:
            </span>
            <ul className="space-y-1.5 text-xs text-[var(--text-secondary)]">
              {data.reasonsForNoTrade && data.reasonsForNoTrade.length > 0 ? (
                data.reasonsForNoTrade.map((reason, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="text-amber-500 font-semibold">•</span>
                    <span>{reason}</span>
                  </li>
                ))
              ) : (
                <li className="flex items-start gap-2">
                  <span className="text-amber-500 font-semibold">•</span>
                  <span>Market regime is in neutral compression or chop. Directional option buying has negative expectancy due to overnight theta decay.</span>
                </li>
              )}
            </ul>
          </div>

          {/* Actionable Rules */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 pt-1 text-xs text-[var(--text-muted)]">
            <div className="p-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
              <span className="font-semibold text-[var(--text-primary)] block mb-0.5">Capital Deployment</span>
              <span className="tabular-nums text-[var(--text-secondary)]">₹0.00 (Zero risk allocated)</span>
            </div>
            <div className="p-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
              <span className="font-semibold text-[var(--text-primary)] block mb-0.5">Re-analysis Trigger</span>
              <span className="text-[var(--text-secondary)]">Wait for 09:15 AM opening candle & VWAP expansion</span>
            </div>
            <div className="p-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
              <span className="font-semibold text-[var(--text-primary)] block mb-0.5">Discipline Note</span>
              <span className="text-[var(--text-secondary)]">Sitting in cash is an active, profitable position.</span>
            </div>
          </div>
        </div>
      ) : (
        /* CASE 2: QUALIFIED CANDIDATE SETUP */
        <div className="space-y-4">
          {/* Main Contract Hero Card */}
          <div
            className={`rounded-2xl border p-5 transition-all ${
              rec.optionType === 'CE'
                ? 'border-emerald-200 dark:border-emerald-500/20 bg-emerald-50/30 dark:bg-emerald-500/5'
                : 'border-rose-200 dark:border-rose-500/20 bg-rose-50/30 dark:bg-rose-500/5'
            }`}
          >
            {/* Contract Title & Basic Details */}
            <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--border-subtle)]">
              <div className="flex items-center gap-2.5">
                <span
                  className={`text-xs px-2.5 py-1 rounded-md font-semibold text-[var(--text-primary)] shadow-sm ${
                    rec.optionType === 'CE' ? 'bg-emerald-600' : 'bg-rose-600'
                  }`}
                >
                  {rec.optionType} ({rec.optionType === 'CE' ? 'CALL' : 'PUT'})
                </span>
                <span className="text-sm font-semibold text-[var(--text-primary)] tabular-nums">
                  {rec.contractSymbol}
                </span>
                <span className="text-xs text-[var(--text-muted)]">
                  ({rec.expiry})
                </span>
              </div>

              <div className="flex items-center gap-2 text-xs">
                <span
                  className="px-2.5 py-1 rounded-md bg-[var(--bg-surface-elevated)] text-[var(--text-secondary)] border border-[var(--border-subtle)] font-semibold tabular-nums"
                  title={`Target 1 R:R: ${rec.riskRewardRatio} | Runner Target 2 R:R: ${(rec as any).rrTarget2 || 'N/A'}`}
                >
                  R:R {rec.riskRewardRatio} {(rec as any).rrTarget2 ? `(T1)` : ''}
                </span>
                <span className="px-2.5 py-1 rounded-md bg-[var(--bg-surface-elevated)] text-[var(--text-secondary)] border border-[var(--border-subtle)] font-semibold tabular-nums">
                  Delta: {rec.greeks?.delta?.toFixed(2) || '0.50'}
                </span>
              </div>
            </div>

            {/* Premium Levels Grid */}
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2.5 py-4">
              {/* Last Verified Premium */}
              <div className="p-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <span className="text-[10px] text-[var(--text-muted)] block font-medium">
                  {rec.dataStatus === 'LIVE' ? 'Live Market LTP' : 'Last Verified'}
                </span>
                <span className="text-base font-semibold text-[var(--text-primary)] tabular-nums">
                  ₹{rec.lastVerifiedPremium?.toFixed(1)}
                </span>
                <span className="text-[10px] text-[var(--text-muted)] block">
                  {rec.dataStatus === 'LIVE' ? 'Angel One NFO Live' : 'Observed close'}
                </span>
              </div>

              {/* Suggested Entry Range */}
              <div className="p-3 rounded-xl border border-[var(--accent-blue)] dark:border-[var(--accent-blue)]/20 bg-[var(--accent-blue-bg)]/50 dark:bg-[var(--accent-blue)]/10">
                <span className="text-[10px] text-[var(--accent-blue)] dark:text-[var(--accent-blue)] font-semibold block">Suggested Entry</span>
                <span className="text-sm font-semibold text-[var(--accent-blue)] dark:text-[var(--accent-blue)] tabular-nums">
                  {rec.suggestedEntryRange}
                </span>
                <span className="text-[10px] text-[var(--text-muted)] block">Planned bracket</span>
              </div>

              {/* Stop Loss */}
              <div className="p-3 rounded-xl border border-rose-200 dark:border-rose-500/20 bg-rose-50/50 dark:bg-rose-500/10">
                <span className="text-[10px] text-rose-600 dark:text-rose-400 font-semibold block">Stop-Loss (SL)</span>
                <span className="text-base font-semibold text-rose-700 dark:text-rose-400 tabular-nums">
                  ₹{rec.stopLossPremium?.toFixed(1)}
                </span>
                <span className="text-[10px] text-rose-500 block">Strict invalidation</span>
              </div>

              {/* Target 1 */}
              <div className="p-3 rounded-xl border border-emerald-200 dark:border-emerald-500/20 bg-emerald-50/50 dark:bg-emerald-500/10">
                <span className="text-[10px] text-emerald-600 dark:text-emerald-400 font-semibold block">
                  Target 1 {rec.stopLossPremium && rec.lastVerifiedPremium && rec.target1Premium && (rec.lastVerifiedPremium - rec.stopLossPremium) > 0
                    ? `(${((rec.target1Premium - rec.lastVerifiedPremium) / (rec.lastVerifiedPremium - rec.stopLossPremium)).toFixed(1)}R)`
                    : '(+30%)'}
                </span>
                <span className="text-base font-semibold text-emerald-700 dark:text-emerald-400 tabular-nums">
                  ₹{rec.target1Premium?.toFixed(1)}
                </span>
                <span className="text-[10px] text-emerald-600 dark:text-emerald-400 block">Book 50% lot</span>
              </div>

              {/* Target 2 */}
              <div className="p-3 rounded-xl border border-emerald-200 dark:border-emerald-500/20 bg-emerald-50/50 dark:bg-emerald-500/10">
                <span className="text-[10px] text-emerald-600 dark:text-emerald-400 font-semibold block">
                  Target 2 {rec.stopLossPremium && rec.lastVerifiedPremium && rec.target2Premium && (rec.lastVerifiedPremium - rec.stopLossPremium) > 0
                    ? `(${((rec.target2Premium - rec.lastVerifiedPremium) / (rec.lastVerifiedPremium - rec.stopLossPremium)).toFixed(1)}R)`
                    : '(+55%)'}
                </span>
                <span className="text-base font-semibold text-emerald-700 dark:text-emerald-400 tabular-nums">
                  ₹{rec.target2Premium?.toFixed(1)}
                </span>
                <span className="text-[10px] text-emerald-600 dark:text-emerald-400 block">Runner target</span>
              </div>

              {/* Target 3 */}
              <div className="p-3 rounded-xl border border-emerald-200 dark:border-emerald-500/20 bg-emerald-50/50 dark:bg-emerald-500/10">
                <span className="text-[10px] text-emerald-600 dark:text-emerald-400 font-semibold block">
                  Target 3 {rec.stopLossPremium && rec.lastVerifiedPremium && rec.target3Premium && (rec.lastVerifiedPremium - rec.stopLossPremium) > 0
                    ? `(${((rec.target3Premium - rec.lastVerifiedPremium) / (rec.lastVerifiedPremium - rec.stopLossPremium)).toFixed(1)}R)`
                    : '(+85%)'}
                </span>
                <span className="text-base font-semibold text-emerald-700 dark:text-emerald-400 tabular-nums">
                  ₹{rec.target3Premium?.toFixed(1)}
                </span>
                <span className="text-[10px] text-emerald-600 dark:text-emerald-400 block">Trend stretch</span>
              </div>
            </div>

            {/* DO-NOT-CHASE THRESHOLD & EXECUTION CAUTION */}
            <div className="rounded-xl border border-amber-200 dark:border-amber-500/20 bg-amber-50 dark:bg-amber-500/10 p-3 text-xs text-amber-800 dark:text-amber-200 flex items-center gap-2.5">
              <AlertOctagon className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
              <div>
                <span className="font-bold">DO-NOT-CHASE THRESHOLD: </span>
                <span className="tabular-nums">{rec.doNotChaseThreshold}</span>
              </div>
            </div>

            {/* Triggers, Confirmation & Invalidation Details */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-3">
              {/* Entry Confirmation Condition */}
              <div className="space-y-2 p-3.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                  <CheckCircle className="w-4 h-4 text-emerald-500" />
                  Entry Confirmation Condition
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                  {rec.entryConfirmationCondition}
                </p>
                <div className="text-[11px] text-[var(--text-muted)] pt-2 border-t border-[var(--border-subtle)]">
                  Holding Horizon: <span className="font-medium text-[var(--text-secondary)]">{rec.estimatedHoldingHorizon}</span>
                </div>
              </div>

              {/* Invalidation Condition */}
              <div className="space-y-2 p-3.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-rose-600 dark:text-rose-400">
                  <AlertOctagon className="w-4 h-4 text-rose-500" />
                  Invalidating Condition (Immediate Exit)
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                  {rec.invalidationCondition}
                </p>
                <div className="text-[11px] text-[var(--text-muted)] pt-2 border-t border-[var(--border-subtle)]">
                  Underlying Trigger: <span className="tabular-nums text-[var(--text-secondary)]">{rec.underlyingTrigger}</span>
                </div>
              </div>
            </div>

            {/* Greeks, Liquidity & Risk Stats */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-3 text-xs">
              <div className="p-2.5 rounded-xl bg-[var(--bg-surface-elevated)] border border-[var(--border-subtle)]">
                <span className="text-[10px] text-[var(--text-muted)] block font-medium">Contract Liquidity</span>
                <span className="font-semibold text-[var(--text-primary)]">
                  {rec.liquidityAssessment} ({rec.contractOpenInterest?.toLocaleString('en-IN') || '—'} OI)
                </span>
              </div>
              <div className="p-2.5 rounded-xl bg-[var(--bg-surface-elevated)] border border-[var(--border-subtle)]">
                <span className="text-[10px] text-[var(--text-muted)] block font-medium">Theta Decay</span>
                <span className="font-semibold text-rose-600 dark:text-rose-400 tabular-nums">
                  {rec.greeks?.thetaPerDay?.toFixed(1) || '-12.5'} ₹/day
                </span>
              </div>
              <div className="p-2.5 rounded-xl bg-[var(--bg-surface-elevated)] border border-[var(--border-subtle)]">
                <span className="text-[10px] text-[var(--text-muted)] block font-medium">Max Risk / Lot ({rec.financialImpact?.lotSize || (rec as any).lotSize || 65} qty)</span>
                <span className="font-semibold text-rose-600 dark:text-rose-400 tabular-nums">
                  ₹{rec.financialImpact?.maxRiskINR?.toLocaleString('en-IN') || (rec as any).maxRiskPerLotINR?.toLocaleString('en-IN') || '—'}
                </span>
              </div>
              <div className="p-2.5 rounded-xl bg-[var(--bg-surface-elevated)] border border-[var(--border-subtle)]">
                <span className="text-[10px] text-[var(--text-muted)] block font-medium">Potential Gain / Lot (Target 2)</span>
                <span className="font-semibold text-emerald-600 dark:text-emerald-400 tabular-nums">
                  ₹{rec.financialImpact?.potentialRewardINR?.toLocaleString('en-IN') || (rec as any).potentialGainPerLotINR?.toLocaleString('en-IN') || '—'}
                </span>
              </div>
            </div>

            {/* Reasons for Selection */}
            {rec.reasonsForSelection && rec.reasonsForSelection.length > 0 && (
              <div className="space-y-2 pt-3">
                <span className="text-xs font-semibold text-[var(--text-primary)] block">
                  Institutional Selection Criteria Met:
                </span>
                <ul className="space-y-1">
                  {rec.reasonsForSelection.map((r, i) => (
                    <li key={i} className="text-xs text-[var(--text-secondary)] flex items-start gap-2">
                      <span className="text-emerald-500 font-semibold">•</span>
                      <span>{r}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* 1-Click Paper Trading Execution Bar */}
            <div className="mt-4 pt-3 border-t border-[var(--border-subtle)] flex flex-wrap items-center justify-between gap-3 bg-[var(--bg-surface)] p-3.5 rounded-xl border border-[var(--border-subtle)]">
              <div className="flex items-center gap-2.5">
                <div
                  className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${
                    rec.optionType === 'CE'
                      ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20'
                      : 'bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/20'
                  }`}
                >
                  <Gamepad2 className="w-5 h-5" />
                </div>
                <div>
                  <span className="text-xs font-semibold text-[var(--text-primary)] block">
                    Simulate this Trade in Paper Trading
                  </span>
                  <span className="text-[11px] text-[var(--text-muted)]">
                    1 Lot ({rec.financialImpact?.lotSize || (rec as any).lotSize || (data.symbol.includes('BANK') ? 30 : 65)} qty) • Max Risk ₹{rec.financialImpact?.maxRiskINR?.toLocaleString('en-IN') || (rec as any).maxRiskPerLotINR || '975'} • Live SL & Target tracking
                  </span>
                </div>
              </div>

              <button
                onClick={handleExecutePaperTrade}
                disabled={isExpired}
                className={`px-4 py-2.5 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all shadow-md ${
                  isExpired
                    ? 'bg-slate-400 dark:bg-slate-700 text-slate-100 cursor-not-allowed opacity-75'
                    : rec.optionType === 'CE'
                    ? 'bg-emerald-600 hover:bg-emerald-700 shadow-emerald-600/20 text-white cursor-pointer'
                    : 'bg-rose-600 hover:bg-rose-700 shadow-rose-600/20 text-white cursor-pointer'
                }`}
              >
                <Gamepad2 className="w-4 h-4" />
                <span>
                  {isExpired
                    ? 'Revalidation Required — Contract Expired'
                    : isLiveStage
                    ? 'Execute 1-Click Paper Trade (1 Lot)'
                    : 'Pre-Market Outlook (Execution at 09:15 IST)'}
                </span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Clear Distinction Banner (Crucial Requirement C) */}
      <div className="rounded-xl bg-[var(--bg-surface-elevated)] p-4 border border-[var(--border-subtle)] space-y-2 text-xs text-[var(--text-muted)]">
        <div className="text-xs font-semibold text-[var(--text-secondary)] flex items-center gap-1.5">
          <ShieldCheck className="w-4 h-4 text-[var(--accent-blue)]" />
          Execution Distinction & Compliance Notice
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 pt-1 text-[11px] leading-relaxed">
          <div>
            <span className="font-semibold text-[var(--text-primary)]">1. Last Observed Premium:</span> Verified market print from prior close.
          </div>
          <div>
            <span className="font-semibold text-[var(--text-primary)]">2. Planned Entry Premium:</span> Calculated mathematical band for opening auction.
          </div>
          <div>
            <span className="font-semibold text-[var(--text-primary)]">3. Actual Fill Price:</span> Unavailable (Platform is purely analytical and does not trade).
          </div>
          <div>
            <span className="font-semibold text-[var(--text-primary)]">4. Calculated Exits:</span> Strict stops and targets based on volatility models.
          </div>
        </div>
      </div>
    </div>
  );
};
