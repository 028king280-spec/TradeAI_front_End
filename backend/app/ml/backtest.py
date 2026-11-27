from typing import Dict, Any, List, Optional
import numpy as np
import pandas as pd


class EconomicBacktester:
    """
    Simulates institutional execution of model predictions with
    realistic transaction costs, slippage, and execution friction.

    Remediated Event-Based Accounting Identity:
    At any bar t:
        Total Equity(t) = Liquid Cash(t) + Unrealized Position Value(t)
    - While holding:
        Cash remains constant; only position value marks-to-market.
    - On exit:
        Position value collapses to 0; net proceeds credit cash.
        Zero double counting between daily mark-to-market and realized returns.
    """

    @classmethod
    def run_backtest(
        cls,
        prices: pd.Series,
        signals: pd.Series,
        initial_capital: float = 100000.0,
        slippage_bps: float = 5.0,
        brokerage_per_trade: float = 20.0,
        allocation_pct: float = 0.90,
        enforce_eod_squareoff: bool = False
    ) -> Dict[str, Any]:
        if len(prices) < 5 or len(signals) < 5:
            return {
                "totalTrades": 0,
                "winRate": 0.0,
                "profitFactor": 0.0,
                "maxDrawdownPercent": 0.0,
                "sharpeRatio": 0.0,
                "sharpeStatus": "UNAVAILABLE_INSUFFICIENT_DATA",
                "totalReturnPercent": 0.0,
                "netProfit": 0.0,
                "grossProfit": 0.0,
                "grossLoss": 0.0,
                "totalFriction": 0.0,
                "equityCurve": [],
            }

        cash = float(initial_capital)
        peak_equity = float(initial_capital)
        max_drawdown = 0.0

        equity_curve: List[Dict[str, Any]] = [{"index": 0, "equity": round(cash, 2)}]
        trades: List[float] = []

        position_units = 0.0
        entry_price = 0.0
        slippage_mult = slippage_bps / 10000.0
        total_brokerage = 0.0
        total_slippage = 0.0
        n_bars = len(signals)

        for i in range(n_bars):
            curr_price = float(prices.iloc[i])
            sig = int(signals.iloc[i])
            is_last_bar = (i == n_bars - 1)

            # 1. Exit Logic (Triggered on signal == 0 or EOD squareoff on last bar)
            if position_units > 0 and (sig == 0 or (is_last_bar and enforce_eod_squareoff)):
                # Fill exit with adverse slippage
                fill_exit_price = curr_price * (1.0 - slippage_mult)
                slippage_cost = (curr_price - fill_exit_price) * position_units
                total_slippage += slippage_cost
                total_brokerage += brokerage_per_trade

                gross_proceeds = position_units * fill_exit_price
                net_proceeds = gross_proceeds - brokerage_per_trade

                # Cost basis of the position
                cost_basis_cash = position_units * entry_price
                trade_net_pnl = net_proceeds - cost_basis_cash

                cash += net_proceeds
                trades.append(round(trade_net_pnl, 2))
                position_units = 0.0
                entry_price = 0.0

            # 2. Entry Logic (Triggered on signal == 1 when flat)
            elif position_units == 0 and sig == 1 and not is_last_bar:
                # Fill entry with adverse slippage
                fill_entry_price = curr_price * (1.0 + slippage_mult)
                allocation_budget = max(0.0, cash * allocation_pct)

                if allocation_budget > fill_entry_price and cash >= (allocation_budget + brokerage_per_trade):
                    units = allocation_budget / fill_entry_price
                    slippage_cost = (fill_entry_price - curr_price) * units
                    total_slippage += slippage_cost
                    total_brokerage += brokerage_per_trade

                    cash -= (allocation_budget + brokerage_per_trade)
                    position_units = units
                    entry_price = fill_entry_price

            # 3. Mark-to-Market Accounting Identity
            # Total Equity = Liquid Cash + Unrealized Position Value
            current_position_value = position_units * curr_price if position_units > 0 else 0.0
            current_equity = cash + current_position_value

            if current_equity > peak_equity:
                peak_equity = current_equity
            dd = (peak_equity - current_equity) / peak_equity * 100.0 if peak_equity > 0 else 0.0
            if dd > max_drawdown:
                max_drawdown = dd

            equity_curve.append({
                "index": i + 1,
                "equity": round(max(0.0, current_equity), 2),
                "cash": round(cash, 2),
                "unrealizedPnl": round(position_units * (curr_price - entry_price), 2) if position_units > 0 else 0.0
            })

        # Calculate final performance metrics
        final_equity = equity_curve[-1]["equity"] if equity_curve else cash
        net_profit = round(final_equity - initial_capital, 2)
        total_return_pct = round((net_profit / initial_capital) * 100.0, 2)

        total_trades = len(trades)
        wins = [t for t in trades if t > 0]
        losses = [t for t in trades if t < 0]

        win_rate = round((len(wins) / total_trades * 100.0), 2) if total_trades > 0 else 0.0
        gross_profit = round(sum(wins), 2) if wins else 0.0
        gross_loss = round(abs(sum(losses)), 2) if losses else 0.0

        if gross_loss > 0:
            profit_factor = round(gross_profit / gross_loss, 2)
        elif gross_profit > 0:
            profit_factor = 10.0  # Capped clean profit factor for zero loss
        else:
            profit_factor = 0.0 if total_trades > 0 else 1.0

        # Sharpe Ratio Estimation (Zero variance -> Truthful 0.0 / Unavailable, Never hardcoded 0.85)
        daily_returns = [
            (equity_curve[j]["equity"] - equity_curve[j-1]["equity"]) / equity_curve[j-1]["equity"]
            for j in range(1, len(equity_curve))
            if equity_curve[j-1]["equity"] > 0
        ]
        ret_std = float(np.std(daily_returns)) if len(daily_returns) >= 5 else 0.0
        if len(daily_returns) >= 5 and ret_std > 1e-8:
            sharpe = round(float(np.mean(daily_returns) / ret_std * np.sqrt(252)), 2)
            sharpe_status = "VERIFIED_MEASURED"
        else:
            sharpe = 0.0
            sharpe_status = "UNAVAILABLE_ZERO_VARIANCE"

        total_friction = round(total_brokerage + total_slippage, 2)

        return {
            "totalTrades": total_trades,
            "winRate": win_rate,
            "profitFactor": profit_factor,
            "maxDrawdownPercent": round(max_drawdown, 2),
            "sharpeRatio": sharpe,
            "sharpeStatus": sharpe_status,
            "totalReturnPercent": total_return_pct,
            "netProfit": net_profit,
            "grossProfit": gross_profit,
            "grossLoss": gross_loss,
            "totalFriction": total_friction,
            "equityCurve": equity_curve[:50],  # Keep reasonable payload size
        }
