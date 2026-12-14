"""
Module B: Core Multi-Asset Event-Driven Backtest Matrix Simulation Engine (V3.9 Bare-Metal JIT Core)
File Name: trading_engine.py
Role: Accelerated JIT Vector Simulation Loop with Universal Vectorized Strategy Dispatch,
      Dual-Clock (UTC & US Eastern) Real-Time Coordination, Pre-Warmed Indicator Buffer Decoupling,
      2D OHLC Structure-of-Arrays (SoA) Buffer Pipelines, Market Liquidity Weekend Gate,
      Early Session Close Intraday Auto-Flatten, Incremental Position-Preserving Margin Governance,
      Virtual Ring-Fencing, Dynamic Strategy Portfolio Construction, Institutional Mandate Risk Tier Governance,
      3-State Execution Circuit Breakers with Hysteresis, Clean State 1 Liquidations, and Upstream Sizing Scalers.
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Multi-Core Parameter Isolation, Strict Separation of Concerns
"""
import inspect
import math
import datetime
from typing import Dict, List, Any, Optional, Tuple
import pandas as pd
import numpy as np
from numba import njit

# Import central JIT strategy dispatcher and metadata resolvers
import strategy
from strategy import (evaluate_strategy_step, evaluate_strategy_step_levels,
                      resolve_strategy_meta, resolve_strategy_intraday_flag,
                      EXIT_SL, EXIT_TP, EXIT_TIME)
from data_handler import StatefulStreamResampler
from portfolio_allocator import (
    InverseVolatilityBudgeter, PortfolioGovernor, DifferentialResolver,
    HierarchicalClusterAllocator,
    _calculate_asset_volatility_jit, _compute_inverse_vol_weights_jit,
    _calculate_margin_scaling_jit, _apply_governor_scaling_jit,
    _apply_incremental_governor_scaling_jit,
    _jit_spc_allocate_master
)
from execution_handler import (
    _numba_calc_m2m_equity, _numba_commit_trade, _numba_liquidate_all, unpack_trade_ledger
)
from core_interfaces import PortfolioStrategy, Strategy


def _strategy_accepts_symbol(strategy_cls):
    """True when the strategy class __init__ accepts a `symbol` keyword (Step 6)."""
    try:
        return "symbol" in inspect.signature(strategy_cls.__init__).parameters
    except (TypeError, ValueError):
        return False


# ==============================================================================
# STAGE 3 (STEP 7) — LABELLED TRADE TRACKING (SECTIONS 3.5 / 3.6)
# ==============================================================================
# One labelled record per closed trade. Label codes match strategy.py:
#   1 = SL, 2 = TP, 3 = TIME_EXIT (EXIT_SL / EXIT_TP / EXIT_TIME).
# The label comes from the exit that fired first, as reported by the strategy's
# evaluate_jit at the decision bar. A forced close (mandate liquidation,
# early-close auto-flatten) with no strategy exit reason falls back to a
# price-vs-levels comparison, and to TIME_EXIT when neither level was crossed.
# labelled_log columns (16):
#   0 trade_id, 1 asset_idx, 2 direction (+1 long / -1 short),
#   3 entry_idx, 4 entry_price, 5 exit_idx, 6 exit_price,
#   7 stop_loss, 8 take_profit, 9 label_code, 10 realized_pnl, 11 duration_bars,
#   12 mae_r, 13 mfe_r, 14 mae_pnl, 15 mfe_pnl
#
# MAE/MFE (added 2026-12-14, Aman): intrabar excursion measured on M1 bar
# high/low. Window convention: from the entry bar (fill at its open, so its
# full range counts) through the last bar before the exit-fill bar, plus the
# exit fill price itself. Forced closes at a bar close (auto-flatten /
# mandate liquidation) include that bar's full range, since the position was
# open through it. Sign convention: MAE_R <= 0, MFE_R >= 0; currency columns
# carry the same sign. Excursion is measured from the ORIGINAL entry price
# and ORIGINAL units opened (scale-ups do not reset it; flips close one
# trade and open another). risk = |entry_price - stop_loss|; when there is
# no stop (stop_loss <= 0) risk is undefined and the R columns are 0.0 while
# the currency columns are still computed. Currency basis matches the
# kernel PnL exactly: excursion_points x units (point value is already
# inside the sized units). Entry fill includes friction; excursion is gross
# of exit friction. Pure measurement: no signal/fill/PnL path reads these.


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _labelled_fallback_label(direction, fill_price, stop_loss, take_profit):
    """Label a forced close by comparing the fill price with the stored levels."""
    if stop_loss <= 0.0 or take_profit <= 0.0:
        return EXIT_TIME
    if direction > 0.0:
        if fill_price <= stop_loss:
            return EXIT_SL
        if fill_price >= take_profit:
            return EXIT_TP
    else:
        if fill_price >= stop_loss:
            return EXIT_SL
        if fill_price <= take_profit:
            return EXIT_TP
    return EXIT_TIME


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _labelled_excursion(direction, exc_entry, stop_loss, units_open, min_price, max_price):
    """Signed MAE/MFE in R and currency from the tracked intrabar extremes.

    Returns (mae_r, mfe_r, mae_pnl, mfe_pnl) with mae <= 0 <= mfe. R is 0.0
    when there is no stop (risk undefined); currency is always computed on
    the kernel PnL basis (excursion_points x units opened)."""
    if direction > 0.0:
        mae_pts = min_price - exc_entry
        mfe_pts = max_price - exc_entry
    else:
        mae_pts = -(max_price - exc_entry)
        mfe_pts = exc_entry - min_price
    if mae_pts > 0.0:
        mae_pts = 0.0
    if mfe_pts < 0.0:
        mfe_pts = 0.0
    mae_r = 0.0
    mfe_r = 0.0
    if stop_loss > 0.0:
        risk = abs(exc_entry - stop_loss)
        if risk > 0.0:
            mae_r = mae_pts / risk
            mfe_r = mfe_pts / risk
    return mae_r, mfe_r, mae_pts * units_open, mfe_pts * units_open


def _labelled_excursion_py(direction, exc_entry, stop_loss, units_open, min_price, max_price):
    """Python twin of _labelled_excursion for the fallback loop (same
    definitions; direction is "LONG"/"SHORT" here)."""
    if direction == "LONG":
        mae_pts = min_price - exc_entry
        mfe_pts = max_price - exc_entry
    else:
        mae_pts = -(max_price - exc_entry)
        mfe_pts = exc_entry - min_price
    mae_pts = min(mae_pts, 0.0)
    mfe_pts = max(mfe_pts, 0.0)
    mae_r = 0.0
    mfe_r = 0.0
    if stop_loss > 0.0:
        risk = abs(exc_entry - stop_loss)
        if risk > 0.0:
            mae_r = mae_pts / risk
            mfe_r = mfe_pts / risk
    return mae_r, mfe_r, mae_pts * units_open, mfe_pts * units_open


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _labelled_emit_row(labelled_log, labelled_counter, trade_id, asset_idx,
                       direction, entry_idx, entry_price, exit_idx, exit_price,
                       stop_loss, take_profit, label_code, realized_pnl,
                       mae_r, mfe_r, mae_pnl, mfe_pnl):
    idx = labelled_counter[0]
    if idx < labelled_log.shape[0]:
        labelled_log[idx, 0] = float(trade_id)
        labelled_log[idx, 1] = float(asset_idx)
        labelled_log[idx, 2] = float(direction)
        labelled_log[idx, 3] = float(entry_idx)
        labelled_log[idx, 4] = float(entry_price)
        labelled_log[idx, 5] = float(exit_idx)
        labelled_log[idx, 6] = float(exit_price)
        labelled_log[idx, 7] = float(stop_loss)
        labelled_log[idx, 8] = float(take_profit)
        labelled_log[idx, 9] = float(label_code)
        labelled_log[idx, 10] = float(realized_pnl)
        labelled_log[idx, 11] = float(exit_idx - entry_idx)
        labelled_log[idx, 12] = float(mae_r)
        labelled_log[idx, 13] = float(mfe_r)
        labelled_log[idx, 14] = float(mae_pnl)
        labelled_log[idx, 15] = float(mfe_pnl)
        labelled_counter[0] = idx + 1


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _labelled_close_position(a, fill_price, pnl, bar_idx,
                             pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                             pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                             labelled_log, labelled_counter):
    """Emit the labelled row for a tracked open position that just closed."""
    if pos_trade_id[a] == 0:
        return
    if pos_exit_reason[a] != 0:
        label_code = pos_exit_reason[a]
    else:
        label_code = _labelled_fallback_label(float(pos_direction[a]), fill_price,
                                              pos_sl[a], pos_tp[a])
    # MAE/MFE window ends at the exit fill: fold the fill price itself into
    # the tracked extremes (the exit-fill bar's range is not counted).
    min_price = pos_min_price[a]
    max_price = pos_max_price[a]
    if fill_price > 0.0 and not np.isnan(fill_price):
        if fill_price < min_price:
            min_price = fill_price
        if fill_price > max_price:
            max_price = fill_price
    mae_r, mfe_r, mae_pnl, mfe_pnl = _labelled_excursion(
        float(pos_direction[a]), pos_exc_entry[a], pos_sl[a], pos_units_open[a],
        min_price, max_price)
    _labelled_emit_row(labelled_log, labelled_counter, pos_trade_id[a], a,
                       float(pos_direction[a]), pos_entry_idx[a], pos_entry_price[a],
                       bar_idx, fill_price, pos_sl[a], pos_tp[a], label_code,
                       pos_partial_pnl[a] + pnl,
                       mae_r, mfe_r, mae_pnl, mfe_pnl)
    pos_trade_id[a] = 0
    pos_direction[a] = 0
    pos_entry_idx[a] = -1
    pos_entry_price[a] = 0.0
    pos_sl[a] = 0.0
    pos_tp[a] = 0.0
    pos_exit_reason[a] = 0
    pos_partial_pnl[a] = 0.0
    pos_min_price[a] = 0.0
    pos_max_price[a] = 0.0
    pos_exc_entry[a] = 0.0
    pos_units_open[a] = 0.0


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _labelled_open_position(a, new_units, entry_price, bar_idx, pend_sl, pend_tp,
                            pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                            pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open, next_trade_id):
    """Assign a Trade_ID and store the entry levels for a newly opened position."""
    tid = next_trade_id[0]
    next_trade_id[0] = tid + 1
    pos_trade_id[a] = tid
    pos_direction[a] = 1 if new_units > 0.0 else -1
    pos_entry_idx[a] = bar_idx
    pos_entry_price[a] = entry_price
    pos_sl[a] = pend_sl[a]
    pos_tp[a] = pend_tp[a]
    pos_exit_reason[a] = 0
    pos_partial_pnl[a] = 0.0
    # MAE/MFE tracking starts at the entry fill; the entry bar's high/low
    # are folded in by the kernel loop later in the same bar.
    pos_min_price[a] = entry_price
    pos_max_price[a] = entry_price
    pos_exc_entry[a] = entry_price
    pos_units_open[a] = abs(new_units)


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _labelled_track_fill(a, prev_units, new_units, fill_price, entry_price_after, pnl, bar_idx,
                         pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                         pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                         pend_sl, pend_tp, labelled_log, labelled_counter, next_trade_id):
    """Reconcile one _numba_commit_trade fill with the labelled-trade state."""
    if abs(prev_units) < 1e-8 and abs(new_units) > 1e-8:
        _labelled_open_position(a, new_units, entry_price_after, bar_idx, pend_sl, pend_tp,
                                pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                                pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open, next_trade_id)
    elif abs(prev_units) > 1e-8 and abs(new_units) < 1e-8:
        _labelled_close_position(a, fill_price, pnl, bar_idx,
                                 pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                                 pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                                 labelled_log, labelled_counter)
    elif abs(prev_units) > 1e-8 and abs(new_units) > 1e-8:
        if (prev_units > 0.0 and new_units < 0.0) or (prev_units < 0.0 and new_units > 0.0):
            # Flip: close leg first (pnl is the close leg's PnL), then open.
            _labelled_close_position(a, fill_price, pnl, bar_idx,
                                     pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                                     pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                                     labelled_log, labelled_counter)
            _labelled_open_position(a, new_units, entry_price_after, bar_idx, pend_sl, pend_tp,
                                    pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                                    pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open, next_trade_id)
        elif abs(new_units) < abs(prev_units):
            # Scale-down: accumulate the realised PnL of the closed portion.
            pos_partial_pnl[a] += pnl
        elif abs(new_units) > abs(prev_units):
            # Scale-up: entry price is the blended average from the fill.
            # MAE/MFE deliberately stay anchored to the original entry
            # price and original units (pos_exc_entry / pos_units_open).
            pos_entry_price[a] = entry_price_after


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _labelled_commit_fill(a, price, target_units, positions, cash_arr, leverage, friction_rate,
                          trade_ledger, trade_counter, bar_idx,
                          pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                          pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                          pend_sl, pend_tp, labelled_log, labelled_counter, next_trade_id):
    """One _numba_commit_trade fill reconciled with the labelled-trade state."""
    prev_u = positions[a, 0]
    tc_before = trade_counter[0]
    fill_pnl = _numba_commit_trade(a, price, target_units, positions, cash_arr, leverage,
                                   friction_rate, trade_ledger, trade_counter, bar_idx)
    fill_price = trade_ledger[tc_before, 3] if trade_counter[0] > tc_before else 0.0
    _labelled_track_fill(a, prev_u, positions[a, 0], fill_price, positions[a, 1],
                         fill_pnl, bar_idx,
                         pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                         pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                         pend_sl, pend_tp, labelled_log, labelled_counter, next_trade_id)
    return fill_pnl


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _labelled_liquidate_all(positions, prices, cash_arr, friction_rate,
                            trade_ledger, trade_counter, bar_idx,
                            pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                            pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                            pend_sl, pend_tp, labelled_log, labelled_counter, next_trade_id):
    """Mandate liquidation through the tracked fill path (leverage 1.0, as in
    _numba_liquidate_all, which is irrelevant for a pure close)."""
    n = positions.shape[0]
    for a in range(n):
        if abs(positions[a, 0]) > 1e-8:
            p = prices[a]
            if p > 0.0 and not np.isnan(p):
                _labelled_commit_fill(a, p, 0.0, positions, cash_arr, 1.0, friction_rate,
                                      trade_ledger, trade_counter, bar_idx,
                                      pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                                      pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                                      pend_sl, pend_tp, labelled_log, labelled_counter, next_trade_id)


# ==============================================================================
# COMPILED NUMBA JIT SIMULATION KERNELS (BARE-METAL C-SPEED EVENT LOOP)
# ==============================================================================

@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _fast_single_strategy_kernel(
    data_matrix: np.ndarray,
    utc_minutes: np.ndarray,
    utc_days: np.ndarray,
    et_minutes: np.ndarray,
    et_days: np.ndarray,
    london_minutes: np.ndarray,
    london_days: np.ndarray,
    asset_col_indices: np.ndarray,
    boundary_mask: np.ndarray,
    strat_type: int,
    strat_window: int,
    strat_params: np.ndarray,
    initial_cash: float,
    leverage: float,
    friction_rate: float,
    vol_floor: float,
    max_weight: float,
    warmup_idx: int,
    mandate_params: np.ndarray,
    out_strategy_eq: np.ndarray,
    out_mandate_state: np.ndarray,
    trade_ledger: np.ndarray,
    trade_counter: np.ndarray,
    labelled_log: np.ndarray,
    labelled_counter: np.ndarray,
    is_intraday: bool = True
):
    """
    High-speed JIT event loop for Single-Strategy evaluation with Institutional Mandate Governance.
    Employs 2D OHLC Structure-of-Arrays (SoA) memory buffers, tracks peak equity, evaluates active
    drawdowns against tier limits, applies clean State 1 emergency flat liquidations, enforces recovery hysteresis,
    feeds dual UTC/ET clocks, flushes partial boundary bars, auto-flattens intraday positions on early session
    closes (>= 30m illiquidity), and protects existing positions via incremental margin governance.
    """
    n_intervals = data_matrix.shape[0]
    num_assets = asset_col_indices.shape[0]

    positions = np.zeros((num_assets, 3), dtype=np.float64)
    cash_arr = np.array([initial_cash], dtype=np.float64)
    pending_orders = np.zeros(num_assets, dtype=np.float64)
    has_pending = np.zeros(num_assets, dtype=np.bool_)

    current_prices = np.zeros(num_assets, dtype=np.float64)
    vol_array = np.zeros(num_assets, dtype=np.float64)
    position_state_arr = np.zeros(num_assets, dtype=np.int64)
    inactive_mins = np.zeros(num_assets, dtype=np.int64)

    # Stage 3 (Step 7): labelled-trade tracking state, one entry per asset.
    pos_trade_id = np.zeros(num_assets, dtype=np.int64)
    pos_direction = np.zeros(num_assets, dtype=np.int64)
    pos_entry_idx = np.full(num_assets, -1, dtype=np.int64)
    pos_entry_price = np.zeros(num_assets, dtype=np.float64)
    pos_sl = np.zeros(num_assets, dtype=np.float64)
    pos_tp = np.zeros(num_assets, dtype=np.float64)
    pos_exit_reason = np.zeros(num_assets, dtype=np.int64)
    pos_partial_pnl = np.zeros(num_assets, dtype=np.float64)
    # MAE/MFE intrabar excursion state (see header convention).
    pos_min_price = np.zeros(num_assets, dtype=np.float64)
    pos_max_price = np.zeros(num_assets, dtype=np.float64)
    pos_exc_entry = np.zeros(num_assets, dtype=np.float64)
    pos_units_open = np.zeros(num_assets, dtype=np.float64)
    pend_sl = np.zeros(num_assets, dtype=np.float64)
    pend_tp = np.zeros(num_assets, dtype=np.float64)
    next_trade_id = np.array([1], dtype=np.int64)

    buf_size = 256 if strat_window < 256 else strat_window * 2

    # 2D OHLC Buffer: [num_assets, buf_size, 4] -> 0: Open, 1: High, 2: Low, 3: Close (Section 3.9, no volume)
    candle_buf = np.zeros((num_assets, buf_size, 4), dtype=np.float64)
    candle_counts = np.zeros(num_assets, dtype=np.int64)

    # Accumulator buffers for inter-boundary tick aggregation (Deterministic Sentinels)
    acc_open = np.full(num_assets, -1.0, dtype=np.float64)
    acc_high = np.full(num_assets, -1e18, dtype=np.float64)
    acc_low = np.full(num_assets, 1e18, dtype=np.float64)
    acc_close = np.zeros(num_assets, dtype=np.float64)

    # Institutional Mandate Parameters: [0: enabled, 1: scale_factor, 2: max_dd_limit, 3: warning_ratio, 4: target_vol, 5: recovery_ratio]
    mandate_enabled = (mandate_params[0] > 0.5)
    mandate_scale = mandate_params[1] if mandate_enabled else 1.0
    mandate_max_dd = mandate_params[2] if mandate_enabled else -1.0
    mandate_warning_ratio = mandate_params[3] if mandate_enabled else 0.70
    mandate_recovery_ratio = mandate_params[5] if len(mandate_params) > 5 else 0.50

    warning_threshold = mandate_max_dd * mandate_warning_ratio
    recovery_threshold = warning_threshold * (1.0 - mandate_recovery_ratio)

    peak_equity = initial_cash
    curr_mandate_state = 0
    is_frozen = False

    for i in range(n_intervals):
        is_active = (i >= warmup_idx)

        step_mins = 1
        if i > 0:
            diff_m = utc_minutes[i] - utc_minutes[i - 1]
            if diff_m <= 0:
                diff_m += 1440
            if diff_m < 1:
                diff_m = 1
            elif diff_m > 1440:
                diff_m = 1440
            step_mins = diff_m

        # 1. Fill pending orders at current bar Open price (strictly during active trading and when not frozen)
        if is_active and not is_frozen:
            for a in range(num_assets):
                if has_pending[a]:
                    open_col = asset_col_indices[a, 0]
                    close_col = asset_col_indices[a, 3]
                    open_val = -1.0
                    if open_col != -1:
                        open_val = data_matrix[i, open_col]
                    elif close_col != -1:
                        open_val = data_matrix[i, close_col]

                    if open_val > 0.0 and not np.isnan(open_val):
                        _labelled_commit_fill(
                            a, open_val, pending_orders[a],
                            positions, cash_arr, leverage, friction_rate,
                            trade_ledger, trade_counter, i,
                            pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                            pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                            pend_sl, pend_tp, labelled_log, labelled_counter, next_trade_id
                        )
                        has_pending[a] = False

        # 2. Extract current Close prices, Accumulate Liquid Ticks & Audit Early Session Closes
        for a in range(num_assets):
            open_col = asset_col_indices[a, 0]
            high_col = asset_col_indices[a, 1]
            low_col = asset_col_indices[a, 2]
            close_col = asset_col_indices[a, 3]
            liquid_col = asset_col_indices[a, 5]

            is_liquid = True
            if liquid_col != -1:
                is_liquid = (data_matrix[i, liquid_col] > 0.5)

            cp = data_matrix[i, close_col] if close_col != -1 else np.nan
            if not np.isnan(cp) and cp > 0.0:
                current_prices[a] = cp

                if is_liquid:
                    op = data_matrix[i, open_col] if open_col != -1 else cp
                    hp = data_matrix[i, high_col] if high_col != -1 else cp
                    lp = data_matrix[i, low_col] if low_col != -1 else cp

                    if acc_open[a] < 0.0 and not np.isnan(op) and op > 0.0:
                        acc_open[a] = op
                    if hp > acc_high[a]:
                        acc_high[a] = hp
                    if lp < acc_low[a]:
                        acc_low[a] = lp
                    acc_close[a] = cp

                # MAE/MFE: fold this bar's intrabar range into the open
                # trade's extremes. Runs after the pending-fill step, so
                # the entry bar counts in full; an exit filled at this
                # bar's open has already closed the trade, so the exit
                # bar's range is excluded (only its fill price counts,
                # folded in at close). Forced closes later in this bar
                # (auto-flatten / mandate) still see the full bar range.
                if pos_trade_id[a] != 0:
                    hp = data_matrix[i, high_col] if high_col != -1 else cp
                    lp = data_matrix[i, low_col] if low_col != -1 else cp
                    if not np.isnan(hp) and hp > 0.0 and hp > pos_max_price[a]:
                        pos_max_price[a] = hp
                    if not np.isnan(lp) and lp > 0.0 and lp < pos_min_price[a]:
                        pos_min_price[a] = lp

            if is_liquid:
                inactive_mins[a] = 0
            else:
                inactive_mins[a] += step_mins

            # Early Session / Holiday Close Auto-Flatten for Intraday Strategies (>= 30m illiquidity)
            if is_active and not is_frozen and is_intraday and inactive_mins[a] >= 30:
                if abs(positions[a, 0]) > 1e-8 or (has_pending[a] and abs(pending_orders[a]) > 1e-8):
                    if abs(positions[a, 0]) > 1e-8 and current_prices[a] > 0.0 and not np.isnan(current_prices[a]):
                        _labelled_commit_fill(
                            a, current_prices[a], 0.0,
                            positions, cash_arr, leverage, friction_rate,
                            trade_ledger, trade_counter, i,
                            pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                            pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                            pend_sl, pend_tp, labelled_log, labelled_counter, next_trade_id
                        )
                    has_pending[a] = False
                    pending_orders[a] = 0.0
                    position_state_arr[a] = (position_state_arr[a] // 10) * 10 + 2

        curr_eq = _numba_calc_m2m_equity(cash_arr[0], positions, current_prices)
        if is_active:
            out_strategy_eq[i] = curr_eq

            # Institutional Mandate Governance Audit
            if mandate_enabled:
                if curr_eq > peak_equity:
                    peak_equity = curr_eq
                current_dd = (curr_eq - peak_equity) / peak_equity if peak_equity > 0.0 else 0.0

                if is_frozen or current_dd <= mandate_max_dd:
                    curr_mandate_state = 2
                    if not is_frozen:
                        is_frozen = True
                        _labelled_liquidate_all(positions, current_prices, cash_arr, friction_rate,
                                                trade_ledger, trade_counter, i,
                                                pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                                                pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                                                pend_sl, pend_tp, labelled_log, labelled_counter, next_trade_id)
                        has_pending[:] = False
                        pending_orders[:] = 0.0
                elif curr_mandate_state == 0 and current_dd <= warning_threshold:
                    curr_mandate_state = 1
                    _labelled_liquidate_all(positions, current_prices, cash_arr, friction_rate,
                                            trade_ledger, trade_counter, i,
                                            pos_trade_id, pos_direction, pos_entry_idx, pos_entry_price,
                                            pos_sl, pos_tp, pos_exit_reason, pos_partial_pnl,
                             pos_min_price, pos_max_price, pos_exc_entry, pos_units_open,
                                            pend_sl, pend_tp, labelled_log, labelled_counter, next_trade_id)
                    has_pending[:] = False
                    pending_orders[:] = 0.0
                elif curr_mandate_state == 1 and current_dd >= recovery_threshold:
                    curr_mandate_state = 0

                out_mandate_state[i] = curr_mandate_state
            else:
                out_mandate_state[i] = 0

        # 3. Strategy Buffer Update & Trade Evaluation
        if boundary_mask[i]:
            for a in range(num_assets):
                # Flush any accumulated candle on timeframe boundary even if exact boundary minute is illiquid
                if acc_open[a] > 0.0:
                    atr_col = asset_col_indices[a, 4]
                    atr_val = data_matrix[i, atr_col] if atr_col != -1 else 0.0

                    c_idx = candle_counts[a] % buf_size
                    candle_buf[a, c_idx, 0] = acc_open[a]
                    candle_buf[a, c_idx, 1] = acc_high[a]
                    candle_buf[a, c_idx, 2] = acc_low[a]
                    candle_buf[a, c_idx, 3] = acc_close[a]
                    candle_counts[a] += 1
                    vol_array[a] = _calculate_asset_volatility_jit(acc_close[a], atr_val, vol_floor)

                    # Reset accumulator for asset a
                    acc_open[a] = -1.0
                    acc_high[a] = -1e18
                    acc_low[a] = 1e18
                    acc_close[a] = 0.0

            if is_active and not is_frozen and curr_eq > 0.0:
                weights = _compute_inverse_vol_weights_jit(vol_array, vol_floor, max_weight)
                mandate_multiplier = 0.50 if (mandate_enabled and curr_mandate_state == 1) else 1.0
                effective_cap = curr_eq * max(1.0, leverage) * mandate_scale * mandate_multiplier

                raw_targets = np.zeros(num_assets, dtype=np.float64)
                for a in range(num_assets):
                    liquid_col = asset_col_indices[a, 5]
                    is_liquid = True
                    if liquid_col != -1:
                        is_liquid = (data_matrix[i, liquid_col] > 0.5)

                    has_open_pos = abs(positions[a, 0]) > 1e-8

                    if (is_liquid or has_open_pos) and candle_counts[a] >= strat_window:
                        ohlc_w = np.empty((strat_window, 4), dtype=np.float64)
                        for k in range(strat_window):
                            pos_k = (candle_counts[a] - strat_window + k) % buf_size
                            ohlc_w[k, 0] = candle_buf[a, pos_k, 0]
                            ohlc_w[k, 1] = candle_buf[a, pos_k, 1]
                            ohlc_w[k, 2] = candle_buf[a, pos_k, 2]
                            ohlc_w[k, 3] = candle_buf[a, pos_k, 3]

                        allocated_b = weights[a] * effective_cap
                        close_p = current_prices[a]
                        curr_u = positions[a, 0]
                        minute_utc = utc_minutes[i]
                        day_utc = utc_days[i]
                        minute_et = et_minutes[i]
                        day_et = et_days[i]
                        minute_lon = london_minutes[i]
                        day_lon = london_days[i]

                        new_state, target_u, exit_reason, eval_sl, eval_tp = evaluate_strategy_step_levels(
                            strat_type, close_p, ohlc_w, position_state_arr[a], curr_u,
                            allocated_b, strat_params, minute_utc, day_utc, minute_et, day_et,
                            minute_lon, day_lon
                        )

                        # Stage 3 (Step 7): capture the levels set at entry and
                        # the exit reason for the labelled trade log.
                        if abs(target_u) > 1e-8 and abs(curr_u) < 1e-8:
                            pend_sl[a] = eval_sl
                            pend_tp[a] = eval_tp
                        elif abs(target_u) < 1e-8 and abs(curr_u) > 1e-8:
                            if exit_reason != 0:
                                pos_exit_reason[a] = exit_reason
                        elif abs(target_u) > 1e-8 and abs(curr_u) > 1e-8 and (target_u * curr_u) < 0.0:
                            if exit_reason != 0:
                                pos_exit_reason[a] = exit_reason
                            pend_sl[a] = eval_sl
                            pend_tp[a] = eval_tp

                        # When illiquid with an open position, allow reductions/exits (e.g., time-stops) but block new entries/scale-ups
                        if not is_liquid and has_open_pos:
                            if abs(target_u) > abs(curr_u):
                                target_u = curr_u

                        position_state_arr[a] = new_state
                        raw_targets[a] = target_u
                    else:
                        raw_targets[a] = positions[a, 0]

                raw_targets = _apply_incremental_governor_scaling_jit(
                    raw_targets, positions[:, 0], current_prices, curr_eq, leverage
                )

                for a in range(num_assets):
                    diff = abs(raw_targets[a] - positions[a, 0])
                    if diff > 1e-6:
                        pending_orders[a] = raw_targets[a]
                        has_pending[a] = True
                    else:
                        has_pending[a] = False


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _fast_multi_strategy_kernel(
    data_matrix: np.ndarray,
    utc_minutes: np.ndarray,
    utc_days: np.ndarray,
    et_minutes: np.ndarray,
    et_days: np.ndarray,
    asset_col_indices: np.ndarray,
    strat_boundary_masks: np.ndarray,
    rebalance_mask: np.ndarray,
    is_day_boundary: np.ndarray,
    strat_types: np.ndarray,
    strat_allocations: np.ndarray,
    strat_windows: np.ndarray,
    strat_params_matrix: np.ndarray,
    strat_asset_masks: np.ndarray,
    initial_cash: float,
    leverage: float,
    friction_rate: float,
    vol_floor: float,
    max_weight: float,
    warmup_idx: int,
    spc_enabled: bool,
    spc_warmup_idx: int,
    spc_lookback_days: int,
    spc_decay_factor: float,
    spc_distance_cut: float,
    spc_target_annual_vol: float,
    spc_max_portfolio_leverage: float,
    spc_drift_threshold: float,
    spc_vol_spike_delever_pct: float,
    spc_margin_cap_pct: float,
    spc_dust_threshold_usd: float,
    mandate_params: np.ndarray,
    out_strategy_eq: np.ndarray,
    out_per_strat_eq: np.ndarray,
    out_per_strat_nav: np.ndarray,
    out_mandate_state: np.ndarray,
    trade_ledger: np.ndarray,
    trade_counter: np.ndarray,
    strat_intraday_flags: Optional[np.ndarray] = None
):
    """
    Bare-Metal Compiled High-Speed JIT Multi-Strategy Kernel (V3.9).
    Employs 2D OHLC Structure-of-Arrays (SoA) memory buffers, decouples multi-strategy indicator warmups,
    coordinates simultaneous dual UTC/ET clocks, flushes partial boundary bars, auto-flattens intraday
    strategies on early session closes (>= 30m illiquidity), protects existing positions via incremental
    margin governance, enforces institutional mandate exposure scaling with clean State 1 flat liquidations,
    and executes 3-state circuit breakers with recovery hysteresis across all strategies.
    """
    n_intervals = data_matrix.shape[0]
    num_assets = asset_col_indices.shape[0]
    num_strats = strat_types.shape[0]

    positions = np.zeros((num_assets, 3), dtype=np.float64)
    cash_arr = np.array([initial_cash], dtype=np.float64)

    virtual_positions = np.zeros((num_strats, num_assets, 3), dtype=np.float64)
    virtual_cash = np.empty(num_strats, dtype=np.float64)
    for s in range(num_strats):
        virtual_cash[s] = initial_cash * strat_allocations[s]

    virtual_targets = np.zeros((num_strats, num_assets), dtype=np.float64)
    pending_physical_orders = np.zeros(num_assets, dtype=np.float64)
    has_pending_phys = np.zeros(num_assets, dtype=np.bool_)

    current_open_prices = np.zeros(num_assets, dtype=np.float64)
    current_close_prices = np.zeros(num_assets, dtype=np.float64)
    position_state_matrix = np.zeros((num_strats, num_assets), dtype=np.int64)
    inactive_mins = np.zeros(num_assets, dtype=np.int64)

    intraday_flags = np.zeros(num_strats, dtype=np.bool_)
    if strat_intraday_flags is not None:
        for s in range(num_strats):
            if s < strat_intraday_flags.shape[0]:
                intraday_flags[s] = strat_intraday_flags[s]

    max_win = 1
    for s in range(num_strats):
        if strat_windows[s] > max_win:
            max_win = strat_windows[s]
    buf_size = 256 if max_win < 256 else max_win * 2

    # 2D OHLC Buffer: [num_strats, num_assets, buf_size, 4] -> 0: Open, 1: High, 2: Low, 3: Close (Section 3.9, no volume)
    candle_buf = np.zeros((num_strats, num_assets, buf_size, 4), dtype=np.float64)
    candle_counts = np.zeros((num_strats, num_assets), dtype=np.int64)

    # Accumulators per strategy and asset (Deterministic Sentinels)
    acc_open = np.full((num_strats, num_assets), -1.0, dtype=np.float64)
    acc_high = np.full((num_strats, num_assets), -1e18, dtype=np.float64)
    acc_low = np.full((num_strats, num_assets), 1e18, dtype=np.float64)
    acc_close = np.zeros((num_strats, num_assets), dtype=np.float64)

    strat_active_budgets = np.zeros(num_strats, dtype=np.float64)
    for s in range(num_strats):
        strat_active_budgets[s] = initial_cash * strat_allocations[s]

    max_daily_obs = 3000
    daily_returns_buffer = np.zeros((max_daily_obs, num_strats), dtype=np.float64)
    daily_obs_count = 0
    prev_day_strat_equities = np.zeros(num_strats, dtype=np.float64)
    for s in range(num_strats):
        prev_day_strat_equities[s] = virtual_cash[s]

    strat_nav_arr = np.ones(num_strats, dtype=np.float64)
    prev_step_strat_equities = np.zeros(num_strats, dtype=np.float64)
    for s in range(num_strats):
        prev_step_strat_equities[s] = virtual_cash[s]

    spc_cooling_buf = np.zeros(10, dtype=np.float64)
    spc_cooling_cnt = 0
    spc_prev_basket_vol = 0.0

    out_budgets = np.zeros(num_strats, dtype=np.float64)
    out_weights = np.zeros(num_strats, dtype=np.float64)
    out_labels = np.zeros(num_strats, dtype=np.int64)

    # Institutional Mandate Parameters: [0: enabled, 1: scale_factor, 2: max_dd_limit, 3: warning_ratio, 4: target_vol, 5: recovery_ratio]
    mandate_enabled = (mandate_params[0] > 0.5)
    mandate_scale = mandate_params[1] if mandate_enabled else 1.0
    mandate_max_dd = mandate_params[2] if mandate_enabled else -1.0
    mandate_warning_ratio = mandate_params[3] if mandate_enabled else 0.70
    mandate_target_vol = mandate_params[4] if (mandate_enabled and mandate_params[4] > 0.0) else spc_target_annual_vol
    mandate_recovery_ratio = mandate_params[5] if len(mandate_params) > 5 else 0.50

    warning_threshold = mandate_max_dd * mandate_warning_ratio
    recovery_threshold = warning_threshold * (1.0 - mandate_recovery_ratio)

    peak_equity = initial_cash
    curr_mandate_state = 0
    is_frozen = False

    for i in range(n_intervals):
        is_active = (i >= warmup_idx)
        is_spc_virtual_warmup = spc_enabled and (i < spc_warmup_idx)

        step_mins = 1
        if i > 0:
            diff_m = utc_minutes[i] - utc_minutes[i - 1]
            if diff_m <= 0:
                diff_m += 1440
            if diff_m < 1:
                diff_m = 1
            elif diff_m > 1440:
                diff_m = 1440
            step_mins = diff_m

        # Extract current Open and Close prices across active universe & accumulate liquid ticks
        for a in range(num_assets):
            open_col = asset_col_indices[a, 0]
            high_col = asset_col_indices[a, 1]
            low_col = asset_col_indices[a, 2]
            close_col = asset_col_indices[a, 3]
            liquid_col = asset_col_indices[a, 5]

            is_liquid = True
            if liquid_col != -1:
                is_liquid = (data_matrix[i, liquid_col] > 0.5)

            op = data_matrix[i, open_col] if open_col != -1 else np.nan
            cp = data_matrix[i, close_col] if close_col != -1 else np.nan
            hp = data_matrix[i, high_col] if high_col != -1 else cp
            lp = data_matrix[i, low_col] if low_col != -1 else cp

            if not np.isnan(op) and op > 0.0:
                current_open_prices[a] = op
            elif not np.isnan(cp) and cp > 0.0:
                current_open_prices[a] = cp

            if not np.isnan(cp) and cp > 0.0:
                current_close_prices[a] = cp
                if is_liquid:
                    for s in range(num_strats):
                        if strat_asset_masks[s, a]:
                            if acc_open[s, a] < 0.0:
                                if not np.isnan(op) and op > 0.0:
                                    acc_open[s, a] = op
                                else:
                                    acc_open[s, a] = cp
                            if hp > acc_high[s, a]:
                                acc_high[s, a] = hp
                            if lp < acc_low[s, a]:
                                acc_low[s, a] = lp
                            acc_close[s, a] = cp

            if is_liquid:
                inactive_mins[a] = 0
            else:
                inactive_mins[a] += step_mins

            # Early Session / Holiday Close Auto-Flatten for Intraday Strategies (>= 30m illiquidity)
            if (is_active or is_spc_virtual_warmup) and not is_frozen and inactive_mins[a] >= 30:
                any_intraday_flattened = False
                for s in range(num_strats):
                    if strat_asset_masks[s, a] and intraday_flags[s]:
                        if abs(virtual_positions[s, a, 0]) > 1e-8 or abs(virtual_targets[s, a]) > 1e-8:
                            if abs(virtual_positions[s, a, 0]) > 1e-8 and current_close_prices[a] > 0.0 and not np.isnan(current_close_prices[a]):
                                v_cash_arr = np.array([virtual_cash[s]], dtype=np.float64)
                                v_dummy_ledger = np.zeros((1, 8), dtype=np.float64)
                                v_dummy_counter = np.zeros(1, dtype=np.int64)
                                _numba_commit_trade(
                                    a, current_close_prices[a], 0.0,
                                    virtual_positions[s], v_cash_arr, leverage, friction_rate,
                                    v_dummy_ledger, v_dummy_counter, i
                                )
                                virtual_cash[s] = v_cash_arr[0]
                            virtual_targets[s, a] = 0.0
                            position_state_matrix[s, a] = (position_state_matrix[s, a] // 10) * 10 + 2
                            any_intraday_flattened = True

                if any_intraday_flattened and is_active and not is_spc_virtual_warmup:
                    net_a = 0.0
                    for s in range(num_strats):
                        if strat_asset_masks[s, a]:
                            net_a += virtual_targets[s, a]
                    if abs(net_a - positions[a, 0]) > 1e-8 and current_close_prices[a] > 0.0 and not np.isnan(current_close_prices[a]):
                        _numba_commit_trade(
                            a, current_close_prices[a], net_a,
                            positions, cash_arr, leverage, friction_rate,
                            trade_ledger, trade_counter, i
                        )
                    has_pending_phys[a] = False
                    pending_physical_orders[a] = 0.0

        # Stage 0: Unitized NAV & Macro Rebalance Pass
        for s in range(num_strats):
            m2m_s = _numba_calc_m2m_equity(virtual_cash[s], virtual_positions[s], current_close_prices)
            p_step = prev_step_strat_equities[s]
            if p_step > 0.0:
                pure_trading_ret = (m2m_s - p_step) / p_step
                strat_nav_arr[s] *= (1.0 + pure_trading_ret)
            prev_step_strat_equities[s] = m2m_s

        if not spc_enabled:
            if rebalance_mask[i] and is_active and not is_frozen:
                _numba_liquidate_all(positions, current_open_prices, cash_arr, friction_rate, trade_ledger, trade_counter, i)

                for s in range(num_strats):
                    v_cash_slice = np.array([virtual_cash[s]], dtype=np.float64)
                    v_dummy_ledger = np.zeros((1, 8), dtype=np.float64)
                    v_dummy_counter = np.zeros(1, dtype=np.int64)
                    _numba_liquidate_all(virtual_positions[s], current_open_prices, v_cash_slice, friction_rate, v_dummy_ledger, v_dummy_counter, i)
                    virtual_cash[s] = cash_arr[0] * strat_allocations[s]
                    virtual_positions[s, :, :] = 0.0
                    position_state_matrix[s, :] = 0
                    virtual_targets[s, :] = 0.0
                    prev_step_strat_equities[s] = virtual_cash[s]

                has_pending_phys[:] = False
        else:
            if is_day_boundary[i] and (is_active or is_spc_virtual_warmup) and not is_frozen:
                current_strat_eqs = np.zeros(num_strats, dtype=np.float64)
                for s in range(num_strats):
                    eq_s = _numba_calc_m2m_equity(virtual_cash[s], virtual_positions[s], current_close_prices)
                    current_strat_eqs[s] = eq_s

                    if daily_obs_count < max_daily_obs:
                        p_eq = prev_day_strat_equities[s]
                        ret_s = (eq_s - p_eq) / p_eq if p_eq > 0.0 else 0.0
                        daily_returns_buffer[daily_obs_count, s] = ret_s

                    prev_day_strat_equities[s] = eq_s

                daily_obs_count += 1

                if daily_obs_count >= 2:
                    eff_lookback = min(daily_obs_count, spc_lookback_days)
                    ret_matrix_slice = daily_returns_buffer[daily_obs_count - eff_lookback:daily_obs_count, :]

                    current_strat_exposures = np.zeros(num_strats, dtype=np.float64)
                    for s in range(num_strats):
                        exp_s = 0.0
                        for a in range(num_assets):
                            u = abs(virtual_positions[s, a, 0])
                            p = current_close_prices[a]
                            if p <= 0.0 or np.isnan(p):
                                p = virtual_positions[s, a, 1]
                            exp_s += u * p
                        current_strat_exposures[s] = exp_s

                    port_eq_now = _numba_calc_m2m_equity(cash_arr[0], positions, current_close_prices)
                    if port_eq_now <= 0.0:
                        port_eq_now = cash_arr[0]

                    effective_spc_equity = port_eq_now * mandate_scale

                    rebal_trig, lev_m, b_vol, eff_vol = _jit_spc_allocate_master(
                        returns_matrix=ret_matrix_slice,
                        decay_factor=spc_decay_factor,
                        distance_cut=spc_distance_cut,
                        target_annual_vol=mandate_target_vol,
                        max_portfolio_leverage=spc_max_portfolio_leverage,
                        drift_threshold=spc_drift_threshold,
                        vol_spike_threshold=spc_vol_spike_delever_pct,
                        periods_per_year=252.0,
                        account_equity=effective_spc_equity,
                        current_exposures=current_strat_exposures,
                        cooling_buffer=spc_cooling_buf,
                        cooling_count=spc_cooling_cnt,
                        prev_basket_vol=spc_prev_basket_vol,
                        out_target_budgets=out_budgets,
                        out_unscaled_weights=out_weights,
                        out_cluster_labels=out_labels
                    )

                    if spc_cooling_cnt < 10:
                        spc_cooling_buf[spc_cooling_cnt] = b_vol
                        spc_cooling_cnt += 1
                    else:
                        for k in range(9):
                            spc_cooling_buf[k] = spc_cooling_buf[k + 1]
                        spc_cooling_buf[9] = b_vol

                    spc_prev_basket_vol = b_vol

                    if rebal_trig:
                        for s in range(num_strats):
                            strat_active_budgets[s] = out_budgets[s]

                            v_margin_reserved = 0.0
                            for a in range(num_assets):
                                v_margin_reserved += virtual_positions[s, a, 2]

                            nominal_cash_anchor = (effective_spc_equity * out_weights[s]) - v_margin_reserved
                            virtual_cash[s] = max(100.0, nominal_cash_anchor)
                            prev_step_strat_equities[s] = _numba_calc_m2m_equity(virtual_cash[s], virtual_positions[s], current_close_prices)

        # Step 1: Execute Pending Orders at Open Price
        for a in range(num_assets):
            open_p = current_open_prices[a]
            if open_p <= 0.0 or np.isnan(open_p):
                continue

            if has_pending_phys[a] and not is_spc_virtual_warmup and is_active and not is_frozen:
                _numba_commit_trade(
                    a, open_p, pending_physical_orders[a],
                    positions, cash_arr, leverage, friction_rate,
                    trade_ledger, trade_counter, i
                )
                has_pending_phys[a] = False

            if (is_active or is_spc_virtual_warmup) and not is_frozen:
                for s in range(num_strats):
                    if strat_asset_masks[s, a]:
                        v_diff = abs(virtual_targets[s, a] - virtual_positions[s, a, 0])
                        if v_diff > 1e-6:
                            v_cash_arr = np.array([virtual_cash[s]], dtype=np.float64)
                            v_dummy_ledger = np.zeros((1, 8), dtype=np.float64)
                            v_dummy_counter = np.zeros(1, dtype=np.int64)
                            _numba_commit_trade(
                                a, open_p, virtual_targets[s, a],
                                virtual_positions[s], v_cash_arr, leverage, friction_rate,
                                v_dummy_ledger, v_dummy_counter, i
                            )
                            virtual_cash[s] = v_cash_arr[0]

        # Step 2: Mark-To-Market Valuation & Mandate Governance State Audit
        curr_eq = _numba_calc_m2m_equity(cash_arr[0], positions, current_close_prices)
        if is_active:
            out_strategy_eq[i] = curr_eq
            for s in range(num_strats):
                out_per_strat_eq[s, i] = _numba_calc_m2m_equity(virtual_cash[s], virtual_positions[s], current_close_prices)
                out_per_strat_nav[s, i] = strat_nav_arr[s]

            if mandate_enabled:
                if curr_eq > peak_equity:
                    peak_equity = curr_eq
                current_dd = (curr_eq - peak_equity) / peak_equity if peak_equity > 0.0 else 0.0

                if is_frozen or current_dd <= mandate_max_dd:
                    curr_mandate_state = 2
                    if not is_frozen:
                        is_frozen = True
                        _numba_liquidate_all(positions, current_close_prices, cash_arr, friction_rate, trade_ledger, trade_counter, i)
                        has_pending_phys[:] = False
                        pending_physical_orders[:] = 0.0

                        for s in range(num_strats):
                            v_cash_slice = np.array([virtual_cash[s]], dtype=np.float64)
                            v_dummy_ledger = np.zeros((1, 8), dtype=np.float64)
                            v_dummy_counter = np.zeros(1, dtype=np.int64)
                            _numba_liquidate_all(virtual_positions[s], current_close_prices, v_cash_slice, friction_rate, v_dummy_ledger, v_dummy_counter, i)
                            virtual_cash[s] = v_cash_slice[0]
                            virtual_positions[s, :, :] = 0.0
                            virtual_targets[s, :] = 0.0
                elif curr_mandate_state == 0 and current_dd <= warning_threshold:
                    curr_mandate_state = 1
                    _numba_liquidate_all(positions, current_close_prices, cash_arr, friction_rate, trade_ledger, trade_counter, i)
                    has_pending_phys[:] = False
                    pending_physical_orders[:] = 0.0

                    for s in range(num_strats):
                        v_cash_slice = np.array([virtual_cash[s]], dtype=np.float64)
                        v_dummy_ledger = np.zeros((1, 8), dtype=np.float64)
                        v_dummy_counter = np.zeros(1, dtype=np.int64)
                        _numba_liquidate_all(virtual_positions[s], current_close_prices, v_cash_slice, friction_rate, v_dummy_ledger, v_dummy_counter, i)
                        virtual_cash[s] = v_cash_slice[0]
                        virtual_positions[s, :, :] = 0.0
                        virtual_targets[s, :] = 0.0
                elif curr_mandate_state == 1 and current_dd >= recovery_threshold:
                    curr_mandate_state = 0

                out_mandate_state[i] = curr_mandate_state
            else:
                out_mandate_state[i] = 0

        # Step 3: Stream Resampling & Strategy Evaluation
        for s in range(num_strats):
            if strat_boundary_masks[s, i]:
                s_window = strat_windows[s]
                s_type = strat_types[s]
                s_params = strat_params_matrix[s]

                vols_s = np.zeros(num_assets, dtype=np.float64)
                for a in range(num_assets):
                    if strat_asset_masks[s, a]:
                        # Flush any accumulated candle on timeframe boundary even if exact boundary minute is illiquid
                        if acc_open[s, a] > 0.0:
                            atr_col = asset_col_indices[a, 4]
                            atr_v = data_matrix[i, atr_col] if atr_col != -1 else 0.0

                            c_idx = candle_counts[s, a] % buf_size
                            candle_buf[s, a, c_idx, 0] = acc_open[s, a]
                            candle_buf[s, a, c_idx, 1] = acc_high[s, a]
                            candle_buf[s, a, c_idx, 2] = acc_low[s, a]
                            candle_buf[s, a, c_idx, 3] = acc_close[s, a]
                            candle_counts[s, a] += 1
                            vols_s[a] = _calculate_asset_volatility_jit(acc_close[s, a], atr_v, vol_floor)

                            # Reset accumulator for strategy s, asset a
                            acc_open[s, a] = -1.0
                            acc_high[s, a] = -1e18
                            acc_low[s, a] = 1e18
                            acc_close[s, a] = 0.0

                if (is_active or is_spc_virtual_warmup) and not is_frozen and (curr_eq > 0.0 or is_spc_virtual_warmup):
                    mandate_multiplier = 0.50 if (mandate_enabled and curr_mandate_state == 1) else 1.0
                    strat_virtual_eq = _numba_calc_m2m_equity(virtual_cash[s], virtual_positions[s], current_close_prices)

                    if spc_enabled:
                        s_budget_cap = strat_active_budgets[s] * mandate_multiplier
                        effective_cap_s = s_budget_cap
                    else:
                        s_budget_cap = strat_virtual_eq * mandate_multiplier
                        effective_cap_s = s_budget_cap * max(1.0, leverage) * mandate_scale

                    weights_s = np.zeros(num_assets, dtype=np.float64)
                    active_count = 0
                    for a in range(num_assets):
                        if strat_asset_masks[s, a]:
                            active_count += 1

                    if active_count > 0:
                        active_vols = np.zeros(active_count, dtype=np.float64)
                        active_indices = np.zeros(active_count, dtype=np.int64)
                        k_idx = 0
                        for a in range(num_assets):
                            if strat_asset_masks[s, a]:
                                active_vols[k_idx] = vols_s[a]
                                active_indices[k_idx] = a
                                k_idx += 1

                        sub_weights = _compute_inverse_vol_weights_jit(active_vols, vol_floor, max_weight)
                        for k in range(active_count):
                            weights_s[active_indices[k]] = sub_weights[k]

                    for a in range(num_assets):
                        if strat_asset_masks[s, a]:
                            liquid_col = asset_col_indices[a, 5]
                            is_liquid = True
                            if liquid_col != -1:
                                is_liquid = (data_matrix[i, liquid_col] > 0.5)

                            has_open_vpos = abs(virtual_positions[s, a, 0]) > 1e-8

                            if (is_liquid or has_open_vpos) and candle_counts[s, a] >= s_window:
                                ohlc_w = np.empty((s_window, 4), dtype=np.float64)
                                for k in range(s_window):
                                    pos_k = (candle_counts[s, a] - s_window + k) % buf_size
                                    ohlc_w[k, 0] = candle_buf[s, a, pos_k, 0]
                                    ohlc_w[k, 1] = candle_buf[s, a, pos_k, 1]
                                    ohlc_w[k, 2] = candle_buf[s, a, pos_k, 2]
                                    ohlc_w[k, 3] = candle_buf[s, a, pos_k, 3]

                                allocated_b = weights_s[a] * effective_cap_s
                                close_p = current_close_prices[a]
                                curr_u = virtual_positions[s, a, 0]
                                minute_utc = utc_minutes[i]
                                day_utc = utc_days[i]
                                minute_et = et_minutes[i]
                                day_et = et_days[i]

                                new_state, target_u = evaluate_strategy_step(
                                    s_type, close_p, ohlc_w, position_state_matrix[s, a], curr_u,
                                    allocated_b, s_params, minute_utc, day_utc, minute_et, day_et
                                )

                                # When illiquid with an open virtual position, allow reductions/exits but block new entries/scale-ups
                                if not is_liquid and has_open_vpos:
                                    if abs(target_u) > abs(curr_u):
                                        target_u = curr_u

                                position_state_matrix[s, a] = new_state
                                virtual_targets[s, a] = target_u
                            else:
                                virtual_targets[s, a] = virtual_positions[s, a, 0]

        # Step 4: Net Target Aggregation, Incremental Governor Margin Scaling & Physical Order Dispatch
        if is_active and not is_frozen and curr_eq > 0.0:
            net_targets = np.zeros(num_assets, dtype=np.float64)
            for a in range(num_assets):
                for s in range(num_strats):
                    if strat_asset_masks[s, a]:
                        net_targets[a] += virtual_targets[s, a]

            governed_net_targets = _apply_incremental_governor_scaling_jit(
                net_targets, positions[:, 0], current_close_prices, curr_eq, leverage
            )

            for a in range(num_assets):
                raw_n = abs(net_targets[a])
                gov_n = abs(governed_net_targets[a])
                if raw_n > 1e-8 and gov_n < raw_n - 1e-8:
                    ratio_a = gov_n / raw_n
                    for s in range(num_strats):
                        if strat_asset_masks[s, a]:
                            virtual_targets[s, a] *= ratio_a
                net_targets[a] = governed_net_targets[a]

            if spc_enabled:
                default_margin_rate = 1.0 / max(1.0, leverage)
                total_margin_req = 0.0
                for a in range(num_assets):
                    total_margin_req += abs(net_targets[a] * current_close_prices[a]) * default_margin_rate
                max_allowed_margin = curr_eq * spc_margin_cap_pct
                if total_margin_req > max_allowed_margin and total_margin_req > 0.0:
                    margin_k = max_allowed_margin / total_margin_req
                    for a in range(num_assets):
                        net_targets[a] *= margin_k
                    for s in range(num_strats):
                        for a in range(num_assets):
                            virtual_targets[s, a] *= margin_k

            for a in range(num_assets):
                diff_u = abs(net_targets[a] - positions[a, 0])
                if diff_u > 1e-6:
                    is_full_exit = abs(net_targets[a]) < 1e-6
                    p_now = current_close_prices[a]
                    delta_notional = diff_u * p_now

                    if not is_full_exit and spc_enabled and delta_notional < spc_dust_threshold_usd:
                        continue

                    pending_physical_orders[a] = net_targets[a]
                    has_pending_phys[a] = True
                else:
                    has_pending_phys[a] = False


# ==============================================================================
# CALENDAR REBALANCE BOUNDARY DETECTION HELPER
# ==============================================================================

def _is_rebalance_boundary(prev_dt: Any, curr_dt: Any, freq: Optional[str]) -> bool:
    """Evaluates whether a calendar macro rebalancing boundary was crossed between two timestamps."""
    if not freq or str(freq).strip().upper() in ["NONE", "DISABLED", "FALSE"]:
        return False

    f = str(freq).strip().upper()
    p_dt = pd.to_datetime(prev_dt)
    c_dt = pd.to_datetime(curr_dt)

    if f in ["1M", "M", "MONTHLY"]:
        return (p_dt.year != c_dt.year) or (p_dt.month != c_dt.month)
    elif f in ["3M", "Q", "QUARTERLY"]:
        prev_q = (p_dt.month - 1) // 3
        curr_q = (c_dt.month - 1) // 3
        return (p_dt.year != c_dt.year) or (prev_q != curr_q)
    elif f in ["6M", "SEMIANNUAL", "SEMI_ANNUAL"]:
        prev_h = (p_dt.month - 1) // 6
        curr_h = (c_dt.month - 1) // 6
        return (p_dt.year != c_dt.year) or (prev_h != curr_h)
    elif f in ["1Y", "Y", "ANNUAL", "YEARLY"]:
        return p_dt.year != c_dt.year
    else:
        return False


# ==============================================================================
# VIRTUAL STRATEGY LEDGER
# ==============================================================================

class VirtualStrategyLedger:
    """
    Isolated Virtual Strategy Accounting Ledger.
    Tracks ring-fenced virtual cash, margin reserved, signed positions, M2M equity,
    unitized time-weighted NAV, and close-to-close daily return series.
    """
    def __init__(self, strategy_id: str, allocation_pct: float, initial_capital: float,
                 leverage: float = 1.0, friction_rate: float = 0.00005):
        self.strategy_id = str(strategy_id)
        self.allocation_pct = float(allocation_pct)
        self.initial_capital = float(initial_capital)
        self.capital = float(initial_capital)
        self.cash = float(initial_capital)
        self.leverage = max(1.0, float(leverage))
        self.friction_rate = float(friction_rate)
        self.positions: Dict[str, Dict[str, float]] = {}
        self.trade_ledger: List[Dict[str, Any]] = []

        self.unit_nav: float = 1.0
        self.nav_history: List[Tuple[str, float]] = []

        self.daily_returns: List[float] = []
        self.daily_equity_history: List[Tuple[str, float]] = []
        self.last_daily_equity: float = float(initial_capital)

    def record_daily_close(self, date_str: str, current_prices: Dict[str, float]) -> float:
        eq = self.get_equity(current_prices)
        if self.last_daily_equity > 0.0:
            daily_ret = (eq - self.last_daily_equity) / self.last_daily_equity
        else:
            daily_ret = 0.0

        self.unit_nav *= (1.0 + daily_ret)
        self.nav_history.append((date_str, float(self.unit_nav)))

        self.daily_returns.append(float(daily_ret))
        self.daily_equity_history.append((date_str, float(eq)))
        self.last_daily_equity = float(eq)
        return daily_ret

    def get_equity(self, current_prices: Dict[str, float]) -> float:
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

    def commit_virtual_fill(self, symbol: str, price: float, target_units: float, date: str) -> Optional[Dict[str, Any]]:
        if symbol not in self.positions:
            self.positions[symbol] = {'units': 0.0, 'sim_entry_price': 0.0, 'margin_reserved': 0.0}

        pos = self.positions[symbol]
        current_units = pos['units']
        desired_target = float(target_units)
        delta_units = desired_target - current_units

        if abs(delta_units) < 1e-8:
            return None

        if delta_units > 0.0:
            actual_fill_price = price * (1.0 + self.friction_rate)
        else:
            actual_fill_price = price * (1.0 - self.friction_rate)

        if (current_units > 0.0 and desired_target < 0.0) or (current_units < 0.0 and desired_target > 0.0):
            self.commit_virtual_fill(symbol, price, 0.0, date)
            return self.commit_virtual_fill(symbol, price, desired_target, date)

        is_opening = abs(current_units) < 1e-8
        is_scaling_up = (current_units > 0.0 and delta_units > 0.0) or (current_units < 0.0 and delta_units < 0.0)

        if is_opening or is_scaling_up:
            added_units = abs(delta_units)
            notional = added_units * actual_fill_price
            margin_required = notional / self.leverage
            margin_required = min(margin_required, max(0.0, self.cash))

            if is_opening:
                new_entry_price = actual_fill_price
            else:
                total_units = abs(current_units) + added_units
                new_entry_price = ((abs(current_units) * pos['sim_entry_price']) + notional) / total_units

            pos['units'] = desired_target
            pos['sim_entry_price'] = new_entry_price
            pos['margin_reserved'] += margin_required
            self.cash -= margin_required

            trade_action = 'BUY_TO_OPEN' if delta_units > 0.0 else 'SELL_TO_OPEN'
            trade_record = {
                'Date': date, 'Strategy_ID': self.strategy_id, 'Symbol': symbol,
                'Action': trade_action, 'Fill_Price': round(actual_fill_price, 5),
                'Units': round(delta_units, 8), 'Position_Units': round(pos['units'], 8),
                'Realized_PnL': 0.0, 'Virtual_Cash': round(self.cash, 2)
            }
            self.trade_ledger.append(trade_record)
            return trade_record

        is_liquidating = abs(desired_target) < 1e-8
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
            pos['units'] = desired_target

            if is_liquidating:
                pos['units'] = 0.0
                pos['sim_entry_price'] = 0.0
                pos['margin_reserved'] = 0.0

            trade_record = {
                'Date': date, 'Strategy_ID': self.strategy_id, 'Symbol': symbol,
                'Action': trade_action, 'Fill_Price': round(actual_fill_price, 5),
                'Units': round(delta_units, 8), 'Position_Units': round(pos['units'], 8),
                'Realized_PnL': round(realized_pnl, 2), 'Virtual_Cash': round(self.cash, 2)
            }
            self.trade_ledger.append(trade_record)
            return trade_record

        return None

    def liquidate_all_to_flat(self, current_prices: Dict[str, float], date: str):
        for symbol in list(self.positions.keys()):
            pos = self.positions[symbol]
            if abs(pos.get('units', 0.0)) > 1e-8:
                price = current_prices.get(symbol, pos.get('sim_entry_price', 0.0))
                self.commit_virtual_fill(symbol, price, 0.0, date)

    def rebalance_capital(self, new_capital: float):
        self.capital = float(new_capital)
        self.cash = float(new_capital)
        for symbol in self.positions:
            self.positions[symbol] = {'units': 0.0, 'sim_entry_price': 0.0, 'margin_reserved': 0.0}


# ==============================================================================
# CENTRAL EVENT-DRIVEN PORTFOLIO SIMULATION ENGINE
# ==============================================================================

class CentralPortfolioEngine:
    """
    Central Event-Driven Portfolio Simulation Engine (V3.9 Bare-Metal JIT Core).
    Supports Single-Strategy Fast-Path JIT and Hierarchical Multi-Strategy Portfolios with
    2D OHLC ring buffers, pre-warmed indicator buffer isolation, dual-clock coordinate distribution,
    strict execution boundary gating, early session close auto-flattening, incremental margin governance,
    clean State 1 emergency flat liquidations, recovery hysteresis, and institutional investor risk mandate governance.
    """
    def __init__(self, matrix_df: pd.DataFrame,
                 target_assets: Optional[List[str]] = None,
                 broker: Any = None,
                 warmup_end_date: Optional[str] = None,
                 strategy_params: Optional[Dict[str, Any]] = None,
                 strategy_class: Optional[Any] = None,
                 timeframe: str = "4h",
                 vol_floor: float = 0.05,
                 max_weight: float = 0.50,
                 portfolio_mode: str = "SINGLE",
                 strategy_roster: Optional[List[Dict[str, Any]]] = None,
                 rebalance_freq: Optional[str] = None,
                 spc_config: Optional[Dict[str, Any]] = None,
                 mandate_config: Optional[Dict[str, Any]] = None):

        self.matrix_df = matrix_df
        self.broker = broker
        self.warmup_end_date = pd.to_datetime(warmup_end_date) if warmup_end_date else None
        self.timeframe = str(timeframe).strip().lower()
        self.vol_floor = float(vol_floor)
        self.max_weight = float(max_weight)
        self.rebalance_freq = rebalance_freq

        # Institutional Mandate Profile Configuration
        self.mandate_config = mandate_config or {}
        self.mandate_enabled = bool(self.mandate_config.get("enabled", False))
        self.exposure_scale_factor = float(self.mandate_config.get("exposure_scale_factor", 1.0))
        self.max_peak_drawdown_limit = float(self.mandate_config.get("max_peak_drawdown_limit", -1.0))
        self.warning_drawdown_ratio = float(self.mandate_config.get("warning_drawdown_ratio", 0.70))
        self.recovery_drawdown_ratio = float(self.mandate_config.get("recovery_drawdown_ratio", 0.50))
        self.mandate_target_annual_vol = float(self.mandate_config.get("target_annual_vol", 0.0))
        self.mandate_name = str(self.mandate_config.get("name", "Unconstrained Baseline"))

        # [0: enabled, 1: scale_factor, 2: max_dd_limit, 3: warning_ratio, 4: target_vol, 5: recovery_ratio]
        self.mandate_params = np.array([
            1.0 if self.mandate_enabled else 0.0,
            self.exposure_scale_factor,
            self.max_peak_drawdown_limit,
            self.warning_drawdown_ratio,
            self.mandate_target_annual_vol,
            self.recovery_drawdown_ratio
        ], dtype=np.float64)

        self.is_portfolio_mode = (str(portfolio_mode).strip().upper() == "PORTFOLIO") or (strategy_roster is not None and len(strategy_roster) > 0)
        self.strategy_roster = strategy_roster if strategy_roster is not None else []

        self.spc_config = spc_config or {}
        self.spc_enabled = bool(self.spc_config.get("enabled", False)) and self.is_portfolio_mode

        if self.spc_enabled:
            target_vol_spc = self.mandate_target_annual_vol if (self.mandate_enabled and self.mandate_target_annual_vol > 0.0) else float(self.spc_config.get("target_annual_vol", 0.35))
            self.cluster_allocator = HierarchicalClusterAllocator(
                lookback_days=int(self.spc_config.get("lookback_days", 60)),
                decay_factor=float(self.spc_config.get("decay_factor", 0.94)),
                distance_cut=float(self.spc_config.get("distance_cut", 0.50)),
                target_annual_vol=target_vol_spc,
                max_portfolio_leverage=float(self.spc_config.get("max_portfolio_leverage", 2.0)),
                drift_threshold=float(self.spc_config.get("drift_threshold", 0.10)),
                vol_spike_delever_pct=float(self.spc_config.get("vol_spike_delever_pct", 0.20)),
                relever_cooling_days=int(self.spc_config.get("relever_cooling_days", 5)),
                margin_cap_pct=float(self.spc_config.get("margin_cap_pct", 1.00)),
                dust_threshold_usd=float(self.spc_config.get("dust_threshold_usd", 500.0)),
                exposure_scale_factor=self.exposure_scale_factor if self.mandate_enabled else 1.0
            )
            self.spc_warmup_days = int(self.spc_config.get("warmup_days", 60))
        else:
            self.cluster_allocator = None
            self.spc_warmup_days = 0

        self.budgeter = InverseVolatilityBudgeter(
            vol_floor=self.vol_floor, max_weight=self.max_weight,
            exposure_scale_factor=self.exposure_scale_factor if self.mandate_enabled else 1.0
        )
        self.governor = PortfolioGovernor()
        self.resolver = DifferentialResolver()
        self.equity_curve_records = pd.DataFrame()
        self.strategy_equity_curves: Dict[str, pd.Series] = {}
        self.strategy_nav_curves: Dict[str, pd.Series] = {}
        # Stage 3 (Step 7): one labelled-trade dict per closed trade (Step 8 schema).
        self.labelled_trades: List[Dict[str, Any]] = []
        self.single_strategy_id = ""

        if self.is_portfolio_mode:
            self._init_multi_strategy_containers(target_assets)
        else:
            self._init_single_strategy_containers(target_assets, strategy_class, strategy_params)

        self._cache_numpy_matrix_structures()

    def _init_single_strategy_containers(self, target_assets: Optional[List[str]], strategy_class: Optional[Any], strategy_params: Optional[Dict[str, Any]]):
        self.target_assets = target_assets if target_assets else []
        self.active_strategy_class = strategy_class if strategy_class is not None else strategy.ACTIVE_STRATEGY
        self.active_params = strategy_params if isinstance(strategy_params, dict) else getattr(strategy, "DEFAULT_PARAMS", {})
        self.is_portfolio_strategy = issubclass(self.active_strategy_class, PortfolioStrategy)
        self.single_is_intraday = resolve_strategy_intraday_flag(self.active_strategy_class)

        self.single_strat_type, self.single_lookback, self.single_param_vector = resolve_strategy_meta(
            self.active_strategy_class, self.active_params
        )
        self.single_strategy_id = getattr(self.active_strategy_class, "__name__", str(self.active_strategy_class))

        if self.is_portfolio_strategy:
            self.portfolio_strategy = self.active_strategy_class(**self.active_params)
            self.strategies = {}
        else:
            self.portfolio_strategy = None
            self.strategies = {}
            for symbol in self.target_assets:
                # Stage 3 (Step 7): pass the symbol so the strategy resolves
                # its point value / lot step from instruments.json (Step 6).
                params = dict(self.active_params)
                if _strategy_accepts_symbol(self.active_strategy_class):
                    params["symbol"] = symbol
                self.strategies[symbol] = self.active_strategy_class(**params)

        self.resamplers = {symbol: StatefulStreamResampler(target_timeframe=self.timeframe) for symbol in self.target_assets}

    def _init_multi_strategy_containers(self, explicit_target_assets: Optional[List[str]]):
        total_alloc = sum(float(s.get("allocation_pct", 0.0)) for s in self.strategy_roster)
        if abs(total_alloc - 1.0) > 0.01:
            if not self.spc_enabled:
                raise ValueError(f"[CRITICAL ABORT] Strategy roster allocation percentages must sum to 1.00 (Found: {total_alloc:.4f})")
            else:
                eq_part = 1.0 / float(max(1, len(self.strategy_roster)))
                for s in self.strategy_roster:
                    s["allocation_pct"] = eq_part

        roster_assets = []
        for s_cfg in self.strategy_roster:
            roster_assets.extend(s_cfg.get("target_assets") or explicit_target_assets or [])

        self.target_assets = list(dict.fromkeys(roster_assets))
        if explicit_target_assets:
            self.target_assets = list(dict.fromkeys(self.target_assets + explicit_target_assets))

        self.virtual_ledgers: Dict[str, VirtualStrategyLedger] = {}
        self.strat_instances: Dict[str, Any] = {}
        self.strat_budgeters: Dict[str, InverseVolatilityBudgeter] = {}
        self.strat_assets: Dict[str, List[str]] = {}
        self.resamplers: Dict[Tuple[str, str], StatefulStreamResampler] = {}
        self.strat_timeframes: Dict[str, str] = {}
        self.strat_intraday_map: Dict[str, bool] = {}
        self.virtual_targets: Dict[str, Dict[str, float]] = {}
        self.active_strategy_budgets: Dict[str, float] = {}

        initial_broker_capital = float(self.broker.capital) if self.broker else 100000.0
        broker_friction = getattr(self.broker, 'friction_rate', 0.00005)
        broker_leverage = getattr(self.broker, 'leverage', 1.0)

        for s_cfg in self.strategy_roster:
            s_id = str(s_cfg["strategy_id"])
            s_cls_name = s_cfg["strategy_class"]
            s_alloc = float(s_cfg.get("allocation_pct", 0.0))
            s_tf = str(s_cfg.get("timeframe", self.timeframe)).strip().lower()
            s_assets = list(s_cfg.get("target_assets") or explicit_target_assets or [])

            if isinstance(s_cls_name, str):
                strat_cls = getattr(strategy, s_cls_name, strategy.ACTIVE_STRATEGY)
            else:
                strat_cls = s_cls_name

            strat_nominal_capital = initial_broker_capital * s_alloc
            self.virtual_ledgers[s_id] = VirtualStrategyLedger(
                strategy_id=s_id,
                allocation_pct=s_alloc,
                initial_capital=strat_nominal_capital,
                leverage=broker_leverage,
                friction_rate=broker_friction
            )

            self.strat_budgeters[s_id] = InverseVolatilityBudgeter(
                vol_floor=self.vol_floor, max_weight=self.max_weight,
                exposure_scale_factor=self.exposure_scale_factor if self.mandate_enabled else 1.0
            )
            self.strat_assets[s_id] = s_assets
            self.strat_timeframes[s_id] = s_tf
            self.strat_intraday_map[s_id] = resolve_strategy_intraday_flag(strat_cls)
            self.virtual_targets[s_id] = {sym: 0.0 for sym in s_assets}
            self.active_strategy_budgets[s_id] = strat_nominal_capital

            s_params_override = {k: v for k, v in s_cfg.items() if k not in ["strategy_id", "strategy_class", "allocation_pct", "timeframe", "target_assets"]}
            if issubclass(strat_cls, PortfolioStrategy):
                self.strat_instances[s_id] = strat_cls(**s_params_override)
            else:
                inst_dict = {}
                for sym in s_assets:
                    s_params = dict(s_params_override)
                    if _strategy_accepts_symbol(strat_cls):
                        s_params["symbol"] = sym
                    inst_dict[sym] = strat_cls(**s_params)
                self.strat_instances[s_id] = inst_dict

            for sym in s_assets:
                self.resamplers[(s_id, sym)] = StatefulStreamResampler(target_timeframe=s_tf)

    def _cache_numpy_matrix_structures(self):
        self.timestamps = self.matrix_df.index.to_pydatetime()

        # 1. Native UTC Coordinates (FX & European/Asian Sessions)
        self.utc_minutes = np.ascontiguousarray(self.matrix_df.index.hour * 60 + self.matrix_df.index.minute, dtype=np.int64)
        self.utc_days = np.ascontiguousarray(self.matrix_df.index.year * 10000 + self.matrix_df.index.month * 100 + self.matrix_df.index.day, dtype=np.int64)

        # 2. Projected US Eastern Coordinates (US RTH 09:30-16:00 Sessions)
        if self.matrix_df.index.tz is None:
            tz_index = self.matrix_df.index.tz_localize('UTC').tz_convert('America/New_York')
        else:
            tz_index = self.matrix_df.index.tz_convert('America/New_York')

        self.et_minutes = np.ascontiguousarray(tz_index.hour * 60 + tz_index.minute, dtype=np.int64)
        self.et_days = np.ascontiguousarray(tz_index.year * 10000 + tz_index.month * 100 + tz_index.day, dtype=np.int64)

        # 3. Projected London Coordinates (16:00 London WMR fix sessions).
        # Europe/London via tz_convert handles DST (BST/GMT) — never a
        # fixed UTC offset. Strategies on the London clock (type 37)
        # read these through the dispatcher's minute_lon / day_lon slots.
        if self.matrix_df.index.tz is None:
            lon_index = self.matrix_df.index.tz_localize('UTC').tz_convert('Europe/London')
        else:
            lon_index = self.matrix_df.index.tz_convert('Europe/London')

        self.london_minutes = np.ascontiguousarray(lon_index.hour * 60 + lon_index.minute, dtype=np.int64)
        self.london_days = np.ascontiguousarray(lon_index.year * 10000 + lon_index.month * 100 + lon_index.day, dtype=np.int64)

        self.col_names = list(self.matrix_df.columns)
        self.raw_data_matrix = np.ascontiguousarray(self.matrix_df.to_numpy(), dtype=np.float64)
        self.n_intervals = len(self.timestamps)

        self.out_strategy_eq = np.zeros(self.n_intervals, dtype=np.float64)
        self.out_bench_eq = np.zeros(self.n_intervals, dtype=np.float64)
        self.out_mandate_state = np.zeros(self.n_intervals, dtype=np.int64)

        if self.is_portfolio_mode:
            self.out_per_strat_eq = {s_id: np.zeros(self.n_intervals, dtype=np.float64) for s_id in self.virtual_ledgers}
            self.out_per_strat_nav = {s_id: np.ones(self.n_intervals, dtype=np.float64) for s_id in self.virtual_ledgers}
        else:
            self.out_per_strat_eq = {}
            self.out_per_strat_nav = {}

        # Stage 3 (Step 7): 6 columns, OHLC + timestamp only (Section 3.9).
        # 0 open, 1 high, 2 low, 3 close, 4 ATR, 5 Is_Liquid. No volume column.
        self.asset_col_indices = np.full((len(self.target_assets), 6), -1, dtype=np.int64)
        for idx, symbol in enumerate(self.target_assets):
            if f"{symbol}_close" in self.col_names:
                self.asset_col_indices[idx, 0] = self.col_names.index(f"{symbol}_open") if f"{symbol}_open" in self.col_names else -1
                self.asset_col_indices[idx, 1] = self.col_names.index(f"{symbol}_high") if f"{symbol}_high" in self.col_names else -1
                self.asset_col_indices[idx, 2] = self.col_names.index(f"{symbol}_low") if f"{symbol}_low" in self.col_names else -1
                self.asset_col_indices[idx, 3] = self.col_names.index(f"{symbol}_close")
                self.asset_col_indices[idx, 4] = self.col_names.index(f"{symbol}_ATR") if f"{symbol}_ATR" in self.col_names else -1
                self.asset_col_indices[idx, 5] = self.col_names.index(f"{symbol}_Is_Liquid") if f"{symbol}_Is_Liquid" in self.col_names else -1

        self.has_combined_bench = 'Combined_Benchmark' in self.col_names
        if self.has_combined_bench:
            self.bench_idx = self.col_names.index('Combined_Benchmark')

        if self.is_portfolio_mode:
            distinct_tfs = set(self.strat_timeframes.values())
            self.boundary_arrays = {tf: self._vectorize_boundaries(self.matrix_df.index, tf) for tf in distinct_tfs}
        else:
            self.is_complete_array = self._vectorize_boundaries(self.matrix_df.index, self.timeframe)

    def _vectorize_boundaries(self, dt_index: pd.DatetimeIndex, tf: str) -> np.ndarray:
        tf_clean = tf.lower().strip()
        if tf_clean in ["1m", "1min"]:
            return np.ones(len(dt_index), dtype=bool)
        elif tf_clean in ["5m", "5min"]:
            return np.asarray(dt_index.minute % 5 == 0, dtype=bool)
        elif tf_clean in ["15m", "15min"]:
            return np.asarray(dt_index.minute % 15 == 0, dtype=bool)
        elif tf_clean in ["30m", "30min"]:
            return np.asarray(dt_index.minute % 30 == 0, dtype=bool)
        elif tf_clean in ["1h", "1hour", "60m"]:
            return np.asarray(dt_index.minute == 0, dtype=bool)
        elif tf_clean in ["2h", "2hour", "120m"]:
            return np.asarray((dt_index.minute == 0) & (dt_index.hour % 2 == 0), dtype=bool)
        elif tf_clean in ["4h", "4hour", "240m"]:
            return np.asarray((dt_index.minute == 0) & (dt_index.hour % 4 == 0), dtype=bool)
        elif tf_clean in ["1d", "1day", "daily"]:
            return np.asarray((dt_index.minute == 0) & (dt_index.hour == 0), dtype=bool)
        else:
            if tf_clean.endswith("min") or tf_clean.endswith("m"):
                num_str = tf_clean.replace("min", "").replace("m", "")
                if num_str.isdigit():
                    m_val = int(num_str)
                    if 0 < m_val <= 60:
                        return np.asarray(dt_index.minute % m_val == 0, dtype=bool)
            return np.ones(len(dt_index), dtype=bool)

    def run(self):
        """Dispatches event loop execution to compiled JIT kernels or fallback loop."""
        if self.is_portfolio_mode:
            can_jit = all(
                resolve_strategy_meta(getattr(strategy, s["strategy_class"]) if isinstance(s["strategy_class"], str) else s["strategy_class"])[0] != 0
                for s in self.strategy_roster
            )
            if can_jit:
                self._run_multi_strategy_jit()
            else:
                self._run_multi_strategy_portfolio_loop()
        else:
            if self.single_strat_type != 0 and not self.is_portfolio_strategy:
                self._run_single_strategy_jit(self.single_strat_type)
            else:
                self._run_single_strategy_loop()

    # ==========================================================================
    # HIGH-SPEED JIT EXECUTION DISPATCHERS
    # ==========================================================================

    def _convert_labelled_log(self, labelled_log: np.ndarray, n_rows: int) -> List[Dict[str, Any]]:
        """Convert the JIT kernel's labelled rows to labelled-trade dicts (Step 8 schema)."""
        label_map = {1: "SL", 2: "TP", 3: "TIME_EXIT"}
        records = []
        for r in range(min(n_rows, labelled_log.shape[0])):
            row = labelled_log[r]
            exit_date = self.timestamps[int(row[5])]
            if self.warmup_end_date is not None and exit_date < self.warmup_end_date:
                continue
            records.append({
                "Trade_ID": int(row[0]),
                "Strategy_ID": self.single_strategy_id,
                "Symbol": self.target_assets[int(row[1])],
                "direction": "LONG" if row[2] > 0 else "SHORT",
                "Entry_Date": self.timestamps[int(row[3])],
                "Entry_Price": float(row[4]),
                "Exit_Date": exit_date,
                "Exit_Price": float(row[6]),
                "Stop_Loss": float(row[7]),
                "Take_Profit": float(row[8]),
                "Label": label_map.get(int(row[9]), "TIME_EXIT"),
                "Realized_PnL": float(row[10]),
                "duration": int(row[11]),
                "MAE_R": float(row[12]),
                "MFE_R": float(row[13]),
                "MAE_PnL": float(row[14]),
                "MFE_PnL": float(row[15]),
            })
        return records

    def _run_single_strategy_jit(self, strat_type: int):
        initial_cash = float(self.broker.cash)
        leverage = float(self.broker.leverage)
        friction_rate = float(self.broker.friction_rate)

        warmup_idx = 0
        if self.warmup_end_date:
            w_matches = np.where(self.timestamps >= self.warmup_end_date)[0]
            if len(w_matches) > 0:
                warmup_idx = int(w_matches[0])

        max_trades = 200000
        trade_ledger = np.zeros((max_trades, 8), dtype=np.float64)
        trade_counter = np.zeros(1, dtype=np.int64)

        # Stage 3 (Step 7): one labelled row per closed trade (16 columns,
        # incl. MAE/MFE in R and currency — see header convention).
        labelled_log = np.zeros((max_trades, 16), dtype=np.float64)
        labelled_counter = np.zeros(1, dtype=np.int64)

        _fast_single_strategy_kernel(
            data_matrix=self.raw_data_matrix,
            utc_minutes=self.utc_minutes,
            utc_days=self.utc_days,
            et_minutes=self.et_minutes,
            et_days=self.et_days,
            london_minutes=self.london_minutes,
            london_days=self.london_days,
            asset_col_indices=self.asset_col_indices,
            boundary_mask=self.is_complete_array,
            strat_type=strat_type,
            strat_window=self.single_lookback,
            strat_params=self.single_param_vector,
            initial_cash=initial_cash,
            leverage=leverage,
            friction_rate=friction_rate,
            vol_floor=self.vol_floor,
            max_weight=self.max_weight,
            warmup_idx=warmup_idx,
            mandate_params=self.mandate_params,
            out_strategy_eq=self.out_strategy_eq,
            out_mandate_state=self.out_mandate_state,
            trade_ledger=trade_ledger,
            trade_counter=trade_counter,
            labelled_log=labelled_log,
            labelled_counter=labelled_counter,
            is_intraday=self.single_is_intraday
        )

        self.labelled_trades = self._convert_labelled_log(labelled_log, int(labelled_counter[0]))

        unpacked_trades = unpack_trade_ledger(trade_ledger, int(trade_counter[0]), self.timestamps, self.target_assets)
        if self.warmup_end_date:
            filtered_trades = [t for t in unpacked_trades if pd.to_datetime(t['Date']) >= self.warmup_end_date]
        else:
            filtered_trades = unpacked_trades

        if self.broker is not None and hasattr(self.broker, 'trade_ledger'):
            self.broker.trade_ledger.extend(filtered_trades)

        if self.has_combined_bench:
            self.out_bench_eq = self.raw_data_matrix[:, self.bench_idx].copy()
        else:
            self.out_bench_eq = self.out_strategy_eq.copy()

        mask = np.arange(self.n_intervals) >= warmup_idx
        peak_eq_series = pd.Series(self.out_strategy_eq[mask]).cummax().values
        strat_eq_series = self.out_strategy_eq[mask]
        dd_series = np.where(peak_eq_series > 0.0, (strat_eq_series - peak_eq_series) / peak_eq_series, 0.0)

        self.equity_curve_records = pd.DataFrame({
            'Master_Date': self.timestamps[mask],
            'Strategy_Equity': strat_eq_series,
            'Benchmark_Equity': self.out_bench_eq[mask],
            'Peak_Equity': peak_eq_series,
            'Mandate_Drawdown': dd_series,
            'Mandate_State': self.out_mandate_state[mask]
        })

    def _run_multi_strategy_jit(self):
        num_strats = len(self.strategy_roster)
        num_assets = len(self.target_assets)

        strat_types = np.empty(num_strats, dtype=np.int64)
        strat_allocs = np.empty(num_strats, dtype=np.float64)
        strat_windows = np.empty(num_strats, dtype=np.int64)
        strat_intraday_flags = np.zeros(num_strats, dtype=bool)
        strat_asset_masks = np.zeros((num_strats, num_assets), dtype=bool)
        strat_boundary_masks = np.zeros((num_strats, self.n_intervals), dtype=bool)

        param_vectors_list = []
        for s_idx, s_cfg in enumerate(self.strategy_roster):
            cls_target = getattr(strategy, s_cfg["strategy_class"]) if isinstance(s_cfg["strategy_class"], str) else s_cfg["strategy_class"]
            s_params_override = {k: v for k, v in s_cfg.items() if k not in ["strategy_id", "strategy_class", "allocation_pct", "timeframe", "target_assets"]}

            s_type, s_lookback, s_param_vec = resolve_strategy_meta(cls_target, s_params_override)

            strat_types[s_idx] = s_type
            strat_allocs[s_idx] = float(s_cfg.get("allocation_pct", 0.0))
            strat_windows[s_idx] = s_lookback
            strat_intraday_flags[s_idx] = resolve_strategy_intraday_flag(cls_target)
            param_vectors_list.append(s_param_vec)

            s_tf = str(s_cfg.get("timeframe", self.timeframe)).strip().lower()
            strat_boundary_masks[s_idx, :] = self._vectorize_boundaries(self.matrix_df.index, s_tf)

            s_assets = s_cfg.get("target_assets") or self.target_assets or []
            for a_idx, sym in enumerate(self.target_assets):
                if sym in s_assets:
                    strat_asset_masks[s_idx, a_idx] = True

        max_p_len = max(len(pv) for pv in param_vectors_list) if param_vectors_list else 1
        strat_params_matrix = np.zeros((num_strats, max_p_len), dtype=np.float64)
        for s_idx, pv in enumerate(param_vectors_list):
            strat_params_matrix[s_idx, :len(pv)] = pv

        rebalance_mask = np.zeros(self.n_intervals, dtype=bool)
        if self.rebalance_freq and self.rebalance_freq.upper() not in ["NONE", "DISABLED"]:
            for i in range(1, self.n_intervals):
                if _is_rebalance_boundary(self.timestamps[i - 1], self.timestamps[i], self.rebalance_freq):
                    rebalance_mask[i] = True

        is_day_boundary = np.zeros(self.n_intervals, dtype=bool)
        for i in range(1, self.n_intervals):
            if self.timestamps[i - 1].date() != self.timestamps[i].date():
                is_day_boundary[i] = True

        warmup_idx = 0
        if self.warmup_end_date:
            w_matches = np.where(self.timestamps >= self.warmup_end_date)[0]
            if len(w_matches) > 0:
                warmup_idx = int(w_matches[0])

        spc_warmup_idx = 0
        if self.spc_enabled:
            start_date_val = self.timestamps[0]
            for i in range(self.n_intervals):
                if (self.timestamps[i] - start_date_val).days >= self.spc_warmup_days:
                    spc_warmup_idx = i
                    break

        out_per_strat_mat = np.zeros((num_strats, self.n_intervals), dtype=np.float64)
        out_per_strat_nav_mat = np.ones((num_strats, self.n_intervals), dtype=np.float64)

        max_trades = 200000
        trade_ledger = np.zeros((max_trades, 8), dtype=np.float64)
        trade_counter = np.zeros(1, dtype=np.int64)

        spc_lb = int(self.spc_config.get("lookback_days", 60))
        spc_decay = float(self.spc_config.get("decay_factor", 0.94))
        spc_dist_cut = float(self.spc_config.get("distance_cut", 0.50))
        spc_tvol = float(self.spc_config.get("target_annual_vol", 0.35))
        spc_max_lev = float(self.spc_config.get("max_portfolio_leverage", 2.0))
        spc_drift = float(self.spc_config.get("drift_threshold", 0.10))
        spc_vol_spike = float(self.spc_config.get("vol_spike_delever_pct", 0.20))
        spc_m_cap = float(self.spc_config.get("margin_cap_pct", 1.00))
        spc_dust = float(self.spc_config.get("dust_threshold_usd", 500.0))

        _fast_multi_strategy_kernel(
            data_matrix=self.raw_data_matrix,
            utc_minutes=self.utc_minutes,
            utc_days=self.utc_days,
            et_minutes=self.et_minutes,
            et_days=self.et_days,
            asset_col_indices=self.asset_col_indices,
            strat_boundary_masks=strat_boundary_masks,
            rebalance_mask=rebalance_mask,
            is_day_boundary=is_day_boundary,
            strat_types=strat_types,
            strat_allocations=strat_allocs,
            strat_windows=strat_windows,
            strat_params_matrix=strat_params_matrix,
            strat_asset_masks=strat_asset_masks,
            initial_cash=float(self.broker.cash),
            leverage=float(self.broker.leverage),
            friction_rate=float(self.broker.friction_rate),
            vol_floor=self.vol_floor,
            max_weight=self.max_weight,
            warmup_idx=warmup_idx,
            spc_enabled=self.spc_enabled,
            spc_warmup_idx=spc_warmup_idx,
            spc_lookback_days=spc_lb,
            spc_decay_factor=spc_decay,
            spc_distance_cut=spc_dist_cut,
            spc_target_annual_vol=spc_tvol,
            spc_max_portfolio_leverage=spc_max_lev,
            spc_drift_threshold=spc_drift,
            spc_vol_spike_delever_pct=spc_vol_spike,
            spc_margin_cap_pct=spc_m_cap,
            spc_dust_threshold_usd=spc_dust,
            mandate_params=self.mandate_params,
            out_strategy_eq=self.out_strategy_eq,
            out_per_strat_eq=out_per_strat_mat,
            out_per_strat_nav=out_per_strat_nav_mat,
            out_mandate_state=self.out_mandate_state,
            trade_ledger=trade_ledger,
            trade_counter=trade_counter,
            strat_intraday_flags=strat_intraday_flags
        )

        unpacked_trades = unpack_trade_ledger(trade_ledger, int(trade_counter[0]), self.timestamps, self.target_assets)
        if self.warmup_end_date:
            filtered_trades = [t for t in unpacked_trades if pd.to_datetime(t['Date']) >= self.warmup_end_date]
        else:
            filtered_trades = unpacked_trades

        if self.broker is not None and hasattr(self.broker, 'trade_ledger'):
            self.broker.trade_ledger.extend(filtered_trades)

        if self.has_combined_bench:
            self.out_bench_eq = self.raw_data_matrix[:, self.bench_idx].copy()
        else:
            self.out_bench_eq = self.out_strategy_eq.copy()

        mask = np.arange(self.n_intervals) >= warmup_idx
        peak_eq_series = pd.Series(self.out_strategy_eq[mask]).cummax().values
        strat_eq_series = self.out_strategy_eq[mask]
        dd_series = np.where(peak_eq_series > 0.0, (strat_eq_series - peak_eq_series) / peak_eq_series, 0.0)

        out_dict = {
            'Master_Date': self.timestamps[mask],
            'Strategy_Equity': strat_eq_series,
            'Benchmark_Equity': self.out_bench_eq[mask],
            'Peak_Equity': peak_eq_series,
            'Mandate_Drawdown': dd_series,
            'Mandate_State': self.out_mandate_state[mask]
        }
        for s_idx, s_cfg in enumerate(self.strategy_roster):
            s_id = str(s_cfg["strategy_id"])
            s_curve = out_per_strat_mat[s_idx, mask]
            s_nav = out_per_strat_nav_mat[s_idx, mask]
            out_dict[f"Strategy_{s_id}_Equity"] = s_curve
            out_dict[f"Strategy_{s_id}_NAV"] = s_nav
            self.strategy_equity_curves[s_id] = pd.Series(s_curve, index=self.timestamps[mask])
            self.strategy_nav_curves[s_id] = pd.Series(s_nav, index=self.timestamps[mask])
            self.out_per_strat_eq[s_id] = out_per_strat_mat[s_idx]
            self.out_per_strat_nav[s_id] = out_per_strat_nav_mat[s_idx]

        self.equity_curve_records = pd.DataFrame(out_dict)

    # ==========================================================================
    # FALLBACK PYTHON SIMULATION LOOPS (NON-JIT / CUSTOM STRATEGIES)
    # ==========================================================================

    def _run_single_strategy_loop(self):
        pending_orders: Dict[str, float] = {}
        inactive_mins: Dict[str, int] = {sym: 0 for sym in self.target_assets}
        peak_equity = float(self.broker.cash)
        curr_mandate_state = 0
        is_frozen = False
        warning_thresh = self.max_peak_drawdown_limit * self.warning_drawdown_ratio
        recovery_thresh = warning_thresh * (1.0 - self.recovery_drawdown_ratio)

        # Stage 3 (Step 7): labelled-trade tracking for the Python fallback loop.
        self.labelled_trades = []
        _next_trade_id = [1]
        _open_trades: Dict[str, Dict[str, Any]] = {}
        _pend_levels: Dict[str, Tuple[float, float]] = {}

        def _fallback_label_py(direction, fill_price, stop_loss, take_profit):
            if stop_loss <= 0.0 or take_profit <= 0.0:
                return "TIME_EXIT"
            if direction == "LONG":
                if fill_price <= stop_loss:
                    return "SL"
                if fill_price >= take_profit:
                    return "TP"
            else:
                if fill_price >= stop_loss:
                    return "SL"
                if fill_price <= take_profit:
                    return "TP"
            return "TIME_EXIT"

        def _close_open_trade_py(symbol, close_row, bar_idx):
            rec = _open_trades.pop(symbol, None)
            if rec is None or close_row is None:
                return
            if self.warmup_end_date is not None and self.timestamps[bar_idx] < self.warmup_end_date:
                return
            label = rec["exit_reason"] or _fallback_label_py(
                rec["direction"], float(close_row["Fill_Price"]), rec["stop_loss"], rec["take_profit"])
            # MAE/MFE window ends at the exit fill price (see header).
            fill_price = float(close_row["Fill_Price"])
            min_price = min(rec["min_price"], fill_price)
            max_price = max(rec["max_price"], fill_price)
            mae_r, mfe_r, mae_pnl, mfe_pnl = _labelled_excursion_py(
                rec["direction"], rec["exc_entry"], rec["stop_loss"],
                rec["units_open"], min_price, max_price)
            self.labelled_trades.append({
                "Trade_ID": rec["trade_id"], "Strategy_ID": self.single_strategy_id,
                "Symbol": symbol, "direction": rec["direction"],
                "Entry_Date": self.timestamps[rec["entry_idx"]], "Entry_Price": rec["entry_price"],
                "Exit_Date": self.timestamps[bar_idx], "Exit_Price": fill_price,
                "Stop_Loss": rec["stop_loss"], "Take_Profit": rec["take_profit"],
                "Label": label, "Realized_PnL": rec["partial_pnl"] + float(close_row["Realized_PnL"]),
                "duration": bar_idx - rec["entry_idx"],
                "MAE_R": mae_r, "MFE_R": mfe_r,
                "MAE_PnL": mae_pnl, "MFE_PnL": mfe_pnl,
            })

        def _track_fill_py(symbol, price, target_units, date, bar_idx):
            """Execute one broker order and reconcile it with the labelled log."""
            prev_pos = self.broker.positions.get(symbol, {})
            prev_units = float(prev_pos.get("units", 0.0))
            ledger_before = len(self.broker.trade_ledger)
            result = self.broker.execute_order(symbol=symbol, signal=1, price=price, target_units=target_units, is_liquid=True, date=date)
            new_pos = self.broker.positions.get(symbol, {})
            new_units = float(new_pos.get("units", 0.0))
            new_entry = float(new_pos.get("sim_entry_price", 0.0))
            new_rows = self.broker.trade_ledger[ledger_before:]
            close_row = next((rw for rw in new_rows if rw.get("Action") in ("SELL_TO_CLOSE", "BUY_TO_COVER")), None)
            open_row = next((rw for rw in new_rows if rw.get("Action") in ("BUY_TO_OPEN", "SELL_TO_OPEN")), None)
            scale_row = next((rw for rw in new_rows if rw.get("Action") in ("SELL_SCALE_DOWN", "BUY_SCALE_DOWN")), None)
            if abs(prev_units) < 1e-8 and abs(new_units) > 1e-8:
                sl, tp = _pend_levels.get(symbol, (0.0, 0.0))
                tid = _next_trade_id[0]
                _next_trade_id[0] = tid + 1
                _open_trades[symbol] = {
                    "trade_id": tid, "direction": "LONG" if new_units > 0.0 else "SHORT",
                    "entry_idx": bar_idx, "entry_price": new_entry,
                    "stop_loss": sl, "take_profit": tp,
                    "exit_reason": None, "partial_pnl": 0.0,
                    # MAE/MFE tracking from the entry fill (see header).
                    "min_price": new_entry, "max_price": new_entry,
                    "exc_entry": new_entry, "units_open": abs(new_units),
                }
            elif abs(prev_units) > 1e-8 and abs(new_units) < 1e-8:
                _close_open_trade_py(symbol, close_row, bar_idx)
            elif abs(prev_units) > 1e-8 and abs(new_units) > 1e-8:
                if (prev_units > 0.0 and new_units < 0.0) or (prev_units < 0.0 and new_units > 0.0):
                    _close_open_trade_py(symbol, close_row, bar_idx)
                    sl, tp = _pend_levels.get(symbol, (0.0, 0.0))
                    tid = _next_trade_id[0]
                    _next_trade_id[0] = tid + 1
                    _open_trades[symbol] = {
                        "trade_id": tid, "direction": "LONG" if new_units > 0.0 else "SHORT",
                        "entry_idx": bar_idx, "entry_price": new_entry,
                        "stop_loss": sl, "take_profit": tp,
                        "exit_reason": None, "partial_pnl": 0.0,
                        # MAE/MFE tracking from the entry fill (see header).
                        "min_price": new_entry, "max_price": new_entry,
                        "exc_entry": new_entry, "units_open": abs(new_units),
                    }
                elif abs(new_units) < abs(prev_units):
                    if symbol in _open_trades and scale_row is not None:
                        _open_trades[symbol]["partial_pnl"] += float(scale_row["Realized_PnL"])
                elif abs(new_units) > abs(prev_units):
                    if symbol in _open_trades:
                        # Blended entry for the log; MAE/MFE stay anchored
                        # to the original entry/units (exc_entry/units_open).
                        _open_trades[symbol]["entry_price"] = new_entry
            return result

        for i in range(self.n_intervals):
            timestamp = self.timestamps[i]
            row_vector = self.raw_data_matrix[i]
            is_boundary = self.is_complete_array[i]

            step_mins = 1
            if i > 0:
                diff_m = int((timestamp - self.timestamps[i - 1]).total_seconds() // 60)
                step_mins = max(1, min(1440, diff_m))

            is_active_trading = True
            if self.warmup_end_date and timestamp < self.warmup_end_date:
                is_active_trading = False

            current_prices: Dict[str, float] = {}
            for a_idx, symbol in enumerate(self.target_assets):
                close_col = self.asset_col_indices[a_idx, 3]
                if close_col != -1:
                    close_val = row_vector[close_col]
                    if not np.isnan(close_val) and close_val > 0.0:
                        current_prices[symbol] = close_val

            if pending_orders and is_active_trading and not is_frozen:
                still_pending = {}
                for symbol, target_units in pending_orders.items():
                    if symbol not in self.target_assets:
                        continue
                    a_idx = self.target_assets.index(symbol)
                    open_col = self.asset_col_indices[a_idx, 0]
                    close_col = self.asset_col_indices[a_idx, 3]
                    open_val = row_vector[open_col] if open_col != -1 else (row_vector[close_col] if close_col != -1 else -1.0)

                    if open_val <= 0.0 or np.isnan(open_val):
                        still_pending[symbol] = target_units
                        continue

                    _track_fill_py(symbol, open_val, target_units, str(timestamp), i)
                pending_orders = still_pending

            # Accumulate liquid ticks and check early session close auto-flatten
            for a_idx, symbol in enumerate(self.target_assets):
                close_col = self.asset_col_indices[a_idx, 3]
                if close_col == -1:
                    continue
                close_price = row_vector[close_col]
                if np.isnan(close_price) or close_price <= 0.0:
                    continue

                liquid_col = self.asset_col_indices[a_idx, 5]
                is_liquid = (row_vector[liquid_col] > 0.5) if liquid_col != -1 else True

                if is_liquid:
                    inactive_mins[symbol] = 0
                    open_col = self.asset_col_indices[a_idx, 0]
                    high_col = self.asset_col_indices[a_idx, 1]
                    low_col = self.asset_col_indices[a_idx, 2]
                    m1_open = row_vector[open_col] if open_col != -1 else close_price
                    m1_high = row_vector[high_col] if high_col != -1 else close_price
                    m1_low = row_vector[low_col] if low_col != -1 else close_price

                    resampler = self.resamplers[symbol]
                    if resampler.current_open is None:
                        resampler.current_open = m1_open
                    resampler.current_high = max(resampler.current_high, m1_high)
                    resampler.current_low = min(resampler.current_low, m1_low)
                    resampler.current_close = close_price
                else:
                    inactive_mins[symbol] += step_mins

                # MAE/MFE: fold this bar's intrabar range into the open
                # trade's extremes (same window convention as the JIT
                # kernel — entry bar counts, exit-fill bar excluded).
                if symbol in _open_trades:
                    high_col = self.asset_col_indices[a_idx, 1]
                    low_col = self.asset_col_indices[a_idx, 2]
                    m1_high = row_vector[high_col] if high_col != -1 else close_price
                    m1_low = row_vector[low_col] if low_col != -1 else close_price
                    rec = _open_trades[symbol]
                    if not np.isnan(m1_high) and m1_high > 0.0:
                        rec["max_price"] = max(rec["max_price"], float(m1_high))
                    if not np.isnan(m1_low) and m1_low > 0.0:
                        rec["min_price"] = min(rec["min_price"], float(m1_low))

                if is_active_trading and not is_frozen and self.single_is_intraday and inactive_mins[symbol] >= 30:
                    curr_pos_u = self.broker.positions.get(symbol, {}).get('units', 0.0)
                    if abs(curr_pos_u) > 1e-8 or abs(pending_orders.get(symbol, 0.0)) > 1e-8:
                        if abs(curr_pos_u) > 1e-8 and symbol in current_prices:
                            _track_fill_py(symbol, current_prices[symbol], 0.0, str(timestamp), i)
                        pending_orders.pop(symbol, None)
                        if not self.is_portfolio_strategy and symbol in self.strategies:
                            inst = self.strategies[symbol]
                            if hasattr(inst, 'position_state') and isinstance(inst.position_state, int):
                                inst.position_state = (inst.position_state // 10) * 10 + 2
                            if hasattr(inst, 'current_units'):
                                inst.current_units = 0.0

            current_portfolio_equity = 0.0
            if is_active_trading:
                current_portfolio_equity = self.broker.get_portfolio_equity(current_prices)
                bench_val = row_vector[self.bench_idx] if self.has_combined_bench else current_portfolio_equity
                self.out_strategy_eq[i] = current_portfolio_equity
                self.out_bench_eq[i] = bench_val

                if self.mandate_enabled:
                    if current_portfolio_equity > peak_equity:
                        peak_equity = current_portfolio_equity
                    current_dd = (current_portfolio_equity - peak_equity) / peak_equity if peak_equity > 0.0 else 0.0

                    if is_frozen or current_dd <= self.max_peak_drawdown_limit:
                        curr_mandate_state = 2
                        if not is_frozen:
                            is_frozen = True
                            for sym, pos in list(self.broker.positions.items()):
                                if abs(pos.get('units', 0.0)) > 1e-8:
                                    p_now = current_prices.get(sym, pos.get('sim_entry_price', 0.0))
                                    _track_fill_py(sym, p_now, 0.0, str(timestamp), i)
                            pending_orders.clear()
                    elif curr_mandate_state == 0 and current_dd <= warning_thresh:
                        curr_mandate_state = 1
                        for sym, pos in list(self.broker.positions.items()):
                            if abs(pos.get('units', 0.0)) > 1e-8:
                                p_now = current_prices.get(sym, pos.get('sim_entry_price', 0.0))
                                _track_fill_py(sym, p_now, 0.0, str(timestamp), i)
                        pending_orders.clear()
                    elif curr_mandate_state == 1 and current_dd >= recovery_thresh:
                        curr_mandate_state = 0

                    self.out_mandate_state[i] = curr_mandate_state

            completed_bars: Dict[str, Dict[str, Any]] = {}
            asset_volatilities: Dict[str, float] = {}
            symbol_liquid_flags: Dict[str, bool] = {}

            if is_boundary:
                for a_idx, symbol in enumerate(self.target_assets):
                    resampler = self.resamplers[symbol]
                    atr_col = self.asset_col_indices[a_idx, 4]
                    m1_atr = row_vector[atr_col] if atr_col != -1 else 0.0
                    liquid_col = self.asset_col_indices[a_idx, 5]
                    is_liquid = (row_vector[liquid_col] > 0.5) if liquid_col != -1 else True
                    symbol_liquid_flags[symbol] = is_liquid

                    if resampler.current_open is not None:
                        completed_bars[symbol] = {
                            'Symbol': symbol,
                            'open': resampler.current_open, 'high': resampler.current_high,
                            'low': resampler.current_low, 'close': resampler.current_close,
                            'H1_ATR': m1_atr, 'ATR': m1_atr,
                            'timestamp': timestamp
                        }
                        vol_i = self.budgeter.calculate_asset_volatility(resampler.current_close, m1_atr)
                        asset_volatilities[symbol] = vol_i
                        resampler.reset_accumulator()

            if completed_bars and not is_active_trading:
                if self.is_portfolio_strategy and self.portfolio_strategy is not None:
                    self.portfolio_strategy.generate_signals(completed_bars=completed_bars, portfolio_equity=0.0, allocated_budgets={})
                else:
                    for symbol, bar in completed_bars.items():
                        if symbol_liquid_flags.get(symbol, True):
                            self.strategies[symbol].generate_signal(bar, 0.0)

            if completed_bars and is_active_trading and not is_frozen and current_portfolio_equity > 0.0:
                mandate_multiplier = 0.50 if (self.mandate_enabled and curr_mandate_state == 1) else 1.0
                effective_scale = self.exposure_scale_factor * mandate_multiplier if self.mandate_enabled else 1.0

                allocated_budgets = self.budgeter.allocate_budgets(
                    total_equity=current_portfolio_equity, leverage=self.broker.leverage, asset_volatilities=asset_volatilities,
                    exposure_scale_factor=effective_scale
                )

                raw_target_orders: Dict[str, float] = {}
                if self.is_portfolio_strategy and self.portfolio_strategy is not None:
                    portfolio_signals = self.portfolio_strategy.generate_signals(
                        completed_bars=completed_bars, portfolio_equity=current_portfolio_equity, allocated_budgets=allocated_budgets
                    )
                    if isinstance(portfolio_signals, dict):
                        for symbol, units in portfolio_signals.items():
                            raw_target_orders[symbol] = float(units) if units is not None else 0.0
                else:
                    for symbol, bar in completed_bars.items():
                        curr_pos_u = self.broker.positions.get(symbol, {}).get('units', 0.0)
                        has_open_pos = abs(curr_pos_u) > 1e-8
                        is_liq = symbol_liquid_flags.get(symbol, True)

                        if is_liq or has_open_pos:
                            c_i = allocated_budgets.get(symbol, current_portfolio_equity / max(1, len(self.target_assets)))
                            signal_payload = self.strategies[symbol].generate_signal(bar, c_i)
                            desired_units = float(signal_payload.get("target_units", 0.0)) if isinstance(signal_payload, dict) else float(signal_payload)
                            # Stage 3 (Step 7): capture levels / exit reason for the labelled log.
                            if isinstance(signal_payload, dict):
                                _sl = signal_payload.get("stop_loss")
                                _tp = signal_payload.get("take_profit")
                                _reason = signal_payload.get("exit_reason")
                                if abs(desired_units) > 1e-8 and abs(curr_pos_u) < 1e-8:
                                    _pend_levels[symbol] = (float(_sl) if _sl else 0.0, float(_tp) if _tp else 0.0)
                                elif abs(desired_units) < 1e-8 and abs(curr_pos_u) > 1e-8:
                                    if symbol in _open_trades and _reason:
                                        _open_trades[symbol]["exit_reason"] = _reason
                                elif abs(desired_units) > 1e-8 and abs(curr_pos_u) > 1e-8 and (desired_units * curr_pos_u) < 0.0:
                                    if symbol in _open_trades and _reason:
                                        _open_trades[symbol]["exit_reason"] = _reason
                                    _pend_levels[symbol] = (float(_sl) if _sl else 0.0, float(_tp) if _tp else 0.0)
                            if not is_liq and has_open_pos and abs(desired_units) > abs(curr_pos_u):
                                desired_units = curr_pos_u
                            raw_target_orders[symbol] = desired_units
                        else:
                            raw_target_orders[symbol] = curr_pos_u

                governed_targets = self.governor.apply_incremental_governor_scaling(
                    target_orders=raw_target_orders, current_positions=self.broker.positions,
                    current_prices=current_prices, portfolio_equity=current_portfolio_equity, leverage=self.broker.leverage
                )

                for symbol, target_units in governed_targets.items():
                    current_pos_units = self.broker.positions.get(symbol, {}).get('units', 0.0)
                    diff = self.resolver.compute_differential(symbol, target_units, current_pos_units)
                    if diff['is_trade']:
                        pending_orders[symbol] = target_units

        mask = (self.timestamps >= self.warmup_end_date) if self.warmup_end_date else np.ones(self.n_intervals, dtype=bool)
        peak_eq_series = pd.Series(self.out_strategy_eq[mask]).cummax().values
        strat_eq_series = self.out_strategy_eq[mask]
        dd_series = np.where(peak_eq_series > 0.0, (strat_eq_series - peak_eq_series) / peak_eq_series, 0.0)

        self.equity_curve_records = pd.DataFrame({
            'Master_Date': self.timestamps[mask],
            'Strategy_Equity': strat_eq_series,
            'Benchmark_Equity': self.out_bench_eq[mask],
            'Peak_Equity': peak_eq_series,
            'Mandate_Drawdown': dd_series,
            'Mandate_State': self.out_mandate_state[mask]
        })

    def _run_multi_strategy_portfolio_loop(self):
        pending_physical_orders: Dict[str, float] = {}
        pending_virtual_orders: Dict[str, Dict[str, float]] = {s_id: {} for s_id in self.virtual_ledgers}
        inactive_mins: Dict[str, int] = {sym: 0 for sym in self.target_assets}
        prev_timestamp: Optional[datetime.datetime] = None
        start_sim_time = self.timestamps[0] if self.n_intervals > 0 else datetime.datetime.min

        strat_ids = [str(s["strategy_id"]) for s in self.strategy_roster]
        peak_equity = float(self.broker.cash)
        curr_mandate_state = 0
        is_frozen = False
        warning_thresh = self.max_peak_drawdown_limit * self.warning_drawdown_ratio
        recovery_thresh = warning_thresh * (1.0 - self.recovery_drawdown_ratio)
        mandate_scale = self.exposure_scale_factor if self.mandate_enabled else 1.0
        spc_dust_threshold_usd = float(self.spc_config.get("dust_threshold_usd", 500.0))

        for i in range(self.n_intervals):
            timestamp = self.timestamps[i]
            row_vector = self.raw_data_matrix[i]

            step_mins = 1
            if i > 0:
                diff_m = int((timestamp - self.timestamps[i - 1]).total_seconds() // 60)
                step_mins = max(1, min(1440, diff_m))

            is_active_trading = True
            if self.warmup_end_date and timestamp < self.warmup_end_date:
                is_active_trading = False

            is_spc_virtual_warmup = False
            if self.spc_enabled:
                elapsed_days = (timestamp - start_sim_time).days
                if elapsed_days < self.spc_warmup_days:
                    is_spc_virtual_warmup = True

            current_open_prices: Dict[str, float] = {}
            current_close_prices: Dict[str, float] = {}
            for a_idx, symbol in enumerate(self.target_assets):
                open_col = self.asset_col_indices[a_idx, 0]
                close_col = self.asset_col_indices[a_idx, 3]
                op = row_vector[open_col] if open_col != -1 else (row_vector[close_col] if close_col != -1 else -1.0)
                cp = row_vector[close_col] if close_col != -1 else np.nan
                if not np.isnan(op) and op > 0.0:
                    current_open_prices[symbol] = float(op)
                if not np.isnan(cp) and cp > 0.0:
                    current_close_prices[symbol] = float(cp)

                liquid_col = self.asset_col_indices[a_idx, 5]
                is_liq = (row_vector[liquid_col] > 0.5) if liquid_col != -1 else True
                if is_liq:
                    inactive_mins[symbol] = 0
                else:
                    inactive_mins[symbol] += step_mins

                if (is_active_trading or is_spc_virtual_warmup) and not is_frozen and inactive_mins[symbol] >= 30:
                    any_fl = False
                    for s_id, ledger in self.virtual_ledgers.items():
                        if symbol in self.strat_assets[s_id] and self.strat_intraday_map.get(s_id, False):
                            v_u = ledger.positions.get(symbol, {}).get('units', 0.0)
                            if abs(v_u) > 1e-8 or abs(self.virtual_targets[s_id].get(symbol, 0.0)) > 1e-8:
                                if abs(v_u) > 1e-8 and symbol in current_close_prices:
                                    ledger.commit_virtual_fill(symbol, current_close_prices[symbol], 0.0, date=str(timestamp))
                                self.virtual_targets[s_id][symbol] = 0.0
                                pending_virtual_orders[s_id].pop(symbol, None)
                                inst_or_dict = self.strat_instances[s_id]
                                if isinstance(inst_or_dict, dict) and symbol in inst_or_dict:
                                    inst = inst_or_dict[symbol]
                                    if hasattr(inst, 'position_state') and isinstance(inst.position_state, int):
                                        inst.position_state = (inst.position_state // 10) * 10 + 2
                                    if hasattr(inst, 'current_units'):
                                        inst.current_units = 0.0
                                any_fl = True
                    if any_fl and is_active_trading and not is_spc_virtual_warmup:
                        net_sym = sum(self.virtual_targets[s_id].get(symbol, 0.0) for s_id in self.virtual_targets)
                        curr_p_u = self.broker.positions.get(symbol, {}).get('units', 0.0)
                        if abs(net_sym - curr_p_u) > 1e-8 and symbol in current_close_prices:
                            self.broker.execute_order(
                                symbol=symbol, signal=1, price=current_close_prices[symbol],
                                target_units=net_sym, is_liquid=True, date=str(timestamp)
                            )
                        pending_physical_orders.pop(symbol, None)

            is_day_boundary = (prev_timestamp is not None) and (prev_timestamp.date() != timestamp.date())

            if not self.spc_enabled:
                is_rebalance_bar = False
                if prev_timestamp is not None:
                    is_rebalance_bar = _is_rebalance_boundary(prev_timestamp, timestamp, self.rebalance_freq)

                if is_rebalance_bar and is_active_trading and not is_frozen:
                    for symbol, pos in list(self.broker.positions.items()):
                        if abs(pos.get('units', 0.0)) > 1e-8:
                            open_p = current_open_prices.get(symbol, current_close_prices.get(symbol, 0.0))
                            if open_p > 0.0:
                                self.broker.execute_order(symbol, 1, open_p, target_units=0.0, is_liquid=True, date=str(timestamp))

                    for s_id, ledger in self.virtual_ledgers.items():
                        ledger.liquidate_all_to_flat(current_open_prices, date=str(timestamp))
                        inst_or_dict = self.strat_instances[s_id]
                        if isinstance(inst_or_dict, dict):
                            for sym_inst in inst_or_dict.values():
                                if hasattr(sym_inst, 'reset_state'):
                                    sym_inst.reset_state()
                        elif hasattr(inst_or_dict, 'reset_state'):
                            inst_or_dict.reset_state()

                        for sym in self.strat_assets[s_id]:
                            self.virtual_targets[s_id][sym] = 0.0

                    total_portfolio_cash = float(self.broker.cash)
                    for s_id, ledger in self.virtual_ledgers.items():
                        rebalanced_cap = total_portfolio_cash * ledger.allocation_pct
                        ledger.rebalance_capital(rebalanced_cap)

                    pending_physical_orders.clear()
                    for s_id in pending_virtual_orders:
                        pending_virtual_orders[s_id].clear()
            else:
                if is_day_boundary and not is_frozen:
                    for s_id, ledger in self.virtual_ledgers.items():
                        ledger.record_daily_close(str(prev_timestamp), current_close_prices)

                    min_returns_len = min(len(l.daily_returns) for l in self.virtual_ledgers.values()) if self.virtual_ledgers else 0
                    if min_returns_len >= 2:
                        lookback_w = min(min_returns_len, self.cluster_allocator.lookback_days)
                        returns_matrix = np.column_stack([
                            np.array(self.virtual_ledgers[s_id].daily_returns[-lookback_w:], dtype=np.float64)
                            for s_id in strat_ids
                        ])

                        current_exposures = {}
                        for s_id, ledger in self.virtual_ledgers.items():
                            e_val = 0.0
                            for sym, pos in ledger.positions.items():
                                u = abs(pos.get('units', 0.0))
                                p = current_close_prices.get(sym, pos.get('sim_entry_price', 0.0))
                                e_val += u * p
                            current_exposures[s_id] = e_val

                        current_port_eq = self.broker.get_portfolio_equity(current_close_prices) if is_active_trading else float(self.broker.cash)
                        if current_port_eq <= 0.0:
                            current_port_eq = float(self.broker.cash)

                        effective_spc_equity = current_port_eq * mandate_scale

                        alloc_state = self.cluster_allocator.allocate_portfolio_strategy_budgets(
                            strategy_ids=strat_ids,
                            returns_history_matrix=returns_matrix,
                            current_exposures=current_exposures,
                            account_equity=effective_spc_equity,
                            periods_per_year=252.0,
                            mandate_target_annual_vol=self.mandate_target_annual_vol if self.mandate_enabled else None,
                            mandate_exposure_scale=self.exposure_scale_factor if self.mandate_enabled else None
                        )

                        if alloc_state["rebalance_triggered"]:
                            self.active_strategy_budgets = alloc_state["target_budgets"]
                            for s_id in strat_ids:
                                target_cap = alloc_state["target_budgets"][s_id]
                                self.virtual_ledgers[s_id].cash = max(100.0, target_cap - sum(p['margin_reserved'] for p in self.virtual_ledgers[s_id].positions.values()))

            if pending_physical_orders and not is_spc_virtual_warmup and is_active_trading and not is_frozen:
                still_pending_phys = {}
                for symbol, net_target_units in pending_physical_orders.items():
                    open_val = current_open_prices.get(symbol)
                    if open_val is None or open_val <= 0.0:
                        still_pending_phys[symbol] = net_target_units
                        continue

                    self.broker.execute_order(
                        symbol=symbol, signal=1, price=open_val, target_units=net_target_units, is_liquid=True, date=str(timestamp)
                    )
                pending_physical_orders = still_pending_phys

            if (is_active_trading or is_spc_virtual_warmup) and not is_frozen:
                for s_id, v_orders in pending_virtual_orders.items():
                    if v_orders:
                        ledger = self.virtual_ledgers[s_id]
                        for symbol, v_target in list(v_orders.items()):
                            open_val = current_open_prices.get(symbol)
                            if open_val is not None and open_val > 0.0:
                                ledger.commit_virtual_fill(symbol, open_val, v_target, date=str(timestamp))
                        v_orders.clear()

            current_portfolio_equity = 0.0
            if is_active_trading:
                current_portfolio_equity = self.broker.get_portfolio_equity(current_close_prices)
                bench_val = row_vector[self.bench_idx] if self.has_combined_bench else current_portfolio_equity
                self.out_strategy_eq[i] = current_portfolio_equity
                self.out_bench_eq[i] = bench_val

                for s_id, ledger in self.virtual_ledgers.items():
                    strat_m2m = ledger.get_equity(current_close_prices)
                    self.out_per_strat_eq[s_id][i] = strat_m2m
                    self.out_per_strat_nav[s_id][i] = ledger.unit_nav

                if self.mandate_enabled:
                    if current_portfolio_equity > peak_equity:
                        peak_equity = current_portfolio_equity
                    current_dd = (current_portfolio_equity - peak_equity) / peak_equity if peak_equity > 0.0 else 0.0

                    if is_frozen or current_dd <= self.max_peak_drawdown_limit:
                        curr_mandate_state = 2
                        if not is_frozen:
                            is_frozen = True
                            for sym, pos in list(self.broker.positions.items()):
                                if abs(pos.get('units', 0.0)) > 1e-8:
                                    p_now = current_close_prices.get(sym, pos.get('sim_entry_price', 0.0))
                                    self.broker.execute_order(sym, 1, p_now, target_units=0.0, is_liquid=True, date=str(timestamp))
                            pending_physical_orders.clear()

                            for s_id, ledger in self.virtual_ledgers.items():
                                ledger.liquidate_all_to_flat(current_close_prices, date=str(timestamp))
                                for sym in self.strat_assets[s_id]:
                                    self.virtual_targets[s_id][sym] = 0.0
                            for s_id in pending_virtual_orders:
                                pending_virtual_orders[s_id].clear()
                    elif curr_mandate_state == 0 and current_dd <= warning_thresh:
                        curr_mandate_state = 1
                        for sym, pos in list(self.broker.positions.items()):
                            if abs(pos.get('units', 0.0)) > 1e-8:
                                p_now = current_close_prices.get(sym, pos.get('sim_entry_price', 0.0))
                                self.broker.execute_order(sym, 1, p_now, target_units=0.0, is_liquid=True, date=str(timestamp))
                        pending_physical_orders.clear()

                        for s_id, ledger in self.virtual_ledgers.items():
                            ledger.liquidate_all_to_flat(current_close_prices, date=str(timestamp))
                            for sym in self.strat_assets[s_id]:
                                self.virtual_targets[s_id][sym] = 0.0
                        for s_id in pending_virtual_orders:
                            pending_virtual_orders[s_id].clear()
                    elif curr_mandate_state == 1 and current_dd >= recovery_thresh:
                        curr_mandate_state = 0

                    self.out_mandate_state[i] = curr_mandate_state

            # Buffer updates and signal evaluations
            for s_cfg in self.strategy_roster:
                strategy_id = str(s_cfg["strategy_id"])
                s_tf = self.strat_timeframes[strategy_id]
                is_boundary_s = self.boundary_arrays[s_tf][i]
                s_assets = self.strat_assets[strategy_id]

                completed_bars_s: Dict[str, Dict[str, Any]] = {}
                asset_vols_s: Dict[str, float] = {}
                sym_liq_flags_s: Dict[str, bool] = {}

                for symbol in s_assets:
                    a_idx = self.target_assets.index(symbol)
                    close_col = self.asset_col_indices[a_idx, 3]
                    if close_col == -1:
                        continue
                    close_p = row_vector[close_col]
                    if np.isnan(close_p) or close_p <= 0.0:
                        continue

                    liquid_col = self.asset_col_indices[a_idx, 5]
                    is_liquid = (row_vector[liquid_col] > 0.5) if liquid_col != -1 else True
                    sym_liq_flags_s[symbol] = is_liquid

                    resampler = self.resamplers[(strategy_id, symbol)]

                    if is_liquid:
                        open_col = self.asset_col_indices[a_idx, 0]
                        high_col = self.asset_col_indices[a_idx, 1]
                        low_col = self.asset_col_indices[a_idx, 2]
                        m1_op = row_vector[open_col] if open_col != -1 else close_p
                        m1_hi = row_vector[high_col] if high_col != -1 else close_p
                        m1_lo = row_vector[low_col] if low_col != -1 else close_p

                        if resampler.current_open is None:
                            resampler.current_open = m1_op
                        resampler.current_high = max(resampler.current_high, m1_hi)
                        resampler.current_low = min(resampler.current_low, m1_lo)
                        resampler.current_close = close_p

                    if is_boundary_s and resampler.current_open is not None:
                        atr_col = self.asset_col_indices[a_idx, 4]
                        m1_atr = row_vector[atr_col] if atr_col != -1 else 0.0
                        completed_bars_s[symbol] = {
                            'Symbol': symbol,
                            'open': resampler.current_open, 'high': resampler.current_high,
                            'low': resampler.current_low, 'close': resampler.current_close,
                            'H1_ATR': m1_atr, 'ATR': m1_atr,
                            'timestamp': timestamp
                        }
                        vol_i = self.strat_budgeters[strategy_id].calculate_asset_volatility(resampler.current_close, m1_atr)
                        asset_vols_s[symbol] = vol_i
                        resampler.reset_accumulator()

                if completed_bars_s and not (is_active_trading or is_spc_virtual_warmup):
                    inst_or_dict = self.strat_instances[strategy_id]
                    if isinstance(inst_or_dict, dict):
                        for symbol, bar in completed_bars_s.items():
                            if sym_liq_flags_s.get(symbol, True):
                                inst_or_dict[symbol].generate_signal(bar, 0.0)
                    else:
                        inst_or_dict.generate_signals(completed_bars=completed_bars_s, portfolio_equity=0.0, allocated_budgets={})

                if completed_bars_s and (is_active_trading or is_spc_virtual_warmup) and not is_frozen and (current_portfolio_equity > 0.0 or is_spc_virtual_warmup):
                    mandate_multiplier = 0.50 if (self.mandate_enabled and curr_mandate_state == 1) else 1.0
                    strat_virtual_eq = self.virtual_ledgers[strategy_id].get_equity(current_close_prices)

                    if self.spc_enabled:
                        s_budget_cap = self.active_strategy_budgets.get(strategy_id, strat_virtual_eq) * mandate_multiplier
                    else:
                        s_budget_cap = strat_virtual_eq * mandate_multiplier

                    strat_budgets = self.strat_budgeters[strategy_id].allocate_budgets(
                        total_equity=s_budget_cap, leverage=1.0 if self.spc_enabled else self.broker.leverage, asset_volatilities=asset_vols_s,
                        exposure_scale_factor=self.exposure_scale_factor if (self.mandate_enabled and not self.spc_enabled) else 1.0
                    )

                    inst_or_dict = self.strat_instances[strategy_id]
                    if isinstance(inst_or_dict, dict):
                        for symbol, bar in completed_bars_s.items():
                            curr_v_u = self.virtual_ledgers[strategy_id].positions.get(symbol, {}).get('units', 0.0)
                            has_open_v = abs(curr_v_u) > 1e-8
                            is_liq = sym_liq_flags_s.get(symbol, True)

                            if is_liq or has_open_v:
                                c_i = strat_budgets.get(symbol, s_budget_cap / max(1, len(s_assets)))
                                sig_payload = inst_or_dict[symbol].generate_signal(bar, c_i)
                                desired_u = float(sig_payload.get("target_units", 0.0)) if isinstance(sig_payload, dict) else float(sig_payload)
                                if not is_liq and has_open_v and abs(desired_u) > abs(curr_v_u):
                                    desired_u = curr_v_u
                                self.virtual_targets[strategy_id][symbol] = desired_u
                            else:
                                self.virtual_targets[strategy_id][symbol] = curr_v_u
                    else:
                        port_signals = inst_or_dict.generate_signals(
                            completed_bars=completed_bars_s, portfolio_equity=s_budget_cap, allocated_budgets=strat_budgets
                        )
                        if isinstance(port_signals, dict):
                            for symbol, units in port_signals.items():
                                u_val = float(units) if units is not None else 0.0
                                self.virtual_targets[strategy_id][symbol] = u_val

            if is_active_trading and not is_frozen and (current_portfolio_equity > 0.0 or is_spc_virtual_warmup):
                for s_id, v_targets in self.virtual_targets.items():
                    for sym, v_target in v_targets.items():
                        curr_v_units = self.virtual_ledgers[s_id].positions.get(sym, {}).get('units', 0.0)
                        if abs(v_target - curr_v_units) > 1e-8:
                            pending_virtual_orders[s_id][sym] = v_target

                if not is_spc_virtual_warmup:
                    net_targets = {sym: 0.0 for sym in self.target_assets}
                    for s_id, v_targets in self.virtual_targets.items():
                        for sym, u in v_targets.items():
                            if sym in net_targets:
                                net_targets[sym] += u

                    governed_net_targets = self.governor.apply_incremental_governor_scaling(
                        target_orders=net_targets, current_positions=self.broker.positions,
                        current_prices=current_close_prices, portfolio_equity=current_portfolio_equity,
                        leverage=self.broker.leverage
                    )

                    for sym in net_targets:
                        raw_n = abs(net_targets[sym])
                        gov_n = abs(governed_net_targets[sym])
                        if raw_n > 1e-8 and gov_n < raw_n - 1e-8:
                            ratio_sym = gov_n / raw_n
                            for s_id in self.virtual_targets:
                                if sym in self.virtual_targets[s_id]:
                                    self.virtual_targets[s_id][sym] *= ratio_sym
                        net_targets[sym] = governed_net_targets[sym]

                    if self.spc_enabled and current_portfolio_equity > 0.0:
                        net_notionals = {sym: abs(u * current_close_prices.get(sym, 0.0)) for sym, u in net_targets.items()}
                        margin_k = self.cluster_allocator.calculate_margin_gate_scaling(
                            target_asset_notionals=net_notionals,
                            account_equity=current_portfolio_equity,
                            default_margin_rate=1.0 / max(1.0, float(self.broker.leverage))
                        )
                        if margin_k < 1.0:
                            for sym in net_targets:
                                net_targets[sym] *= margin_k
                            for s_id in self.virtual_targets:
                                for sym in self.virtual_targets[s_id]:
                                    self.virtual_targets[s_id][sym] *= margin_k

                    for sym, net_target in net_targets.items():
                        curr_phys_units = self.broker.positions.get(sym, {}).get('units', 0.0)
                        diff = self.resolver.compute_differential(sym, net_target, curr_phys_units)

                        if diff['is_trade']:
                            is_full_exit = abs(net_target) < 1e-6
                            price_now = current_close_prices.get(sym, 0.0)
                            delta_notional = abs(diff['delta_units']) * price_now

                            if not is_full_exit and self.spc_enabled and delta_notional < spc_dust_threshold_usd:
                                continue

                            pending_physical_orders[sym] = net_target

            prev_timestamp = timestamp

        mask = (self.timestamps >= self.warmup_end_date) if self.warmup_end_date else np.ones(self.n_intervals, dtype=bool)
        peak_eq_series = pd.Series(self.out_strategy_eq[mask]).cummax().values
        strat_eq_series = self.out_strategy_eq[mask]
        dd_series = np.where(peak_eq_series > 0.0, (strat_eq_series - peak_eq_series) / peak_eq_series, 0.0)

        out_dict = {
            'Master_Date': self.timestamps[mask],
            'Strategy_Equity': strat_eq_series,
            'Benchmark_Equity': self.out_bench_eq[mask],
            'Peak_Equity': peak_eq_series,
            'Mandate_Drawdown': dd_series,
            'Mandate_State': self.out_mandate_state[mask]
        }
        for s_cfg in self.strategy_roster:
            s_id = str(s_cfg["strategy_id"])
            s_curve = self.out_per_strat_eq[s_id][mask]
            s_nav = self.out_per_strat_nav[s_id][mask]
            out_dict[f"Strategy_{s_id}_Equity"] = s_curve
            out_dict[f"Strategy_{s_id}_NAV"] = s_nav
            self.strategy_equity_curves[s_id] = pd.Series(s_curve, index=self.timestamps[mask])
            self.strategy_nav_curves[s_id] = pd.Series(s_nav, index=self.timestamps[mask])

        self.equity_curve_records = pd.DataFrame(out_dict)


# Backward-compatible alias
PortfolioEngine = CentralPortfolioEngine