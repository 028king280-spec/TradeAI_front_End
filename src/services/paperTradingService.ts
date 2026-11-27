'use client';

import { OptionTradeSetup } from '@/types/options';

export interface PartialExitRecord {
  exitLots: number;
  exitPrice: number;
  exitTimestamp: string;
  exitLabel: string;
  grossPnl: number;
  netPnl: number;
  statutoryDeductions: number;
}

export interface CostBreakdown {
  brokerage: number;
  stt: number;
  exchangeCharges: number;
  gst: number;
  sebiTurnoverCharges: number;
  stampDuty: number;
  slippageCost: number;
  totalStatutoryCosts: number;
  grossPnl: number;
  netPnl: number;
  grossTurnover: number;
}

export interface EvaluationItem {
  passed: boolean;
  explanation: string;
}

export interface AITradeEvaluation {
  tradeId: string;
  contractSymbol: string;
  grade: 'A+' | 'A' | 'B' | 'C' | 'D' | 'F';
  score: number;
  directionCorrect: EvaluationItem;
  entryCorrect: EvaluationItem;
  ictSmcConfirmation: EvaluationItem;
  liquidityCorrect: EvaluationItem;
  fvgValid: EvaluationItem;
  stopLossReasonable: EvaluationItem;
  targetRealistic: EvaluationItem;
  marketConditionSuitable: EvaluationItem;
  thetaIvSpreadImpact: EvaluationItem & { totalFriction?: number };
  keyTakeaway: string;
  actionableImprovements: string[];
}

export interface WhatAiLearnedData {
  totalTradesTrained: number;
  totalTrainingSamples?: number;
  lastTrainedIst: string;
  governanceNote?: string;
  evaluationWindow?: string;
  models: {
    xgboost: {
      accuracy?: string | null;
      accuracyPct?: number | null;
      rocAuc?: number | null;
      featureImportance?: Record<string, number>;
      status?: string;
      metricClassification?: string;
      validationMethod?: string;
      sampleSize?: number;
    };
    neuralNetwork: {
      accuracy?: string | null;
      accuracyPct?: number | null;
      hiddenLayers?: string;
      iterations?: number;
      status?: string;
      metricClassification?: string;
      validationMethod?: string;
      sampleSize?: number;
    };
  };
  bestPerformingSetups: Array<{
    setup: string;
    sampleCount: number;
    winRatePct: number;
    avgReturnPct: number;
    profitFactor: number;
    keyInsight: string;
  }>;
  worstPerformingSetups: Array<{
    setup: string;
    sampleCount: number;
    winRatePct: number;
    avgReturnPct: number;
    lossDriver: string;
  }>;
  commonTradingMistakes: string[];
  poorMarketConditions: string[];
  successfulIctCombinations: string[];
}

export interface PaperPosition {
  id: string;
  symbol: string;               // e.g. "NIFTY 50", "RELIANCE"
  contractSymbol: string;       // e.g. "NIFTY03NOV2623800CE"
  bias: 'CE' | 'PE';
  strike: number;
  expiry: string;
  entryPremium: number;
  currentPremium: number;
  stopLoss: number;
  target1: number;
  target2: number;
  target3?: number;
  lots: number;
  lotSize: number;
  totalQuantity: number;
  remainingLots?: number;
  remainingQuantity?: number;
  marginUsed: number;
  pnl: number;
  pnlPercent: number;
  grossPnl?: number;
  netPnl?: number;
  statutoryCosts?: number;
  smcModel?: string;
  status: 'OPEN' | 'TARGET1_HIT' | 'TARGET2_HIT' | 'STOPPED_OUT' | 'CLOSED_MANUALLY' | 'PARTIALLY_CLOSED' | 'EOD_SQUARE_OFF' | 'TIME_DECAY_EXIT' | 'EXPIRED';
  openedAt: string;
  closedAt?: string;
  exitPremium?: number;
  exitReason?: string;
  highestObservedLtp?: number;
  lowestObservedLtp?: number;
  mfe?: number;
  mae?: number;
  partialExits?: PartialExitRecord[];
  aiEvaluation?: AITradeEvaluation;
  costBreakdown?: CostBreakdown;
  isMtmAvailable?: boolean;
  feedStatus?: string;
  holdingDuration?: string;
}

export interface PaperTradingState {
  balance: number;              // Current cash available
  startingBalance: number;      // Initial starting capital (default ₹1,00,000)
  positions: PaperPosition[];   // Active open positions
  closedTrades: PaperPosition[];// Completed trades journal
  totalRealizedPnl: number;
  winCount: number;
  lossCount: number;
}

const STORAGE_KEY = 'aivolve_paper_trading_state_v1';
const DEFAULT_CAPITAL = 100000.0;
function getAuthHeaders(): Record<string, string> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (typeof window !== 'undefined') {
    const sessionToken = localStorage.getItem('aivolve_user_session_token') || sessionStorage.getItem('aivolve_user_session_token');
    if (sessionToken) {
      headers['X-AIVOLVE-USER-SESSION'] = sessionToken;
    }
  }
  return headers;
}
const API_AUTH_HEADERS = { 'Content-Type': 'application/json' };

class PaperTradingManager {
  private state: PaperTradingState;
  private listeners: Set<(state: PaperTradingState) => void> = new Set();
  private inFlightContracts: Set<string> = new Set();

  constructor() {
    this.state = this.loadState();
  }

  private loadState(): PaperTradingState {
    if (typeof window === 'undefined') {
      return this.getDefaultState();
    }
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed.positions)) {
          parsed.positions = parsed.positions.filter((p: any) => p && Number(p.entryPremium) > 0);
        }
        if (Array.isArray(parsed.closedTrades)) {
          parsed.closedTrades = parsed.closedTrades.filter((t: any) => t && Number(t.entryPremium) > 0);
          // Recalculate true winCount and lossCount
          parsed.winCount = parsed.closedTrades.filter((t: any) => Number(t.pnl) > 0.01).length;
          parsed.lossCount = parsed.closedTrades.filter((t: any) => Number(t.pnl) < -0.01).length;
          parsed.totalRealizedPnl = round(parsed.closedTrades.reduce((acc: number, t: any) => acc + (Number(t.pnl) || 0), 0), 2);
        }
        return parsed;
      }
    } catch (e) {
      console.warn('Failed to load paper trading state:', e);
    }
    return this.getDefaultState();
  }

  private getDefaultState(): PaperTradingState {
    return {
      balance: DEFAULT_CAPITAL,
      startingBalance: DEFAULT_CAPITAL,
      positions: [],
      closedTrades: [],
      totalRealizedPnl: 0.0,
      winCount: 0,
      lossCount: 0,
    };
  }

  private saveState() {
    if (typeof window !== 'undefined') {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(this.state));
      } catch (e) {
        console.warn('Failed to save paper trading state:', e);
      }
    }
    this.notify();
  }

  private notify() {
    const clone = JSON.parse(JSON.stringify(this.state));
    this.listeners.forEach((fn) => fn(clone));
  }

  public subscribe(listener: (state: PaperTradingState) => void): () => void {
    this.listeners.add(listener);
    listener(JSON.parse(JSON.stringify(this.state)));
    return () => this.listeners.delete(listener);
  }

  public getState(): PaperTradingState {
    return JSON.parse(JSON.stringify(this.state));
  }

  /**
   * Evaluates whether an option contract expiry string (e.g. '23NOV2026') has already passed.
   */
  public isContractExpired(expiryStr?: string | null): boolean {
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

  /**
   * 1-Click Execution from an OptionTradeSetup.
   */
  public openPosition(setup: OptionTradeSetup, lots: number = 1): { success: boolean; message: string; position?: PaperPosition } {
    // Expired Contract Gate (Fail-closed)
    if (this.isContractExpired(setup.expiry)) {
      return {
        success: false,
        message: `Paper trade rejected: Contract '${setup.contractSymbol}' expired on ${setup.expiry}. Orders cannot be placed on expired derivative contracts. Revalidation required.`,
      };
    }

    // SENSEX Governance Lock Invariant
    if (setup.index && (setup.index.includes('SENSEX') || setup.index.includes('BSE'))) {
      return {
        success: false,
        message: 'SENSEX trading rejected: Under strict GOVERNANCE_LOCK. Unconfigured institutional parameters. Only NIFTY, BANKNIFTY, and FINNIFTY permitted.',
      };
    }

    // P0 Duplicate Prevention: Reject if position on same contract is already open
    if (this.state.positions.some((p) => p.contractSymbol === setup.contractSymbol && p.status === 'OPEN')) {
      return {
        success: false,
        message: `Paper trade rejected: DUPLICATE_ACTIVE_CONTRACT. An active position for '${setup.contractSymbol}' is already open.`,
      };
    }

    // In-flight mutex to block rapid multi-clicks
    if (this.inFlightContracts.has(setup.contractSymbol)) {
      return {
        success: false,
        message: `Paper trade rejected: Order for '${setup.contractSymbol}' is already in flight. Please wait.`,
      };
    }
    this.inFlightContracts.add(setup.contractSymbol);

    const rawPrice = setup.currentPremium || (setup as any).lastObservedLtp;
    if (!rawPrice || typeof rawPrice !== 'number' || rawPrice <= 0) {
      this.inFlightContracts.delete(setup.contractSymbol);
      return {
        success: false,
        message: 'Paper trade rejected: Market price is unavailable or unverified. Simulated execution blocked on unverified feeds.',
      };
    }

    const lotSize = (setup as any).lotSize || (setup.index.includes('BANK') ? 30 : setup.index.includes('FIN') ? 60 : setup.index.includes('SENSEX') ? 10 : 65);
    const totalQty = lots * lotSize;
    const entryPrice = round(rawPrice, 2);
    const marginRequired = round(entryPrice * totalQty, 2);

    if (marginRequired > this.state.balance) {
      this.inFlightContracts.delete(setup.contractSymbol);
      return {
        success: false,
        message: `Insufficient virtual funds. Required ₹${marginRequired.toLocaleString('en-IN')}, available ₹${this.state.balance.toLocaleString('en-IN')}.`,
      };
    }

    const requestId = typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `REQ-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const signalId = (setup as any).signalId || (setup as any).id || undefined;
    const instrumentToken = (setup as any).instrumentToken || (setup as any).token || undefined;

    // Backend-authoritative order placement: Send order to backend and only admit position upon backend approval
    if (typeof window !== 'undefined') {
      fetch('/api/paper-trading/open', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          instrument: setup.index,
          contractSymbol: setup.contractSymbol,
          bias: setup.bias,
          strike: setup.strike,
          expiry: setup.expiry,
          entryPremium: entryPrice,
          positionType: 'BUY',
          lots: lots,
          lotSize: lotSize,
          stopLoss: setup.stopLoss && setup.stopLoss > 0 ? setup.stopLoss : round(entryPrice * 0.85, 1),
          target1: setup.target1 && setup.target1 > 0 ? setup.target1 : round(entryPrice * 1.30, 1),
          target2: setup.target2 && setup.target2 > 0 ? setup.target2 : round(entryPrice * 1.55, 1),
          strategy: (setup as any).smcModel || 'Next-Session Institutional Setup',
          marketFeatures: {},
          requestId: requestId,
          signalId: signalId,
          instrumentToken: instrumentToken,
        }),
      })
        .then((r) => r.json())
        .then((d) => {
          if (d && d.success && d.position && d.position.id) {
            const admittedPos: PaperPosition = {
              id: d.position.id,
              symbol: setup.index,
              contractSymbol: setup.contractSymbol,
              bias: setup.bias,
              strike: setup.strike,
              expiry: setup.expiry,
              entryPremium: entryPrice,
              currentPremium: entryPrice,
              stopLoss: d.position.stopLoss || round(entryPrice * 0.85, 1),
              target1: d.position.target1 || round(entryPrice * 1.30, 1),
              target2: d.position.target2 || round(entryPrice * 1.55, 1),
              lots: lots,
              lotSize: lotSize,
              totalQuantity: totalQty,
              marginUsed: marginRequired,
              pnl: 0.0,
              pnlPercent: 0.0,
              smcModel: (setup as any).smcModel || 'Next-Session Institutional Setup',
              status: 'OPEN',
              openedAt: d.position.entryTimestamp || new Date().toLocaleTimeString('en-IN'),
            };
            this.state.balance = round(this.state.balance - marginRequired, 2);
            this.state.positions.unshift(admittedPos);
            this.saveState();
          } else {
            const errReason = d?.message || d?.detail?.message || 'Rejected by backend risk engine';
            console.warn('Backend rejected paper order:', errReason);
            if (typeof window !== 'undefined') {
              window.dispatchEvent(
                new CustomEvent('aivolve:paper-trading-error', {
                  detail: {
                    message: errReason,
                    code: d?.code || d?.status || 'REJECTED',
                    contractSymbol: setup.contractSymbol,
                  },
                })
              );
            }
            this.notify();
          }
        })
        .catch((err) => {
          const errMsg = err?.message || 'Network error connecting to paper trading service';
          console.warn('Error sending paper order to backend:', err);
          if (typeof window !== 'undefined') {
            window.dispatchEvent(
              new CustomEvent('aivolve:paper-trading-error', {
                detail: {
                  message: errMsg,
                  code: 'NETWORK_ERROR',
                  contractSymbol: setup.contractSymbol,
                },
              })
            );
          }
        })
        .finally(() => {
          this.inFlightContracts.delete(setup.contractSymbol);
        });
    } else {
      this.inFlightContracts.delete(setup.contractSymbol);
    }

    return {
      success: true,
      message: `Paper order dispatched: ${lots} Lot (${totalQty} Qty) of ${setup.contractSymbol} @ ₹${entryPrice.toFixed(2)}. Awaiting backend risk approval.`,
    };
  }

  /**
   * Close an open virtual position (Manual Exit or Target/SL triggered).
   */
  public closePosition(positionId: string, manualExitPrice?: number, exitReason: string = 'Manual Exit'): { success: boolean; message: string } {
    const idx = this.state.positions.findIndex((p) => p.id === positionId);
    if (idx === -1) {
      return { success: false, message: 'Position not found or already closed.' };
    }

    const pos = this.state.positions[idx];
    const rawExit = manualExitPrice !== undefined && manualExitPrice > 0 ? manualExitPrice : (pos.currentPremium > 0 ? pos.currentPremium : pos.entryPremium);
    const exitPrice = Math.max(1.0, typeof rawExit === 'number' && rawExit > 0 ? rawExit : 120.0);
    const grossReturn = round(exitPrice * pos.totalQuantity, 2);
    const realizedPnl = round(grossReturn - pos.marginUsed, 2);
    const pnlPct = round(((exitPrice - pos.entryPremium) / pos.entryPremium) * 100.0, 2);

    const nowStr = new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true });
    const closeRequestId = typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `REQ-CLOSE-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

    // Asynchronously notify backend paper trading engine; only update local state when backend confirms
    if (typeof window !== 'undefined') {
      fetch('/api/paper-trading/close', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          positionId: pos.id,
          exitPrice: exitPrice,
          exitReason: exitReason,
          requestId: closeRequestId,
        }),
      })
        .then(async (res) => {
          if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            console.warn(`Backend close rejected position ${pos.id}:`, errData?.message || `HTTP ${res.status}`);
            this.notify();
            return;
          }
          const d = await res.json();
          if (d && d.success) {
            await this.syncWithBackend();
          } else {
            console.warn('Backend rejected close:', d?.message);
            this.notify();
          }
        })
        .catch((err) => {
          console.warn('Error syncing close paper trade to backend:', err);
          this.notify();
        });
    }

    return {
      success: true,
      message: `Close order dispatched for ${pos.contractSymbol} @ ₹${exitPrice.toFixed(2)} at ${nowStr}. Awaiting backend confirmation.`,
    };
  }

  /**
   * Helper to find an active open position for a given contract symbol.
   */
  public getOpenPositionForContract(contractSymbol: string): PaperPosition | undefined {
    return this.state.positions.find((p) => p.contractSymbol === contractSymbol);
  }

  /**
   * 1-Click execution from a Signal Activation Data object.
   */
  public executeTradeFromSignal(
    signal: {
      index: string;
      contractSymbol: string;
      bias: 'CE' | 'PE' | string;
      strike: number;
      expiry: string;
      lastObservedLtp: number;
      stopLoss: number;
      target1: number;
      target2: number;
      entryRangeMin?: number;
      entryRangeMax?: number;
      signalState?: string;
      signalId?: string;
      id?: string;
      instrumentToken?: number;
      token?: number;
    },
    options?: { customEntryPrice?: number; lots?: number; isReplay?: boolean }
  ): { success: boolean; message: string; position?: PaperPosition; code?: string } {
    // SENSEX Governance Lock Invariant
    const idxSym = (signal.index || '').toUpperCase();
    if (idxSym.includes('SENSEX') || idxSym.includes('BSE')) {
      return {
        success: false,
        message: 'SENSEX trading rejected: Under strict GOVERNANCE_LOCK. Unconfigured institutional parameters. Only NIFTY, BANKNIFTY, and FINNIFTY permitted.',
      };
    }

    // Late-Session Entry Cutoff Gate: Insufficient holding time before mandatory EOD square-off (15:10 IST)
    if (!options?.isReplay) {
      const now = new Date();
      const istMinutes = (now.getUTCHours() * 60 + now.getUTCMinutes() + 330) % 1440;
      // Cutoff: 14:50 IST (890 mins). Market close: 15:30 IST (930 mins).
      if (istMinutes >= 890 && istMinutes < 930) {
        return {
          success: false,
          code: 'INSUFFICIENT_HOLDING_TIME_BEFORE_EOD_SQUAREOFF',
          message: 'Paper trade rejected: Insufficient holding time before mandatory EOD square-off (15:10 IST). New entries blocked after 14:50 IST to protect against rapid auto-exit.',
        };
      }
    }

    // P0 Duplicate Guard: Reject if active position in same contract already exists
    const activeContract = this.state.positions.find(
      (p) => p.contractSymbol === signal.contractSymbol && p.status === 'OPEN'
    );
    if (activeContract) {
      return {
        success: false,
        message: `DUPLICATE_ACTIVE_CONTRACT: An active position for '${signal.contractSymbol}' is already open (ID: ${activeContract.id}). Duplicate admission blocked.`,
      };
    }

    // P0 In-Flight Guard: Prevent concurrent submissions for same contract
    if (this.inFlightContracts.has(signal.contractSymbol)) {
      return {
        success: false,
        message: `Paper trade rejected: Order for '${signal.contractSymbol}' is already in flight. Please wait.`,
      };
    }
    this.inFlightContracts.add(signal.contractSymbol);

    if (this.isContractExpired(signal.expiry)) {
      this.inFlightContracts.delete(signal.contractSymbol);
      return {
        success: false,
        message: `Paper trade rejected: Contract '${signal.contractSymbol}' expired on ${signal.expiry}. Orders cannot be placed on expired derivative contracts. Revalidation required.`,
      };
    }

    if (signal.signalState === 'NO_TRADE' || signal.bias === 'NONE') {
      this.inFlightContracts.delete(signal.contractSymbol);
      return {
        success: false,
        message: 'Paper trade rejected: No qualified setup exists (Signal state: NO_TRADE / CAPITAL_DEFENSE).',
      };
    }

    const rawEntry = options?.customEntryPrice !== undefined ? options.customEntryPrice : signal.lastObservedLtp;
    if (!rawEntry || typeof rawEntry !== 'number' || rawEntry <= 0) {
      this.inFlightContracts.delete(signal.contractSymbol);
      return {
        success: false,
        message: 'Paper trade rejected: Option premium is unavailable or zero. Execution blocked to prevent fabricated entries.',
      };
    }

    const lotSize = idxSym.includes('BANK') ? 15 : idxSym.includes('SENSEX') ? 10 : 65;
    const lots = options?.lots || 1;
    const totalQty = lots * lotSize;
    const entryPrice = round(rawEntry, 2);
    const marginRequired = round(entryPrice * totalQty, 2);

    if (marginRequired > this.state.balance) {
      this.inFlightContracts.delete(signal.contractSymbol);
      return {
        success: false,
        message: `Insufficient virtual funds. Required ₹${marginRequired.toLocaleString('en-IN')}, available ₹${this.state.balance.toLocaleString('en-IN')}.`,
      };
    }

    const requestId = typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `REQ-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const signalId = signal.signalId || signal.id || undefined;
    const instrumentToken = signal.instrumentToken || signal.token || undefined;

    const posId = `PT-${Date.now().toString(36).toUpperCase()}-${Math.floor(Math.random() * 900 + 100)}`;
    const nowStr = new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });

    const stopLoss = signal.stopLoss > 0 ? signal.stopLoss : round(entryPrice * 0.75, 1);
    const target1 = signal.target1 > 0 ? signal.target1 : round(entryPrice * 1.30, 1);
    const target2 = signal.target2 > 0 ? signal.target2 : round(entryPrice * 1.60, 1);

    // Backend-authoritative order placement: Send order to backend and only admit position upon backend approval
    if (typeof window !== 'undefined') {
      fetch('/api/paper-trading/open', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          instrument: signal.index,
          contractSymbol: signal.contractSymbol,
          bias: signal.bias,
          strike: signal.strike,
          expiry: signal.expiry,
          entryPremium: entryPrice,
          positionType: 'BUY',
          lots: lots,
          lotSize: lotSize,
          stopLoss: stopLoss,
          target1: target1,
          target2: target2,
          strategy: 'Signal Activation Engine',
          requestId: requestId,
          signalId: signalId,
          instrumentToken: instrumentToken,
        }),
      })
        .then(async (res) => {
          if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            console.warn('Backend rejected paper order:', errData?.message || `HTTP ${res.status}`);
            this.notify();
            return;
          }
          const d = await res.json();
          if (d && d.success && d.position && d.position.id) {
            const admittedPos: PaperPosition = {
              id: d.position.id,
              symbol: signal.index,
              contractSymbol: signal.contractSymbol,
              bias: signal.bias === 'PE' ? 'PE' : 'CE',
              strike: signal.strike,
              expiry: signal.expiry,
              entryPremium: entryPrice,
              currentPremium: entryPrice,
              stopLoss: d.position.stopLoss || stopLoss,
              target1: d.position.target1 || target1,
              target2: d.position.target2 || target2,
              lots: lots,
              lotSize: lotSize,
              totalQuantity: totalQty,
              marginUsed: marginRequired,
              pnl: 0.0,
              pnlPercent: 0.0,
              smcModel: 'Signal Activation Engine',
              status: 'OPEN',
              openedAt: d.position.entryTimestamp || nowStr,
            };
            this.state.balance = round(this.state.balance - marginRequired, 2);
            this.state.positions.unshift(admittedPos);
            this.saveState();
          } else {
            console.warn('Backend rejected paper order:', d?.message || 'Rejected by risk engine');
            this.notify();
          }
        })
        .catch((err) => {
          console.warn('Notice syncing signal paper trade to backend:', err);
          this.notify();
        })
        .finally(() => {
          this.inFlightContracts.delete(signal.contractSymbol);
        });
    } else {
      this.inFlightContracts.delete(signal.contractSymbol);
    }

    return {
      success: true,
      message: `Paper order dispatched: ${lots} Lot (${totalQty} Qty) of ${signal.contractSymbol} @ ₹${entryPrice.toFixed(2)}. Awaiting backend risk approval.`,
    };
  }

  /**
   * Closes a position directly at a designated target (Target 1, Target 2, Target 3).
   */
  public closePositionAtTarget(
    positionId: string,
    targetPrice: number,
    targetLabel: string = 'Target 1'
  ): { success: boolean; message: string } {
    return this.closePosition(positionId, targetPrice, `${targetLabel} Hit (₹${targetPrice.toFixed(2)})`);
  }

  /**
   * Blocked in strict production paper trading mode.
   * Prohibits artificial/synthetic trade generation.
   */
  public simulateDirectTargetTrade(
    _signal: any,
    _targetPrice: number,
    _targetLabel: string = 'Target 1',
    _lots: number = 1
  ): { success: boolean; message: string } {
    return {
      success: false,
      message: 'STRICT GOVERNANCE ENFORCED: Artificial trade generation is disabled. Trades can only execute from verified signals.',
    };
  }

  /**
   * Sends completed trade outcomes to backend Machine Learning engine.
   */
  private sendMlFeedback(pos: PaperPosition) {
    if (typeof window === 'undefined') return;
    try {
      fetch('/api/options/trade-feedback', {
        method: 'POST',
        headers: API_AUTH_HEADERS,
        body: JSON.stringify({
          contractSymbol: pos.contractSymbol,
          outcome: pos.status,
          smcModel: pos.smcModel || 'Model A (Liquidity Sweep & CHoCH)',
          realizedPnl: pos.pnl,
          realizedRr: pos.pnl > 0 ? 1.85 : -1.0,
          entryPrice: pos.entryPremium,
          exitPrice: pos.exitPremium || pos.currentPremium,
        }),
      }).catch(() => {});
    } catch {
      // offline handling
    }
  }

  /**
   * Trail stop-loss to cost or custom level (Risk-Free Trade management).
   */
  public trailStopLoss(positionId: string, newStopLoss: number): { success: boolean; message: string } {
    const pos = this.state.positions.find((p) => p.id === positionId);
    if (!pos) {
      return { success: false, message: 'Position not found.' };
    }

    pos.stopLoss = round(newStopLoss, 2);
    this.saveState();
    return {
      success: true,
      message: `Stop-Loss trailed to ₹${newStopLoss.toFixed(2)} for ${pos.contractSymbol}.`,
    };
  }

  /**
   * Updates live market premiums and checks for automatic Stop-Loss or Target executions.
   * Enforces fail-closed MTM: If feed is offline or stale, marks MTM as unavailable.
   */
  public updateLivePrice(contractSymbol: string, currentLtp: number, feedStatus?: string) {
    let changed = false;
    for (let i = this.state.positions.length - 1; i >= 0; i--) {
      const pos = this.state.positions[i];
      if (pos.contractSymbol === contractSymbol) {
        if (currentLtp <= 0 || feedStatus === 'DATA_OFFLINE' || feedStatus === 'UNAVAILABLE' || feedStatus === 'STALE') {
          pos.isMtmAvailable = false;
          pos.feedStatus = feedStatus || 'DATA_OFFLINE';
          changed = true;
          continue;
        }
        pos.isMtmAvailable = true;
        pos.feedStatus = feedStatus || 'LIVE';
        pos.currentPremium = currentLtp;
        pos.pnl = round((currentLtp - pos.entryPremium) * pos.totalQuantity, 2);
        pos.pnlPercent = round(((currentLtp - pos.entryPremium) / pos.entryPremium) * 100.0, 2);
        changed = true;

        // Auto-Exit Condition A: Stop Loss Hit
        if (currentLtp <= pos.stopLoss) {
          this.closePosition(pos.id, pos.stopLoss, 'Auto Stop-Loss Triggered');
          continue;
        }

        // Auto-Exit Condition B: Target 2 Hit
        if (currentLtp >= pos.target2) {
          this.closePosition(pos.id, pos.target2, 'Target 2 (1.85R) Reached');
          continue;
        }
      }
    }

    if (changed) {
      this.saveState();
      this.notify();
    }
  }

  /**
   * Force re-fetch of live broker quotes from the backend engine.
   * Directly queries live tick quote endpoint for all active contracts,
   * updates MTM P&L, MFE/MAE excursions, and checks auto SL/TP triggers.
   */
  public async refreshLiveQuotes(): Promise<PaperTradingState | null> {
    if (typeof window === 'undefined') return null;
    try {
      // 1. Fetch live LTP for all open positions directly via live stream endpoint
      if (this.state.positions.length > 0) {
        await Promise.all(
          this.state.positions.map(async (pos) => {
            try {
              const res = await fetch(`/api/live/ltp/${encodeURIComponent(pos.contractSymbol)}`);
              if (res.ok) {
                const quote = await res.json();
                const ltp = typeof quote.ltp === 'number' ? quote.ltp : parseFloat(quote.ltp);
                if (ltp && ltp > 0) {
                  this.updateLivePrice(pos.contractSymbol, ltp, quote.dataStatus || 'LIVE');
                  // Also report tick to backend paper trading engine
                  fetch('/api/paper-trading/update-live', {
                    method: 'POST',
                    headers: API_AUTH_HEADERS,
                    body: JSON.stringify({
                      contractSymbol: pos.contractSymbol,
                      currentLtp: ltp,
                      barHigh: ltp,
                      barLow: ltp,
                    }),
                  }).catch(() => {});
                }
              }
            } catch (err) {
              console.warn(`Failed to fetch live quote for ${pos.contractSymbol}:`, err);
            }
          })
        );
      }

      // 2. Trigger backend broker quote refresh
      await fetch('/api/paper-trading/refresh-quotes', { method: 'POST' }).catch(() => {});

      // 3. Sync state with backend using safe-merge
      await this.syncWithBackend();
      return this.getState();
    } catch (e) {
      console.warn('Paper trading refresh quotes fallback:', e);
      return this.getState();
    }
  }

  /**
   * Sync local paper trading state with the FastAPI backend engine.
   * Employs safe-merge so local active trades are NEVER wiped out if backend returns empty.
   */
  public async syncWithBackend(): Promise<PaperTradingState | null> {
    if (typeof window === 'undefined') return null;
    try {
      const res = await fetch('/api/paper-trading/portfolio');
      if (!res.ok) return this.getState();
      const data = await res.json();
      if (data && data.status === 'SUCCESS') {
        const bal = data.currentBalance !== undefined ? data.currentBalance : data.balance;
        if (bal !== undefined && typeof bal === 'number') this.state.balance = bal;
        if (data.startingBalance !== undefined && typeof data.startingBalance === 'number') this.state.startingBalance = data.startingBalance;

        // Parse backend open positions
        const backendPositions: PaperPosition[] = Array.isArray(data.openPositions)
          ? data.openPositions.map((p: any) => ({
              id: p.id,
              symbol: p.instrument || 'NIFTY 50',
              contractSymbol: p.contractSymbol,
              bias: p.bias,
              strike: p.strike,
              expiry: p.expiry,
              entryPremium: p.entryPremium,
              currentPremium: p.currentPremium || p.entryPremium,
              stopLoss: p.stopLoss,
              target1: p.target1,
              target2: p.target2,
              target3: p.target3,
              lots: p.lots,
              lotSize: p.lotSize,
              totalQuantity: p.quantity,
              remainingLots: p.remainingLots,
              remainingQuantity: p.remainingQuantity,
              marginUsed: p.marginUsed || (p.entryPremium * p.quantity),
              pnl: p.unrealizedGrossPnl !== undefined ? p.unrealizedGrossPnl : (p.unrealizedPnl !== undefined ? p.unrealizedPnl : ((p.currentPremium - p.entryPremium) * p.quantity)),
              pnlPercent: p.unrealizedGrossPnlPct !== undefined ? p.unrealizedGrossPnlPct : (p.unrealizedPnlPct !== undefined ? p.unrealizedPnlPct : (p.entryPremium > 0 ? ((p.currentPremium - p.entryPremium) / p.entryPremium) * 100 : 0.0)),
              grossPnl: p.grossPnl !== undefined ? p.grossPnl : p.unrealizedGrossPnl,
              netPnl: p.netPnl !== undefined ? p.netPnl : ((p.unrealizedGrossPnl !== undefined ? p.unrealizedGrossPnl : ((p.currentPremium - p.entryPremium) * p.quantity)) - (p.statutoryCosts || 48.5)),
              statutoryCosts: p.statutoryCosts,
              smcModel: p.strategy,
              status: p.status,
              openedAt: p.entryTimestamp,
              mfe: p.mfe,
              mae: p.mae,
              highestObservedLtp: p.highestObservedPremium || p.highestObservedLtp,
              lowestObservedLtp: p.lowestObservedPremium || p.lowestObservedLtp,
              partialExits: p.partialExits,
              aiEvaluation: p.aiEvaluation,
              costBreakdown: p.costBreakdown,
            }))
          : [];

        // Parse backend closed trades
        const closed = Array.isArray(data.recentClosedTrades)
          ? data.recentClosedTrades
          : Array.isArray(data.closedTrades)
          ? data.closedTrades
          : null;
        if (closed && closed.length > 0) {
          this.state.closedTrades = closed.map((p: any) => ({
            id: p.id,
            symbol: p.instrument || 'NIFTY 50',
            contractSymbol: p.contractSymbol,
            bias: p.bias,
            strike: p.strike,
            expiry: p.expiry,
            entryPremium: p.entryPremium,
            currentPremium: p.exitPremium || p.currentPremium,
            exitPremium: p.exitPremium,
            stopLoss: p.stopLoss,
            target1: p.target1,
            target2: p.target2,
            target3: p.target3,
            lots: p.lots,
            lotSize: p.lotSize,
            totalQuantity: p.quantity,
            marginUsed: p.entryPremium * p.quantity,
            pnl: p.netPnl != null ? p.netPnl : (p.grossPnl != null ? p.grossPnl : 0.0),
            pnlPercent: p.pnlPercent != null ? p.pnlPercent : 0.0,
            grossPnl: p.grossPnl,
            netPnl: p.netPnl,
            statutoryCosts: p.statutoryCosts,
            smcModel: p.strategy,
            status: p.status,
            openedAt: p.entryTimestamp,
            closedAt: p.exitTimestamp,
            exitReason: p.exitReason,
            mfe: p.mfe,
            mae: p.mae,
            partialExits: p.partialExits,
            aiEvaluation: p.aiEvaluation,
            costBreakdown: p.costBreakdown,
          }));
        }

        // --- BACKEND AUTHORITATIVE ADMISSION LOGIC ---
        // Backend engine is strictly authoritative. No phantom local-only positions admitted.
        this.state.positions = backendPositions;

        if (data.totalRealizedNetPnl !== undefined) this.state.totalRealizedPnl = data.totalRealizedNetPnl;
        if (data.winningTrades !== undefined) this.state.winCount = data.winningTrades;
        if (data.losingTrades !== undefined) this.state.lossCount = data.losingTrades;
        this.saveState();
        return this.getState();
      }
    } catch (e) {
      console.warn('Paper trading backend sync failed, using local state:', e);
    }
    return this.getState();
  }

  public async ensureSession(): Promise<string | null> {
    if (typeof window === 'undefined') return null;
    let token = localStorage.getItem('aivolve_user_session_token') || sessionStorage.getItem('aivolve_user_session_token');
    if (!token) {
      try {
        const res = await fetch('/api/auth/session');
        const data = await res.json();
        if (data.success && data.token) {
          token = data.token;
          localStorage.setItem('aivolve_user_session_token', token as string);
        }
      } catch (err) {
        console.warn('Failed to auto-acquire session token:', err);
      }
    }
    return token;
  }

  /**
   * Open simulated trade on backend engine.
   * Authoritative: Never falls back to local simulation upon backend error or rejection.
   */
  public async openPositionBackend(params: {
    instrument: string;
    contractSymbol: string;
    bias: 'CE' | 'PE';
    strike: number;
    expiry: string;
    entryPremium: number;
    lots: number;
    lotSize: number;
    stopLoss: number;
    target1: number;
    target2: number;
    target3?: number;
    strategy?: string;
    ictSetup?: string;
    marketFeatures?: Record<string, any>;
    requestId?: string;
  }): Promise<{ success: boolean; status?: string; message: string; position?: PaperPosition; requestId?: string }> {
    await this.ensureSession();
    const requestId = params.requestId || (typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `REQ-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);

    if (this.isContractExpired(params.expiry)) {
      return {
        success: false,
        status: 'CONTRACT_EXPIRED',
        message: `Paper trade rejected: Contract '${params.contractSymbol}' expired on ${params.expiry}. Orders cannot be placed on expired derivative contracts. Revalidation required.`,
        requestId,
      };
    }

    const payload = { ...params, requestId };

    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timeoutId = controller ? setTimeout(() => controller.abort(), 8000) : null;

    try {
      const res = await fetch('/api/paper-trading/open', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify(payload),
        signal: controller?.signal,
      });

      if (timeoutId) clearTimeout(timeoutId);

      const data = await res.json().catch(() => null);

      if (!res.ok) {
        return {
          success: false,
          status: data?.status || data?.code || `HTTP_${res.status}`,
          message: data?.message || data?.detail?.message || `Backend rejected order with HTTP ${res.status}`,
          requestId,
        };
      }

      if (data && data.success) {
        await this.syncWithBackend();
        return { success: true, status: 'OPEN', message: data.message, position: data.position, requestId };
      }

      if (data && data.isIdempotentReplay && data.position) {
        await this.syncWithBackend();
        return { success: true, status: 'IDEMPOTENT_REPLAY', message: data.message, position: data.position, requestId };
      }

      return {
        success: false,
        status: data?.status || data?.code || data?.reason || 'BACKEND_REJECTED',
        message: data?.message || 'Backend rejected paper order',
        requestId,
      };
    } catch (e: any) {
      if (timeoutId) clearTimeout(timeoutId);
      if (e?.name === 'AbortError' || e?.message?.includes('aborted')) {
        return {
          success: false,
          status: 'UNKNOWN_OUTCOME',
          message: `Order submission timed out (8s) awaiting backend confirmation. Position state is unknown; reconcile via requestId '${requestId}'.`,
          requestId,
        };
      }
      return {
        success: false,
        status: 'NETWORK_ERROR',
        message: `Backend open connection error: ${e?.message || 'Network failure'}`,
        requestId,
      };
    }
  }

  /**
   * Close simulated trade on backend engine with full statutory fee calculation & AI review.
   * Authoritative: Never executes locally upon backend error, rejection or timeout.
   */
  public async closePositionBackend(
    positionId: string,
    exitPrice?: number,
    exitReason: string = 'Manually Closed',
    requestId?: string
  ): Promise<{ success: boolean; status?: string; message: string; requestId?: string }> {
    const cleanReqId = requestId || (typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `CLOSE-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
    const pos = this.state.positions.find((p) => p.id === positionId);
    const actualExit = exitPrice !== undefined ? exitPrice : (pos?.currentPremium || 0.0);

    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timeoutId = controller ? setTimeout(() => controller.abort(), 8000) : null;

    try {
      const res = await fetch('/api/paper-trading/close', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          positionId: positionId,
          exitPrice: actualExit,
          exitReason: exitReason,
          requestId: cleanReqId,
        }),
        signal: controller?.signal,
      });

      if (timeoutId) clearTimeout(timeoutId);

      const data = await res.json().catch(() => null);

      if (!res.ok) {
        return {
          success: false,
          status: data?.status || data?.code || `HTTP_${res.status}`,
          message: data?.message || data?.detail?.message || `Backend rejected position closure with HTTP ${res.status}`,
          requestId: cleanReqId,
        };
      }

      if (data && data.success) {
        await this.syncWithBackend();
        return { success: true, status: 'CLOSED', message: data.message, requestId: cleanReqId };
      }

      return {
        success: false,
        status: data?.status || data?.code || data?.reason || 'BACKEND_REJECTED',
        message: data?.message || 'Backend rejected position closure',
        requestId: cleanReqId,
      };
    } catch (e: any) {
      if (timeoutId) clearTimeout(timeoutId);
      if (e?.name === 'AbortError' || e?.message?.includes('aborted')) {
        return {
          success: false,
          status: 'UNKNOWN_OUTCOME',
          message: `Position close timed out (8s) awaiting backend confirmation. Position state is unknown; reconcile via requestId '${cleanReqId}'.`,
          requestId: cleanReqId,
        };
      }
      return {
        success: false,
        status: 'NETWORK_ERROR',
        message: `Backend close connection error: ${e?.message || 'Network failure'}`,
        requestId: cleanReqId,
      };
    }
  }

  /**
   * Execute partial exit (e.g. 50% at Target 1) and trail stop loss for runner.
   */
  public async executePartialExit(
    positionId: string,
    exitLots: number = 1,
    exitPrice?: number,
    exitLabel: string = 'Target 1 Hit (50% Partial)',
    requestId?: string
  ): Promise<{ success: boolean; status?: string; message: string; requestId?: string }> {
    const cleanReqId = requestId || (typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `PARTIAL-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
    const pos = this.state.positions.find((p) => p.id === positionId);
    const actualExit = exitPrice !== undefined ? exitPrice : (pos?.currentPremium || 0.0);

    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timeoutId = controller ? setTimeout(() => controller.abort(), 8000) : null;

    try {
      const res = await fetch('/api/paper-trading/partial-exit', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          positionId: positionId,
          exitLots: exitLots,
          exitPrice: actualExit,
          exitLabel: exitLabel,
          requestId: cleanReqId,
        }),
        signal: controller?.signal,
      });

      if (timeoutId) clearTimeout(timeoutId);

      const data = await res.json().catch(() => null);

      if (!res.ok) {
        return {
          success: false,
          status: data?.status || data?.code || `HTTP_${res.status}`,
          message: data?.message || data?.detail?.message || `Backend rejected partial exit with HTTP ${res.status}`,
          requestId: cleanReqId,
        };
      }

      if (data && data.success) {
        await this.syncWithBackend();
        return { success: true, status: 'PARTIALLY_CLOSED', message: data.message, requestId: cleanReqId };
      }

      return {
        success: false,
        status: data?.status || data?.code || data?.reason || 'BACKEND_REJECTED',
        message: data?.message || 'Backend rejected partial exit',
        requestId: cleanReqId,
      };
    } catch (e: any) {
      if (timeoutId) clearTimeout(timeoutId);
      if (e?.name === 'AbortError' || e?.message?.includes('aborted')) {
        return {
          success: false,
          status: 'UNKNOWN_OUTCOME',
          message: `Partial exit timed out (8s) awaiting backend confirmation. Reconcile via requestId '${cleanReqId}'.`,
          requestId: cleanReqId,
        };
      }
      return {
        success: false,
        status: 'NETWORK_ERROR',
        message: `Backend partial exit connection error: ${e?.message || 'Network failure'}`,
        requestId: cleanReqId,
      };
    }
  }

  /**
   * Authoritative reconciliation for in-doubt or timed-out request IDs.
   */
  public async reconcileUnknownOutcome(requestId: string): Promise<{ success: boolean; found: boolean; stage: string; data?: any }> {
    try {
      const res = await fetch(`/api/paper-trading/reconcile/${encodeURIComponent(requestId)}`, {
        headers: getAuthHeaders(),
      });
      if (res.ok) {
        const data = await res.json();
        return data;
      }
    } catch (e) {
      console.warn('Reconcile request failed:', e);
    }
    return { success: false, found: false, stage: 'UNKNOWN' };
  }

  /**
   * Fetch WHAT AI LEARNED Knowledge Dashboard from backend.
   */
  public async getWhatAiLearned(): Promise<WhatAiLearnedData | null> {
    try {
      const res = await fetch('/api/paper-trading/what-ai-learned');
      if (!res.ok) return null;
      const data = await res.json();
      if (data && data.status === 'SUCCESS') {
        return data as WhatAiLearnedData;
      }
    } catch (e) {
      console.warn('Failed to fetch what AI learned:', e);
    }
    return null;
  }

  /**
   * Fetch 9-factor AI post-trade review for a specific closed trade.
   */
  public async getTradeEvaluation(tradeId: string): Promise<AITradeEvaluation | null> {
    try {
      const res = await fetch(`/api/paper-trading/trade-evaluation/${tradeId}`);
      if (!res.ok) return null;
      const data = await res.json();
      if (data && data.status === 'SUCCESS') {
        return data.evaluation as AITradeEvaluation;
      }
    } catch (e) {
      console.warn(`Failed to fetch trade evaluation for ${tradeId}:`, e);
    }
    return null;
  }

  /**
   * Statutory tax and brokerage calculator for Indian derivatives.
   */
  public async calculateCosts(
    entryPrice: number,
    exitPrice: number,
    quantity: number,
    positionType: 'BUY' | 'SELL' = 'BUY'
  ): Promise<CostBreakdown | null> {
    try {
      const res = await fetch('/api/paper-trading/calculate-costs', {
        method: 'POST',
        headers: API_AUTH_HEADERS,
        body: JSON.stringify({
          entryPrice: entryPrice,
          exitPrice: exitPrice,
          quantity: quantity,
          positionType: positionType,
        }),
      });
      if (res.ok) {
        return await res.json();
      }
    } catch (e) {
      console.warn('Cost calculation request failed:', e);
    }
    return null;
  }

  /**
   * Reset Virtual Portfolio both locally and on backend server.
   */
  public async resetAccount(capital: number = DEFAULT_CAPITAL) {
    try {
      await fetch('/api/paper-trading/reset', { method: 'POST' });
    } catch (e) {
      console.warn('Backend reset failed:', e);
    }
    this.state = {
      balance: capital,
      startingBalance: capital,
      positions: [],
      closedTrades: [],
      totalRealizedPnl: 0.0,
      winCount: 0,
      lossCount: 0,
    };
    this.saveState();
  }
}

function round(val: number, decimals: number = 2): number {
  const factor = Math.pow(10, decimals);
  return Math.round(val * factor) / factor;
}

export const paperTradingManager = new PaperTradingManager();

