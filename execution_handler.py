"""
Module: Universal Bidirectional Portfolio Execution Handler & Signed Ledger (V3.1 High-Speed JIT Core)
File Name: execution_handler.py
Role: Enforces Two-Phase Commit, Signed-Unit Inventory, Directional Realized PnL, Portfolio Margin Capacity,
      Overdraft Protection, and Compiled Numba JIT State Mutation.
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Complete Operational Continuity, Dual Python/JIT Interface
"""
import os
import csv
import math
from typing import Dict, Any, Optional, List, Tuple
import numpy as np
from numba import njit
from core_interfaces import ExecutionHandler


# ==============================================================================
# COMPILED NUMBA JIT EXECUTION KERNELS (BARE-METAL C-EXECUTION)
# ==============================================================================

ACTION_CODE_MAP = {
    1.0: 'BUY_TO_OPEN',
    2.0: 'SELL_TO_OPEN',
    3.0: 'SELL_TO_CLOSE',
    4.0: 'BUY_TO_COVER',
    5.0: 'SELL_SCALE_DOWN',
    6.0: 'BUY_SCALE_DOWN'
}


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _numba_calc_m2m_equity(cash: float, positions: np.ndarray, prices: np.ndarray) -> float:
    """
    positions: shape (num_assets, 3) -> [units, sim_entry_price, margin_reserved]
    prices: shape (num_assets,)
    Equity = Cash + Sum(Margin_Reserved_i) + Sum(Unrealized_PnL_i)
    """
    total_equity = cash
    n = positions.shape[0]
    for i in range(n):
        units = positions[i, 0]
        margin_reserved = positions[i, 2]
        total_equity += margin_reserved

        if abs(units) > 1e-8:
            price = prices[i]
            if price > 0.0 and not np.isnan(price):
                entry_price = positions[i, 1]
                if units > 0.0:
                    total_equity += (price - entry_price) * units
                else:
                    total_equity += (entry_price - price) * abs(units)
    return total_equity


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _numba_commit_trade(asset_idx: int,
                        price: float,
                        desired_target: float,
                        positions: np.ndarray,
                        cash_arr: np.ndarray,
                        leverage: float,
                        friction_rate: float,
                        trade_ledger: np.ndarray,
                        trade_counter: np.ndarray,
                        timestamp_idx: int) -> float:
    """
    Executes atomic two-phase position transitions on flat NumPy arrays.
    Evaluates order capacity against total portfolio margin capacity rather than raw idle cash.
    positions: shape (num_assets, 3) -> [units, sim_entry_price, margin_reserved]
    cash_arr: shape (1,) -> [cash]
    trade_ledger: shape (max_trades, 8) -> [timestamp_idx, asset_idx, action_code, fill_price, delta_units, position_units, realized_pnl, cash]
    trade_counter: shape (1,) -> [count]
    Returns: realized_pnl
    """
    current_units = positions[asset_idx, 0]
    delta_units = desired_target - current_units

    if abs(delta_units) < 1e-8 or price <= 0.0 or np.isnan(price):
        return 0.0

    if delta_units > 0.0:
        actual_fill_price = price * (1.0 + friction_rate)
    else:
        actual_fill_price = price * (1.0 - friction_rate)

    is_flip = (current_units > 0.0 and desired_target < 0.0) or (current_units < 0.0 and desired_target > 0.0)
    is_opening = abs(current_units) < 1e-8
    is_scaling_up = (current_units > 0.0 and delta_units > 0.0) or (current_units < 0.0 and delta_units < 0.0)

    # --------------------------------------------------------------------------
    # PORTFOLIO MARGIN CAPACITY & PURCHASING POWER AUDIT
    # --------------------------------------------------------------------------
    if is_opening or is_scaling_up or is_flip:
        n_assets = positions.shape[0]
        total_margin_reserved = 0.0
        for j in range(n_assets):
            total_margin_reserved += positions[j, 2]

        account_balance = cash_arr[0] + total_margin_reserved
        other_margin_locked = total_margin_reserved - positions[asset_idx, 2]

        # Calculate floating PnL on asset_idx at fill price if currently open
        asset_unrealized_pnl = 0.0
        if abs(current_units) > 1e-8:
            entry_p = positions[asset_idx, 1]
            if current_units > 0.0:
                asset_unrealized_pnl = (actual_fill_price - entry_p) * current_units
            else:
                asset_unrealized_pnl = (entry_p - actual_fill_price) * abs(current_units)

        # Available collateral capacity dedicated to asset_idx
        available_equity_for_asset = (account_balance - other_margin_locked) + asset_unrealized_pnl
        max_allowed_margin = max(0.0, available_equity_for_asset)
        max_allowable_notional = max_allowed_margin * leverage

        target_notional = abs(desired_target) * actual_fill_price

        if target_notional > max_allowable_notional:
            if max_allowable_notional > 0.0:
                max_allowable_units = max_allowable_notional / actual_fill_price
                desired_target = math.copysign(max_allowable_units, desired_target)
                delta_units = desired_target - current_units
            else:
                if is_opening or is_scaling_up:
                    return 0.0
                elif is_flip:
                    desired_target = 0.0
                    delta_units = -current_units

    if abs(delta_units) < 1e-8:
        return 0.0

    # --------------------------------------------------------------------------
    # CASE 1: POSITION FLIP (TWO-STEP ATOMIC EXECUTION)
    # --------------------------------------------------------------------------
    if is_flip:
        # Step A: Close existing position to flat
        close_delta = -current_units
        closed_units = abs(close_delta)
        entry_p = positions[asset_idx, 1]
        margin_release = positions[asset_idx, 2]

        if current_units > 0.0:
            step_a_pnl = (actual_fill_price - entry_p) * closed_units
            action_code = 3.0  # SELL_TO_CLOSE
        else:
            step_a_pnl = (entry_p - actual_fill_price) * closed_units
            action_code = 4.0  # BUY_TO_COVER

        cash_arr[0] += margin_release + step_a_pnl
        positions[asset_idx, 0] = 0.0
        positions[asset_idx, 1] = 0.0
        positions[asset_idx, 2] = 0.0

        idx = trade_counter[0]
        if idx < trade_ledger.shape[0]:
            trade_ledger[idx, 0] = float(timestamp_idx)
            trade_ledger[idx, 1] = float(asset_idx)
            trade_ledger[idx, 2] = action_code
            trade_ledger[idx, 3] = actual_fill_price
            trade_ledger[idx, 4] = close_delta
            trade_ledger[idx, 5] = 0.0
            trade_ledger[idx, 6] = step_a_pnl
            trade_ledger[idx, 7] = cash_arr[0]
            trade_counter[0] += 1

        # Step B: Open opposite position
        open_delta = desired_target
        open_units = abs(open_delta)
        notional_b = open_units * actual_fill_price
        margin_req_b = notional_b / leverage

        positions[asset_idx, 0] = desired_target
        positions[asset_idx, 1] = actual_fill_price
        positions[asset_idx, 2] = margin_req_b
        cash_arr[0] -= margin_req_b

        b_action_code = 1.0 if open_delta > 0.0 else 2.0  # BUY_TO_OPEN : SELL_TO_OPEN
        idx = trade_counter[0]
        if idx < trade_ledger.shape[0]:
            trade_ledger[idx, 0] = float(timestamp_idx)
            trade_ledger[idx, 1] = float(asset_idx)
            trade_ledger[idx, 2] = b_action_code
            trade_ledger[idx, 3] = actual_fill_price
            trade_ledger[idx, 4] = open_delta
            trade_ledger[idx, 5] = desired_target
            trade_ledger[idx, 6] = 0.0
            trade_ledger[idx, 7] = cash_arr[0]
            trade_counter[0] += 1

        return step_a_pnl

    # --------------------------------------------------------------------------
    # CASE 2: OPENING FROM FLAT OR SCALING UP
    # --------------------------------------------------------------------------
    if is_opening or is_scaling_up:
        added_units = abs(delta_units)
        notional = added_units * actual_fill_price
        margin_req = notional / leverage

        if is_opening:
            new_entry_p = actual_fill_price
        else:
            total_u = abs(current_units) + added_units
            new_entry_p = ((abs(current_units) * positions[asset_idx, 1]) + notional) / total_u

        positions[asset_idx, 0] = desired_target
        positions[asset_idx, 1] = new_entry_p
        positions[asset_idx, 2] += margin_req
        cash_arr[0] -= margin_req

        action_code = 1.0 if delta_units > 0.0 else 2.0  # BUY_TO_OPEN : SELL_TO_OPEN
        idx = trade_counter[0]
        if idx < trade_ledger.shape[0]:
            trade_ledger[idx, 0] = float(timestamp_idx)
            trade_ledger[idx, 1] = float(asset_idx)
            trade_ledger[idx, 2] = action_code
            trade_ledger[idx, 3] = actual_fill_price
            trade_ledger[idx, 4] = delta_units
            trade_ledger[idx, 5] = desired_target
            trade_ledger[idx, 6] = 0.0
            trade_ledger[idx, 7] = cash_arr[0]
            trade_counter[0] += 1

        return 0.0

    # --------------------------------------------------------------------------
    # CASE 3: LIQUIDATING TO FLAT OR SCALING DOWN
    # --------------------------------------------------------------------------
    is_liquidating = abs(desired_target) < 1e-8
    is_scaling_down = (current_units > 0.0 and delta_units < 0.0) or (current_units < 0.0 and delta_units > 0.0)

    if is_liquidating or is_scaling_down:
        closed_units = abs(delta_units)
        prior_total_units = abs(current_units)
        entry_p = positions[asset_idx, 1]
        prop_closed = closed_units / prior_total_units if prior_total_units > 0.0 else 1.0
        margin_release = positions[asset_idx, 2] * prop_closed

        if current_units > 0.0:
            realized_pnl = (actual_fill_price - entry_p) * closed_units
            action_code = 3.0 if is_liquidating else 5.0  # SELL_TO_CLOSE : SELL_SCALE_DOWN
        else:
            realized_pnl = (entry_p - actual_fill_price) * closed_units
            action_code = 4.0 if is_liquidating else 6.0  # BUY_TO_COVER : BUY_SCALE_DOWN

        cash_returned = margin_release + realized_pnl
        cash_arr[0] += cash_returned

        positions[asset_idx, 2] -= margin_release
        positions[asset_idx, 0] = desired_target

        if is_liquidating:
            positions[asset_idx, 0] = 0.0
            positions[asset_idx, 1] = 0.0
            positions[asset_idx, 2] = 0.0

        idx = trade_counter[0]
        if idx < trade_ledger.shape[0]:
            trade_ledger[idx, 0] = float(timestamp_idx)
            trade_ledger[idx, 1] = float(asset_idx)
            trade_ledger[idx, 2] = action_code
            trade_ledger[idx, 3] = actual_fill_price
            trade_ledger[idx, 4] = delta_units
            trade_ledger[idx, 5] = desired_target
            trade_ledger[idx, 6] = realized_pnl
            trade_ledger[idx, 7] = cash_arr[0]
            trade_counter[0] += 1

        return realized_pnl

    return 0.0


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _numba_liquidate_all(positions: np.ndarray,
                         prices: np.ndarray,
                         cash_arr: np.ndarray,
                         friction_rate: float,
                         trade_ledger: np.ndarray,
                         trade_counter: np.ndarray,
                         timestamp_idx: int):
    """Liquidates all open virtual/physical positions to cash in a single vector pass."""
    n = positions.shape[0]
    for i in range(n):
        if abs(positions[i, 0]) > 1e-8:
            p = prices[i]
            if p > 0.0 and not np.isnan(p):
                _numba_commit_trade(i, p, 0.0, positions, cash_arr, 1.0, friction_rate, trade_ledger, trade_counter, timestamp_idx)


def unpack_trade_ledger(trade_ledger: np.ndarray, trade_count: int, 
                        timestamps: List[Any], symbols: List[str]) -> List[Dict[str, Any]]:
    """Unpacks a pre-allocated 2D NumPy trade ledger into Python dict records for tearsheet analysis."""
    records = []
    count = min(trade_count, trade_ledger.shape[0])
    for i in range(count):
        row = trade_ledger[i]
        ts_idx = int(row[0])
        asset_idx = int(row[1])
        act_code = float(row[2])

        ts_str = str(timestamps[ts_idx]) if 0 <= ts_idx < len(timestamps) else "N/A"
        sym_str = symbols[asset_idx] if 0 <= asset_idx < len(symbols) else "UNKNOWN"
        act_str = ACTION_CODE_MAP.get(act_code, "UNKNOWN")

        records.append({
            'Date': ts_str,
            'Symbol': sym_str,
            'Action': act_str,
            'Fill_Price': round(float(row[3]), 5),
            'Units': round(float(row[4]), 8),
            'Position_Units': round(float(row[5]), 8),
            'Realized_PnL': round(float(row[6]), 2),
            'Portfolio_Cash': round(float(row[7]), 2)
        })
    return records


# ==============================================================================
# HIGH-LEVEL PYTHON BROKER CLASSES (MT5 & BACKWARD COMPLIANT)
# ==============================================================================

class BaseBroker(ExecutionHandler):
    """
    The Single Source of Mathematical Truth (V3.1 Bidirectional Engine).
    Manages exact M2M Equity calculations, signed-unit inventory, portfolio margin capacity,
    and side-aware realized/unrealized accounting for Long, Short, and Flat states.
    """
    def __init__(self, initial_capital: float = 100000.0, dynamic_friction_bps: int = 10, leverage: float = 1.0):
        self.capital = float(initial_capital)
        self.cash = float(initial_capital)
        self.leverage = max(1.0, float(leverage))
        self.friction_rate = float(dynamic_friction_bps) / 10000.0
        # Position Schema: {Symbol: {'units': float, 'sim_entry_price': float, 'margin_reserved': float}}
        self.positions: Dict[str, Dict[str, float]] = {}
        self.trade_ledger: List[Dict[str, Any]] = []
        self.verbose: bool = True

    def get_current_equity(self, current_prices: Dict[str, float]) -> float:
        """
        Calculates universal real-time portfolio valuation across all signed holdings:
        Equity = Cash + Sum(Margin_Reserved_i) + Sum(sgn(units_i) * (Price_i - Entry_i) * |units_i|)
        """
        total_equity = self.cash
        for symbol, pos in self.positions.items():
            units = pos.get('units', 0.0)
            margin_reserved = pos.get('margin_reserved', 0.0)
            total_equity += margin_reserved

            if abs(units) > 1e-8 and symbol in current_prices:
                price = current_prices[symbol]
                if not np.isnan(price) and price > 0.0:
                    entry_price = pos.get('sim_entry_price', 0.0)
                    if units > 0.0:
                        unrealized_pnl = (price - entry_price) * units
                    else:
                        unrealized_pnl = (entry_price - price) * abs(units)
                    total_equity += unrealized_pnl
        return float(total_equity)

    def get_portfolio_equity(self, current_prices: Dict[str, float]) -> float:
        """Standardized interface alias for real-time portfolio equity."""
        return self.get_current_equity(current_prices)

    def get_portfolio_equity_array(self, positions_matrix: np.ndarray, prices_array: np.ndarray) -> float:
        """Zero-overhead JIT calculation dispatch."""
        return _numba_calc_m2m_equity(self.cash, positions_matrix, prices_array)

    def execute_order(self, symbol: str, signal: int, price: float, target_units: float, is_liquid: bool = True, date: str = ""):
        """Concrete default execution implementation satisfying ExecutionHandler abstract interface."""
        return self._process_simulation_math(symbol, signal, price, target_units, is_liquid, date)

    def _calc_intended_trade(self, symbol: str, signal: int, price: float, target_units: float, is_liquid: bool) -> Optional[Dict[str, Any]]:
        """
        Pure computation pass — reads state without mutation.
        Resolves signed target units against current positions and checks portfolio margin capacity.
        """
        if symbol not in self.positions:
            self.positions[symbol] = {'units': 0.0, 'sim_entry_price': 0.0, 'margin_reserved': 0.0}

        if not is_liquid or price <= 0.0 or np.isnan(price):
            return None

        current_units = self.positions[symbol]['units']
        desired_target = float(target_units)

        delta_units = desired_target - current_units
        if abs(delta_units) < 1e-8:
            return None

        if delta_units > 0.0:
            action = 'buy'
            theoretical_fill_price = price * (1.0 + self.friction_rate)
        else:
            action = 'sell'
            theoretical_fill_price = price * (1.0 - self.friction_rate)

        is_flip = (current_units > 0.0 and desired_target < 0.0) or (current_units < 0.0 and desired_target > 0.0)
        is_opening = abs(current_units) < 1e-8
        is_scaling_up = (current_units > 0.0 and delta_units > 0.0) or (current_units < 0.0 and delta_units < 0.0)

        if is_opening or is_scaling_up or is_flip:
            total_margin_reserved = sum(p.get('margin_reserved', 0.0) for p in self.positions.values())
            account_balance = self.cash + total_margin_reserved
            other_margin_locked = total_margin_reserved - self.positions[symbol]['margin_reserved']

            asset_unrealized_pnl = 0.0
            if abs(current_units) > 1e-8:
                entry_p = self.positions[symbol]['sim_entry_price']
                if current_units > 0.0:
                    asset_unrealized_pnl = (theoretical_fill_price - entry_p) * current_units
                else:
                    asset_unrealized_pnl = (entry_p - theoretical_fill_price) * abs(current_units)

            available_equity_for_asset = (account_balance - other_margin_locked) + asset_unrealized_pnl
            max_allowed_margin = max(0.0, available_equity_for_asset)
            max_allowable_notional = max_allowed_margin * self.leverage

            target_notional = abs(desired_target) * theoretical_fill_price

            if target_notional > max_allowable_notional:
                if max_allowable_notional > 0.0:
                    max_allowable_units = max_allowable_notional / theoretical_fill_price
                    desired_target = math.copysign(max_allowable_units, desired_target)
                    delta_units = desired_target - current_units
                else:
                    if is_opening or is_scaling_up:
                        return None
                    elif is_flip:
                        desired_target = 0.0
                        delta_units = -current_units

        if abs(delta_units) < 1e-8:
            return None

        return {
            'action': action,
            'symbol': symbol,
            'delta_units': delta_units,
            'target_units': desired_target,
            'current_units': current_units,
            'theoretical_fill_price': theoretical_fill_price,
            'is_flip': is_flip
        }

    def _commit_trade(self, symbol: str, action: str, actual_fill_price: float, delta_units: float, date: str) -> Optional[Dict[str, Any]]:
        """
        Atomic position transitions: Opening, Adding, Closing, and Two-Step Flipping.
        Mutates self.cash, self.positions, and self.trade_ledger.
        """
        if symbol not in self.positions:
            self.positions[symbol] = {'units': 0.0, 'sim_entry_price': 0.0, 'margin_reserved': 0.0}

        pos = self.positions[symbol]
        current_units = pos['units']
        target_units = current_units + delta_units

        # Case 1: Position Flip (Two-Step Atomic Execution)
        if (current_units > 0.0 and target_units < 0.0) or (current_units < 0.0 and target_units > 0.0):
            close_delta = -current_units
            close_action = 'sell' if current_units > 0.0 else 'buy'
            self._commit_trade(symbol, close_action, actual_fill_price, close_delta, date)

            open_delta = target_units
            open_action = 'buy' if target_units > 0.0 else 'sell'
            return self._commit_trade(symbol, open_action, actual_fill_price, open_delta, date)

        # Case 2: Opening from Flat or Scaling Up
        is_opening = abs(current_units) < 1e-8
        is_scaling_up = (current_units > 0.0 and delta_units > 0.0) or (current_units < 0.0 and delta_units < 0.0)

        if is_opening or is_scaling_up:
            added_units = abs(delta_units)
            notional = added_units * actual_fill_price
            margin_required = notional / self.leverage

            if is_opening:
                new_entry_price = actual_fill_price
            else:
                total_units = abs(current_units) + added_units
                new_entry_price = ((abs(current_units) * pos['sim_entry_price']) + notional) / total_units

            pos['units'] = target_units
            pos['sim_entry_price'] = new_entry_price
            pos['margin_reserved'] += margin_required
            self.cash -= margin_required

            trade_action = 'BUY_TO_OPEN' if delta_units > 0.0 else 'SELL_TO_OPEN'
            self.trade_ledger.append({
                'Date': date, 'Symbol': symbol, 'Action': trade_action,
                'Fill_Price': round(actual_fill_price, 5), 'Units': round(delta_units, 8),
                'Position_Units': round(pos['units'], 8), 'Realized_PnL': 0.0,
                'Portfolio_Cash': round(self.cash, 2)
            })

            return {
                'action': trade_action, 'units': delta_units, 'position_units': pos['units'],
                'fill_price': actual_fill_price, 'margin_used': margin_required, 'realized_pnl': 0.0
            }

        # Case 3: Liquidating to Flat or Scaling Down
        is_liquidating = abs(target_units) < 1e-8
        is_scaling_down = (current_units > 0.0 and delta_units < 0.0) or (current_units < 0.0 and delta_units > 0.0)

        if is_liquidating or is_scaling_down:
            closed_units = abs(delta_units)
            prior_total_units = abs(current_units)
            entry_price = pos['sim_entry_price']

            prop_closed = closed_units / prior_total_units if prior_total_units > 0.0 else 1.0
            margin_to_release = pos['margin_reserved'] * prop_closed

            if current_units > 0.0:
                realized_pnl = (actual_fill_price - entry_price) * closed_units
                trade_action = 'SELL_TO_CLOSE' if is_liquidating else 'SELL_SCALE_DOWN'
            else:
                realized_pnl = (entry_price - actual_fill_price) * closed_units
                trade_action = 'BUY_TO_COVER' if is_liquidating else 'BUY_SCALE_DOWN'

            cash_returned = margin_to_release + realized_pnl
            self.cash += cash_returned

            pos['margin_reserved'] -= margin_to_release
            pos['units'] = target_units

            if is_liquidating:
                pos['units'] = 0.0
                pos['sim_entry_price'] = 0.0
                pos['margin_reserved'] = 0.0

            self.trade_ledger.append({
                'Date': date, 'Symbol': symbol, 'Action': trade_action,
                'Fill_Price': round(actual_fill_price, 5), 'Units': round(delta_units, 8),
                'Position_Units': round(pos['units'], 8), 'Realized_PnL': round(realized_pnl, 2),
                'Portfolio_Cash': round(self.cash, 2)
            })

            return {
                'action': trade_action, 'units': delta_units, 'position_units': pos['units'],
                'fill_price': actual_fill_price, 'cash_released': cash_returned, 'realized_pnl': realized_pnl
            }

        return None

    def _process_simulation_math(self, symbol: str, signal: int, price: float, target_units: float, is_liquid: bool, date: str) -> Optional[Dict[str, Any]]:
        """Backtest convenience method: evaluates intended differential and commits atomic simulation fill."""
        intended = self._calc_intended_trade(symbol, signal, price, target_units, is_liquid)
        if intended is None:
            if not is_liquid and self.verbose:
                print(f"[{date}] [{symbol}] ORDER REJECTED: Asset is Illiquid (Market Closed).")
            return None

        return self._commit_trade(
            symbol=intended['symbol'],
            action=intended['action'],
            actual_fill_price=intended['theoretical_fill_price'],
            delta_units=intended['delta_units'],
            date=date
        )


class CentralPortfolioBroker(BaseBroker):
    """
    Production Backtest Broker. Inherits mathematical truth and adds reporting telemetry.
    """
    def __init__(self, initial_capital: float = 100000.0, dynamic_friction_bps: int = 10, leverage: float = 1.0):
        super().__init__(initial_capital, dynamic_friction_bps, leverage)
        print(f"[BROKER] Central Portfolio Vault Online | Balance: ${self.capital:,.2f} | Friction: {dynamic_friction_bps} BPS | Leverage: 1:{int(self.leverage)}")

    def execute_order(self, symbol: str, signal: int, price: float, target_units: float, is_liquid: bool = True, date: str = ""):
        result = self._process_simulation_math(symbol, signal, price, target_units, is_liquid, date)
        if result and self.verbose:
            action = result['action']
            units = result['units']
            fill_p = result['fill_price']
            p_units = result['position_units']
            pnl = result.get('realized_pnl', 0.0)
            if pnl != 0.0:
                print(f"[{date}] [{symbol}] {action:<14} | Fill: ${fill_p:.5f} | Delta: {units:+.4f} | Pos: {p_units:.4f} | Realized PnL: ${pnl:+.2f} | Cash: ${self.cash:,.2f}")
            else:
                margin = result.get('margin_used', 0.0)
                print(f"[{date}] [{symbol}] {action:<14} | Fill: ${fill_p:.5f} | Delta: {units:+.4f} | Pos: {p_units:.4f} | Margin: ${margin:.2f} | Cash: ${self.cash:,.2f}")

    def export_trade_log(self, strategy_name: str = "Strategy"):
        if not self.trade_ledger:
            return
        os.makedirs("logs", exist_ok=True)
        filename = os.path.join("logs", f"portfolio_trade_log_{strategy_name}.csv")
        keys = ['Date', 'Symbol', 'Action', 'Fill_Price', 'Units', 'Position_Units', 'Realized_PnL', 'Portfolio_Cash']
        with open(filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            writer.writerows(self.trade_ledger)
        print(f"[SYSTEM] Centralized Portfolio Trade Log exported to {filename}")