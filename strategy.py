"""
Module E: Strategy Definition - Universal Operational Alpha Blueprint (V4.3 Production Core)
File Name: strategy.py
Role: Decoupled Multi-Asset Signal Generation, 2D OHLC Matrix Ingestion,
      Asset-Agnostic Dynamic ATR Normalization, Wilder's ADX Microstructure Filtering,
      Static Entry-Anchored TP/SL Locking, US Central/Eastern/UTC Dual-Clock Routing,
      and Encapsulated JIT Alpha Kernels.
Directives: Verbatim Complete-File Rule, Standardized 8-Section Layout, Zero-Boilerplate, Dual Python/JIT Interface

================================================================================
STANDARDIZED 8-SECTION BLUEPRINT FOR STRATEGY CLASSES
================================================================================
1. Class Declaration & Metadata (strategy_type_id: int, timezone: str, is_intraday_strategy: bool)
2. __init__(self, ...) (Accept hyperparameters, pack params, initialize deques)
3. pack_params(cls, params) -> (lookback_window, param_vector: np.ndarray)
4. CLASS-ENCAPSULATED JIT NUMERICAL KERNEL (evaluate_jit @njit with 2D OHLC)
5. STATE SYNCHRONIZATION HOOKS (sync_position_state, reset_state)
6. DEDICATED PYTHON HELPER METHODS (_check_entry, _check_exit, _calculate_position_size)
7. MASTER SIGNAL GENERATOR & ORCHESTRATOR (generate_signal with deque buffering)
8. DEFAULT PARAMETERS TEMPLATE (DEFAULT_PARAMS dict)
================================================================================
"""

import json
import math
import os
import sys
from typing import Dict, List, Tuple, Any, Optional
from collections import deque
import numpy as np
import pandas as pd
from numba import njit
from core_interfaces import Strategy, PortfolioStrategy


# =============================================================================
# STAGE 3 (STEP 6) — EXIT REASON CODES
# =============================================================================
# The JIT evaluation kernels return, alongside the new state and target units,
# the reason the bar's decision closed a position (0 = no exit decided on
# this bar) and the stop loss / take profit levels for the open position
# (0.0 when flat). trading_engine.py stores the levels at entry and labels
# the trade on close from the reason (Section 3.5).
EXIT_NONE = 0
EXIT_SL = 1
EXIT_TP = 2
EXIT_TIME = 3
EXIT_REASON_NAMES = {EXIT_NONE: None, EXIT_SL: "SL", EXIT_TP: "TP", EXIT_TIME: "TIME_EXIT"}


# ==============================================================================
# STRATEGY 1: Intraday_ORB_30 (OPENING RANGE IMBALANCE DRIFT, LONG ONLY)
# ==============================================================================
# Stage 3 (workflow run, ORB-30): Aman's own strategy, frozen spec
# specs/intraday-opening-range-imbalance-drift-orb-30_baseline.md.
# Inspired by the causal mechanism of Gao, Han, Li & Zhou (2018) — never a
# copy of the paper (alpha decay): the entry, exit and sizing below are
# Aman's feasible conditions for US100.cash, from his domain knowledge.
#
# Spec, line by line:
#   Entry — long only. Opening range 09:30:00-09:59:59 ET: OR_High = highest
#     High, OR_Low = lowest Low, OR_Width = OR_High - OR_Low. From 10:00:00 ET
#     until 14:00:00 ET, enter LONG on the first bar CLOSE > OR_High.
#     Maximum 1 entry per trading day, no re-entries.
#   Exits — hard stop at OR_Low placed immediately upon fill; limit at
#     OR_High + 1.5 x OR_Width; time exit: market exit immediately if the
#     position is open at 15:30:00 ET. Labels SL / TP / TIME_EXIT.
#   Sizing — 1.0% of portfolio equity per trade; cash risk budget =
#     equity x 0.01; dollar risk per contract = OR_Width x Point_Value;
#     size = max(1, floor(budget / dollar risk per contract)).
#   Parameters — opening range 30 min (09:30-10:00 ET), risk 1.0%,
#     TP multiple 1.5x OR_Width, time exit cutoff 15:30 ET, entry window
#     expiry 14:00 ET, entry bar timeframe 5 minutes, max entries/day 1.
#   Instruments — US100.cash only. Timeframes — 5-minute bars aggregated
#     from M1 data, US Regular Trading Hours 09:30-16:00 ET.
#
# Engine mapping (the engine's own conventions, shared by all strategies):
# - Bars are the engine's resampled 5-minute candles. A candle is evaluated
#   at the minute its last M1 row carries (boundary minute % 5 == 0), so the
#   candle evaluated at 09:30 aggregates the five M1 rows ending 09:30. The
#   OR is therefore the six candles evaluated at 09:30, 09:35, 09:40, 09:45,
#   09:50, 09:55 ET; the first candle that can trigger entry is the one
#   evaluated at 10:00 ET. The effective price window is shifted a few
#   minutes early versus the nominal clock window — a property of the
#   engine's resampler, not a deviation from the spec.
# - All clocks are ET minutes from midnight (the spec is written in ET);
#   this kernel does NOT convert to CT. minute_et and curr_day_id arrive
#   as ET already.
# - The entry signal fires on a candle close; the engine fills at the next
#   M1 bar's open (standard engine execution). SL / TP are the OR levels,
#   locked at entry — they do not depend on the fill price.
# - Exits are decided on candle closes (engine convention): TP / SL are
#   checked on the close, and the time exit fires on the first candle
#   evaluated at or after 15:30 ET, checked before TP / SL on that candle
#   (engine convention — the position open at 15:30 exits then).
# - Sizing against leveraged buying power (engine plumbing, NOT a spec
#   parameter): the engine hands the kernel allocated_equity, the
#   strategy's share of buying power — equity x leverage. The spec's 1%
#   risk is on true equity, so the risk budget is allocated_equity x
#   risk_pct / leverage. The requested size is then capped at 0.99 x
#   allocated_equity / close, floored to lot_step — the size the leveraged
#   account can actually hold. The spec's 1%-risk sizing on US100 implies
#   ~2.5x notional at the median OR width (measured Jan 2018: median OR
#   27.8 pts, price ~6700, implied 2.5x, range 1.3x-12.2x). At leverage 10
#   the cap only binds on the narrowest-OR days (implied >10x); without
#   the cap the engine's margin governor would silently scale the fill
#   down anyway. The cap makes the effective size explicit and auditable
#   here. Leverage is a config / broker decision, not a strategy change.
# - No look-ahead: every decision uses only candles up to and including
#   the current candle's close. The OR scan reads the six OR candles by
#   minute arithmetic from the current candle, never a future candle.
@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
# Phase 2 (Step 1): the five frozen Stage 5 variations are first-class
# strategy classes below (Intraday_ORB_30_TP1x / _Confirm / _Entry1200 /
# _NarrowOR / _OR15, type ids 2-6), each with its own JIT kernel path.
# The dispatcher routes them in evaluate_strategy_step_levels.


def _orb_range_jit(ohlc_window: np.ndarray, minute_et: int, bar_minutes: int,
                   or_start_et: int, or_end_et: int) -> Tuple[float, float, bool]:
    """Opening range of the current ET day, from the candle window.

    The six OR candles are the ones evaluated at or_start_et, or_start_et +
    bar_minutes, ... up to (not including) or_end_et. The candle evaluated
    at minute_et is the window's last row, so the candle evaluated at minute
    m sits (minute_et - m) // bar_minutes rows back. Returns
    (or_high, or_low, found); found is False when any OR candle is missing
    from the window or its minute is not yet complete (m >= minute_et).
    OHLC only — no volume column is read.
    """
    n_bars = ohlc_window.shape[0]
    or_high = -1e18
    or_low = 1e18
    m = or_start_et
    while m < or_end_et:
        if m >= minute_et:
            return 0.0, 0.0, False
        bars_back = (minute_et - m) // bar_minutes
        idx = n_bars - 1 - bars_back
        if idx < 0 or idx >= n_bars:
            return 0.0, 0.0, False
        h = ohlc_window[idx, 1]
        l = ohlc_window[idx, 2]
        if h > or_high:
            or_high = h
        if l < or_low:
            or_low = l
        m += bar_minutes
    if or_high <= -1e17 or or_low >= 1e17:
        return 0.0, 0.0, False
    return or_high, or_low, True


class Intraday_ORB_30(Strategy):
    """
    Strategy 4: Intraday Opening Range Imbalance Drift (ORB-30), long only.
    Source: Matteo Conte / Chart Fanatics & Gao, Han, Li, Zhou (2018, JFE)
      — mechanism only; entry / exit / sizing are Aman's own (see header).
    Category: Momentum / Slow Information Diffusion & Institutional
      Execution Slicing.
    Asset Support: US100.cash only (spec).
    Timeframe: 5-minute bars (09:30-16:00 ET session).
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 1
    timezone: str = "America/New_York"  # Spec is written in ET; kernel uses ET minutes directly.
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9. True = the signal
    # needs volume / spread / fundamentals, so it is rejected as a baseline.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 or_start_et: int = 570,
                 or_end_et: int = 600,
                 entry_start_et: int = 600,
                 entry_end_et: int = 840,
                 time_exit_et: int = 930,
                 risk_pct: float = 0.01,
                 tp_mult: float = 1.5,
                 bar_minutes: int = 5,
                 max_trades_daily: int = 1,
                 point_val: float = 1.0,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None,
                 leverage: float = 1.0):
        self.or_start_et = int(or_start_et)            # 09:30 ET = 9*60 + 30
        self.or_end_et = int(or_end_et)                # 10:00 ET = 10*60
        self.entry_start_et = int(entry_start_et)      # 10:00 ET
        self.entry_end_et = int(entry_end_et)          # 14:00 ET = 14*60
        self.time_exit_et = int(time_exit_et)          # 15:30 ET = 15*60 + 30
        self.risk_pct = float(risk_pct)                # 0.01 (1.0%)
        self.tp_mult = float(tp_mult)                  # 1.5x OR_Width
        self.bar_minutes = int(bar_minutes)            # 5-minute bars
        self.max_trades_daily = int(max_trades_daily)  # 1 entry per day
        # Stage 3 (Step 6, Section 3.10): point value and lot step come from
        # the instrument's entry in instruments.json when a symbol is given;
        # the registry wins over the point_val argument. Without a symbol the
        # arguments (US100 defaults) are kept as a fallback.
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01
        # Broker leverage (config simulation_settings, single source of
        # truth via main.py injection). The sizing cap is leverage-aware:
        # the account can hold leverage x equity in notional.
        self.leverage = float(leverage)

        self.lookback, self.param_vector = self.pack_params({
            'or_start_et': self.or_start_et,
            'or_end_et': self.or_end_et,
            'entry_start_et': self.entry_start_et,
            'entry_end_et': self.entry_end_et,
            'time_exit_et': self.time_exit_et,
            'risk_pct': self.risk_pct,
            'tp_mult': self.tp_mult,
            'bar_minutes': self.bar_minutes,
            'max_trades_daily': self.max_trades_daily,
            'point_val': self.point_val,
            'lot_step': self.lot_step,
            'leverage': self.leverage
        })

        self.bar_buffer = deque(maxlen=self.lookback)
        self.position_state = 0
        self.current_units = 0.0

    # --------------------------------------------------------------------------
    # 3. PARAMETER PACKER
    # --------------------------------------------------------------------------
    @classmethod
    def pack_params(cls, params: Optional[Dict[str, Any]] = None) -> Tuple[int, np.ndarray]:
        p = params or {}
        or_start_et = int(p.get('or_start_et', 570))              # 09:30 ET
        or_end_et = int(p.get('or_end_et', 600))                  # 10:00 ET
        entry_start_et = int(p.get('entry_start_et', 600))        # 10:00 ET
        entry_end_et = int(p.get('entry_end_et', 840))            # 14:00 ET
        time_exit_et = int(p.get('time_exit_et', 930))            # 15:30 ET
        risk_pct = float(p.get('risk_pct', 0.01))
        tp_mult = float(p.get('tp_mult', 1.5))
        bar_minutes = int(p.get('bar_minutes', 5))
        max_trades_daily = int(p.get('max_trades_daily', 1))
        point_val = float(p.get('point_val', 1.0))
        lot_step = float(p.get('lot_step', 0.01))
        leverage = float(p.get('leverage', 1.0))

        # 120 five-minute bars covers the full 78-bar RTH session plus
        # margin: at 15:30 ET the 09:30 OR candle sits 72 bars back, so the
        # window must hold at least 73 bars for the latest decision.
        required_lookback = 120

        # Param vector layout: [0] or_start_et, [1] or_end_et,
        # [2] entry_start_et, [3] entry_end_et, [4] time_exit_et,
        # [5] risk_pct, [6] tp_mult, [7] bar_minutes,
        # [8] max_trades_daily, [9] point_val, [10] lot_step,
        # [11] leverage (broker leverage; sizes the purchasing-power cap).
        param_vector = np.array([
            float(or_start_et),
            float(or_end_et),
            float(entry_start_et),
            float(entry_end_et),
            float(time_exit_et),
            risk_pct,
            tp_mult,
            float(bar_minutes),
            float(max_trades_daily),
            point_val,
            lot_step,
            leverage
        ], dtype=np.float64)

        return required_lookback, param_vector

    # --------------------------------------------------------------------------
    # 4. CLASS-ENCAPSULATED JIT NUMERICAL KERNEL (BARE-METAL C-EXECUTION)
    # --------------------------------------------------------------------------
    @staticmethod
    @njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
    def evaluate_jit(close_price: float,
                     ohlc_window: np.ndarray,
                     position_state: int,
                     current_units: float,
                     allocated_equity: float,
                     params: np.ndarray,
                     minute_et: int,
                     curr_day_id: int) -> Tuple[int, float, int, float, float]:
        """
        Numba-accelerated Intraday ORB-30 evaluation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). All clocks are ET minutes from
        midnight (0 to 1439); the spec is written in ET, so no CT conversion.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss and
        take_profit are the OR levels for the open position, 0.0 when flat.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        or_start_et = int(params[0])                # 570 (09:30 ET)
        or_end_et = int(params[1])                  # 600 (10:00 ET)
        entry_start_et = int(params[2])             # 600 (10:00 ET)
        entry_end_et = int(params[3])               # 840 (14:00 ET)
        time_exit_et = int(params[4])               # 930 (15:30 ET)
        risk_pct = params[5]                        # 0.01 (1.0%)
        tp_mult = params[6]                         # 1.5x OR_Width
        bar_minutes = int(params[7]) if len(params) > 7 and params[7] > 0.0 else 5
        max_trades_daily = int(params[8])           # 1
        point_val = params[9]                       # 1.0 ($/pt on US100.cash)
        lot_step = float(params[10]) if len(params) > 10 and params[10] > 0.0 else 0.01
        leverage = float(params[11]) if len(params) > 11 and params[11] > 0.0 else 1.0

        # ----------------------------------------------------------------------
        # COLLISION-FREE 64-BIT INTEGER STATE PACKING SCHEMA (ET minutes):
        # position_state = (stored_day * 100_000_000)
        #                + (entry_minute_et * 100)
        #                + (trades_today * 10)
        #                + state_code
        # entry_minute_et: 0..1439 (ET minute of entry signal candle)
        # state_code: 0 = Flat/Ready, 1 = Long Active, 2 = Exited/Blocked for Day
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        stored_day = position_state // 100_000_000
        rem = position_state % 100_000_000
        entry_minute_et = rem // 100
        rem2 = rem % 100
        trades_today = rem2 // 10
        state_code = rem2 % 10

        # Session reset on calendar day boundary with forced liquidation of open positions
        if stored_day != today_code:
            stored_day = today_code
            trades_today = 0
            entry_minute_et = 0
            if state_code == 1:
                state_code = 2
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + state_code)
                # Overnight carry flattened at the day boundary: a time exit.
                # (Unreachable in practice: the 15:30 ET time exit closes
                # every position the same day; this is the safety net.)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0

        n_bars = ohlc_window.shape[0]
        # The OR scan needs the six OR candles plus the current candle.
        if n_bars < 7:
            new_state = (stored_day * 100_000_000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (OR-LOCKED TP / SL, TIME EXIT)
        # ----------------------------------------------------------------------
        if state_code == 1:
            # 1. Hard time exit: first candle evaluated at or after 15:30 ET,
            #    checked before TP / SL on that candle (engine convention).
            #    The pre-session guard covers an overnight carry.
            if minute_et >= time_exit_et or minute_et < or_start_et:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # 2. Recompute the day's OR levels from the window (the levels
            #    are OR-anchored, not entry-price-anchored).
            or_high, or_low, or_found = _orb_range_jit(
                ohlc_window, minute_et, bar_minutes, or_start_et, or_end_et)
            if not or_found:
                # Defensive: entry required the OR, so the same-day OR stays
                # in the window while a position is open. Flatten rather than
                # hold a position with no levels.
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            or_width = or_high - or_low
            static_tp = or_high + (tp_mult * or_width)
            static_sl = or_low

            # 3. Take profit (checked before stop loss; TP > SL always since
            #    OR_Width > 0, so the two can never fire together).
            if close_price >= static_tp:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TP, static_sl, static_tp

            # 4. Stop loss.
            if close_price <= static_sl:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_SL, static_sl, static_tp

            # Hold position with locked entry_minute_et preserved.
            new_state = (stored_day * 100_000_000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + 1)
            return new_state, current_units, EXIT_NONE, static_sl, static_tp

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (LONG ONLY)
        # ----------------------------------------------------------------------
        # Time Window Gate: 10:00 ET <= minute_et < 14:00 ET (600 <= m < 840).
        # The 14:00 candle itself is outside the window: "until 14:00:00 ET"
        # means the last eligible candle is the 13:55 candle (closes 14:00).
        # Execution Gate: trades_today < max_trades_daily (1) and state_code == 0.
        if (entry_start_et <= minute_et < entry_end_et) and (trades_today < max_trades_daily) and (state_code == 0):
            or_high, or_low, or_found = _orb_range_jit(
                ohlc_window, minute_et, bar_minutes, or_start_et, or_end_et)
            if or_found:
                or_width = or_high - or_low
                # A flat opening range (width 0) has no breakout to trade
                # and would divide by zero in sizing.
                if or_width > 0.0 and close_price > or_high:
                    # Spec sizing: 1.0% equity risk; dollar risk per contract
                    # = OR_Width x Point_Value; size = max(1, floor(budget /
                    # dollar risk per contract)).
                    dollar_risk_per_unit = or_width * point_val
                    # allocated_equity is leveraged buying power (equity x
                    # leverage); the spec's 1% risk is on true equity.
                    cash_risk_budget = allocated_equity * risk_pct / leverage
                    raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                    spec_size = raw_units if raw_units > 1.0 else 1.0

                    # Purchasing-power cap (engine plumbing — see the class
                    # header): the spec size implies ~2.5x notional at the
                    # median OR width. Cap the requested size at 0.99 x
                    # allocated_equity / close, floored to lot_step
                    # (allocated_equity already includes leverage), so the
                    # fill is the size the account can actually hold
                    # instead of a silent governor scale-down.
                    target_u = spec_size
                    if allocated_equity > 0.0:
                        max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                        if target_u > max_cap_units:
                            target_u = max_cap_units
                    else:
                        target_u = 0.0

                    if target_u >= lot_step:
                        # Levels set at entry (Section 3.5): SL = OR_Low,
                        # TP = OR_High + 1.5 x OR_Width.
                        entry_sl = or_low
                        entry_tp = or_high + (tp_mult * or_width)

                        trades_today += 1
                        new_state = (stored_day * 100_000_000
                                     + minute_et * 100
                                     + trades_today * 10
                                     + 1)
                        return new_state, target_u, EXIT_NONE, entry_sl, entry_tp

        new_state = (stored_day * 100_000_000
                     + entry_minute_et * 100
                     + trades_today * 10
                     + state_code)
        return new_state, 0.0, EXIT_NONE, 0.0, 0.0

    # --------------------------------------------------------------------------
    # 5. STATE SYNCHRONIZATION HOOKS (MT5 RECOVERY)
    # --------------------------------------------------------------------------
    def sync_position_state(self, position_state: Any):
        if isinstance(position_state, (int, np.integer)):
            self.position_state = int(position_state)
        else:
            self.position_state = 0
        if (self.position_state % 10) == 0:
            self.current_units = 0.0

    def reset_state(self):
        self.position_state = 0
        self.current_units = 0.0
        self.bar_buffer.clear()

    # --------------------------------------------------------------------------
    # 6. DEDICATED PYTHON HELPER METHODS
    # --------------------------------------------------------------------------
    def _check_entry_condition(self, close_price: float, or_high: float,
                               minute_et: int, trades_today: int, state_code: int) -> bool:
        if trades_today >= self.max_trades_daily or state_code != 0:
            return False
        if minute_et < self.entry_start_et or minute_et >= self.entry_end_et:
            return False
        return close_price > or_high

    def _check_exit_condition(self, close_price: float, static_tp: float, static_sl: float, minute_et: int) -> bool:
        if minute_et >= self.time_exit_et or minute_et < self.or_start_et:
            return True
        if close_price >= static_tp or close_price <= static_sl:
            return True
        return False

    def _calculate_position_size(self, allocated_equity: float, or_width: float, close_price: float) -> float:
        """Spec sizing with the engine's purchasing-power cap (see the class header)."""
        if allocated_equity <= 0.0 or or_width <= 0.0:
            return 0.0
        dollar_risk_per_unit = or_width * self.point_val
        cash_risk_budget = allocated_equity * self.risk_pct / self.leverage
        raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit)
        spec_size = max(1.0, float(raw_units))
        max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / self.lot_step) * self.lot_step
        target_u = min(spec_size, max_cap_units)
        return float(target_u) if target_u >= self.lot_step else 0.0

    # --------------------------------------------------------------------------
    # 7. MASTER SIGNAL GENERATOR & ORCHESTRATOR
    # --------------------------------------------------------------------------
    def generate_signal(self, current_bar: Dict[str, Any], allocated_equity: float) -> Dict[str, Any]:
        close_p = current_bar.get('close')
        if close_p is None or close_p <= 0.0 or np.isnan(close_p):
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None, "exit_reason": None}

        open_p = current_bar.get('open', close_p)
        high_p = current_bar.get('high', close_p)
        low_p = current_bar.get('low', close_p)

        # Stage 3 (Step 6): OHLC only — the bar buffer is 4 columns, no volume.
        self.bar_buffer.append([float(open_p), float(high_p), float(low_p), float(close_p)])

        # 10 bars is enough for the earliest entry decision (the six OR
        # candles plus the current candle); the JIT guards the rest.
        if len(self.bar_buffer) < 10:
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None, "exit_reason": None}

        ts = current_bar.get('timestamp')
        dt = pd.to_datetime(ts)
        dt_et = dt.tz_localize('UTC').tz_convert('America/New_York') if dt.tz is None else dt.tz_convert('America/New_York')

        minute_et = dt_et.hour * 60 + dt_et.minute
        day_id = dt_et.year * 10000 + dt_et.month * 100 + dt_et.day

        ohlc_arr = np.array(list(self.bar_buffer), dtype=np.float64)

        new_state, target_u, exit_reason, stop_loss, take_profit = self.evaluate_jit(
            close_price=float(close_p),
            ohlc_window=ohlc_arr,
            position_state=self.position_state,
            current_units=self.current_units,
            allocated_equity=float(allocated_equity),
            params=self.param_vector,
            minute_et=minute_et,
            curr_day_id=day_id
        )

        self.position_state = new_state
        self.current_units = target_u
        # Stage 3 (Step 6): the payload carries the actual SL / TP levels for
        # the open position — never None while a position is open. Flat bars
        # report None. exit_reason is "SL" / "TP" / "TIME_EXIT" on the bar
        # whose decision closed the position, else None.
        return {"target_units": self.current_units,
                "stop_loss": float(stop_loss) if stop_loss > 0.0 else None,
                "take_profit": float(take_profit) if take_profit > 0.0 else None,
                "exit_reason": EXIT_REASON_NAMES.get(exit_reason)}

    # --------------------------------------------------------------------------
    # 8. DEFAULT PARAMETERS TEMPLATE
    # --------------------------------------------------------------------------
    # DEFAULT_PARAMS = {
    #     'or_start_et': 570,
    #     'or_end_et': 600,
    #     'entry_start_et': 600,
    #     'entry_end_et': 840,
    #     'time_exit_et': 930,
    #     'risk_pct': 0.01,
    #     'tp_mult': 1.5,
    #     'bar_minutes': 5,
    #     'max_trades_daily': 1,
    #     'point_val': 1.0,
    #     'leverage': 1.0
    # }


# ==============================================================================
# PHASE 2 (STEP 1) — ORB-30 VARIATIONS AS FIRST-CLASS STRATEGIES
# ==============================================================================
# The five frozen Stage 5 variations, each its own strategy class with its
# own type_id and its own JIT kernel path. Type ids follow variation order
# (1 is the baseline Intraday_ORB_30 above):
#   2 = V1 TP 1.0x — thin subclass: only tp_mult differs, inherits the kernel.
#   3 = V2 confirm margin — own kernel: close > OR_High + 0.25 x OR_Width.
#   4 = V3 entry ends 12:00 — thin subclass: only entry_end_et differs.
#   5 = V4 skip OR_Width > 50 — own kernel: width filter on entry.
#   6 = V5 15-minute OR — thin subclass: or_end_et / entry_start_et 585.
# A thin subclass FORCES its defining parameters in pack_params and
# __init__ (plain assignment, not setdefault): the caller's params carry
# the baseline values (tp_mult 1.5, entry_end_et 840, ...), so a default
# would never take effect. The class IS the variation; its defining
# parameters are not overridable by accident. All other parameters flow
# through unchanged. The dispatcher routes each type_id to its kernel
# below; the engine's param matrix pads shorter vectors with zeros, so
# the 13-length V2/V4 vectors need no engine change.
# Stage 5 numbers these must reproduce exactly (validation_report_orb30):
#   V1 643 trades / -$85.64 / PF 0.714, V2 512 / -$69.58 / 0.806,
#   V3 577 / -$77.19 / 0.797, V4 80 / -$363.41 / 0.450,
#   V5 737 / -$101.93 / 0.721.


class Intraday_ORB_30_TP1x(Intraday_ORB_30):
    """V1: take profit at 1.0x OR_Width instead of 1.5x.

    Parameter-only change: the inherited kernel runs unchanged.
    """
    strategy_type_id = 2

    def __init__(self, *args, **kwargs):
        kwargs['tp_mult'] = 1.0
        super().__init__(*args, **kwargs)

    @classmethod
    def pack_params(cls, params=None):
        p = dict(params or {})
        p['tp_mult'] = 1.0
        return super().pack_params(p)


class ORB30_VariantBase(Intraday_ORB_30):
    """Shared Python-path helper for the rule-changing variants (V2, V4).

    The JIT kernels below are per-class; this base exists only so the
    Python fallback loop (generate_signal) behaves exactly like the JIT
    path: the JIT kernel evaluates only once 120 five-minute candles have
    accumulated, so the guard here is 120, not the base class's 10.
    Not a strategy itself — subclasses set their own type_id.
    """
    strategy_type_id = 0

    def generate_signal(self, current_bar: Dict[str, Any], allocated_equity: float) -> Dict[str, Any]:
        close_p = current_bar.get('close')
        if close_p is None or close_p <= 0.0 or np.isnan(close_p):
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None, "exit_reason": None}

        open_p = current_bar.get('open', close_p)
        high_p = current_bar.get('high', close_p)
        low_p = current_bar.get('low', close_p)

        # Stage 3 (Step 6): OHLC only — the bar buffer is 4 columns, no volume.
        self.bar_buffer.append([float(open_p), float(high_p), float(low_p), float(close_p)])

        # Variants run through the Python fallback loop, whose
        # generate_signal would otherwise evaluate after 10 bars.
        # The JIT kernel only evaluates once 120 five-minute candles
        # have accumulated, so the guard is 120 here: a variant must
        # behave exactly as the baseline would with the modified
        # entry rule, with no day-1 artifact. The equivalence check
        # in main() proves the two paths agree.
        if len(self.bar_buffer) < 120:
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None, "exit_reason": None}

        ts = current_bar.get('timestamp')
        dt = pd.to_datetime(ts)
        dt_et = dt.tz_localize('UTC').tz_convert('America/New_York') if dt.tz is None else dt.tz_convert('America/New_York')

        minute_et = dt_et.hour * 60 + dt_et.minute
        day_id = dt_et.year * 10000 + dt_et.month * 100 + dt_et.day

        ohlc_arr = np.array(list(self.bar_buffer), dtype=np.float64)

        new_state, target_u, exit_reason, stop_loss, take_profit = self.evaluate_jit(
            close_price=float(close_p),
            ohlc_window=ohlc_arr,
            position_state=self.position_state,
            current_units=self.current_units,
            allocated_equity=float(allocated_equity),
            params=self.param_vector,
            minute_et=minute_et,
            curr_day_id=day_id
        )

        self.position_state = new_state
        self.current_units = target_u
        # Stage 3 (Step 6): the payload carries the actual SL / TP levels for
        # the open position — never None while a position is open. Flat bars
        # report None. exit_reason is "SL" / "TP" / "TIME_EXIT" on the bar
        # whose decision closed the position, else None.
        return {"target_units": self.current_units,
                "stop_loss": float(stop_loss) if stop_loss > 0.0 else None,
                "take_profit": float(take_profit) if take_profit > 0.0 else None,
                "exit_reason": EXIT_REASON_NAMES.get(exit_reason)}


class Intraday_ORB_30_Confirm(ORB30_VariantBase):
    """V2: entry needs close > OR_High + 0.25x OR_Width.

    Own JIT kernel: the base kernel with only the entry condition
    changed. The margin lives in the param vector (params[12]), set
    from this class attribute by pack_params.
    """
    strategy_type_id = 3
    confirm_margin = 0.25

    @classmethod
    def pack_params(cls, params=None):
        lookback, vec = super().pack_params(params)
        extra = np.array([float(cls.confirm_margin)], dtype=np.float64)
        return lookback, np.concatenate([vec, extra])

    @staticmethod
    @njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
    def evaluate_jit(close_price: float,
                     ohlc_window: np.ndarray,
                     position_state: int,
                     current_units: float,
                     allocated_equity: float,
                     params: np.ndarray,
                     minute_et: int,
                     curr_day_id: int) -> Tuple[int, float, int, float, float]:
        """
        Numba-accelerated Intraday ORB-30 Confirm (V2) evaluation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). All clocks are ET minutes from
        midnight (0 to 1439); the spec is written in ET, so no CT conversion.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss and
        take_profit are the OR levels for the open position, 0.0 when flat.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        or_start_et = int(params[0])                # 570 (09:30 ET)
        or_end_et = int(params[1])                  # 600 (10:00 ET)
        entry_start_et = int(params[2])             # 600 (10:00 ET)
        entry_end_et = int(params[3])               # 840 (14:00 ET)
        time_exit_et = int(params[4])               # 930 (15:30 ET)
        risk_pct = params[5]                        # 0.01 (1.0%)
        tp_mult = params[6]                         # 1.5x OR_Width
        bar_minutes = int(params[7]) if len(params) > 7 and params[7] > 0.0 else 5
        max_trades_daily = int(params[8])           # 1
        point_val = params[9]                       # 1.0 ($/pt on US100.cash)
        lot_step = float(params[10]) if len(params) > 10 and params[10] > 0.0 else 0.01
        leverage = float(params[11]) if len(params) > 11 and params[11] > 0.0 else 1.0
        confirm_margin = float(params[12]) if len(params) > 12 else 0.0

        # ----------------------------------------------------------------------
        # COLLISION-FREE 64-BIT INTEGER STATE PACKING SCHEMA (ET minutes):
        # position_state = (stored_day * 100_000_000)
        #                + (entry_minute_et * 100)
        #                + (trades_today * 10)
        #                + state_code
        # entry_minute_et: 0..1439 (ET minute of entry signal candle)
        # state_code: 0 = Flat/Ready, 1 = Long Active, 2 = Exited/Blocked for Day
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        stored_day = position_state // 100_000_000
        rem = position_state % 100_000_000
        entry_minute_et = rem // 100
        rem2 = rem % 100
        trades_today = rem2 // 10
        state_code = rem2 % 10

        # Session reset on calendar day boundary with forced liquidation of open positions
        if stored_day != today_code:
            stored_day = today_code
            trades_today = 0
            entry_minute_et = 0
            if state_code == 1:
                state_code = 2
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + state_code)
                # Overnight carry flattened at the day boundary: a time exit.
                # (Unreachable in practice: the 15:30 ET time exit closes
                # every position the same day; this is the safety net.)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0

        n_bars = ohlc_window.shape[0]
        # The OR scan needs the six OR candles plus the current candle.
        if n_bars < 7:
            new_state = (stored_day * 100_000_000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (OR-LOCKED TP / SL, TIME EXIT)
        # ----------------------------------------------------------------------
        if state_code == 1:
            # 1. Hard time exit: first candle evaluated at or after 15:30 ET,
            #    checked before TP / SL on that candle (engine convention).
            #    The pre-session guard covers an overnight carry.
            if minute_et >= time_exit_et or minute_et < or_start_et:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # 2. Recompute the day's OR levels from the window (the levels
            #    are OR-anchored, not entry-price-anchored).
            or_high, or_low, or_found = _orb_range_jit(
                ohlc_window, minute_et, bar_minutes, or_start_et, or_end_et)
            if not or_found:
                # Defensive: entry required the OR, so the same-day OR stays
                # in the window while a position is open. Flatten rather than
                # hold a position with no levels.
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            or_width = or_high - or_low
            static_tp = or_high + (tp_mult * or_width)
            static_sl = or_low

            # 3. Take profit (checked before stop loss; TP > SL always since
            #    OR_Width > 0, so the two can never fire together).
            if close_price >= static_tp:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TP, static_sl, static_tp

            # 4. Stop loss.
            if close_price <= static_sl:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_SL, static_sl, static_tp

            # Hold position with locked entry_minute_et preserved.
            new_state = (stored_day * 100_000_000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + 1)
            return new_state, current_units, EXIT_NONE, static_sl, static_tp

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (LONG ONLY)
        # ----------------------------------------------------------------------
        # Time Window Gate: 10:00 ET <= minute_et < 14:00 ET (600 <= m < 840).
        # The 14:00 candle itself is outside the window: "until 14:00:00 ET"
        # means the last eligible candle is the 13:55 candle (closes 14:00).
        # Execution Gate: trades_today < max_trades_daily (1) and state_code == 0.
        if (entry_start_et <= minute_et < entry_end_et) and (trades_today < max_trades_daily) and (state_code == 0):
            or_high, or_low, or_found = _orb_range_jit(
                ohlc_window, minute_et, bar_minutes, or_start_et, or_end_et)
            if or_found:
                or_width = or_high - or_low
                # A flat opening range (width 0) has no breakout to trade
                # and would divide by zero in sizing.
                if or_width > 0.0 and close_price > or_high + confirm_margin * or_width:
                    # Spec sizing: 1.0% equity risk; dollar risk per contract
                    # = OR_Width x Point_Value; size = max(1, floor(budget /
                    # dollar risk per contract)).
                    dollar_risk_per_unit = or_width * point_val
                    # allocated_equity is leveraged buying power (equity x
                    # leverage); the spec's 1% risk is on true equity.
                    cash_risk_budget = allocated_equity * risk_pct / leverage
                    raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                    spec_size = raw_units if raw_units > 1.0 else 1.0

                    # Purchasing-power cap (engine plumbing — see the class
                    # header): the spec size implies ~2.5x notional at the
                    # median OR width. Cap the requested size at 0.99 x
                    # allocated_equity / close, floored to lot_step
                    # (allocated_equity already includes leverage), so the
                    # fill is the size the account can actually hold
                    # instead of a silent governor scale-down.
                    target_u = spec_size
                    if allocated_equity > 0.0:
                        max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                        if target_u > max_cap_units:
                            target_u = max_cap_units
                    else:
                        target_u = 0.0

                    if target_u >= lot_step:
                        # Levels set at entry (Section 3.5): SL = OR_Low,
                        # TP = OR_High + 1.5 x OR_Width.
                        entry_sl = or_low
                        entry_tp = or_high + (tp_mult * or_width)

                        trades_today += 1
                        new_state = (stored_day * 100_000_000
                                     + minute_et * 100
                                     + trades_today * 10
                                     + 1)
                        return new_state, target_u, EXIT_NONE, entry_sl, entry_tp

        new_state = (stored_day * 100_000_000
                     + entry_minute_et * 100
                     + trades_today * 10
                     + state_code)
        return new_state, 0.0, EXIT_NONE, 0.0, 0.0


class Intraday_ORB_30_Entry1200(Intraday_ORB_30):
    """V3: the entry window ends at 12:00 ET instead of 14:00 ET.

    Parameter-only change: the inherited kernel runs unchanged.
    """
    strategy_type_id = 4

    def __init__(self, *args, **kwargs):
        kwargs['entry_end_et'] = 720
        super().__init__(*args, **kwargs)

    @classmethod
    def pack_params(cls, params=None):
        p = dict(params or {})
        p['entry_end_et'] = 720
        return super().pack_params(p)


class Intraday_ORB_30_NarrowOR(ORB30_VariantBase):
    """V4: skip days with OR_Width > 50 points.

    Own JIT kernel: the base kernel with only the entry condition
    changed. The cap lives in the param vector (params[12]), set
    from this class attribute by pack_params.
    """
    strategy_type_id = 5
    max_or_width = 50.0

    @classmethod
    def pack_params(cls, params=None):
        lookback, vec = super().pack_params(params)
        extra = np.array([float(cls.max_or_width)], dtype=np.float64)
        return lookback, np.concatenate([vec, extra])

    @staticmethod
    @njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
    def evaluate_jit(close_price: float,
                     ohlc_window: np.ndarray,
                     position_state: int,
                     current_units: float,
                     allocated_equity: float,
                     params: np.ndarray,
                     minute_et: int,
                     curr_day_id: int) -> Tuple[int, float, int, float, float]:
        """
        Numba-accelerated Intraday ORB-30 Narrow OR (V4) evaluation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). All clocks are ET minutes from
        midnight (0 to 1439); the spec is written in ET, so no CT conversion.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss and
        take_profit are the OR levels for the open position, 0.0 when flat.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        or_start_et = int(params[0])                # 570 (09:30 ET)
        or_end_et = int(params[1])                  # 600 (10:00 ET)
        entry_start_et = int(params[2])             # 600 (10:00 ET)
        entry_end_et = int(params[3])               # 840 (14:00 ET)
        time_exit_et = int(params[4])               # 930 (15:30 ET)
        risk_pct = params[5]                        # 0.01 (1.0%)
        tp_mult = params[6]                         # 1.5x OR_Width
        bar_minutes = int(params[7]) if len(params) > 7 and params[7] > 0.0 else 5
        max_trades_daily = int(params[8])           # 1
        point_val = params[9]                       # 1.0 ($/pt on US100.cash)
        lot_step = float(params[10]) if len(params) > 10 and params[10] > 0.0 else 0.01
        leverage = float(params[11]) if len(params) > 11 and params[11] > 0.0 else 1.0
        max_or_width = float(params[12]) if len(params) > 12 else 0.0

        # ----------------------------------------------------------------------
        # COLLISION-FREE 64-BIT INTEGER STATE PACKING SCHEMA (ET minutes):
        # position_state = (stored_day * 100_000_000)
        #                + (entry_minute_et * 100)
        #                + (trades_today * 10)
        #                + state_code
        # entry_minute_et: 0..1439 (ET minute of entry signal candle)
        # state_code: 0 = Flat/Ready, 1 = Long Active, 2 = Exited/Blocked for Day
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        stored_day = position_state // 100_000_000
        rem = position_state % 100_000_000
        entry_minute_et = rem // 100
        rem2 = rem % 100
        trades_today = rem2 // 10
        state_code = rem2 % 10

        # Session reset on calendar day boundary with forced liquidation of open positions
        if stored_day != today_code:
            stored_day = today_code
            trades_today = 0
            entry_minute_et = 0
            if state_code == 1:
                state_code = 2
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + state_code)
                # Overnight carry flattened at the day boundary: a time exit.
                # (Unreachable in practice: the 15:30 ET time exit closes
                # every position the same day; this is the safety net.)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0

        n_bars = ohlc_window.shape[0]
        # The OR scan needs the six OR candles plus the current candle.
        if n_bars < 7:
            new_state = (stored_day * 100_000_000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (OR-LOCKED TP / SL, TIME EXIT)
        # ----------------------------------------------------------------------
        if state_code == 1:
            # 1. Hard time exit: first candle evaluated at or after 15:30 ET,
            #    checked before TP / SL on that candle (engine convention).
            #    The pre-session guard covers an overnight carry.
            if minute_et >= time_exit_et or minute_et < or_start_et:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # 2. Recompute the day's OR levels from the window (the levels
            #    are OR-anchored, not entry-price-anchored).
            or_high, or_low, or_found = _orb_range_jit(
                ohlc_window, minute_et, bar_minutes, or_start_et, or_end_et)
            if not or_found:
                # Defensive: entry required the OR, so the same-day OR stays
                # in the window while a position is open. Flatten rather than
                # hold a position with no levels.
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            or_width = or_high - or_low
            static_tp = or_high + (tp_mult * or_width)
            static_sl = or_low

            # 3. Take profit (checked before stop loss; TP > SL always since
            #    OR_Width > 0, so the two can never fire together).
            if close_price >= static_tp:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TP, static_sl, static_tp

            # 4. Stop loss.
            if close_price <= static_sl:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_SL, static_sl, static_tp

            # Hold position with locked entry_minute_et preserved.
            new_state = (stored_day * 100_000_000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + 1)
            return new_state, current_units, EXIT_NONE, static_sl, static_tp

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (LONG ONLY)
        # ----------------------------------------------------------------------
        # Time Window Gate: 10:00 ET <= minute_et < 14:00 ET (600 <= m < 840).
        # The 14:00 candle itself is outside the window: "until 14:00:00 ET"
        # means the last eligible candle is the 13:55 candle (closes 14:00).
        # Execution Gate: trades_today < max_trades_daily (1) and state_code == 0.
        if (entry_start_et <= minute_et < entry_end_et) and (trades_today < max_trades_daily) and (state_code == 0):
            or_high, or_low, or_found = _orb_range_jit(
                ohlc_window, minute_et, bar_minutes, or_start_et, or_end_et)
            if or_found:
                or_width = or_high - or_low
                # A flat opening range (width 0) has no breakout to trade
                # and would divide by zero in sizing.
                if or_width > 0.0 and close_price > or_high and (max_or_width <= 0.0 or or_width <= max_or_width):
                    # Spec sizing: 1.0% equity risk; dollar risk per contract
                    # = OR_Width x Point_Value; size = max(1, floor(budget /
                    # dollar risk per contract)).
                    dollar_risk_per_unit = or_width * point_val
                    # allocated_equity is leveraged buying power (equity x
                    # leverage); the spec's 1% risk is on true equity.
                    cash_risk_budget = allocated_equity * risk_pct / leverage
                    raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                    spec_size = raw_units if raw_units > 1.0 else 1.0

                    # Purchasing-power cap (engine plumbing — see the class
                    # header): the spec size implies ~2.5x notional at the
                    # median OR width. Cap the requested size at 0.99 x
                    # allocated_equity / close, floored to lot_step
                    # (allocated_equity already includes leverage), so the
                    # fill is the size the account can actually hold
                    # instead of a silent governor scale-down.
                    target_u = spec_size
                    if allocated_equity > 0.0:
                        max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                        if target_u > max_cap_units:
                            target_u = max_cap_units
                    else:
                        target_u = 0.0

                    if target_u >= lot_step:
                        # Levels set at entry (Section 3.5): SL = OR_Low,
                        # TP = OR_High + 1.5 x OR_Width.
                        entry_sl = or_low
                        entry_tp = or_high + (tp_mult * or_width)

                        trades_today += 1
                        new_state = (stored_day * 100_000_000
                                     + minute_et * 100
                                     + trades_today * 10
                                     + 1)
                        return new_state, target_u, EXIT_NONE, entry_sl, entry_tp

        new_state = (stored_day * 100_000_000
                     + entry_minute_et * 100
                     + trades_today * 10
                     + state_code)
        return new_state, 0.0, EXIT_NONE, 0.0, 0.0


class Intraday_ORB_30_OR15(Intraday_ORB_30):
    """V5: a 15-minute opening range (09:30-09:45 ET) instead of 30 minutes.

    Parameter-only change: the inherited kernel runs unchanged.
    """
    strategy_type_id = 6

    def __init__(self, *args, **kwargs):
        kwargs['or_end_et'] = 585
        kwargs['entry_start_et'] = 585
        super().__init__(*args, **kwargs)

    @classmethod
    def pack_params(cls, params=None):
        p = dict(params or {})
        p['or_end_et'] = 585
        p['entry_start_et'] = 585
        return super().pack_params(p)


# ==============================================================================
# UNIVERSAL STRATEGY METADATA RESOLVER
# ==============================================================================
def resolve_strategy_meta(strategy_target: Any, params: Optional[Dict[str, Any]] = None) -> Tuple[int, int, np.ndarray]:
    """
    Dynamically resolves strategy metadata (type_id, lookback, and param_vector).
    """
    if isinstance(strategy_target, str):
        curr_module = sys.modules[__name__]
        strat_cls = getattr(curr_module, strategy_target, None)
        if strat_cls is None:
            strat_cls = ACTIVE_STRATEGY
    elif isinstance(strategy_target, type):
        strat_cls = strategy_target
    else:
        strat_cls = strategy_target.__class__

    type_id = int(getattr(strat_cls, 'strategy_type_id', 0))

    if hasattr(strat_cls, 'pack_params'):
        lookback, param_vector = strat_cls.pack_params(params)
    else:
        p = params or {}
        window = int(p.get('window', 50))
        lookback = max(1, window)
        param_vector = np.array([float(window)], dtype=np.float64)

    return type_id, int(lookback), np.ascontiguousarray(param_vector, dtype=np.float64)


def resolve_strategy_intraday_flag(strategy_target: Any) -> bool:
    """
    Dynamically resolves whether a strategy class is strictly intraday (no overnight/weekend holding).
    """
    if isinstance(strategy_target, str):
        curr_module = sys.modules[__name__]
        strat_cls = getattr(curr_module, strategy_target, None)
        if strat_cls is None:
            strat_cls = ACTIVE_STRATEGY
    elif isinstance(strategy_target, type):
        strat_cls = strategy_target
    else:
        strat_cls = strategy_target.__class__

    return bool(getattr(strat_cls, 'is_intraday_strategy', False))


# ==============================================================================
# CENTRAL JIT STRATEGY DISPATCHER
# ==============================================================================

# Module-level static pointers for direct JIT execution
_intraday_orb_30_eval = Intraday_ORB_30.evaluate_jit
_intraday_orb_30_tp1x_eval = Intraday_ORB_30_TP1x.evaluate_jit
_intraday_orb_30_confirm_eval = Intraday_ORB_30_Confirm.evaluate_jit
_intraday_orb_30_entry1200_eval = Intraday_ORB_30_Entry1200.evaluate_jit
_intraday_orb_30_narrow_eval = Intraday_ORB_30_NarrowOR.evaluate_jit
_intraday_orb_30_or15_eval = Intraday_ORB_30_OR15.evaluate_jit


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def evaluate_strategy_step_levels(strat_type: int,
                                  close_price: float,
                                  ohlc_window: np.ndarray,
                                  position_state: int,
                                  current_units: float,
                                  allocated_equity: float,
                                  params: np.ndarray,
                                  minute_utc: int = 0,
                                  day_utc: int = 0,
                                  minute_et: int = 0,
                                  day_et: int = 0) -> Tuple[int, float, int, float, float]:
    """
    Central JIT Strategy Dispatcher (with exit levels):
    Routes integer strat_type directly to the static evaluate_jit method and
    returns (new_state, target_units, exit_reason, stop_loss, take_profit).
    """
    if strat_type == 1:
        return _intraday_orb_30_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 2:
        return _intraday_orb_30_tp1x_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 3:
        return _intraday_orb_30_confirm_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 4:
        return _intraday_orb_30_entry1200_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 5:
        return _intraday_orb_30_narrow_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 6:
        return _intraday_orb_30_or15_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )

    return position_state, current_units, EXIT_NONE, 0.0, 0.0


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def evaluate_strategy_step(strat_type: int,
                           close_price: float,
                           ohlc_window: np.ndarray,
                           position_state: int,
                           current_units: float,
                           allocated_equity: float,
                           params: np.ndarray,
                           minute_utc: int = 0,
                           day_utc: int = 0,
                           minute_et: int = 0,
                           day_et: int = 0) -> Tuple[int, float]:
    """
    Central JIT Strategy Dispatcher:
    Routes integer strat_type directly to the static evaluate_jit method.
    Kept for backward compatibility (2-tuple). The engine's labelling path
    uses evaluate_strategy_step_levels instead.
    """
    new_state, target_u, _exit_reason, _stop_loss, _take_profit = evaluate_strategy_step_levels(
        strat_type, close_price, ohlc_window, position_state, current_units,
        allocated_equity, params, minute_utc, day_utc, minute_et, day_et
    )
    return new_state, target_u


# ==============================================================================
# STAGE 3 (STEP 6) — BASELINE REGISTRATION (SECTIONS 3.9 / 3.10)
# ==============================================================================
# A baseline strategy must return its actual stop loss and take profit levels,
# not None, and must follow the existing blueprint (core_interfaces.Strategy:
# generate_signal returns {"target_units", "stop_loss", "take_profit"}).
# Registration is the gate: it rejects a strategy that needs volume / spread /
# fundamentals as a signal and a strategy that opens
# a position without returning real SL / TP levels. It does NOT write to the
# Trial Ledger — Stage 1 intake owns ledger registration.


class BaselineRegistrationError(ValueError):
    """Raised when a strategy class cannot be registered as a baseline."""


def _instruments_registry_path():
    """instruments.json in configs/."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "configs", "instruments.json")


def resolve_instrument_economics(symbol, instruments_path=None):
    """(point_value, lot_step) for one instrument, from instruments.json.

    Section 3.10: the registry is the only source of truth. Point value is
    the registry metadata contract_size — dollars of PnL per 1.0 price move
    per 1.0 lot (US100.cash 1.0, XAUUSD 100.0, EURUSD 100000.0). Lot step is
    metadata volume_step (0.01 for all 6 active instruments). Raises
    ValueError for a symbol with no registry entry.
    """
    path = instruments_path or _instruments_registry_path()
    if not os.path.exists(path):
        raise FileNotFoundError("No instruments registry at %s" % path)
    with open(path, "r", encoding="utf-8") as f:
        instruments = json.load(f).get("instruments", {})
    entry = instruments.get(symbol)
    if entry is None:
        raise ValueError("Unknown instrument %r: no entry in instruments.json" % (symbol,))
    meta = entry.get("metadata", {}) or {}
    point_value = float(meta.get("contract_size", 1.0))
    lot_step = float(meta.get("volume_step", 0.01))
    if point_value <= 0.0 or lot_step <= 0.0:
        raise ValueError("Bad economics for %r in instruments.json" % (symbol,))
    return point_value, lot_step


def _sample_ohlc_bars(start_et, end_et, bar_minutes, start_price=100.0,
                      drift_per_bar=0.10, bar_range=0.20):
    """Deterministic synthetic OHLC bars for the registration drive.

    Bars are bar_minutes apart, from start_et to end_et inclusive (naive
    datetimes read as ET wall time). Timestamps are tz-aware UTC so
    generate_signal's ET conversion lands on the intended ET wall time.
    Prices drift steadily upward so a momentum entry can trigger; ranges are
    constant so ATR is stable. No volume column (OHLC only).
    """
    from datetime import timedelta
    bars = []
    t_et = start_et
    price = float(start_price)
    while t_et <= end_et:
        open_p = price
        close_p = price + drift_per_bar
        high_p = max(open_p, close_p) + bar_range / 4.0
        low_p = min(open_p, close_p) - bar_range / 4.0
        t_utc = pd.Timestamp(t_et, tz="America/New_York").tz_convert("UTC")
        bars.append({"timestamp": t_utc, "open": open_p, "high": high_p,
                     "low": low_p, "close": close_p})
        price = close_p
        t_et = t_et + timedelta(minutes=bar_minutes)
    return bars


def _active_position_state(day_id, entry_minute_ct, trades_today=1, state_code=1):
    """Pack a position_state int for an ACTIVE long, as the JIT kernels pack
    it: (stored_day * 100_000_000) + (entry_minute_ct * 100) +
    (trades_today * 10) + state_code. day_id is the ET day id; stored_day is
    day_id % 10000. state_code 1 is the active-long code."""
    stored_day = int(day_id) % 10000
    return (stored_day * 100_000_000 + int(entry_minute_ct) * 100
            + int(trades_today) * 10 + int(state_code))


def register_baseline(strategy_cls, symbol, params=None, sample_bars=None):
    """Validate a strategy class as a baseline and return its registration.

    Checks, in order:
    1. Blueprint — the class has a non-zero strategy_type_id, generate_signal,
       pack_params, and evaluate_jit, and declares is_intraday_strategy.
    2. Inputs — requires_volume must be False (Section 3.9: a strategy whose
       signal needs volume / spread / fundamentals cannot be a baseline).
    3. Economics — the symbol resolves in instruments.json (Section 3.10).
    4. Levels — the strategy is driven over sample OHLC bars; if it opens a
       position, the returned stop_loss / take_profit must be real numbers,
       never None. Then evaluate_jit is called directly with an ACTIVE
       position state and must return real SL / TP levels.
    Returns a registration dict. Raises BaselineRegistrationError on failure.
    The sample drive uses deterministic synthetic bars ending mid-session
    (13:00 ET, inside the entry window); pass sample_bars to drive it with
    your own OHLC bars (timestamp/open/high/low/close, no volume).
    """
    # 1. Blueprint.
    type_id = int(getattr(strategy_cls, "strategy_type_id", 0) or 0)
    if type_id == 0:
        raise BaselineRegistrationError(
            "%s has no strategy_type_id; it does not follow the blueprint"
            % getattr(strategy_cls, "__name__", strategy_cls))
    for attr in ("generate_signal", "pack_params", "evaluate_jit"):
        if not hasattr(strategy_cls, attr):
            raise BaselineRegistrationError(
                "%s is missing %s; it does not follow the blueprint"
                % (getattr(strategy_cls, "__name__", strategy_cls), attr))
    if not hasattr(strategy_cls, "is_intraday_strategy"):
        raise BaselineRegistrationError(
            "%s does not declare is_intraday_strategy"
            % getattr(strategy_cls, "__name__", strategy_cls))
    # 2. Inputs.
    if bool(getattr(strategy_cls, "requires_volume", False)):
        raise BaselineRegistrationError(
            "%s requires volume as a signal and cannot be a baseline (Section 3.9)"
            % getattr(strategy_cls, "__name__", strategy_cls))
    # 3. Economics.
    point_value, lot_step = resolve_instrument_economics(symbol)
    # 4a. Drive generate_signal over sample bars.
    init_kwargs = dict(params or {})
    init_kwargs["symbol"] = symbol
    inst = strategy_cls(**init_kwargs)
    if sample_bars is None:
        from datetime import datetime, timedelta
        bar_minutes = int(getattr(inst, "bar_minutes", 30))
        start_et = datetime(2026, 1, 5, 0, 0)
        if bar_minutes >= 30:
            end_et = start_et + timedelta(days=4, hours=13)
            sample_bars = _sample_ohlc_bars(start_et, end_et, bar_minutes,
                                            drift_per_bar=0.10, bar_range=0.20)
        else:
            end_et = start_et + timedelta(days=17, hours=13)
            sample_bars = _sample_ohlc_bars(start_et, end_et, bar_minutes,
                                            drift_per_bar=0.05, bar_range=0.10)
    opened = False
    observed_reasons = set()
    for bar in sample_bars:
        payload = inst.generate_signal(bar, 100000.0)
        if isinstance(payload, dict):
            reason = payload.get("exit_reason")
            if reason:
                observed_reasons.add(reason)
            if payload.get("target_units", 0.0) not in (0.0, None) and abs(float(payload.get("target_units", 0.0))) > 1e-8:
                opened = True
                if payload.get("stop_loss") is None or payload.get("take_profit") is None:
                    raise BaselineRegistrationError(
                        "%s opened a position but returned stop_loss=%r / take_profit=%r; "
                        "a baseline must return its actual levels, not None"
                        % (getattr(strategy_cls, "__name__", strategy_cls),
                           payload.get("stop_loss"), payload.get("take_profit")))
    # 4b. Direct check: evaluate_jit with an ACTIVE position must return
    # real SL / TP levels. This is deterministic — it does not depend on the
    # sample bars triggering an entry.
    ohlc_arr = np.array([[b["open"], b["high"], b["low"], b["close"]] for b in sample_bars],
                        dtype=np.float64)
    last = sample_bars[-1]
    dt = pd.to_datetime(last["timestamp"])
    dt_et = dt.tz_convert("America/New_York") if dt.tz is not None else dt.tz_localize("UTC").tz_convert("America/New_York")
    minute_et = dt_et.hour * 60 + dt_et.minute
    day_id = dt_et.year * 10000 + dt_et.month * 100 + dt_et.day
    minute_ct = (minute_et - 60) % 1440
    bar_minutes = int(getattr(inst, "bar_minutes", 30))
    entry_minute_ct = (minute_ct - 3 * bar_minutes) % 1440
    state = _active_position_state(day_id, entry_minute_ct, trades_today=1, state_code=1)
    _ns, _tu, reason, sl, tp = strategy_cls.evaluate_jit(
        close_price=float(last["close"]), ohlc_window=ohlc_arr, position_state=state,
        current_units=1.0, allocated_equity=100000.0, params=inst.param_vector,
        minute_et=minute_et, curr_day_id=day_id)
    if not (sl > 0.0 and tp > 0.0):
        raise BaselineRegistrationError(
            "%s returned no real SL / TP levels for an active position "
            "(stop_loss=%r, take_profit=%r)" % (getattr(strategy_cls, "__name__", strategy_cls), sl, tp))
    if reason not in (EXIT_NONE, EXIT_SL, EXIT_TP, EXIT_TIME):
        raise BaselineRegistrationError(
            "%s returned an unknown exit reason %r" % (getattr(strategy_cls, "__name__", strategy_cls), reason))
    return {"strategy": getattr(strategy_cls, "__name__", str(strategy_cls)),
            "strategy_type_id": type_id,
            "symbol": symbol,
            "point_value": point_value,
            "lot_step": lot_step,
            "requires_volume": False,
            "sample_bars": len(sample_bars),
            "sample_opened_position": opened,
            "observed_exit_reasons": sorted(observed_reasons)}


# ==============================================================================
# MASTER STRATEGY REGISTRY & ACTIVE DEFAULTS
# ==============================================================================
Intraday_ORB_30 = Intraday_ORB_30

ACTIVE_STRATEGY = Intraday_ORB_30
DEFAULT_PARAMS = {
         'or_start_et': 570,
         'or_end_et': 600,
         'entry_start_et': 600,
         'entry_end_et': 840,
         'time_exit_et': 930,
         'risk_pct': 0.01,
         'tp_mult': 1.5,
         'bar_minutes': 5,
         'max_trades_daily': 1,
         'point_val': 1.0,
         'leverage': 1.0
     }