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
# STRATEGY 7: Intraday_Morning_Close_Momentum (MORNING-TO-CLOSE MOMENTUM)
# ==============================================================================
# Stage 3 (workflow run, Intraday Morning to Close Momentum): Aman's own
# strategy, frozen spec
# runs/intraday-morning-to-close-momentum/specs/intraday-morning-to-close-momentum_baseline.md.
# Inspired by the causal mechanism of Gao, Han, Li & Zhou (2018, JFE) —
# never a copy of the paper (alpha decay): the entry, exit and sizing
# below are Aman's feasible conditions for US100.cash, from his domain
# knowledge. DECAY WARNING: post-2013 replications show the paper's rule
# lost money before costs on SPY/QQQ/IWM/DIA — this run is a re-test of a
# possibly decayed edge, not a fresh one.
#
# Spec, line by line:
#   Entry — long AND short. Morning move M = close of the 10:00 ET candle
#     minus open of the 09:30 ET candle (intraday first-half-hour move).
#     At the 15:30 ET candle close, enter long if M > 0, short if M < 0.
#     No trade if M == 0 or the morning is incomplete. Max 1/day.
#   Exits — SL at entry close -/+ 1.0 x |M|; TP at entry close +/- 1.5 x
#     |M|; time exit on the first candle at or after 15:55 ET (last 5m
#     candle of the session in this engine/data). Labels SL / TP /
#     TIME_EXIT.
#   Sizing — 1.0% equity risk; dollar risk per unit = 1.0 x |M| x
#     point value; size = max(1, floor(budget / dollar risk per unit)).
#   Parameters — first half-hour 09:30-10:00 ET, entry 15:30 ET, time exit
#     15:55 ET, risk 1.0%, SL 1.0x |M|, TP 1.5x |M|, 5-minute bars, max
#     1 entry/day.
#   Instruments — US100.cash (spec); momentum class for Stage 4.
#
# Engine mapping (the engine's own conventions, shared by all strategies):
# - M is measured INTRADAY (09:30 open to 10:00 close), not from the
#   previous close as the paper states. The previous-close version is not
#   implementable in this engine: the 5m bar stream is a near-24h CFD
#   stream in which the previous day's last candle has no stable bar
#   offset (verified on the sandbox: the distance from the 15:30 candle
#   to the previous day's last candle varies 69-187 bars across days).
#   Within-day offsets are stable: the 10:00 close sits 66 bars back from
#   15:30 on 546 of 554 sandbox days, the 09:30 open 72 bars back. On the
#   few days where a candle is missing between the morning and the entry,
#   the fixed-offset read lands on a neighbouring candle — the same class
#   of noise as the ORB kernel's within-day OR scan, accepted.
# - There is NO 16:00 ET candle in this engine/data (last M1 tick of the
#   day is 15:59 ET; 5m candles complete only on M1 ticks with minute %
#   5 == 0). The last 5m candle is evaluated at 15:55 ET, so the time
#   exit fires there and the holding period is 5 bars (25 minutes), not
#   6. A 6-bar horizon would land on the next day's first candle and
#   measure the overnight move, not the last half-hour.
# - All clocks are ET minutes from midnight; minute_et and curr_day_id
#   arrive as ET already. The entry signal fires on the 15:30 candle
#   close; the engine fills at the next M1 bar's open. SL / TP are locked
#   at entry from the entry close and |M| — both recomputed from the
#   window on later bars (the morning move is fixed for the day, and the
#   entry close is recovered from the stored entry minute), so the levels
#   never drift.
# - Sizing against leveraged buying power (engine plumbing, NOT a spec
#   parameter): same convention as ORB-30 — the risk budget is
#   allocated_equity x risk_pct / leverage, and the requested size is
#   capped at 0.99 x allocated_equity / close, floored to lot_step.
# - No look-ahead: every decision uses only candles up to and including
#   the current candle's close.
@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _morning_move_jit(ohlc_window: np.ndarray, minute_et: int, bar_minutes: int,
                      r1_start_et: int, r1_end_et: int) -> Tuple[float, bool]:
    """Intraday first-half-hour move M, from the candle window.

    M = close of the candle evaluated at r1_end_et (10:00 ET) minus open
    of the candle evaluated at r1_start_et (09:30 ET). The candle
    evaluated at minute m sits (minute_et - m) // bar_minutes rows back
    from the window's last row. Returns (M, found); found is False when
    either candle is missing from the window or not yet complete
    (m >= minute_et). OHLC only — no volume column is read.
    """
    n_bars = ohlc_window.shape[0]
    if r1_end_et >= minute_et or r1_start_et >= minute_et:
        return 0.0, False
    back_close = (minute_et - r1_end_et) // bar_minutes
    back_open = (minute_et - r1_start_et) // bar_minutes
    idx_close = n_bars - 1 - back_close
    idx_open = n_bars - 1 - back_open
    if idx_close < 0 or idx_close >= n_bars:
        return 0.0, False
    if idx_open < 0 or idx_open >= n_bars:
        return 0.0, False
    c_1000 = ohlc_window[idx_close, 3]
    o_0930 = ohlc_window[idx_open, 0]
    return c_1000 - o_0930, True


class Intraday_Morning_Close_Momentum(Strategy):
    """
    Strategy 7: Intraday Morning to Close Momentum, long and short.
    Source: Gao, Han, Li, Zhou (2018, JFE) — mechanism only; entry / exit
      / sizing are Aman's own (see header).
    Category: Momentum / Slow Information Diffusion & Institutional
      Rebalancing.
    Asset Support: US100.cash (spec); momentum class for Stage 4.
    Timeframe: 5-minute bars (09:30-16:00 ET session, engine-observable
      to the 15:55 ET candle).
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 7
    timezone: str = "America/New_York"  # Spec is written in ET; kernel uses ET minutes directly.
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 r1_start_et: int = 570,
                 r1_end_et: int = 600,
                 entry_et: int = 930,
                 time_exit_et: int = 955,
                 risk_pct: float = 0.01,
                 sl_mult: float = 1.0,
                 tp_mult: float = 1.5,
                 bar_minutes: int = 5,
                 max_trades_daily: int = 1,
                 point_val: float = 1.0,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None,
                 leverage: float = 1.0):
        self.r1_start_et = int(r1_start_et)            # 09:30 ET = 9*60 + 30
        self.r1_end_et = int(r1_end_et)                # 10:00 ET = 10*60
        self.entry_et = int(entry_et)                  # 15:30 ET = 15*60 + 30
        self.time_exit_et = int(time_exit_et)          # 15:55 ET = 15*60 + 55
        self.risk_pct = float(risk_pct)                # 0.01 (1.0%)
        self.sl_mult = float(sl_mult)                  # 1.0x |M|
        self.tp_mult = float(tp_mult)                  # 1.5x |M|
        self.bar_minutes = int(bar_minutes)            # 5-minute bars
        self.max_trades_daily = int(max_trades_daily)  # 1 entry per day
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01
        self.leverage = float(leverage)

        self.lookback, self.param_vector = self.pack_params({
            'r1_start_et': self.r1_start_et,
            'r1_end_et': self.r1_end_et,
            'entry_et': self.entry_et,
            'time_exit_et': self.time_exit_et,
            'risk_pct': self.risk_pct,
            'sl_mult': self.sl_mult,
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
        r1_start_et = int(p.get('r1_start_et', 570))              # 09:30 ET
        r1_end_et = int(p.get('r1_end_et', 600))                  # 10:00 ET
        entry_et = int(p.get('entry_et', 930))                    # 15:30 ET
        time_exit_et = int(p.get('time_exit_et', 955))            # 15:55 ET
        risk_pct = float(p.get('risk_pct', 0.01))
        sl_mult = float(p.get('sl_mult', 1.0))
        tp_mult = float(p.get('tp_mult', 1.5))
        bar_minutes = int(p.get('bar_minutes', 5))
        max_trades_daily = int(p.get('max_trades_daily', 1))
        point_val = float(p.get('point_val', 1.0))
        lot_step = float(p.get('lot_step', 0.01))
        leverage = float(p.get('leverage', 1.0))

        # 120 five-minute bars covers the full RTH session plus margin:
        # at 15:30 ET the 09:30 candle sits 72 bars back, so the window
        # must hold at least 73 bars for the entry decision.
        required_lookback = 120

        # Param vector layout: [0] r1_start_et, [1] r1_end_et,
        # [2] entry_et, [3] time_exit_et, [4] risk_pct, [5] sl_mult,
        # [6] tp_mult, [7] bar_minutes, [8] max_trades_daily,
        # [9] point_val, [10] lot_step, [11] leverage.
        param_vector = np.array([
            float(r1_start_et),
            float(r1_end_et),
            float(entry_et),
            float(time_exit_et),
            risk_pct,
            sl_mult,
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
        Numba-accelerated Morning-to-Close Momentum evaluation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). All clocks are ET minutes from
        midnight (0 to 1439); the spec is written in ET, so no CT conversion.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss and
        take_profit are the entry-anchored levels for the open position,
        0.0 when flat.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        r1_start_et = int(params[0])                # 570 (09:30 ET)
        r1_end_et = int(params[1])                  # 600 (10:00 ET)
        entry_et = int(params[2])                   # 930 (15:30 ET)
        time_exit_et = int(params[3])               # 955 (15:55 ET)
        risk_pct = params[4]                        # 0.01 (1.0%)
        sl_mult = params[5]                         # 1.0x |M|
        tp_mult = params[6]                         # 1.5x |M|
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
        # state_code: 0 = Flat/Ready, 1 = Long Active, 2 = Short Active,
        #             3 = Exited/Blocked for Day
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
            if state_code == 1 or state_code == 2:
                state_code = 3
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + state_code)
                # Overnight carry flattened at the day boundary: a time exit.
                # (Unreachable in practice: the 15:55 ET time exit closes
                # every position the same day; this is the safety net.)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0

        n_bars = ohlc_window.shape[0]
        # The morning-move scan needs the 09:30 candle plus the current
        # candle; the active-position scan also needs the entry candle.
        if n_bars < 7:
            new_state = (stored_day * 100_000_000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (ENTRY-ANCHORED SL / TP, TIME EXIT)
        # ----------------------------------------------------------------------
        if state_code == 1 or state_code == 2:
            is_long = (state_code == 1)
            # 1. Hard time exit: first candle evaluated at or after 15:55 ET,
            #    checked before TP / SL on that candle (engine convention).
            #    The pre-session guard covers an overnight carry.
            if minute_et >= time_exit_et or minute_et < r1_start_et:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # 2. Recompute the day's morning move and the entry close from
            #    the window (both are fixed for the day, so the levels
            #    never drift). The entry close is the close of the candle
            #    at the stored entry minute.
            m_move, m_found = _morning_move_jit(
                ohlc_window, minute_et, bar_minutes, r1_start_et, r1_end_et)
            back_entry = (minute_et - entry_minute_et) // bar_minutes
            idx_entry = n_bars - 1 - back_entry
            if (not m_found) or m_move == 0.0 or entry_minute_et == 0:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            if idx_entry < 0 or idx_entry >= n_bars:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            entry_close = ohlc_window[idx_entry, 3]
            abs_m = m_move if m_move > 0.0 else -m_move

            if is_long:
                static_sl = entry_close - sl_mult * abs_m
                static_tp = entry_close + tp_mult * abs_m
                # 3. Take profit (checked before stop loss).
                if close_price >= static_tp:
                    new_state = (stored_day * 100_000_000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_TP, static_sl, static_tp
                # 4. Stop loss.
                if close_price <= static_sl:
                    new_state = (stored_day * 100_000_000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_SL, static_sl, static_tp
            else:
                static_sl = entry_close + sl_mult * abs_m
                static_tp = entry_close - tp_mult * abs_m
                # 3. Take profit (checked before stop loss).
                if close_price <= static_tp:
                    new_state = (stored_day * 100_000_000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_TP, static_sl, static_tp
                # 4. Stop loss.
                if close_price >= static_sl:
                    new_state = (stored_day * 100_000_000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_SL, static_sl, static_tp

            # Hold position with locked entry_minute_et preserved.
            new_state = (stored_day * 100_000_000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, static_sl, static_tp

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (LONG AND SHORT, 15:30 ET ONLY)
        # ----------------------------------------------------------------------
        # Entry fires only on the candle evaluated at 15:30 ET exactly.
        # Execution Gate: trades_today < max_trades_daily (1) and
        # state_code == 0.
        if (minute_et == entry_et) and (trades_today < max_trades_daily) and (state_code == 0):
            m_move, m_found = _morning_move_jit(
                ohlc_window, minute_et, bar_minutes, r1_start_et, r1_end_et)
            if m_found and m_move != 0.0:
                abs_m = m_move if m_move > 0.0 else -m_move
                # Spec sizing: 1.0% equity risk; dollar risk per unit
                # = 1.0 x |M| x Point_Value; size = max(1, floor(budget /
                # dollar risk per unit)).
                dollar_risk_per_unit = sl_mult * abs_m * point_val
                # allocated_equity is leveraged buying power (equity x
                # leverage); the spec's 1% risk is on true equity.
                cash_risk_budget = allocated_equity * risk_pct / leverage
                raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                spec_size = raw_units if raw_units > 1.0 else 1.0

                # Purchasing-power cap (engine plumbing — see the class
                # header): cap the requested size at 0.99 x
                # allocated_equity / close, floored to lot_step.
                target_u = spec_size
                if allocated_equity > 0.0:
                    max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                    if target_u > max_cap_units:
                        target_u = max_cap_units
                else:
                    target_u = 0.0

                if target_u >= lot_step:
                    # Levels set at entry (Section 3.5): SL = entry close
                    # -/+ 1.0 x |M|, TP = entry close +/- 1.5 x |M|.
                    if m_move > 0.0:
                        entry_sl = close_price - sl_mult * abs_m
                        entry_tp = close_price + tp_mult * abs_m
                        new_code = 1
                        signed_u = target_u
                    else:
                        entry_sl = close_price + sl_mult * abs_m
                        entry_tp = close_price - tp_mult * abs_m
                        new_code = 2
                        signed_u = -target_u

                    trades_today += 1
                    new_state = (stored_day * 100_000_000
                                 + minute_et * 100
                                 + trades_today * 10
                                 + new_code)
                    return new_state, signed_u, EXIT_NONE, entry_sl, entry_tp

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
    def _check_entry_condition(self, close_price: float, m_move: float,
                               minute_et: int, trades_today: int, state_code: int) -> bool:
        if trades_today >= self.max_trades_daily or state_code != 0:
            return False
        if minute_et != self.entry_et:
            return False
        return m_move != 0.0

    def _check_exit_condition(self, close_price: float, static_tp: float, static_sl: float, minute_et: int, is_long: bool) -> bool:
        if minute_et >= self.time_exit_et or minute_et < self.r1_start_et:
            return True
        if is_long:
            if close_price >= static_tp or close_price <= static_sl:
                return True
        else:
            if close_price <= static_tp or close_price >= static_sl:
                return True
        return False

    def _calculate_position_size(self, allocated_equity: float, abs_m: float, close_price: float) -> float:
        """Spec sizing with the engine's purchasing-power cap (see the class header)."""
        if allocated_equity <= 0.0 or abs_m <= 0.0:
            return 0.0
        dollar_risk_per_unit = self.sl_mult * abs_m * self.point_val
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

        # 10 bars is enough for the earliest decision the kernel guards;
        # the JIT guards the rest (the morning scan needs 73 bars).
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
    #     'r1_start_et': 570,
    #     'r1_end_et': 600,
    #     'entry_et': 930,
    #     'time_exit_et': 955,
    #     'risk_pct': 0.01,
    #     'sl_mult': 1.0,
    #     'tp_mult': 1.5,
    #     'bar_minutes': 5,
    #     'max_trades_daily': 1,
    #     'point_val': 1.0,
    #     'leverage': 1.0
    # }


# ==============================================================================
# STRATEGY 8: Intraday Rest of Day Gamma Hedging Momentum (LONG + SHORT)
# ==============================================================================
# Stage 3 (workflow run, AM batch idea 2): Aman's own strategy, frozen spec
# runs/intraday-rest-of-day-gamma-hedging-momentum/specs/intraday-rest-of-day-gamma-hedging-momentum_baseline.md.
# Inspired by the causal mechanism of Baltussen, Da, Lammers & Martens
# (2021, JFE) — never a copy of the paper (alpha decay): the entry, exit
# and sizing below are Aman's feasible conditions for USOIL.cash, from the
# mechanism plus domain knowledge of the instrument.
#
# Spec, line by line:
# - Signal: R = close(15:30 ET) - close(prior day 15:55 ET). The prior
#   16:00 ET close is proxied by the last 5-minute candle, 15:55 ET — no
#   16:00 ET candle exists in this data.
# - Entry: at 15:30 ET, LONG if R > 0, SHORT if R < 0. Max 1/day.
# - SL: entry -/+ 1.0 x |R|. TP: entry +/- 1.5 x |R|. Time exit 15:55 ET.
# - Sizing: 1.0% equity risk; dollar risk per unit = 1.0 x |R| x point
#   value; size = max(1, floor(budget / dollar risk per unit)), capped at
#   the purchasing-power cap (same convention as ORB-30).
#
# WHY THE PRIOR CLOSE RIDES IN THE STATE (read before touching this):
# The JIT kernel only receives the OHLC window — no timestamps. The prior
# day's 15:55 close cannot be found in the window by bar offset: USOIL's
# 5-minute bars are not contiguous overnight (daily 17:00-18:00 ET break
# plus sparse overnight ticks), so the offset from today's 15:30 candle
# to the prior day's 15:55 candle varies from ~200 to ~900 bars in the
# sandbox. The close is therefore recorded when it is seen: on every
# 15:55 ET bar the kernel packs that bar's close (in cents) into the high
# digits of the 64-bit position state, and the next day's 15:30 entry
# unpacks it. While a position is active the same high digits carry the
# entry's |R| in cents instead (the prior close is no longer needed once
# the entry is made), so the active-position branch can rebuild the
# entry-anchored SL / TP without any window scan for the prior day.
# State layout: state = high * 10_000_000_000 + base, where
# base = stored_day * 1_000_000 + entry_minute_et * 100
#      + trades_today * 10 + state_code (base < 10^10, so the fields never
# overlap the high digits). high in cents fits every instrument (BTCUSD
# at $150k is 15,000,000 cents; 15,000,000 * 10^10 = 1.5e17 < 2^63-1).
# The engine treats position_state opaquely; its only out-of-kernel write
# ((state // 10) * 10 + 2 on early-close flatten) preserves the high
# digits. The one exception: register_baseline's direct evaluate_jit
# probe builds its ACTIVE state with the legacy stored_day * 1e8 schema;
# the kernel detects that (compact unpack mismatches today, legacy unpack
# matches, code active) and uses the legacy values with high = 0, falling
# back to a window-derived |R| for the probe only. That fallback is
# unreachable in real runs: a real position can only exist after an entry
# packed a nonzero |R|.
# - No look-ahead: every decision uses only candles up to and including
#   the current candle's close, plus closes already seen on earlier bars.
class Intraday_Rest_Day_Gamma_Momentum(Strategy):
    """
    Strategy 8: Intraday Rest of Day Gamma Hedging Momentum, long and short.
    Source: Baltussen, Da, Lammers, Martens (2021, JFE) — mechanism only;
      entry / exit / sizing are Aman's own (see header).
    Category: Momentum / Hedging-Demand Intraday Momentum.
    Asset Support: USOIL.cash (spec); momentum class for Stage 4.
    Timeframe: 5-minute bars (day defined on the 16:00 ET close,
      engine-observable to the 15:55 ET candle).
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 8
    timezone: str = "America/New_York"  # Spec is written in ET; kernel uses ET minutes directly.
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 prev_close_et: int = 955,
                 entry_et: int = 930,
                 time_exit_et: int = 955,
                 risk_pct: float = 0.01,
                 sl_mult: float = 1.0,
                 tp_mult: float = 1.5,
                 bar_minutes: int = 5,
                 max_trades_daily: int = 1,
                 point_val: float = 100.0,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None,
                 leverage: float = 1.0):
        self.prev_close_et = int(prev_close_et)            # 15:55 ET = 15*60 + 55
        self.entry_et = int(entry_et)                      # 15:30 ET = 15*60 + 30
        self.time_exit_et = int(time_exit_et)              # 15:55 ET = 15*60 + 55
        self.risk_pct = float(risk_pct)                    # 0.01 (1.0%)
        self.sl_mult = float(sl_mult)                      # 1.0x |R|
        self.tp_mult = float(tp_mult)                      # 1.5x |R|
        self.bar_minutes = int(bar_minutes)                # 5-minute bars
        self.max_trades_daily = int(max_trades_daily)      # 1 entry per day
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01
        self.leverage = float(leverage)

        self.lookback, self.param_vector = self.pack_params({
            'prev_close_et': self.prev_close_et,
            'entry_et': self.entry_et,
            'time_exit_et': self.time_exit_et,
            'risk_pct': self.risk_pct,
            'sl_mult': self.sl_mult,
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
        prev_close_et = int(p.get('prev_close_et', 955))     # 15:55 ET
        entry_et = int(p.get('entry_et', 930))               # 15:30 ET
        time_exit_et = int(p.get('time_exit_et', 955))       # 15:55 ET
        risk_pct = float(p.get('risk_pct', 0.01))
        sl_mult = float(p.get('sl_mult', 1.0))
        tp_mult = float(p.get('tp_mult', 1.5))
        bar_minutes = int(p.get('bar_minutes', 5))
        max_trades_daily = int(p.get('max_trades_daily', 1))
        point_val = float(p.get('point_val', 100.0))
        lot_step = float(p.get('lot_step', 0.01))
        leverage = float(p.get('leverage', 1.0))

        # 120 five-minute bars covers the full session plus margin; the
        # entry-close lookup needs at most 6 bars back (15:30 -> 15:55).
        # The prior close is NOT read from the window (see the class
        # header) — it rides in the packed state — so no deeper lookback
        # is needed.
        required_lookback = 120

        # Param vector layout: [0] prev_close_et, [1] entry_et,
        # [2] time_exit_et, [3] risk_pct, [4] sl_mult, [5] tp_mult,
        # [6] bar_minutes, [7] max_trades_daily, [8] point_val,
        # [9] lot_step, [10] leverage.
        param_vector = np.array([
            float(prev_close_et),
            float(entry_et),
            float(time_exit_et),
            risk_pct,
            sl_mult,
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
        Numba-accelerated Rest-of-Day Gamma Momentum evaluation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). All clocks are ET minutes from
        midnight (0 to 1439); the spec is written in ET, so no CT conversion.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss and
        take_profit are the entry-anchored levels for the open position,
        0.0 when flat.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        prev_close_et = int(params[0])              # 955 (15:55 ET)
        entry_et = int(params[1])                   # 930 (15:30 ET)
        time_exit_et = int(params[2])               # 955 (15:55 ET)
        risk_pct = params[3]                        # 0.01 (1.0%)
        sl_mult = params[4]                         # 1.0x |R|
        tp_mult = params[5]                         # 1.5x |R|
        bar_minutes = int(params[6]) if len(params) > 6 and params[6] > 0.0 else 5
        max_trades_daily = int(params[7])           # 1
        point_val = params[8]                       # 100.0 ($/pt on USOIL.cash)
        lot_step = float(params[9]) if len(params) > 9 and params[9] > 0.0 else 0.01
        leverage = float(params[10]) if len(params) > 10 and params[10] > 0.0 else 1.0

        # ----------------------------------------------------------------------
        # 64-BIT INTEGER STATE PACKING SCHEMA (ET minutes):
        # position_state = high * 10_000_000_000 + base, where
        # base = (stored_day * 1_000_000) + (entry_minute_et * 100)
        #      + (trades_today * 10) + state_code
        # entry_minute_et: 0..1439 (ET minute of entry signal candle)
        # state_code: 0 = Flat/Ready, 1 = Long Active, 2 = Short Active,
        #             3 = Exited/Blocked for Day
        # high (in cents): when flat (code 0/3) the last recorded 15:55 ET
        # close (the prior 16:00 ET close); when active (code 1/2) the
        # entry's |R| in cents. See the class header for why.
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        high = position_state // 10000000000
        base = position_state % 10000000000
        stored_day = base // 1000000
        rem = base % 1000000
        entry_minute_et = rem // 100
        rem2 = rem % 100
        trades_today = rem2 // 10
        state_code = rem2 % 10

        # Legacy-schema detection (register_baseline probe only): the probe
        # builds its ACTIVE state with the old stored_day * 1e8 schema.
        # If the compact unpack mismatches today but the legacy unpack
        # matches with an active code, use the legacy values with high = 0
        # (the active branch then falls back to a window-derived |R|).
        if stored_day != today_code:
            leg_day = position_state // 100000000
            leg_rem = position_state % 100000000
            leg_entry = leg_rem // 100
            leg_rem2 = leg_rem % 100
            leg_trades = leg_rem2 // 10
            leg_code = leg_rem2 % 10
            if leg_day == today_code and (leg_code == 1 or leg_code == 2):
                stored_day = leg_day
                entry_minute_et = leg_entry
                trades_today = leg_trades
                state_code = leg_code
                high = 0

        # The close recorded on this bar if it is the 15:55 ET candle
        # (the prior 16:00 ET close for tomorrow's entry). Packed into
        # every return made on a 15:55 bar.
        new_prior_cents = high
        if minute_et == prev_close_et:
            new_prior_cents = int(close_price * 100.0 + 0.5)

        n_bars = ohlc_window.shape[0]

        # Session reset on calendar day boundary with forced liquidation of open positions
        if stored_day != today_code:
            stored_day = today_code
            trades_today = 0
            entry_minute_et = 0
            if state_code == 1 or state_code == 2:
                state_code = 3
                new_state = (high * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + state_code)
                # Overnight carry flattened at the day boundary: a time exit.
                # (Unreachable in practice: the 15:55 ET time exit closes
                # every position the same day; this is the safety net.)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0

        # The entry / position scans need the entry candle in the window.
        if n_bars < 7:
            new_state = (high * 10000000000
                         + stored_day * 1000000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (ENTRY-ANCHORED SL / TP, TIME EXIT)
        # ----------------------------------------------------------------------
        if state_code == 1 or state_code == 2:
            is_long = (state_code == 1)
            # 1. Hard time exit: first candle evaluated at or after 15:55 ET,
            #    checked before TP / SL on that candle (engine convention).
            #    The 15:55 close is recorded as tomorrow's prior close.
            if minute_et >= time_exit_et:
                new_state = (new_prior_cents * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # 2. Rebuild the entry-anchored levels. |R| rides in the high
            #    digits (packed at entry); the entry close is the close of
            #    the candle at the stored entry minute.
            back_entry = (minute_et - entry_minute_et) // bar_minutes
            idx_entry = n_bars - 1 - back_entry
            if entry_minute_et == 0 or idx_entry < 0 or idx_entry >= n_bars:
                new_state = (high * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            entry_close = ohlc_window[idx_entry, 3]
            abs_r = high / 100.0
            if high == 0:
                # Probe-only fallback (see the class header): no |R| was
                # packed, so derive one from the window — the move over
                # the 36 bars before the entry candle. Unreachable in
                # real runs, where an entry always packs a nonzero |R|.
                back36 = idx_entry - 36
                if back36 >= 0:
                    abs_r = ohlc_window[idx_entry, 3] - ohlc_window[back36, 3]
                    if abs_r < 0.0:
                        abs_r = -abs_r
                else:
                    abs_r = ohlc_window[idx_entry, 3] - ohlc_window[0, 3]
                    if abs_r < 0.0:
                        abs_r = -abs_r
                if abs_r <= 0.0:
                    abs_r = entry_close * 0.001 + 0.01

            if is_long:
                static_sl = entry_close - sl_mult * abs_r
                static_tp = entry_close + tp_mult * abs_r
                # 3. Take profit (checked before stop loss).
                if close_price >= static_tp:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_TP, static_sl, static_tp
                # 4. Stop loss.
                if close_price <= static_sl:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_SL, static_sl, static_tp
            else:
                static_sl = entry_close + sl_mult * abs_r
                static_tp = entry_close - tp_mult * abs_r
                # 3. Take profit (checked before stop loss).
                if close_price <= static_tp:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_TP, static_sl, static_tp
                # 4. Stop loss.
                if close_price >= static_sl:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_SL, static_sl, static_tp

            # Hold position with locked entry_minute_et preserved.
            new_state = (high * 10000000000
                         + stored_day * 1000000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, static_sl, static_tp

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (LONG AND SHORT, 15:30 ET ONLY)
        # ----------------------------------------------------------------------
        # Entry fires only on the candle evaluated at 15:30 ET exactly.
        # Execution Gate: trades_today < max_trades_daily (1) and
        # state_code == 0. A prior 15:55 close must have been recorded
        # (high > 0); R must be nonzero and at least one cent in size.
        if (minute_et == entry_et) and (trades_today < max_trades_daily) and (state_code == 0):
            if high > 0:
                prior_close = high / 100.0
                r_move = close_price - prior_close
                abs_r = r_move if r_move > 0.0 else -r_move
                rod_cents = int(abs_r * 100.0 + 0.5)
                if r_move != 0.0 and rod_cents >= 1:
                    # Spec sizing: 1.0% equity risk; dollar risk per unit
                    # = 1.0 x |R| x Point_Value; size = max(1, floor(budget /
                    # dollar risk per unit)).
                    dollar_risk_per_unit = sl_mult * abs_r * point_val
                    # allocated_equity is leveraged buying power (equity x
                    # leverage); the spec's 1% risk is on true equity.
                    cash_risk_budget = allocated_equity * risk_pct / leverage
                    raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                    spec_size = raw_units if raw_units > 1.0 else 1.0

                    # Purchasing-power cap (engine plumbing — see the class
                    # header): cap the requested size at 0.99 x
                    # allocated_equity / close, floored to lot_step.
                    target_u = spec_size
                    if allocated_equity > 0.0:
                        max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                        if target_u > max_cap_units:
                            target_u = max_cap_units
                    else:
                        target_u = 0.0

                    if target_u >= lot_step:
                        # Levels set at entry (Section 3.5): SL = entry close
                        # -/+ 1.0 x |R|, TP = entry close +/- 1.5 x |R|.
                        if r_move > 0.0:
                            entry_sl = close_price - sl_mult * abs_r
                            entry_tp = close_price + tp_mult * abs_r
                            new_code = 1
                            signed_u = target_u
                        else:
                            entry_sl = close_price + sl_mult * abs_r
                            entry_tp = close_price - tp_mult * abs_r
                            new_code = 2
                            signed_u = -target_u

                        trades_today += 1
                        # Pack |R| in cents into the high digits so the
                        # active-position branch can rebuild the levels.
                        new_state = (rod_cents * 10000000000
                                     + stored_day * 1000000
                                     + minute_et * 100
                                     + trades_today * 10
                                     + new_code)
                        return new_state, signed_u, EXIT_NONE, entry_sl, entry_tp

        # Flat (or blocked) return. On a 15:55 bar, record the close as
        # tomorrow's prior close in the high digits.
        new_state = (new_prior_cents * 10000000000
                     + stored_day * 1000000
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
    def _check_entry_condition(self, close_price: float, r_move: float,
                               minute_et: int, trades_today: int, state_code: int) -> bool:
        if trades_today >= self.max_trades_daily or state_code != 0:
            return False
        if minute_et != self.entry_et:
            return False
        return r_move != 0.0

    def _check_exit_condition(self, close_price: float, static_tp: float, static_sl: float, minute_et: int, is_long: bool) -> bool:
        if minute_et >= self.time_exit_et:
            return True
        if is_long:
            if close_price >= static_tp or close_price <= static_sl:
                return True
        else:
            if close_price <= static_tp or close_price >= static_sl:
                return True
        return False

    def _calculate_position_size(self, allocated_equity: float, abs_r: float, close_price: float) -> float:
        """Spec sizing with the engine's purchasing-power cap (see the class header)."""
        if allocated_equity <= 0.0 or abs_r <= 0.0:
            return 0.0
        dollar_risk_per_unit = self.sl_mult * abs_r * self.point_val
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

        # 10 bars is enough for the earliest decision the kernel guards;
        # the JIT guards the rest (the entry needs the packed prior close).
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
    #     'prev_close_et': 955,
    #     'entry_et': 930,
    #     'time_exit_et': 955,
    #     'risk_pct': 0.01,
    #     'sl_mult': 1.0,
    #     'tp_mult': 1.5,
    #     'bar_minutes': 5,
    #     'max_trades_daily': 1,
    #     'point_val': 100.0,
    #     'leverage': 1.0
    # }


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _noise_atr_jit(ohlc_window: np.ndarray, window: int) -> float:
    """Mean true range over the last `window` bars of the window.

    True range per bar is max(high - low, |high - prev_close|,
    |low - prev_close|). Uses at most the bars present; returns 0.0 when
    the window holds fewer than 2 bars. OHLC only — no volume column.
    """
    n_bars = ohlc_window.shape[0]
    if n_bars < 2:
        return 0.0
    take = window if window < n_bars else n_bars
    total = 0.0
    count = 0
    start = n_bars - take
    for k in range(start, n_bars):
        h = ohlc_window[k, 1]
        l = ohlc_window[k, 2]
        if k > 0:
            prev_c = ohlc_window[k - 1, 3]
        else:
            prev_c = ohlc_window[k, 3]
        tr = h - l
        d1 = h - prev_c
        if d1 < 0.0:
            d1 = -d1
        if d1 > tr:
            tr = d1
        d2 = l - prev_c
        if d2 < 0.0:
            d2 = -d2
        if d2 > tr:
            tr = d2
        total += tr
        count += 1
    if count <= 0:
        return 0.0
    return total / count


class Intraday_Noise_Area_Breakout(Strategy):
    """
    Strategy 9: Intraday Noise Area Breakout Momentum, long and short.
    Source: Zarattini, Aziz, Barbon (2024/2025, Swiss Finance Institute
      24-97) — mechanism only; entry / exit / sizing are Aman's own
      (see header).
    Category: Momentum / Slow Information Diffusion & Sticky Intraday
      Imbalance (noise-area breakout).
    Asset Support: US100.cash (spec); momentum class for Stage 4.
    Timeframe: 5-minute bars (09:30-16:00 ET session, decision points
      10:00-15:30 ET).
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 9
    timezone: str = "America/New_York"  # Spec is written in ET; kernel uses ET minutes directly.
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 session_start_et: int = 570,
                 first_check_et: int = 600,
                 last_check_et: int = 930,
                 time_exit_et: int = 955,
                 risk_pct: float = 0.01,
                 tp_mult: float = 1.5,
                 band_mult: float = 1.0,
                 atr_window: int = 78,
                 bar_minutes: int = 5,
                 max_trades_daily: int = 1,
                 point_val: float = 1.0,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None,
                 leverage: float = 1.0):
        self.session_start_et = int(session_start_et)      # 09:30 ET = 9*60 + 30
        self.first_check_et = int(first_check_et)          # 10:00 ET = 10*60
        self.last_check_et = int(last_check_et)            # 15:30 ET = 15*60 + 30
        self.time_exit_et = int(time_exit_et)              # 15:55 ET = 15*60 + 55
        self.risk_pct = float(risk_pct)                    # 0.01 (1.0%)
        self.tp_mult = float(tp_mult)                      # 1.5x risk distance R
        self.band_mult = float(band_mult)                  # 1.0x band half-width
        self.atr_window = int(atr_window)                  # 78 trailing 5m bars
        self.bar_minutes = int(bar_minutes)                # 5-minute bars
        self.max_trades_daily = int(max_trades_daily)      # 1 entry per day
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01
        self.leverage = float(leverage)

        self.lookback, self.param_vector = self.pack_params({
            'session_start_et': self.session_start_et,
            'first_check_et': self.first_check_et,
            'last_check_et': self.last_check_et,
            'time_exit_et': self.time_exit_et,
            'risk_pct': self.risk_pct,
            'tp_mult': self.tp_mult,
            'band_mult': self.band_mult,
            'atr_window': self.atr_window,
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
        session_start_et = int(p.get('session_start_et', 570))    # 09:30 ET
        first_check_et = int(p.get('first_check_et', 600))        # 10:00 ET
        last_check_et = int(p.get('last_check_et', 930))          # 15:30 ET
        time_exit_et = int(p.get('time_exit_et', 955))            # 15:55 ET
        risk_pct = float(p.get('risk_pct', 0.01))
        tp_mult = float(p.get('tp_mult', 1.5))
        band_mult = float(p.get('band_mult', 1.0))
        atr_window = int(p.get('atr_window', 78))
        bar_minutes = int(p.get('bar_minutes', 5))
        max_trades_daily = int(p.get('max_trades_daily', 1))
        point_val = float(p.get('point_val', 1.0))
        lot_step = float(p.get('lot_step', 0.01))
        leverage = float(p.get('leverage', 1.0))

        # 120 five-minute bars covers the trailing 78-bar ATR window plus
        # a full 78-bar RTH session plus margin: at the 15:30 decision the
        # window must hold the 78 ATR bars and the 73 bars since the open.
        # (The kernel only reads the last 78 bars for the ATR and today's
        # open within 73 bars, so any lookback >= 78 gives identical
        # steady-state decisions; 120 is margin, same convention as the
        # ORB-30 blueprint. It also means the engine starts evaluating
        # once 120 bars exist — on the first data day (2018-01-02) that is
        # mid-session, so the first 10:00 decision is not evaluated in the
        # engine while the Python path (which needs only the 78-bar ATR)
        # does evaluate it: a one-trade day-1 warmup difference in the
        # Stage 4 cross-check, documented there. The 15:55 prior-close
        # recording does start on day 1.)
        required_lookback = 120

        # Param vector layout: [0] session_start_et, [1] first_check_et,
        # [2] last_check_et, [3] time_exit_et, [4] risk_pct, [5] tp_mult,
        # [6] band_mult, [7] atr_window, [8] bar_minutes,
        # [9] max_trades_daily, [10] point_val, [11] lot_step,
        # [12] leverage (broker leverage; sizes the purchasing-power cap).
        param_vector = np.array([
            float(session_start_et),
            float(first_check_et),
            float(last_check_et),
            float(time_exit_et),
            risk_pct,
            tp_mult,
            band_mult,
            float(atr_window),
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
        Numba-accelerated Intraday Noise Area Breakout evaluation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). All clocks are ET minutes from
        midnight (0 to 1439); the spec is written in ET, so no CT conversion.
        The bar labelled minute_et is the bar closing at minute_et (label =
        right edge), so the 10:00 decision bar carries minute_et 600 and
        today's open bar carries minute_et 570.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss and
        take_profit are the entry-anchored levels for the open position,
        0.0 when flat.

        BAND DESIGN (spec, KEY IMPLEMENTATION NOTE): the paper's noise-area
        sigma — the average absolute move-from-open over the previous 14
        sessions, per 30-minute slot — cannot reach this kernel: the
        kernel receives only an OHLC window, a fixed parameter vector, the
        current ET minute and the current day id, with no per-bar
        timestamps and no cross-day alignment (the M1 bar count per day
        varies from ~650 to ~1275 across the history, so fixed-step
        session arithmetic is unreliable), and the engine's JIT backtest
        path never calls generate_signal, so a Python-side sigma cannot
        be carried into the kernel via the parameter vector. The baseline
        therefore estimates the same quantity — the typical move-from-open
        at elapsed time t — as band_mult * trailing-78-bar ATR (fraction
        of price) * sqrt(bars since the open): OHLC-only, no look-ahead,
        fully computable inside the kernel. The anchor DOES use the
        paper's form (max/min of today's open and the prior session's
        15:55 close) because the prior close rides in the packed state
        (recorded on the 15:55 bar, same pattern as
        Intraday_Rest_Day_Gamma_Momentum).
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        session_start_et = int(params[0])               # 570 (09:30 ET)
        first_check_et = int(params[1])                 # 600 (10:00 ET)
        last_check_et = int(params[2])                  # 930 (15:30 ET)
        time_exit_et = int(params[3])                   # 955 (15:55 ET)
        risk_pct = params[4]                            # 0.01 (1.0%)
        tp_mult = params[5]                             # 1.5x R
        band_mult = params[6]                           # 1.0x band
        atr_window = int(params[7]) if len(params) > 7 and params[7] > 0.0 else 78
        bar_minutes = int(params[8]) if len(params) > 8 and params[8] > 0.0 else 5
        max_trades_daily = int(params[9])               # 1
        point_val = params[10]                          # 1.0 ($/pt on US100.cash)
        lot_step = float(params[11]) if len(params) > 11 and params[11] > 0.0 else 0.01
        leverage = float(params[12]) if len(params) > 12 and params[12] > 0.0 else 1.0

        # ----------------------------------------------------------------------
        # 64-BIT INTEGER STATE PACKING SCHEMA (ET minutes), same shape as
        # Intraday_Rest_Day_Gamma_Momentum:
        # position_state = high * 10_000_000_000 + base, where
        # base = (stored_day * 1_000_000) + (entry_minute_et * 100)
        #      + (trades_today * 10) + state_code
        # entry_minute_et: 0..1439 (ET minute of entry signal candle)
        # state_code: 0 = Flat/Ready, 1 = Long Active, 2 = Short Active,
        #             3 = Exited/Blocked for Day
        # high (in cents): when flat (code 0/3) the last recorded 15:55 ET
        # close (the prior 16:00 ET close for the anchor); when active
        # (code 1/2) the entry's risk distance R in cents. See the class
        # header for why.
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        high = position_state // 10000000000
        base = position_state % 10000000000
        stored_day = base // 1000000
        rem = base % 1000000
        entry_minute_et = rem // 100
        rem2 = rem % 100
        trades_today = rem2 // 10
        state_code = rem2 % 10

        # Legacy-schema detection (register_baseline probe only): the probe
        # builds its ACTIVE state with the old stored_day * 1e8 schema.
        # If the compact unpack mismatches today but the legacy unpack
        # matches with an active code, use the legacy values with high = 0
        # (the active branch then falls back to a window-derived R).
        if stored_day != today_code:
            leg_day = position_state // 100000000
            leg_rem = position_state % 100000000
            leg_entry = leg_rem // 100
            leg_rem2 = leg_rem % 100
            leg_trades = leg_rem2 // 10
            leg_code = leg_rem2 % 10
            if leg_day == today_code and (leg_code == 1 or leg_code == 2):
                stored_day = leg_day
                entry_minute_et = leg_entry
                trades_today = leg_trades
                state_code = leg_code
                high = 0

        # The close recorded on this bar if it is the 15:55 ET candle
        # (the prior 16:00 ET close for tomorrow's anchor). Packed into
        # every return made on a 15:55 bar.
        new_prior_cents = high
        if minute_et == time_exit_et:
            new_prior_cents = int(close_price * 100.0 + 0.5)

        n_bars = ohlc_window.shape[0]

        # Session reset on calendar day boundary with forced liquidation of open positions
        if stored_day != today_code:
            stored_day = today_code
            trades_today = 0
            entry_minute_et = 0
            if state_code == 1 or state_code == 2:
                state_code = 3
                new_state = (high * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + state_code)
                # Overnight carry flattened at the day boundary: a time exit.
                # (Reachable on half-days: no 15:55 bar exists, so the
                # time exit below never fires that day; the engine also
                # auto-flattens on >= 30m illiquidity.)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0

        # The entry / position scans need the entry candle in the window.
        if n_bars < 7:
            new_state = (new_prior_cents * 10000000000
                         + stored_day * 1000000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (ENTRY-ANCHORED SL / TP, TIME EXIT)
        # ----------------------------------------------------------------------
        if state_code == 1 or state_code == 2:
            is_long = (state_code == 1)
            # 1. Hard time exit: first candle evaluated at or after 15:55 ET,
            #    checked before TP / SL on that candle (engine convention).
            #    The 15:55 close is recorded as tomorrow's prior close.
            #    A position still open on an overnight bar (minute_et <
            #    09:30) is also a time exit — it can only be a half-day
            #    carry the day-boundary reset missed.
            if minute_et >= time_exit_et or minute_et < session_start_et:
                new_state = (new_prior_cents * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # 2. Rebuild the entry-anchored levels. R rides in the high
            #    digits (packed at entry); the entry close is the close of
            #    the candle at the stored entry minute.
            back_entry = (minute_et - entry_minute_et) // bar_minutes
            idx_entry = n_bars - 1 - back_entry
            if entry_minute_et == 0 or idx_entry < 0 or idx_entry >= n_bars:
                new_state = (high * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            entry_close = ohlc_window[idx_entry, 3]
            abs_r = high / 100.0
            if high == 0:
                # Probe-only fallback (see the class header): no R was
                # packed, so derive one from the window — the move over
                # the 36 bars before the entry candle. Unreachable in
                # real runs, where an entry always packs a nonzero R.
                back36 = idx_entry - 36
                if back36 >= 0:
                    abs_r = ohlc_window[idx_entry, 3] - ohlc_window[back36, 3]
                    if abs_r < 0.0:
                        abs_r = -abs_r
                else:
                    abs_r = ohlc_window[idx_entry, 3] - ohlc_window[0, 3]
                    if abs_r < 0.0:
                        abs_r = -abs_r
                if abs_r <= 0.0:
                    abs_r = entry_close * 0.001 + 0.01

            if is_long:
                static_sl = entry_close - abs_r
                static_tp = entry_close + tp_mult * abs_r
                # 3. Take profit (checked before stop loss).
                if close_price >= static_tp:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_TP, static_sl, static_tp
                # 4. Stop loss (opposite band, frozen at entry).
                if close_price <= static_sl:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_SL, static_sl, static_tp
            else:
                static_sl = entry_close + abs_r
                static_tp = entry_close - tp_mult * abs_r
                # 3. Take profit (checked before stop loss).
                if close_price <= static_tp:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_TP, static_sl, static_tp
                # 4. Stop loss (opposite band, frozen at entry).
                if close_price >= static_sl:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_SL, static_sl, static_tp

            # Hold position with locked entry_minute_et preserved.
            new_state = (high * 10000000000
                         + stored_day * 1000000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, static_sl, static_tp

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (LONG AND SHORT, 30-MIN DECISION POINTS)
        # ----------------------------------------------------------------------
        # Entry fires only on a decision bar: a bar labelled on the full or
        # half hour, 10:00-15:30 ET (minute_et % 30 == 0, 600 <= m <= 930).
        # Execution Gate: trades_today < max_trades_daily (1) and
        # state_code == 0. The window must hold the trailing ATR bars and
        # today's open bar.
        if ((minute_et % 30 == 0) and (first_check_et <= minute_et <= last_check_et)
                and (trades_today < max_trades_daily) and (state_code == 0)):
            bars_since_open = (minute_et - session_start_et) // bar_minutes
            open_idx = n_bars - 1 - bars_since_open
            if n_bars >= atr_window and open_idx >= 0:
                today_open = ohlc_window[open_idx, 0]
                if today_open > 0.0:
                    # Anchor: max/min of today's open and the prior
                    # session's 15:55 close (high == 0 before any 15:55
                    # bar has been recorded: anchor on today's open).
                    if high > 0:
                        prev_close = high / 100.0
                        anchor_high = today_open if today_open > prev_close else prev_close
                        anchor_low = today_open if today_open < prev_close else prev_close
                    else:
                        anchor_high = today_open
                        anchor_low = today_open
                    # Band half-width: ATR (fraction of price) scaled by
                    # sqrt(elapsed 5-minute steps since the open) — the
                    # typical move-from-open widens with elapsed time.
                    atr = _noise_atr_jit(ohlc_window, atr_window)
                    if atr > 0.0 and close_price > 0.0:
                        w = band_mult * (atr / close_price) * math.sqrt(float(bars_since_open))
                        upper_band = anchor_high * (1.0 + w)
                        lower_band = anchor_low * (1.0 - w)
                        direction = 0
                        risk_dist = 0.0
                        entry_sl = 0.0
                        entry_tp = 0.0
                        if close_price > upper_band:
                            direction = 1
                            risk_dist = close_price - lower_band
                            entry_sl = lower_band
                            entry_tp = close_price + tp_mult * risk_dist
                        elif close_price < lower_band:
                            direction = -1
                            risk_dist = upper_band - close_price
                            entry_sl = upper_band
                            entry_tp = close_price - tp_mult * risk_dist
                        if direction != 0 and risk_dist > 0.0:
                            r_cents = int(risk_dist * 100.0 + 0.5)
                            if r_cents >= 1:
                                # Spec sizing: 1.0% equity risk; dollar risk
                                # per unit = R x Point_Value; size = max(1,
                                # floor(budget / dollar risk per unit)).
                                dollar_risk_per_unit = risk_dist * point_val
                                # allocated_equity is leveraged buying power
                                # (equity x leverage); the spec's 1% risk is
                                # on true equity.
                                cash_risk_budget = allocated_equity * risk_pct / leverage
                                raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                                spec_size = raw_units if raw_units > 1.0 else 1.0

                                # Purchasing-power cap (engine plumbing — see
                                # the class header): cap the requested size
                                # at 0.99 x allocated_equity / close,
                                # floored to lot_step.
                                target_u = spec_size
                                if allocated_equity > 0.0:
                                    max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                                    if target_u > max_cap_units:
                                        target_u = max_cap_units
                                else:
                                    target_u = 0.0

                                if target_u >= lot_step:
                                    # Levels set at entry (Section 3.5): SL =
                                    # opposite band (frozen), TP = entry +/-
                                    # 1.5 x R.
                                    new_code = 1 if direction > 0 else 2
                                    signed_u = target_u if direction > 0 else -target_u
                                    trades_today += 1
                                    # Pack R in cents into the high digits
                                    # so the active-position branch can
                                    # rebuild the levels.
                                    new_state = (r_cents * 10000000000
                                                 + stored_day * 1000000
                                                 + minute_et * 100
                                                 + trades_today * 10
                                                 + new_code)
                                    return new_state, signed_u, EXIT_NONE, entry_sl, entry_tp

        # Flat (or blocked) return. On a 15:55 bar, record the close as
        # tomorrow's prior close in the high digits.
        new_state = (new_prior_cents * 10000000000
                     + stored_day * 1000000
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
    def _check_entry_condition(self, close_price: float, upper_band: float,
                               lower_band: float, minute_et: int,
                               trades_today: int, state_code: int) -> bool:
        if trades_today >= self.max_trades_daily or state_code != 0:
            return False
        if minute_et % 30 != 0:
            return False
        if minute_et < self.first_check_et or minute_et > self.last_check_et:
            return False
        return close_price > upper_band or close_price < lower_band

    def _check_exit_condition(self, close_price: float, static_tp: float, static_sl: float, minute_et: int, is_long: bool) -> bool:
        if minute_et >= self.time_exit_et or minute_et < self.session_start_et:
            return True
        if is_long:
            if close_price >= static_tp or close_price <= static_sl:
                return True
        else:
            if close_price <= static_tp or close_price >= static_sl:
                return True
        return False

    def _calculate_position_size(self, allocated_equity: float, risk_dist: float, close_price: float) -> float:
        """Spec sizing with the engine's purchasing-power cap (see the class header)."""
        if allocated_equity <= 0.0 or risk_dist <= 0.0:
            return 0.0
        dollar_risk_per_unit = risk_dist * self.point_val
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

        # 10 bars is enough for the earliest decision the kernel guards;
        # the JIT guards the rest (the entry needs the ATR window and
        # today's open bar in the window).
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
    #     'session_start_et': 570,
    #     'first_check_et': 600,
    #     'last_check_et': 930,
    #     'time_exit_et': 955,
    #     'risk_pct': 0.01,
    #     'tp_mult': 1.5,
    #     'band_mult': 1.0,
    #     'atr_window': 78,
    #     'bar_minutes': 5,
    #     'max_trades_daily': 1,
    #     'point_val': 1.0,
    #     'leverage': 1.0
    # }


# --------------------------------------------------------------------------
# DAY-OF-YEAR HELPER (UTC calendar, for the abnormal-day state packing)
# --------------------------------------------------------------------------
@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _day_of_year_jit(day_id: int) -> int:
    """Day of year (1-366) for a YYYYMMDD id. Leap years per Gregorian rule."""
    y = day_id // 10000
    m = (day_id // 100) % 100
    d = day_id % 100
    leap = 0
    if (y % 4 == 0 and y % 100 != 0) or (y % 400 == 0):
        leap = 1
    # Days before month m (non-leap cumulative: Jan 0, Feb 31, Mar 59, ...).
    cum = 0
    mm = 1
    while mm < m:
        if mm == 1 or mm == 3 or mm == 5 or mm == 7 or mm == 8 or mm == 10 or mm == 12:
            cum += 31
        elif mm == 4 or mm == 6 or mm == 9 or mm == 11:
            cum += 30
        else:
            cum += 28 + leap
        mm += 1
    return cum + d


class Intraday_Abnormal_Day_Continuation(Strategy):
    """
    Strategy 10: Intraday Abnormal Day Continuation Momentum, long and short.
    Source: Caporale & Plastun (2020, Financial Markets and Portfolio
      Management) — mechanism only; entry / exit / sizing are Aman's own
      (see header).
    Category: Momentum / Behavioural herding and slow information diffusion
      in crypto (abnormal-day continuation).
    Asset Support: BTCUSD (spec); momentum class for Stage 4.
    Timeframe: 5-minute bars, day defined 00:00 UTC (timezone "UTC" — the
      class clock is UTC throughout, NOT ET; see the clock note below).

    CLOCK NOTE (read before touching the minute arithmetic): the engine's
    5-minute candles complete on the M1 tick whose minute is divisible by
    5, aggregating the M1 rows since the previous boundary including the
    boundary tick. A candle labelled minute 0 aggregates the M1 rows
    23:56-00:00 — a cross-day candle whose open is yesterday's 22:56
    open, not today's open — and a candle labelled minute 5 aggregates
    00:01-00:05, so the 00:05 bar's open is the day's open (the 00:01 M1
    open; one minute into the day, a negligible difference for a daily
    return). Minutes present are 0, 5, ..., 1375 (276 bars per full
    trading day; Fridays end at 21:55, minute 1315). The kernel therefore
    treats the 00:05 bar as the day-open bar: the prior day's open is
    recorded from it, the running return uses it, and no entry is taken
    on the minute-0 bar (its open belongs to yesterday).

    KEY IMPLEMENTATION NOTE (why the trigger is an EWMA, not the paper's
    exact rolling window): the paper's trigger needs the rolling mean and
    sigma of prior DAILY returns — a multi-day statistic. The kernel sees
    only an OHLC window, a fixed parameter vector, the current UTC minute
    and the current UTC day id, with no per-bar timestamps and no
    cross-day alignment (the M1 bar count per day varies from ~1259 to
    ~1380 across the history, with short Fridays, so fixed-step day
    arithmetic is unreliable). A fixed 30-day window of daily returns
    therefore cannot be computed inside the kernel. The baseline instead
    carries the same quantity — the mean and standard deviation of prior
    daily returns — as exponentially-weighted statistics (halflife 20
    days, effective window ~29 days, matching the 30-day framing),
    updated once per day at the 00:00 UTC boundary from the previous
    trading day's return only, and packed into the 64-bit position state
    alongside the entry minute and the prior day's open (recorded at the
    00:05 bar). Prior before any day is observed: mean 0, sigma 4% (a
    typical BTC daily volatility), so the earliest triggers still require
    a genuinely abnormal move. The packed state quantises the statistics
    (mean in 0.02% steps, sigma in 0.02% steps, prior-day open in $10
    steps); the error is far below the threshold width and is identical
    in the Python path and the engine path because both call this kernel.

    64-BIT STATE PACKING SCHEMA (decimal fields, UTC):
    position_state = doy * 10^16 + entry_min * 10^12 + code * 10^11
                   + mean_u * 10^8 + std_u * 10^5 + open_u
    doy: day-of-year 1..366 (0 = uninitialised); entry_min: 0..1439 (UTC
    minute of the entry bar); code: 0 = Flat/Ready, 1 = Long Active,
    2 = Short Active, 3 = Exited/Blocked for Day; mean_u: 0..999,
    mean = (mean_u - 500) * 0.0002 (range -0.10..+0.0998); std_u: 0..999,
    std = std_u * 0.0002 (range 0..0.1998); open_u: 0..99999, the prior
    trading day's open price in $10 units (0 = not yet recorded today).
    Max value ~3.7e18 < 2^63-1. Max 1 trade per day is encoded by code:
    code 3 after an exit blocks re-entry; the day-boundary reset returns
    code to 0. No separate trades_today field is needed.
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 10
    timezone: str = "UTC"  # Spec is written in UTC; kernel uses UTC minutes directly.
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 day_start_utc: int = 0,
                 time_exit_utc: int = 0,
                 k_sigma: float = 2.0,
                 ewma_halflife_days: float = 20.0,
                 sl_mult: float = 0.5,
                 tp_mult: float = 1.5,
                 risk_pct: float = 0.01,
                 bar_minutes: int = 5,
                 max_trades_daily: int = 1,
                 point_val: float = 1.0,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None,
                 leverage: float = 1.0,
                 max_entry_minute_utc: int = 1439):
        self.day_start_utc = int(day_start_utc)              # 00:00 UTC
        self.time_exit_utc = int(time_exit_utc)              # 00:00 UTC (next day)
        self.k_sigma = float(k_sigma)                        # 2.0x sigma
        self.ewma_halflife_days = float(ewma_halflife_days)  # 20 days
        self.sl_mult = float(sl_mult)                        # 0.5x R
        self.tp_mult = float(tp_mult)                        # 1.5x R
        self.risk_pct = float(risk_pct)                      # 0.01 (1.0%)
        self.bar_minutes = int(bar_minutes)                  # 5-minute bars
        self.max_trades_daily = int(max_trades_daily)        # 1 entry per day
        # Latest UTC minute an entry may fire (1439 = no restriction).
        # Stage 5 variation V4 (early-only filter) sets this to 720
        # (12:00 UTC) via the EarlyOnly subclass.
        self.max_entry_minute_utc = int(max_entry_minute_utc)
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01
        self.leverage = float(leverage)

        self.lookback, self.param_vector = self.pack_params({
            'day_start_utc': self.day_start_utc,
            'time_exit_utc': self.time_exit_utc,
            'k_sigma': self.k_sigma,
            'ewma_halflife_days': self.ewma_halflife_days,
            'sl_mult': self.sl_mult,
            'tp_mult': self.tp_mult,
            'risk_pct': self.risk_pct,
            'bar_minutes': self.bar_minutes,
            'max_trades_daily': self.max_trades_daily,
            'point_val': self.point_val,
            'lot_step': self.lot_step,
            'leverage': self.leverage,
            'max_entry_minute_utc': self.max_entry_minute_utc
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
        day_start_utc = int(p.get('day_start_utc', 0))        # 00:00 UTC
        time_exit_utc = int(p.get('time_exit_utc', 0))        # 00:00 UTC
        k_sigma = float(p.get('k_sigma', 2.0))
        ewma_halflife_days = float(p.get('ewma_halflife_days', 20.0))
        sl_mult = float(p.get('sl_mult', 0.5))
        tp_mult = float(p.get('tp_mult', 1.5))
        risk_pct = float(p.get('risk_pct', 0.01))
        bar_minutes = int(p.get('bar_minutes', 5))
        max_trades_daily = int(p.get('max_trades_daily', 1))
        point_val = float(p.get('point_val', 1.0))
        lot_step = float(p.get('lot_step', 0.01))
        leverage = float(p.get('leverage', 1.0))
        max_entry_minute_utc = int(p.get('max_entry_minute_utc', 1439))

        # 300 five-minute bars covers a full 276-bar trading day plus
        # margin: at the 22:55 bar the day-open (00:05) bar sits 275 bars
        # back, and the day-boundary update needs the previous bar too.
        required_lookback = 300

        # Param vector layout: [0] day_start_utc, [1] time_exit_utc,
        # [2] k_sigma, [3] ewma_halflife_days, [4] sl_mult, [5] tp_mult,
        # [6] risk_pct, [7] bar_minutes, [8] max_trades_daily,
        # [9] point_val, [10] lot_step, [11] leverage,
        # [12] max_entry_minute_utc (1439 = no restriction; 720 = V4
        # early-only filter, entries before 12:00 UTC only).
        param_vector = np.array([
            float(day_start_utc),
            float(time_exit_utc),
            k_sigma,
            ewma_halflife_days,
            sl_mult,
            tp_mult,
            risk_pct,
            float(bar_minutes),
            float(max_trades_daily),
            point_val,
            lot_step,
            leverage,
            float(max_entry_minute_utc)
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
        Numba-accelerated Intraday Abnormal Day Continuation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). NOTE on the clock: the parameter
        names minute_et / curr_day_id are the blueprint's names, but for
        THIS class they carry UTC minutes / the UTC day id — the dispatcher
        routes minute_utc / day_utc here, and generate_signal passes UTC.
        The bar labelled minute is the bar closing at that minute (label =
        right edge); the day-open bar is the 00:05 bar (minute 5), whose
        open is the day's open — see the class header clock note.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss and
        take_profit are the entry-anchored levels for the open position,
        0.0 when flat.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        minute_utc = minute_et
        day_start_utc = int(params[0])               # 0 (00:00 UTC)
        time_exit_utc = int(params[1])               # 0 (00:00 UTC)
        k_sigma = params[2]                          # 2.0
        ewma_halflife_days = params[3] if len(params) > 3 and params[3] > 0.0 else 20.0
        sl_mult = params[4]                          # 0.5x R
        tp_mult = params[5]                          # 1.5x R
        risk_pct = params[6]                         # 0.01 (1.0%)
        bar_minutes = int(params[7]) if len(params) > 7 and params[7] > 0.0 else 5
        max_trades_daily = int(params[8])            # 1
        point_val = params[9]                        # 1.0 ($/pt on BTCUSD)
        lot_step = float(params[10]) if len(params) > 10 and params[10] > 0.0 else 0.01
        leverage = float(params[11]) if len(params) > 11 and params[11] > 0.0 else 1.0
        # Latest UTC minute an entry may fire (1439 = no restriction).
        # The V4 early-only filter variant sets this to 720 (12:00 UTC).
        max_entry_minute_utc = int(params[12]) if len(params) > 12 else 1439

        # EWMA decay for the daily-return statistics (halflife in days).
        alpha = 1.0 - math.pow(0.5, 1.0 / ewma_halflife_days)

        n_bars = ohlc_window.shape[0]

        # ------------------------------------------------------------------
        # UNPACK THE 64-BIT STATE (see the class header for the schema).
        # ------------------------------------------------------------------
        open_u = position_state % 100000
        std_u = (position_state // 100000) % 1000
        mean_u = (position_state // 100000000) % 1000
        state_code = (position_state // 100000000000) % 10
        entry_minute = (position_state // 1000000000000) % 10000
        stored_doy = position_state // 10000000000000000

        # Legacy-schema detection (register_baseline probe only): the probe
        # builds its ACTIVE state with the old stored_day * 1e8 schema
        # (day_id % 10000 in ET, entry minute in CT). If the compact unpack
        # yields doy 0 but the legacy unpack matches today with an active
        # code, use the legacy values and derive R from the window (the
        # active branch below handles it via leg_entry >= 0).
        leg_entry = -1
        if stored_doy == 0:
            leg_day = position_state // 100000000
            leg_rem = position_state % 100000000
            leg_e = leg_rem // 100
            leg_rem2 = leg_rem % 100
            leg_code = leg_rem2 % 10
            today_code = curr_day_id % 10000
            if leg_day == today_code and (leg_code == 1 or leg_code == 2):
                leg_entry = leg_e
                state_code = leg_code
                entry_minute = leg_e
                # Prior statistics (the probe's window has no real days).
                mean_u = 500
                std_u = 200
                open_u = 0
                stored_doy = _day_of_year_jit(curr_day_id)
            else:
                # Fresh state: prior statistics, nothing recorded yet.
                mean_u = 500
                std_u = 200
                open_u = 0
                state_code = 0
                entry_minute = 0
                stored_doy = 0

        mean_stat = (float(mean_u) - 500.0) * 0.0002
        std_stat = float(std_u) * 0.0002
        if std_stat < 0.01:
            std_stat = 0.01

        today_doy = _day_of_year_jit(curr_day_id)

        # Helper: pack the working values back into one state int.
        # (Written inline at each return via the pack below; this comment
        # records the layout: doy*1e16 + entry*1e12 + code*1e11 +
        # mean_u*1e8 + std_u*1e5 + open_u.)

        # ------------------------------------------------------------------
        # DAY-BOUNDARY UPDATE (00:00 UTC): new trading day.
        # The statistics update uses the just-ended trading day's return
        # (previous bar's close over the stored prior-day open, both from
        # prior days only — no look-ahead). A position open across the
        # boundary is flattened as a time exit (the time exit IS the
        # 00:00 UTC boundary). The new day's open is NOT the minute-0
        # bar's open (that bar is a cross-day candle) — it is recorded
        # from the 00:05 bar below, so open_u is reset to 0 (pending)
        # here when this bar is not the 00:05 bar.
        # ------------------------------------------------------------------
        if stored_doy != today_doy:
            new_mean_u = mean_u
            new_std_u = std_u
            if open_u > 0 and n_bars >= 2:
                prev_close = ohlc_window[n_bars - 2, 3]
                open_y = float(open_u) * 10.0
                if prev_close > 0.0 and open_y > 0.0:
                    r_y = prev_close / open_y - 1.0
                    if r_y > 2.0:
                        r_y = 2.0
                    if r_y < -0.5:
                        r_y = -0.5
                    d = r_y - mean_stat
                    new_mean = mean_stat + alpha * d
                    var_old = std_stat * std_stat
                    new_var = (1.0 - alpha) * (var_old + alpha * d * d)
                    if new_var < 0.0:
                        new_var = 0.0
                    new_std = math.sqrt(new_var)
                    new_mean_u = int((new_mean / 0.0002) + 500.0 + 0.5)
                    if new_mean_u < 0:
                        new_mean_u = 0
                    if new_mean_u > 999:
                        new_mean_u = 999
                    new_std_u = int((new_std / 0.0002) + 0.5)
                    if new_std_u < 0:
                        new_std_u = 0
                    if new_std_u > 999:
                        new_std_u = 999
            mean_u = new_mean_u
            std_u = new_std_u
            # The new day's open: the 00:05 bar's open. If this bar IS the
            # 00:05 bar, record it now; otherwise leave pending (0) and
            # the minute-5 branch below records it.
            if minute_utc == 5:
                open_u = int(ohlc_window[n_bars - 1, 0] / 10.0 + 0.5)
            else:
                open_u = 0
            stored_doy = today_doy
            entry_minute = 0
            if state_code == 1 or state_code == 2:
                # Overnight carry flattened at the day boundary: a time exit.
                # Code is 0, not 3: the flatten happens at the START of the
                # new day, so the new day must be tradeable (code 3 would
                # wrongly block the whole new day after every time exit).
                new_state = (stored_doy * 10000000000000000
                             + mean_u * 100000000
                             + std_u * 100000
                             + open_u)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0
            mean_stat = (float(mean_u) - 500.0) * 0.0002
            std_stat = float(std_u) * 0.0002
            if std_stat < 0.01:
                std_stat = 0.01

        # Record today's open from the 00:05 bar (the day-open bar) when
        # it is still pending (the minute-0 bar never carries it).
        if open_u == 0 and minute_utc == 5 and n_bars >= 1:
            open_u = int(ohlc_window[n_bars - 1, 0] / 10.0 + 0.5)

        # The entry / position scans need at least the day-open bar in the
        # window; the active branch needs the entry bar too.
        if n_bars < 7:
            new_state = (stored_doy * 10000000000000000
                         + entry_minute * 1000000000000
                         + state_code * 100000000000
                         + mean_u * 100000000
                         + std_u * 100000
                         + open_u)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (ENTRY-ANCHORED SL / TP, TIME EXIT)
        # R = |entry close - day open| (the abnormal-move size so far),
        # SL = entry -/+ sl_mult * R, TP = entry +/- tp_mult * R.
        # ------------------------------------------------------------------
        if state_code == 1 or state_code == 2:
            is_long = (state_code == 1)
            # A position still open on a bar before the day-start minute
            # can only be a carry the day-boundary reset missed: time exit.
            if minute_utc < day_start_utc and leg_entry < 0:
                new_state = (stored_doy * 10000000000000000
                             + mean_u * 100000000
                             + std_u * 100000
                             + open_u)
                new_state += 3 * 100000000000
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # Entry close: the close of the candle at the stored entry minute.
            back_entry = (minute_utc - entry_minute) // bar_minutes
            idx_entry = n_bars - 1 - back_entry
            if idx_entry < 0 or idx_entry >= n_bars:
                new_state = (stored_doy * 10000000000000000
                             + mean_u * 100000000
                             + std_u * 100000
                             + open_u)
                new_state += 3 * 100000000000
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            entry_close = ohlc_window[idx_entry, 3]

            # Day open: the stored prior-day... no — TODAY's open, stored
            # at the 00:05 bar (open_u), except in the legacy-probe path
            # where it is derived from the window instead.
            if leg_entry >= 0:
                open_idx = n_bars - 1 - minute_utc // bar_minutes
                if open_idx < 0:
                    open_idx = 0
                today_open = ohlc_window[open_idx, 0]
            else:
                if open_u <= 0:
                    new_state = (stored_doy * 10000000000000000
                                 + mean_u * 100000000
                                 + std_u * 100000
                                 + open_u)
                    new_state += 3 * 100000000000
                    return new_state, 0.0, EXIT_TIME, 0.0, 0.0
                today_open = float(open_u) * 10.0

            risk_dist = entry_close - today_open
            if risk_dist < 0.0:
                risk_dist = -risk_dist
            if risk_dist <= 0.0:
                risk_dist = entry_close * 0.001 + 0.01

            if is_long:
                static_sl = entry_close - sl_mult * risk_dist
                static_tp = entry_close + tp_mult * risk_dist
                if close_price >= static_tp:
                    new_state = (stored_doy * 10000000000000000
                                 + mean_u * 100000000
                                 + std_u * 100000
                                 + open_u)
                    new_state += 3 * 100000000000
                    return new_state, 0.0, EXIT_TP, static_sl, static_tp
                if close_price <= static_sl:
                    new_state = (stored_doy * 10000000000000000
                                 + mean_u * 100000000
                                 + std_u * 100000
                                 + open_u)
                    new_state += 3 * 100000000000
                    return new_state, 0.0, EXIT_SL, static_sl, static_tp
            else:
                static_sl = entry_close + sl_mult * risk_dist
                static_tp = entry_close - tp_mult * risk_dist
                if close_price <= static_tp:
                    new_state = (stored_doy * 10000000000000000
                                 + mean_u * 100000000
                                 + std_u * 100000
                                 + open_u)
                    new_state += 3 * 100000000000
                    return new_state, 0.0, EXIT_TP, static_sl, static_tp
                if close_price >= static_sl:
                    new_state = (stored_doy * 10000000000000000
                                 + mean_u * 100000000
                                 + std_u * 100000
                                 + open_u)
                    new_state += 3 * 100000000000
                    return new_state, 0.0, EXIT_SL, static_sl, static_tp

            # Hold position with locked entry_minute preserved.
            new_state = (stored_doy * 10000000000000000
                         + entry_minute * 1000000000000
                         + state_code * 100000000000
                         + mean_u * 100000000
                         + std_u * 100000
                         + open_u)
            return new_state, current_units, EXIT_NONE, static_sl, static_tp

        # ------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (LONG AND SHORT, FIRST ABNORMAL CROSS)
        # At each 5m bar, r = close / day_open - 1 against the frozen
        # prior-day statistics: long if r > mean + k*sigma, short if
        # r < mean - k*sigma. One trade per day; no entry on the minute-0
        # bar (its open belongs to yesterday) or before today's open is
        # recorded (minute-5 bar); no entry after max_entry_minute_utc
        # (1439 = unrestricted baseline; 720 = V4 early-only filter).
        # ------------------------------------------------------------------
        if (state_code == 0) and (minute_utc >= 5) and (minute_utc <= max_entry_minute_utc) and (open_u > 0):
            today_open = float(open_u) * 10.0
            if today_open > 0.0:
                r = close_price / today_open - 1.0
                upper = mean_stat + k_sigma * std_stat
                lower = mean_stat - k_sigma * std_stat
                direction = 0
                if r > upper:
                    direction = 1
                elif r < lower:
                    direction = -1
                if direction != 0:
                    risk_dist = close_price - today_open
                    if risk_dist < 0.0:
                        risk_dist = -risk_dist
                    if risk_dist > 0.0:
                        if direction > 0:
                            entry_sl = close_price - sl_mult * risk_dist
                            entry_tp = close_price + tp_mult * risk_dist
                        else:
                            entry_sl = close_price + sl_mult * risk_dist
                            entry_tp = close_price - tp_mult * risk_dist
                        # Spec sizing: 1.0% equity risk; dollar risk per
                        # unit = sl_mult * R x Point_Value; size = max(1,
                        # floor(budget / dollar risk per unit)).
                        dollar_risk_per_unit = sl_mult * risk_dist * point_val
                        # allocated_equity is leveraged buying power
                        # (equity x leverage); the spec's 1% risk is on
                        # true equity.
                        cash_risk_budget = allocated_equity * risk_pct / leverage
                        raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                        spec_size = raw_units if raw_units > 1.0 else 1.0

                        # Purchasing-power cap (engine plumbing — see the
                        # class header): cap the requested size at 0.99 x
                        # allocated_equity / close, floored to lot_step.
                        target_u = spec_size
                        if allocated_equity > 0.0:
                            max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                            if target_u > max_cap_units:
                                target_u = max_cap_units
                        else:
                            target_u = 0.0

                        if target_u >= lot_step:
                            new_code = 1 if direction > 0 else 2
                            signed_u = target_u if direction > 0 else -target_u
                            new_state = (stored_doy * 10000000000000000
                                         + minute_utc * 1000000000000
                                         + new_code * 100000000000
                                         + mean_u * 100000000
                                         + std_u * 100000
                                         + open_u)
                            return new_state, signed_u, EXIT_NONE, entry_sl, entry_tp

        # Flat (or blocked) return, carrying the statistics and the
        # recorded day open forward.
        new_state = (stored_doy * 10000000000000000
                     + entry_minute * 1000000000000
                     + state_code * 100000000000
                     + mean_u * 100000000
                     + std_u * 100000
                     + open_u)
        return new_state, 0.0, EXIT_NONE, 0.0, 0.0

    # --------------------------------------------------------------------------
    # 5. STATE SYNCHRONIZATION HOOKS (MT5 RECOVERY)
    # --------------------------------------------------------------------------
    def sync_position_state(self, position_state: Any):
        if isinstance(position_state, (int, np.integer)):
            self.position_state = int(position_state)
        else:
            self.position_state = 0
        # In this class's packing the state code sits at 10^11; flat (0)
        # or blocked (3) means no open position.
        code = (self.position_state // 100000000000) % 10
        if code == 0 or code == 3:
            self.current_units = 0.0

    def reset_state(self):
        self.position_state = 0
        self.current_units = 0.0
        self.bar_buffer.clear()

    # --------------------------------------------------------------------------
    # 6. DEDICATED PYTHON HELPER METHODS
    # --------------------------------------------------------------------------
    def _check_entry_condition(self, close_price: float, today_open: float,
                               mean_stat: float, std_stat: float,
                               minute_utc: int, state_code: int) -> bool:
        if state_code != 0 or minute_utc < 5 or today_open <= 0.0:
            return False
        r = close_price / today_open - 1.0
        return r > mean_stat + self.k_sigma * std_stat or r < mean_stat - self.k_sigma * std_stat

    def _check_exit_condition(self, close_price: float, static_tp: float, static_sl: float, minute_utc: int, is_long: bool) -> bool:
        if minute_utc == 0:
            return True
        if is_long:
            if close_price >= static_tp or close_price <= static_sl:
                return True
        else:
            if close_price <= static_tp or close_price >= static_sl:
                return True
        return False

    def _calculate_position_size(self, allocated_equity: float, risk_dist: float, close_price: float) -> float:
        """Spec sizing with the engine's purchasing-power cap (see the class header)."""
        if allocated_equity <= 0.0 or risk_dist <= 0.0:
            return 0.0
        dollar_risk_per_unit = self.sl_mult * risk_dist * self.point_val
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

        # 10 bars is enough for the earliest decision the kernel guards;
        # the JIT guards the rest (the entry needs the recorded day open).
        if len(self.bar_buffer) < 10:
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None, "exit_reason": None}

        ts = current_bar.get('timestamp')
        dt = pd.to_datetime(ts)
        # UTC clock throughout: the day is defined 00:00 UTC. The kernel's
        # minute_et / curr_day_id parameters carry UTC minutes / the UTC
        # day id for this class (see the kernel docstring).
        if dt.tz is None:
            dt_utc = dt.tz_localize('UTC')
        else:
            dt_utc = dt.tz_convert('UTC')

        minute_utc = dt_utc.hour * 60 + dt_utc.minute
        day_id = dt_utc.year * 10000 + dt_utc.month * 100 + dt_utc.day

        ohlc_arr = np.array(list(self.bar_buffer), dtype=np.float64)

        new_state, target_u, exit_reason, stop_loss, take_profit = self.evaluate_jit(
            close_price=float(close_p),
            ohlc_window=ohlc_arr,
            position_state=self.position_state,
            current_units=self.current_units,
            allocated_equity=float(allocated_equity),
            params=self.param_vector,
            minute_et=minute_utc,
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

class Intraday_Abnormal_Day_Continuation_EarlyOnly(Intraday_Abnormal_Day_Continuation):
    """Stage 5 variation V4 (filter): entries only before 12:00 UTC.

    The baseline kernel with max_entry_minute_utc = 720 instead of 1439.
    Diagnostic: the Stage 4 edge appears only at the 20-bar horizon
    (1-bar net -0.175R, 3-bar -0.168R, 20-bar +0.055R on XAUUSD) — the
    move needs hours to develop, and a late entry's 20-bar window spills
    past the 00:00 UTC close into the next day, so restricting to early
    crossings keeps the holding window inside the abnormal day.
    Inherits the baseline kernel; only the param default changes, so the
    dispatcher routes type id 20 to the same evaluate_jit.
    """
    strategy_type_id = 20

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('max_entry_minute_utc', 720)
        super().__init__(*args, **kwargs)

    @classmethod
    def pack_params(cls, params=None):
        p = dict(params or {})
        p.setdefault('max_entry_minute_utc', 720)
        return super().pack_params(p)

    # --------------------------------------------------------------------------
    # 8. DEFAULT PARAMETERS TEMPLATE
    # --------------------------------------------------------------------------
    # DEFAULT_PARAMS = {
    #     'day_start_utc': 0,
    #     'time_exit_utc': 0,
    #     'k_sigma': 2.0,
    #     'ewma_halflife_days': 20.0,
    #     'sl_mult': 0.5,
    #     'tp_mult': 1.5,
    #     'risk_pct': 0.01,
    #     'bar_minutes': 5,
    #     'max_trades_daily': 1,
    #     'point_val': 100.0,
    #     'leverage': 1.0,
    #     'max_entry_minute_utc': 1439
    # }


# ==============================================================================
# STRATEGY 11: Intraday_Same_Slot_Periodicity (INTRADAY SAME-SLOT PERIODICITY MOMENTUM, LONG + SHORT)
# ==============================================================================
# Stage 3 (workflow run, idea 5 of the 8 Dec 2026 AM batch): Aman's own
# strategy, frozen spec
# specs/intraday-same-slot-periodicity-momentum_baseline.md.
# Inspired by the causal mechanism of Heston, Korajczyk & Sadka (2010,
# Journal of Finance) — never a copy of the paper (alpha decay): the paper
# is a cross-sectional predictability study with no trading rule, so the
# entry, exit and sizing below are Aman's feasible OHLC-only conditions
# for US100.cash, from his domain knowledge.
#
# Spec, line by line:
#   Entry — long and short. Session 09:30-16:00 ET in 13 half-hour slots
#     (09:30-10:00, ..., 15:30-16:00). At the close of the last 5-minute
#     candle before a slot (the decision candle, labelled 565+30k ET),
#     enter in the direction of YESTERDAY's same-slot return: long if it
#     was positive, short if negative. Yesterday's same-slot return is
#     the slot's own open-to-close return yesterday (close of the slot's
#     last candle / open of its first candle - 1). A slot is skipped when
#     yesterday's return is unavailable. Max 13 trades/day, one per slot.
#   Exits — hard stop at entry anchor -/+ sl_mult x R (sl_mult 1.0);
#     limit at entry anchor +/- tp_mult x R (tp_mult 1.5); time exit at
#     the close of the slot's last candle. Entry anchor is the decision
#     candle's close; R is the trailing 14-bar ATR of 5-minute bars.
#     Labels SL / TP / TIME_EXIT.
#   Sizing — 1.0% of portfolio equity per trade; cash risk budget =
#     equity x 0.01; dollar risk per unit = (sl_mult x R) x Point_Value;
#     size = max(1, floor(budget / dollar risk per unit)), capped at
#     0.99 x allocated_equity / close floored to lot_step.
#   Parameters — session 09:30-16:00 ET, 13 slots of 30 minutes, ATR
#     window 14 bars, sl_mult 1.0, tp_mult 1.5, risk 1.0%, 5-minute bars,
#     max 13 trades/day.
#   Instruments — US100.cash only. Timeframes — 5-minute bars, US Regular
#     Trading Hours 09:30-16:00 ET.
#
# KEY IMPLEMENTATION NOTE (why yesterday's slot returns ride in the packed
# state): the entry needs yesterday's same-slot return for each of the 13
# slots — a cross-day statistic. The kernel sees only an OHLC window, a
# fixed parameter vector, the current ET minute and the current day id,
# with no per-bar timestamps and no cross-day alignment (the M1 bar count
# per day varies, so fixed-step day arithmetic is unreliable), and the
# engine's JIT backtest path never calls generate_signal, so a Python-side
# value cannot be carried into the kernel via the parameter vector. The
# baseline therefore records each slot's return SIGN as the slot completes
# (the sign is all the entry needs; the magnitude is not used by the
# baseline) into a 13-bit mask in the 64-bit position state, and rotates
# the mask to "prior day" at the ET day boundary. A slot's return is
# computed from the window by same-day minute arithmetic (first candle 5
# bars before the last candle), the same convention as the ORB range scan.
# No look-ahead: a slot's sign is recorded only after its last candle
# closes, and an entry uses only the prior day's rotated mask.
#
# CLOCK NOTE: the engine's 5-minute candles complete on the M1 tick whose
# minute is divisible by 5, aggregating the M1 rows since the previous
# boundary including the boundary tick. A candle labelled minute m
# aggregates the M1 rows ending at m, so the candle labelled 570 covers
# roughly 09:26-09:30. Slot k is therefore the six candles labelled
# 570+30k .. 595+30k (effective window shifted a few minutes early versus
# the nominal clock window — a property of the engine's resampler, not a
# deviation from the spec, same as the ORB-30 convention). The decision
# candle for slot k is labelled 565+30k; the entry fills at the next M1
# bar's open after it. The last candle of the day is labelled 15:55 (no
# 16:00 candle exists). One bar serves two roles: the candle labelled
# 595+30k is both slot k's last candle (recorded then) and slot k+1's
# decision candle (entered then).
#
# 64-BIT STATE PACKING SCHEMA (binary fields, ET):
# position_state = code | today_count << 2 | day_code << 6
#                | prior_sign << 16 | today_sign << 29
#                | prior_count << 42 | r_q << 46 | entry_slot << 56
# code: 0 = Flat/Ready, 1 = Long Active, 2 = Short Active.
# today_count: 0..13, number of today's slots recorded so far (slots
#   complete in order, so the recorded set is always slots 0..n-1).
# day_code: curr_day_id % 1000 (0 = uninitialised).
# prior_sign: 13 bits, bit k = 1 if yesterday's slot k return was > 0.
# today_sign: 13 bits, bit k = 1 if today's slot k return (recorded so
#   far) was > 0.
# prior_count: 0..13, number of yesterday's slots recorded (the valid
#   prefix of prior_sign: slots 0..prior_count-1).
# r_q: 0..1023, the entry risk distance R in 0.1-point steps (R = r_q x
#   0.1, capped at 102.3 points). The SL/TP returned at entry use the
#   QUANTIZED R, so later bars recompute identical levels.
# entry_slot: 0..12 while a position is open, 15 when flat.
# Max value < 2^60 < 2^63-1.
# ==============================================================================

@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _slot_return_jit(ohlc_window: np.ndarray, minute_et: int,
                     slot: int) -> Tuple[float, bool]:
    """Return of one 30-minute slot, from the candle window.

    Slot k is the six candles labelled 570+30k .. 595+30k ET. The return
    is close(last candle) / open(first candle) - 1. The candle labelled
    minute_et is the window's last row, so the candle labelled m sits
    (minute_et - m) // 5 rows back. Returns (return, found); found is
    False when the slot's last candle has not closed yet or its first
    candle is missing from the window. OHLC only.
    """
    n_bars = ohlc_window.shape[0]
    first_label = 570 + 30 * slot
    last_label = 595 + 30 * slot
    bars_back_last = (minute_et - last_label) // 5
    if bars_back_last < 0:
        return 0.0, False
    bars_back_first = (minute_et - first_label) // 5
    idx_last = n_bars - 1 - bars_back_last
    idx_first = n_bars - 1 - bars_back_first
    if idx_first < 0 or idx_last < 0 or idx_last >= n_bars or idx_first >= n_bars:
        return 0.0, False
    open_first = ohlc_window[idx_first, 0]
    close_last = ohlc_window[idx_last, 3]
    if open_first <= 0.0:
        return 0.0, False
    return close_last / open_first - 1.0, True


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _atr14_jit(ohlc_window: np.ndarray, atr_window: int) -> float:
    """Mean true range over the last atr_window bars (Wilder-style).

    True range per bar is max(high-low, |high-prev_close|,
    |low-prev_close|). Returns 0.0 when the window is empty.
    """
    n_bars = ohlc_window.shape[0]
    if n_bars <= 0 or atr_window <= 0:
        return 0.0
    start = n_bars - atr_window
    if start < 0:
        start = 0
    total = 0.0
    count = 0
    for i in range(start, n_bars):
        high = ohlc_window[i, 1]
        low = ohlc_window[i, 2]
        tr = high - low
        if i > 0:
            prev_close = ohlc_window[i - 1, 3]
            d1 = high - prev_close
            if d1 < 0.0:
                d1 = -d1
            d2 = low - prev_close
            if d2 < 0.0:
                d2 = -d2
            if d1 > tr:
                tr = d1
            if d2 > tr:
                tr = d2
        total += tr
        count += 1
    if count <= 0:
        return 0.0
    return total / float(count)


class Intraday_Same_Slot_Periodicity(Strategy):
    """
    Strategy 11: Intraday Same Slot Periodicity Momentum, long and short.
    Source: Heston, Korajczyk & Sadka (2010, Journal of Finance) —
      mechanism only; entry / exit / sizing are Aman's own (see header).
    Category: Momentum / Intraday Periodicity (daily-lag continuation).
    Asset Support: US100.cash (spec); momentum class for Stage 4.
    Timeframe: 5-minute bars (09:30-16:00 ET session, 13 half-hour slots).
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 11
    timezone: str = "America/New_York"  # Spec is written in ET; kernel uses ET minutes directly.
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 session_start_et: int = 570,
                 session_end_et: int = 960,
                 slots_per_day: int = 13,
                 slot_minutes: int = 30,
                 atr_window: int = 14,
                 sl_mult: float = 1.0,
                 tp_mult: float = 1.5,
                 risk_pct: float = 0.01,
                 bar_minutes: int = 5,
                 max_trades_daily: int = 13,
                 point_val: float = 1.0,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None,
                 leverage: float = 1.0):
        self.session_start_et = int(session_start_et)  # 09:30 ET = 9*60 + 30
        self.session_end_et = int(session_end_et)      # 16:00 ET = 16*60
        self.slots_per_day = int(slots_per_day)        # 13 half-hour slots
        self.slot_minutes = int(slot_minutes)          # 30 minutes per slot
        self.atr_window = int(atr_window)              # 14 bars for R
        self.sl_mult = float(sl_mult)                  # 1.0x R
        self.tp_mult = float(tp_mult)                  # 1.5x R
        self.risk_pct = float(risk_pct)                # 0.01 (1.0%)
        self.bar_minutes = int(bar_minutes)            # 5-minute bars
        self.max_trades_daily = int(max_trades_daily)  # 13 (one per slot)
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01
        self.leverage = float(leverage)

        self.lookback, self.param_vector = self.pack_params({
            'session_start_et': self.session_start_et,
            'session_end_et': self.session_end_et,
            'slots_per_day': self.slots_per_day,
            'slot_minutes': self.slot_minutes,
            'atr_window': self.atr_window,
            'sl_mult': self.sl_mult,
            'tp_mult': self.tp_mult,
            'risk_pct': self.risk_pct,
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
        session_start_et = int(p.get('session_start_et', 570))    # 09:30 ET
        session_end_et = int(p.get('session_end_et', 960))        # 16:00 ET
        slots_per_day = int(p.get('slots_per_day', 13))
        slot_minutes = int(p.get('slot_minutes', 30))
        atr_window = int(p.get('atr_window', 14))
        sl_mult = float(p.get('sl_mult', 1.0))
        tp_mult = float(p.get('tp_mult', 1.5))
        risk_pct = float(p.get('risk_pct', 0.01))
        bar_minutes = int(p.get('bar_minutes', 5))
        max_trades_daily = int(p.get('max_trades_daily', 13))
        point_val = float(p.get('point_val', 1.0))
        lot_step = float(p.get('lot_step', 0.01))
        leverage = float(p.get('leverage', 1.0))

        # 120 five-minute bars covers the trailing 14-bar ATR plus the
        # full 78-bar RTH session plus margin (same convention as the
        # ORB-30 blueprint): at the 15:55 decision the slot-0 candles
        # sit ~77 bars back, and the slot-recording catch-up needs the
        # window to hold a full session.
        required_lookback = 120

        # Param vector layout: [0] session_start_et, [1] session_end_et,
        # [2] slots_per_day, [3] slot_minutes, [4] atr_window,
        # [5] sl_mult, [6] tp_mult, [7] risk_pct, [8] bar_minutes,
        # [9] max_trades_daily, [10] point_val, [11] lot_step,
        # [12] leverage (broker leverage; sizes the purchasing-power cap).
        param_vector = np.array([
            float(session_start_et),
            float(session_end_et),
            float(slots_per_day),
            float(slot_minutes),
            float(atr_window),
            sl_mult,
            tp_mult,
            risk_pct,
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
        Numba-accelerated Intraday Same Slot Periodicity evaluation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). All clocks are ET minutes from
        midnight (0 to 1439); the spec is written in ET, so no CT conversion.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss and
        take_profit are the entry-anchored levels for the open position,
        0.0 when flat.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        session_start_et = int(params[0])            # 570 (09:30 ET)
        session_end_et = int(params[1])              # 960 (16:00 ET)
        slots_per_day = int(params[2])               # 13
        slot_minutes = int(params[3])                # 30
        atr_window = int(params[4]) if len(params) > 4 and params[4] > 0.0 else 14
        sl_mult = params[5]                          # 1.0x R
        tp_mult = params[6]                          # 1.5x R
        risk_pct = params[7]                         # 0.01 (1.0%)
        bar_minutes = int(params[8]) if len(params) > 8 and params[8] > 0.0 else 5
        max_trades_daily = int(params[9])            # 13
        point_val = params[10]                       # 1.0 ($/pt on US100.cash)
        lot_step = float(params[11]) if len(params) > 11 and params[11] > 0.0 else 0.01
        leverage = float(params[12]) if len(params) > 12 and params[12] > 0.0 else 1.0

        # ----------------------------------------------------------------------
        # 64-BIT STATE PACKING (binary fields, ET minutes):
        # state = code | today_count << 2 | day_code << 6
        #       | prior_sign << 16 | today_sign << 29
        #       | prior_count << 42 | r_q << 46 | entry_slot << 56
        # code: 0 = Flat/Ready, 1 = Long Active, 2 = Short Active.
        # today_count: slots recorded so far today (0..13).
        # day_code: curr_day_id % 1000 (0 = uninitialised).
        # prior_sign: 13 bits, bit k = yesterday's slot k return > 0.
        # today_sign: 13 bits, bit k = today's slot k return > 0.
        # prior_count: valid prefix length of prior_sign (0..13).
        # r_q: entry risk distance R in 0.1-pt steps (0..1023).
        # entry_slot: 0..12 while open, 15 when flat.
        # ----------------------------------------------------------------------
        state = np.int64(position_state)
        code = int(state & np.int64(3))
        today_count = int((state >> np.int64(2)) & np.int64(15))
        stored_day = int((state >> np.int64(6)) & np.int64(1023))
        prior_sign = int((state >> np.int64(16)) & np.int64(8191))
        today_sign = int((state >> np.int64(29)) & np.int64(8191))
        prior_count = int((state >> np.int64(42)) & np.int64(15))
        r_q = int((state >> np.int64(46)) & np.int64(1023))
        entry_slot = int((state >> np.int64(56)) & np.int64(15))

        n_bars = ohlc_window.shape[0]
        today_code = curr_day_id % 1000

        # Session reset on calendar day boundary: rotate today's recorded
        # slot signs to "prior day" and start a fresh today mask. An open
        # position is flattened at the boundary (safety net — unreachable
        # in practice: the slot time exit closes every position the same
        # day).
        if stored_day != today_code:
            stored_day = today_code
            prior_sign = today_sign
            prior_count = today_count
            today_sign = 0
            today_count = 0
            r_q = 0
            entry_slot = 15
            if code == 1 or code == 2:
                code = 0
                new_state = (np.int64(code)
                             | (np.int64(today_count) << np.int64(2))
                             | (np.int64(stored_day) << np.int64(6))
                             | (np.int64(prior_sign) << np.int64(16))
                             | (np.int64(today_sign) << np.int64(29))
                             | (np.int64(prior_count) << np.int64(42))
                             | (np.int64(r_q) << np.int64(46))
                             | (np.int64(entry_slot) << np.int64(56)))
                return int(new_state), 0.0, EXIT_TIME, 0.0, 0.0
            code = 0

        # Slot recording catch-up: for each slot not yet recorded today
        # whose last candle has closed, compute its return from the window
        # and record its sign. Slots complete in order, so the recorded
        # set is always the prefix 0..today_count-1. A slot whose candles
        # are missing from the window is retried on later bars.
        j = today_count
        while j < slots_per_day:
            last_label = session_start_et + slot_minutes * j + (slot_minutes - bar_minutes)
            if last_label > minute_et:
                break
            slot_ret, slot_found = _slot_return_jit(ohlc_window, minute_et, j)
            if not slot_found:
                break
            if slot_ret > 0.0:
                today_sign = today_sign | (1 << j)
            today_count = j + 1
            j += 1

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (ENTRY-ANCHORED TP / SL, SLOT TIME EXIT)
        # ----------------------------------------------------------------------
        if code == 1 or code == 2:
            # Defensive: a position outside its slot (or outside the
            # session) is flattened rather than held without levels.
            if entry_slot < 0 or entry_slot >= slots_per_day or minute_et < session_start_et:
                new_state = (np.int64(0)
                             | (np.int64(today_count) << np.int64(2))
                             | (np.int64(stored_day) << np.int64(6))
                             | (np.int64(prior_sign) << np.int64(16))
                             | (np.int64(today_sign) << np.int64(29))
                             | (np.int64(prior_count) << np.int64(42))
                             | (np.int64(0) << np.int64(46))
                             | (np.int64(15) << np.int64(56)))
                return int(new_state), 0.0, EXIT_TIME, 0.0, 0.0

            slot_end = session_start_et + slot_minutes * entry_slot + (slot_minutes - bar_minutes)
            # 1. Hard time exit: first candle evaluated at or after the
            #    slot's last candle, checked before TP / SL on that candle
            #    (engine convention).
            if minute_et >= slot_end:
                new_state = (np.int64(0)
                             | (np.int64(today_count) << np.int64(2))
                             | (np.int64(stored_day) << np.int64(6))
                             | (np.int64(prior_sign) << np.int64(16))
                             | (np.int64(today_sign) << np.int64(29))
                             | (np.int64(prior_count) << np.int64(42))
                             | (np.int64(0) << np.int64(46))
                             | (np.int64(15) << np.int64(56)))
                return int(new_state), 0.0, EXIT_TIME, 0.0, 0.0

            # 2. Recompute the entry anchor (decision candle close) and
            #    the frozen risk distance from the packed state.
            dec_label = session_start_et - bar_minutes + slot_minutes * entry_slot
            bars_back_dec = (minute_et - dec_label) // bar_minutes
            idx_dec = n_bars - 1 - bars_back_dec
            risk_dist = float(r_q) * 0.1
            if idx_dec < 0 or idx_dec >= n_bars or risk_dist <= 0.0:
                # Defensive: entry required the decision candle and a
                # positive R, so this is unreachable in practice.
                # Flatten rather than hold a position with no levels.
                new_state = (np.int64(0)
                             | (np.int64(today_count) << np.int64(2))
                             | (np.int64(stored_day) << np.int64(6))
                             | (np.int64(prior_sign) << np.int64(16))
                             | (np.int64(today_sign) << np.int64(29))
                             | (np.int64(prior_count) << np.int64(42))
                             | (np.int64(0) << np.int64(46))
                             | (np.int64(15) << np.int64(56)))
                return int(new_state), 0.0, EXIT_TIME, 0.0, 0.0
            anchor = ohlc_window[idx_dec, 3]
            if code == 1:
                static_sl = anchor - sl_mult * risk_dist
                static_tp = anchor + tp_mult * risk_dist
            else:
                static_sl = anchor + sl_mult * risk_dist
                static_tp = anchor - tp_mult * risk_dist

            # 3. Take profit (checked before stop loss; TP and SL sit on
            #    opposite sides of the anchor, so the two can never fire
            #    together).
            if code == 1 and close_price >= static_tp:
                new_state = (np.int64(0)
                             | (np.int64(today_count) << np.int64(2))
                             | (np.int64(stored_day) << np.int64(6))
                             | (np.int64(prior_sign) << np.int64(16))
                             | (np.int64(today_sign) << np.int64(29))
                             | (np.int64(prior_count) << np.int64(42))
                             | (np.int64(0) << np.int64(46))
                             | (np.int64(15) << np.int64(56)))
                return int(new_state), 0.0, EXIT_TP, static_sl, static_tp
            if code == 2 and close_price <= static_tp:
                new_state = (np.int64(0)
                             | (np.int64(today_count) << np.int64(2))
                             | (np.int64(stored_day) << np.int64(6))
                             | (np.int64(prior_sign) << np.int64(16))
                             | (np.int64(today_sign) << np.int64(29))
                             | (np.int64(prior_count) << np.int64(42))
                             | (np.int64(0) << np.int64(46))
                             | (np.int64(15) << np.int64(56)))
                return int(new_state), 0.0, EXIT_TP, static_sl, static_tp

            # 4. Stop loss.
            if code == 1 and close_price <= static_sl:
                new_state = (np.int64(0)
                             | (np.int64(today_count) << np.int64(2))
                             | (np.int64(stored_day) << np.int64(6))
                             | (np.int64(prior_sign) << np.int64(16))
                             | (np.int64(today_sign) << np.int64(29))
                             | (np.int64(prior_count) << np.int64(42))
                             | (np.int64(0) << np.int64(46))
                             | (np.int64(15) << np.int64(56)))
                return int(new_state), 0.0, EXIT_SL, static_sl, static_tp
            if code == 2 and close_price >= static_sl:
                new_state = (np.int64(0)
                             | (np.int64(today_count) << np.int64(2))
                             | (np.int64(stored_day) << np.int64(6))
                             | (np.int64(prior_sign) << np.int64(16))
                             | (np.int64(today_sign) << np.int64(29))
                             | (np.int64(prior_count) << np.int64(42))
                             | (np.int64(0) << np.int64(46))
                             | (np.int64(15) << np.int64(56)))
                return int(new_state), 0.0, EXIT_SL, static_sl, static_tp

            # Hold position with the packed state preserved.
            new_state = (np.int64(code)
                         | (np.int64(today_count) << np.int64(2))
                         | (np.int64(stored_day) << np.int64(6))
                         | (np.int64(prior_sign) << np.int64(16))
                         | (np.int64(today_sign) << np.int64(29))
                         | (np.int64(prior_count) << np.int64(42))
                         | (np.int64(r_q) << np.int64(46))
                         | (np.int64(entry_slot) << np.int64(56)))
            return int(new_state), current_units, EXIT_NONE, static_sl, static_tp

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (LONG + SHORT, SIGN OF YESTERDAY'S SLOT)
        # ----------------------------------------------------------------------
        # Decision candle for slot k is labelled session_start_et - 5 + 30k
        # (565, 595, ..., 925 ET). One decision candle per slot, so at most
        # one entry per slot and max_trades_daily = 13 per day.
        if minute_et >= session_start_et - bar_minutes and minute_et <= session_start_et - bar_minutes + slot_minutes * (slots_per_day - 1):
            dec_offset = minute_et - (session_start_et - bar_minutes)
            if dec_offset % slot_minutes == 0:
                slot = dec_offset // slot_minutes
                if slot < prior_count and slot < max_trades_daily:
                    # Direction from yesterday's same-slot return sign.
                    if (prior_sign >> slot) & 1 == 1:
                        direction = 1
                    else:
                        direction = -1
                    # R is the trailing ATR over the last atr_window bars.
                    if n_bars >= atr_window:
                        risk_raw = _atr14_jit(ohlc_window, atr_window)
                    else:
                        risk_raw = 0.0
                    if risk_raw > 0.0:
                        # Quantize R to 0.1-pt steps FIRST: the SL/TP
                        # returned at entry use the quantized R, so later
                        # bars recompute identical levels.
                        r_q_new = int(risk_raw / 0.1 + 0.5)
                        if r_q_new > 1023:
                            r_q_new = 1023
                        if r_q_new > 0:
                            risk_dist = float(r_q_new) * 0.1
                            anchor = close_price
                            if direction == 1:
                                entry_sl = anchor - sl_mult * risk_dist
                                entry_tp = anchor + tp_mult * risk_dist
                            else:
                                entry_sl = anchor + sl_mult * risk_dist
                                entry_tp = anchor - tp_mult * risk_dist
                            # Spec sizing: 1.0% equity risk; dollar risk
                            # per unit = risk distance x Point_Value.
                            dollar_risk_per_unit = risk_dist * point_val
                            # allocated_equity is leveraged buying power
                            # (equity x leverage); the spec's 1% risk is
                            # on true equity.
                            cash_risk_budget = allocated_equity * risk_pct / leverage
                            raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                            spec_size = raw_units if raw_units > 1.0 else 1.0

                            # Purchasing-power cap (engine plumbing — see
                            # the ORB-30 header): cap the requested size
                            # at 0.99 x allocated_equity / close, floored
                            # to lot_step, so the fill is the size the
                            # account can actually hold instead of a
                            # silent governor scale-down.
                            target_u = spec_size
                            if allocated_equity > 0.0:
                                max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                                if target_u > max_cap_units:
                                    target_u = max_cap_units
                            else:
                                target_u = 0.0

                            if target_u >= lot_step:
                                new_code = 1 if direction == 1 else 2
                                # Shorts target NEGATIVE units: the engine
                                # reads the sign of target_units as the
                                # direction. A positive target here would
                                # buy long while the levels are short levels.
                                signed_u = target_u if direction == 1 else -target_u
                                new_state = (np.int64(new_code)
                                             | (np.int64(today_count) << np.int64(2))
                                             | (np.int64(stored_day) << np.int64(6))
                                             | (np.int64(prior_sign) << np.int64(16))
                                             | (np.int64(today_sign) << np.int64(29))
                                             | (np.int64(prior_count) << np.int64(42))
                                             | (np.int64(r_q_new) << np.int64(46))
                                             | (np.int64(slot) << np.int64(56)))
                                return int(new_state), signed_u, EXIT_NONE, entry_sl, entry_tp

        new_state = (np.int64(code)
                     | (np.int64(today_count) << np.int64(2))
                     | (np.int64(stored_day) << np.int64(6))
                     | (np.int64(prior_sign) << np.int64(16))
                     | (np.int64(today_sign) << np.int64(29))
                     | (np.int64(prior_count) << np.int64(42))
                     | (np.int64(r_q) << np.int64(46))
                     | (np.int64(15) << np.int64(56)))
        return int(new_state), 0.0, EXIT_NONE, 0.0, 0.0

    # --------------------------------------------------------------------------
    # 5. STATE SYNCHRONIZATION HOOKS (MT5 RECOVERY)
    # --------------------------------------------------------------------------
    def sync_position_state(self, position_state: Any):
        if isinstance(position_state, (int, np.integer)):
            self.position_state = int(position_state)
        else:
            self.position_state = 0
        if (self.position_state & 3) == 0:
            self.current_units = 0.0

    def reset_state(self):
        self.position_state = 0
        self.current_units = 0.0
        self.bar_buffer.clear()

    # --------------------------------------------------------------------------
    # 6. DEDICATED PYTHON HELPER METHODS
    # --------------------------------------------------------------------------
    def _check_entry_condition(self, close_price: float, slot: int,
                               prior_count: int, state_code: int) -> bool:
        if state_code != 0:
            return False
        if slot < 0 or slot >= self.slots_per_day:
            return False
        if slot >= prior_count:
            return False
        return True

    def _check_exit_condition(self, close_price: float, static_tp: float, static_sl: float, minute_et: int, entry_slot: int) -> bool:
        slot_end = self.session_start_et + self.slot_minutes * entry_slot + (self.slot_minutes - self.bar_minutes)
        if minute_et >= slot_end or minute_et < self.session_start_et:
            return True
        if close_price >= static_tp or close_price <= static_sl:
            return True
        return False

    def _calculate_position_size(self, allocated_equity: float, risk_dist: float, close_price: float) -> float:
        """Spec sizing with the engine's purchasing-power cap (see the ORB-30 header)."""
        if allocated_equity <= 0.0 or risk_dist <= 0.0:
            return 0.0
        dollar_risk_per_unit = risk_dist * self.point_val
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

        # 15 bars is enough for the earliest entry decision (the trailing
        # 14-bar ATR plus the current candle); the JIT guards the rest.
        if len(self.bar_buffer) < 15:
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
    #     'session_start_et': 570,
    #     'session_end_et': 960,
    #     'slots_per_day': 13,
    #     'slot_minutes': 30,
    #     'atr_window': 14,
    #     'sl_mult': 1.0,
    #     'tp_mult': 1.5,
    #     'risk_pct': 0.01,
    #     'bar_minutes': 5,
    #     'max_trades_daily': 13,
    #     'point_val': 1.0,
    #     'leverage': 1.0
    # }


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _atr_ending_at_jit(ohlc_window: np.ndarray, end_idx: int, window: int) -> float:
    """Mean true range over the ``window`` bars ending at index ``end_idx``.

    Same true-range definition as _noise_atr_jit, but the window is
    anchored at ``end_idx`` instead of at the last bar, so a risk distance
    fixed at entry can be rebuilt on any later bar from the same bars
    (identical value every time: the bars and their previous closes are
    the same). Used by Intraday_Noise_Band_Trend_Momentum to rebuild its
    stop distance without packing R into the state.
    """
    n_bars = ohlc_window.shape[0]
    if n_bars < 2 or window <= 0 or end_idx < 0 or end_idx >= n_bars:
        return 0.0
    start = end_idx - window + 1
    if start < 0:
        start = 0
    total = 0.0
    count = 0
    for k in range(start, end_idx + 1):
        h = ohlc_window[k, 1]
        l = ohlc_window[k, 2]
        if k > 0:
            prev_c = ohlc_window[k - 1, 3]
        else:
            prev_c = ohlc_window[k, 3]
        tr = h - l
        d1 = h - prev_c
        if d1 < 0.0:
            d1 = -d1
        if d1 > tr:
            tr = d1
        d2 = l - prev_c
        if d2 < 0.0:
            d2 = -d2
        if d2 > tr:
            tr = d2
        total += tr
        count += 1
    if count <= 0:
        return 0.0
    return total / count


class Intraday_Noise_Band_Trend_Momentum(Strategy):
    """
    Strategy 12: Intraday Noise Band Trend Momentum, long and short.
    Source: YouTube video https://youtu.be/vP9YNnrftiA + description
      (16-period MA, efficiency ratio over 20 candles, ATR(14) stops) and
      Zarattini, Aziz, Barbon (2024/2025, Swiss Finance Institute 24-97)
      for the noise-band mechanism only; entry / exit / sizing are Aman's
      own (see header). The viewer's 32-page PDF is paywalled and was NOT
      accessed.
    Category: Momentum / Slow Information Diffusion & Sticky Intraday
      Imbalance (noise-band breakout, trend-filtered).
    Asset Support: US100.cash (spec); momentum class for Stage 4.
    Timeframe: 5-minute bars (09:30-16:00 ET session, entry evaluated on
      every 5m bar close 09:40-15:00 ET).
    Family: SAME mechanism as Intraday_Noise_Area_Breakout (strategy 9,
      idea 3) — family intraday-trend-continuation-after-price-exits-a-
      9b0c1fe9. The Mechanism text in the frozen spec is idea 3's text
      verbatim; the extra filters (16-period SMA, 8-bar breakout,
      efficiency ratio) and the dumb exit make this a new strategy in the
      same family.

    STATE NOTE (2026-12-08 fix): the packed ``high`` field ALWAYS holds
    the prior session's 15:55 close (or 0 before any has been recorded);
    the risk distance R is rebuilt in the active branch from the window
    and never packed. An earlier version packed R into ``high`` (the
    Intraday_Noise_Area_Breakout pattern); the Stage 4 cross-check caught
    it corrupting the next day's anchor after overnight carries on
    2018-02-20, 2018-05-29 and 2018-07-04 (R ~$15 read as a ~$7,000 prior
    close), and it was fixed before Stage 4 ran. The same latent flaw
    exists in Intraday_Noise_Area_Breakout (strategy 9) — NOT fixed here;
    that strategy is frozen and out of scope for this run; flagged to Aman.

    DUMB EXIT — NO TAKE PROFIT: this strategy has no take-profit level.
    The kernel returns take_profit 0.0 on every bar; generate_signal maps
    0.0 to None, the engine stores 0.0 in the labelled log (Take_Profit
    0.0 = no take profit), and the label set is exactly SL / TIME_EXIT.
    The kernel never evaluates a TP level — the active branch checks the
    stop loss and the 15:55 time exit only. The engine plumbing
    (exploration._entries_from_class, register_baseline) requires a real
    TP level, so Stage 4 drives this strategy through the documented
    entry-callable interface of exploration.extract_entries instead of
    the class, and cross-checks the callable's entries against the
    engine's sandbox labelled log. No fake TP level is ever written: a
    sentinel TP in the log would be fabricated data.
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 12
    timezone: str = "America/New_York"  # Spec is written in ET; kernel uses ET minutes directly.
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 session_start_et: int = 570,
                 entry_start_et: int = 580,
                 entry_end_et: int = 900,
                 time_exit_et: int = 955,
                 risk_pct: float = 0.01,
                 ma_period: int = 16,
                 breakout_len: int = 8,
                 er_window: int = 20,
                 er_threshold: float = 0.4,
                 band_mult: float = 1.0,
                 atr_window: int = 78,
                 atr_stop_window: int = 14,
                 sl_mult: float = 2.0,
                 bar_minutes: int = 5,
                 max_trades_daily: int = 1,
                 point_val: float = 1.0,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None,
                 leverage: float = 1.0):
        self.session_start_et = int(session_start_et)      # 09:30 ET = 9*60 + 30
        self.entry_start_et = int(entry_start_et)          # 09:40 ET = 9*60 + 40
        self.entry_end_et = int(entry_end_et)              # 15:00 ET = 15*60
        self.time_exit_et = int(time_exit_et)              # 15:55 ET = 15*60 + 55
        self.risk_pct = float(risk_pct)                    # 0.01 (1.0%)
        self.ma_period = int(ma_period)                    # 16-period SMA
        self.breakout_len = int(breakout_len)              # 8 prior bars
        self.er_window = int(er_window)                    # 20 candles
        self.er_threshold = float(er_threshold)            # 0.4
        self.band_mult = float(band_mult)                  # 1.0x band half-width
        self.atr_window = int(atr_window)                  # 78 trailing 5m bars
        self.atr_stop_window = int(atr_stop_window)        # 14 bars (stop ATR)
        self.sl_mult = float(sl_mult)                      # 2.0x ATR(14)
        self.bar_minutes = int(bar_minutes)                # 5-minute bars
        self.max_trades_daily = int(max_trades_daily)      # 1 entry per day
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01
        self.leverage = float(leverage)

        self.lookback, self.param_vector = self.pack_params({
            'session_start_et': self.session_start_et,
            'entry_start_et': self.entry_start_et,
            'entry_end_et': self.entry_end_et,
            'time_exit_et': self.time_exit_et,
            'risk_pct': self.risk_pct,
            'ma_period': self.ma_period,
            'breakout_len': self.breakout_len,
            'er_window': self.er_window,
            'er_threshold': self.er_threshold,
            'band_mult': self.band_mult,
            'atr_window': self.atr_window,
            'atr_stop_window': self.atr_stop_window,
            'sl_mult': self.sl_mult,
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
        session_start_et = int(p.get('session_start_et', 570))    # 09:30 ET
        entry_start_et = int(p.get('entry_start_et', 580))        # 09:40 ET
        entry_end_et = int(p.get('entry_end_et', 900))            # 15:00 ET
        time_exit_et = int(p.get('time_exit_et', 955))            # 15:55 ET
        risk_pct = float(p.get('risk_pct', 0.01))
        ma_period = int(p.get('ma_period', 16))
        breakout_len = int(p.get('breakout_len', 8))
        er_window = int(p.get('er_window', 20))
        er_threshold = float(p.get('er_threshold', 0.4))
        band_mult = float(p.get('band_mult', 1.0))
        atr_window = int(p.get('atr_window', 78))
        atr_stop_window = int(p.get('atr_stop_window', 14))
        sl_mult = float(p.get('sl_mult', 2.0))
        bar_minutes = int(p.get('bar_minutes', 5))
        max_trades_daily = int(p.get('max_trades_daily', 1))
        point_val = float(p.get('point_val', 1.0))
        lot_step = float(p.get('lot_step', 0.01))
        leverage = float(p.get('leverage', 1.0))

        # 120 five-minute bars covers the trailing 78-bar ATR window plus
        # a full 78-bar RTH session plus margin: at the 15:00 entry the
        # window must hold the 78 ATR bars and the 66 bars since the open.
        # (The kernel only reads the last 78 bars for the ATR and today's
        # open within 66 bars, so any lookback >= 78 gives identical
        # steady-state decisions; 120 is margin, same convention as the
        # Intraday_Noise_Area_Breakout blueprint.)
        required_lookback = 120

        # Param vector layout: [0] session_start_et, [1] entry_start_et,
        # [2] entry_end_et, [3] time_exit_et, [4] risk_pct, [5] ma_period,
        # [6] breakout_len, [7] er_window, [8] er_threshold, [9] band_mult,
        # [10] atr_window, [11] atr_stop_window, [12] sl_mult,
        # [13] bar_minutes, [14] max_trades_daily, [15] point_val,
        # [16] lot_step, [17] leverage (broker leverage; sizes the
        # purchasing-power cap).
        param_vector = np.array([
            float(session_start_et),
            float(entry_start_et),
            float(entry_end_et),
            float(time_exit_et),
            risk_pct,
            float(ma_period),
            float(breakout_len),
            float(er_window),
            er_threshold,
            band_mult,
            float(atr_window),
            float(atr_stop_window),
            sl_mult,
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
        Numba-accelerated Intraday Noise Band Trend Momentum evaluation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). All clocks are ET minutes from
        midnight (0 to 1439); the spec is written in ET, so no CT conversion.
        The bar labelled minute_et is the bar closing at minute_et (label =
        right edge), so the 09:40 entry bar carries minute_et 580 and
        today's open bar carries minute_et 570.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TIME (no EXIT_TP: the dumb
        exit has no take profit); stop_loss is the entry-anchored level for
        the open position, 0.0 when flat; take_profit is ALWAYS 0.0.

        BAND DESIGN (spec, KEY IMPLEMENTATION NOTE): same as
        Intraday_Noise_Area_Breakout — the paper's noise-area sigma (the
        average absolute move-from-open over the previous 14 sessions, per
        30-minute slot) cannot reach this kernel, so the baseline estimates
        the typical move-from-open at elapsed time t as band_mult *
        trailing-78-bar ATR (fraction of price) * sqrt(bars since the open).
        The anchor DOES use the paper's form (max/min of today's open and
        the prior session's 15:55 close) because the prior close rides in
        the packed state (recorded on the 15:55 bar, same pattern as
        Intraday_Noise_Area_Breakout).
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        session_start_et = int(params[0])               # 570 (09:30 ET)
        entry_start_et = int(params[1])                 # 580 (09:40 ET)
        entry_end_et = int(params[2])                   # 900 (15:00 ET)
        time_exit_et = int(params[3])                   # 955 (15:55 ET)
        risk_pct = params[4]                            # 0.01 (1.0%)
        ma_period = int(params[5]) if len(params) > 5 and params[5] > 0.0 else 16
        breakout_len = int(params[6]) if len(params) > 6 and params[6] > 0.0 else 8
        er_window = int(params[7]) if len(params) > 7 and params[7] > 0.0 else 20
        er_threshold = params[8] if len(params) > 8 else 0.4
        band_mult = params[9]                           # 1.0x band
        atr_window = int(params[10]) if len(params) > 10 and params[10] > 0.0 else 78
        atr_stop_window = int(params[11]) if len(params) > 11 and params[11] > 0.0 else 14
        sl_mult = params[12] if len(params) > 12 else 2.0
        bar_minutes = int(params[13]) if len(params) > 13 and params[13] > 0.0 else 5
        max_trades_daily = int(params[14])              # 1
        point_val = params[15]                          # 1.0 ($/pt on US100.cash)
        lot_step = float(params[16]) if len(params) > 16 and params[16] > 0.0 else 0.01
        leverage = float(params[17]) if len(params) > 17 and params[17] > 0.0 else 1.0

        # ----------------------------------------------------------------------
        # 64-BIT INTEGER STATE PACKING SCHEMA (ET minutes), same shape as
        # Intraday_Noise_Area_Breakout:
        # position_state = high * 10_000_000_000 + base, where
        # base = (stored_day * 1_000_000) + (entry_minute_et * 100)
        #      + (trades_today * 10) + state_code
        # entry_minute_et: 0..1439 (ET minute of entry signal candle)
        # state_code: 0 = Flat/Ready, 1 = Long Active, 2 = Short Active,
        #             3 = Exited/Blocked for Day
        # high (in cents): ALWAYS the last recorded 15:55 ET close (the
        # prior 16:00 ET close for the anchor), in every state code. The
        # risk distance R = sl_mult x ATR(14) is NEVER packed here: the
        # active branch rebuilds it from the window with
        # _atr_ending_at_jit (same bars, same value every bar). Packing R
        # into high (as the Intraday_Noise_Area_Breakout blueprint does)
        # loses the prior close, and after an overnight carry (a position
        # open at the day boundary on a day with no 15:55 bar — a holiday
        # or half-day) the next day's anchor would read R (~$15) as the
        # prior close (~$7,000). Fixed 2026-12-08 after the Stage 4
        # cross-check caught 3 such entries (2018-02-20, 2018-05-29,
        # 2018-07-04). No TP is ever packed: there is no take profit.
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        high = position_state // 10000000000
        base = position_state % 10000000000
        stored_day = base // 1000000
        rem = base % 1000000
        entry_minute_et = rem // 100
        rem2 = rem % 100
        trades_today = rem2 // 10
        state_code = rem2 % 10

        # Legacy-schema detection (register_baseline probe only): the probe
        # builds its ACTIVE state with the old stored_day * 1e8 schema.
        # If the compact unpack mismatches today but the legacy unpack
        # matches with an active code, use the legacy values with high = 0
        # (the active branch then falls back to a window-derived R).
        if stored_day != today_code:
            leg_day = position_state // 100000000
            leg_rem = position_state % 100000000
            leg_entry = leg_rem // 100
            leg_rem2 = leg_rem % 100
            leg_trades = leg_rem2 // 10
            leg_code = leg_rem2 % 10
            if leg_day == today_code and (leg_code == 1 or leg_code == 2):
                stored_day = leg_day
                entry_minute_et = leg_entry
                trades_today = leg_trades
                state_code = leg_code
                high = 0

        # The close recorded on this bar if it is the 15:55 ET candle
        # (the prior 16:00 ET close for tomorrow's anchor). Packed into
        # every return made on a 15:55 bar.
        new_prior_cents = high
        if minute_et == time_exit_et:
            new_prior_cents = int(close_price * 100.0 + 0.5)

        n_bars = ohlc_window.shape[0]

        # Session reset on calendar day boundary with forced liquidation of open positions
        if stored_day != today_code:
            stored_day = today_code
            trades_today = 0
            entry_minute_et = 0
            if state_code == 1 or state_code == 2:
                state_code = 3
                new_state = (high * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + state_code)
                # Overnight carry flattened at the day boundary: a time exit.
                # (Reachable on half-days: no 15:55 bar exists, so the
                # time exit below never fires that day; the engine also
                # auto-flattens on >= 30m illiquidity.)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0

        # The entry / position scans need the entry candle in the window.
        if n_bars < 7:
            new_state = (new_prior_cents * 10000000000
                         + stored_day * 1000000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (DUMB EXIT: SL 2 x ATR(14), TIME 15:55)
        # ----------------------------------------------------------------------
        if state_code == 1 or state_code == 2:
            is_long = (state_code == 1)
            # 1. Hard time exit: first candle evaluated at or after 15:55 ET,
            #    checked before SL on that candle (engine convention).
            #    The 15:55 close is recorded as tomorrow's prior close.
            #    A position still open on an overnight bar (minute_et <
            #    09:30) is also a time exit — it can only be a half-day
            #    carry the day-boundary reset missed.
            if minute_et >= time_exit_et or minute_et < session_start_et:
                new_state = (new_prior_cents * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # 2. Rebuild the entry-anchored level. R rides in the high
            #    digits (packed at entry); the entry close is the close of
            #    the candle at the stored entry minute.
            back_entry = (minute_et - entry_minute_et) // bar_minutes
            idx_entry = n_bars - 1 - back_entry
            if entry_minute_et == 0 or idx_entry < 0 or idx_entry >= n_bars:
                new_state = (high * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            entry_close = ohlc_window[idx_entry, 3]
            # Rebuild the risk distance from the window: sl_mult x
            # ATR(atr_stop_window) over the bars ending at the entry
            # candle. Deterministic — the same bars every time, so this
            # equals the R computed at entry. (R is never packed into
            # the state; see the schema note above.)
            abs_r = sl_mult * _atr_ending_at_jit(ohlc_window, idx_entry, atr_stop_window)
            if abs_r <= 0.0:
                new_state = (high * 10000000000
                             + stored_day * 1000000
                             + trades_today * 10
                             + 3)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # 3. Stop loss only — there is no take profit to check.
            if is_long:
                static_sl = entry_close - abs_r
                if close_price <= static_sl:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_SL, static_sl, 0.0
            else:
                static_sl = entry_close + abs_r
                if close_price >= static_sl:
                    new_state = (high * 10000000000
                                 + stored_day * 1000000
                                 + trades_today * 10
                                 + 3)
                    return new_state, 0.0, EXIT_SL, static_sl, 0.0

            # Hold position with locked entry_minute_et preserved.
            new_state = (high * 10000000000
                         + stored_day * 1000000
                         + entry_minute_et * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, static_sl, 0.0

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (LONG AND SHORT, EVERY 5M BAR CLOSE 09:40-15:00)
        # ----------------------------------------------------------------------
        # Entry fires on any bar close inside the window, when all five
        # conditions hold at once. Execution Gate: trades_today <
        # max_trades_daily (1) and state_code == 0. The window must hold
        # the trailing ATR bars and today's open bar.
        if ((entry_start_et <= minute_et <= entry_end_et)
                and (trades_today < max_trades_daily) and (state_code == 0)):
            bars_since_open = (minute_et - session_start_et) // bar_minutes
            open_idx = n_bars - 1 - bars_since_open
            if n_bars >= atr_window and open_idx >= 0:
                today_open = ohlc_window[open_idx, 0]
                if today_open > 0.0:
                    # Anchor: max/min of today's open and the prior
                    # session's 15:55 close (high == 0 before any 15:55
                    # bar has been recorded: anchor on today's open).
                    if high > 0:
                        prev_close = high / 100.0
                        anchor_high = today_open if today_open > prev_close else prev_close
                        anchor_low = today_open if today_open < prev_close else prev_close
                    else:
                        anchor_high = today_open
                        anchor_low = today_open
                    # Band half-width: ATR (fraction of price) scaled by
                    # sqrt(elapsed 5-minute steps since the open) — the
                    # typical move-from-open widens with elapsed time.
                    atr = _noise_atr_jit(ohlc_window, atr_window)
                    if atr > 0.0 and close_price > 0.0:
                        w = band_mult * (atr / close_price) * math.sqrt(float(bars_since_open))
                        upper_band = anchor_high * (1.0 + w)
                        lower_band = anchor_low * (1.0 - w)
                        # (1) 16-period SMA and its slope: SMA over the
                        # last ma_period closes vs the ma_period closes
                        # ending one bar earlier.
                        sma_sum = 0.0
                        for k in range(n_bars - ma_period, n_bars):
                            sma_sum += ohlc_window[k, 3]
                        sma = sma_sum / float(ma_period)
                        sma_prev_sum = 0.0
                        for k in range(n_bars - ma_period - 1, n_bars - 1):
                            sma_prev_sum += ohlc_window[k, 3]
                        sma_prev = sma_prev_sum / float(ma_period)
                        # (2) Breakout vs the prior breakout_len bars'
                        # high/low, excluding the current bar.
                        hh = ohlc_window[n_bars - 1 - breakout_len, 1]
                        ll = ohlc_window[n_bars - 1 - breakout_len, 2]
                        for k in range(n_bars - breakout_len, n_bars - 1):
                            if ohlc_window[k, 1] > hh:
                                hh = ohlc_window[k, 1]
                            if ohlc_window[k, 2] < ll:
                                ll = ohlc_window[k, 2]
                        # (3) Kaufman-style efficiency ratio over
                        # er_window candles, on closes.
                        er_num = ohlc_window[n_bars - 1, 3] - ohlc_window[n_bars - 1 - er_window, 3]
                        if er_num < 0.0:
                            er_num = -er_num
                        er_den = 0.0
                        for k in range(n_bars - er_window, n_bars):
                            d = ohlc_window[k, 3] - ohlc_window[k - 1, 3]
                            if d < 0.0:
                                d = -d
                            er_den += d
                        er = er_num / er_den if er_den > 0.0 else 0.0
                        direction = 0
                        if (close_price > sma and sma > sma_prev
                                and close_price > hh and er > er_threshold
                                and close_price > upper_band):
                            direction = 1
                        elif (close_price < sma and sma < sma_prev
                                and close_price < ll and er > er_threshold
                                and close_price < lower_band):
                            direction = -1
                        if direction != 0:
                            # Stop distance: sl_mult x ATR(atr_stop_window).
                            atr_stop = _noise_atr_jit(ohlc_window, atr_stop_window)
                            risk_dist = sl_mult * atr_stop
                            if risk_dist > 0.0:
                                r_cents = int(risk_dist * 100.0 + 0.5)
                                if r_cents >= 1:
                                    if direction > 0:
                                        entry_sl = close_price - risk_dist
                                    else:
                                        entry_sl = close_price + risk_dist
                                    # Spec sizing: 1.0% equity risk; dollar
                                    # risk per unit = R x Point_Value,
                                    # where R = sl_mult x ATR(14); size =
                                    # max(1, floor(budget / dollar risk
                                    # per unit)). allocated_equity is
                                    # leveraged buying power (equity x
                                    # leverage); the spec's 1% risk is on
                                    # true equity.
                                    dollar_risk_per_unit = risk_dist * point_val
                                    cash_risk_budget = allocated_equity * risk_pct / leverage
                                    raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                                    spec_size = raw_units if raw_units > 1.0 else 1.0

                                    # Purchasing-power cap (engine plumbing
                                    # — see the class header): cap the
                                    # requested size at 0.99 x
                                    # allocated_equity / close, floored to
                                    # lot_step.
                                    target_u = spec_size
                                    if allocated_equity > 0.0:
                                        max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                                        if target_u > max_cap_units:
                                            target_u = max_cap_units
                                    else:
                                        target_u = 0.0

                                    if target_u >= lot_step:
                                        # Level set at entry (Section 3.5):
                                        # SL = entry -/+ R. No TP.
                                        new_code = 1 if direction > 0 else 2
                                        signed_u = target_u if direction > 0 else -target_u
                                        trades_today += 1
                                        # Preserve the prior 15:55 close
                                        # in the high digits (the anchor
                                        # for tomorrow); R is rebuilt
                                        # from the window, never packed.
                                        new_state = (high * 10000000000
                                                     + stored_day * 1000000
                                                     + minute_et * 100
                                                     + trades_today * 10
                                                     + new_code)
                                        return new_state, signed_u, EXIT_NONE, entry_sl, 0.0

        # Flat (or blocked) return. On a 15:55 bar, record the close as
        # tomorrow's prior close in the high digits.
        new_state = (new_prior_cents * 10000000000
                     + stored_day * 1000000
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
    def _check_entry_condition(self, close_price: float, upper_band: float,
                               lower_band: float, minute_et: int,
                               trades_today: int, state_code: int) -> bool:
        if trades_today >= self.max_trades_daily or state_code != 0:
            return False
        if minute_et < self.entry_start_et or minute_et > self.entry_end_et:
            return False
        return close_price > upper_band or close_price < lower_band

    def _check_exit_condition(self, close_price: float, static_sl: float, minute_et: int, is_long: bool) -> bool:
        # Dumb exit: stop loss or the 15:55 time exit. No take profit.
        if minute_et >= self.time_exit_et or minute_et < self.session_start_et:
            return True
        if is_long:
            return close_price <= static_sl
        return close_price >= static_sl

    def _calculate_position_size(self, allocated_equity: float, risk_dist: float, close_price: float) -> float:
        """Spec sizing with the engine's purchasing-power cap (see the class header).

        risk_dist is the full risk distance R = sl_mult x ATR(14).
        """
        if allocated_equity <= 0.0 or risk_dist <= 0.0:
            return 0.0
        dollar_risk_per_unit = risk_dist * self.point_val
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

        # 10 bars is enough for the earliest decision the kernel guards;
        # the JIT guards the rest (the entry needs the ATR window and
        # today's open bar in the window).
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
        # Stage 3 (Step 6): the payload carries the actual SL level for
        # the open position — never None while a position is open. Flat
        # bars report None. take_profit is ALWAYS None: this strategy has
        # no take profit (dumb exit); the kernel returns 0.0 for TP and
        # the engine stores 0.0 in the labelled log. exit_reason is "SL"
        # / "TIME_EXIT" on the bar whose decision closed the position,
        # else None.
        return {"target_units": self.current_units,
                "stop_loss": float(stop_loss) if stop_loss > 0.0 else None,
                "take_profit": float(take_profit) if take_profit > 0.0 else None,
                "exit_reason": EXIT_REASON_NAMES.get(exit_reason)}

    # --------------------------------------------------------------------------
    # 8. DEFAULT PARAMETERS TEMPLATE
    # --------------------------------------------------------------------------
    # DEFAULT_PARAMS = {
    #     'session_start_et': 570,
    #     'entry_start_et': 580,
    #     'entry_end_et': 900,
    #     'time_exit_et': 955,
    #     'risk_pct': 0.01,
    #     'ma_period': 16,
    #     'breakout_len': 8,
    #     'er_window': 20,
    #     'er_threshold': 0.4,
    #     'band_mult': 1.0,
    #     'atr_window': 78,
    #     'atr_stop_window': 14,
    #     'sl_mult': 2.0,
    #     'bar_minutes': 5,
    #     'max_trades_daily': 1,
    #     'point_val': 1.0,
    #     'lot_step': 0.01,
    #     'leverage': 1.0
    # }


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
_intraday_morning_close_eval = Intraday_Morning_Close_Momentum.evaluate_jit
_intraday_rest_day_gamma_eval = Intraday_Rest_Day_Gamma_Momentum.evaluate_jit
_intraday_noise_area_eval = Intraday_Noise_Area_Breakout.evaluate_jit
_intraday_abnormal_day_eval = Intraday_Abnormal_Day_Continuation.evaluate_jit
_intraday_abnormal_day_early_eval = Intraday_Abnormal_Day_Continuation_EarlyOnly.evaluate_jit
_intraday_same_slot_eval = Intraday_Same_Slot_Periodicity.evaluate_jit
_intraday_noise_band_trend_eval = Intraday_Noise_Band_Trend_Momentum.evaluate_jit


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
    if strat_type == 7:
        return _intraday_morning_close_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 8:
        return _intraday_rest_day_gamma_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 9:
        return _intraday_noise_area_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 10:
        # Abnormal-day continuation runs on the UTC clock: route the UTC
        # minute / day (the kernel's minute_et / curr_day_id parameters
        # carry UTC for this class — see its docstring).
        return _intraday_abnormal_day_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_utc, day_utc
        )
    if strat_type == 20:
        # Stage 5 variation V4 (early-only filter): the same kernel,
        # routed on the variant's type id; params[12] carries 720.
        return _intraday_abnormal_day_early_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_utc, day_utc
        )
    if strat_type == 11:
        return _intraday_same_slot_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )

    if strat_type == 12:
        return _intraday_noise_band_trend_eval(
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

ACTIVE_STRATEGY = Intraday_Noise_Band_Trend_Momentum
DEFAULT_PARAMS = {
         'session_start_et': 570,
         'entry_start_et': 580,
         'entry_end_et': 900,
         'time_exit_et': 955,
         'risk_pct': 0.01,
         'ma_period': 16,
         'breakout_len': 8,
         'er_window': 20,
         'er_threshold': 0.4,
         'band_mult': 1.0,
         'atr_window': 78,
         'atr_stop_window': 14,
         'sl_mult': 2.0,
         'bar_minutes': 5,
         'max_trades_daily': 1,
         'point_val': 1.0,
         'lot_step': 0.01,
         'leverage': 1.0
     }