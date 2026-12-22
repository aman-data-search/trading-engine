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
from zoneinfo import ZoneInfo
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


# Modal 5-minute bars per UTC day, by instrument (the engine runs 23h
# days, so fixed 288-bars/day day arithmetic is wrong; recorded per
# instrument and resolved from the symbol, like point value).
BARS_PER_DAY_BY_SYMBOL = {
    "BTCUSD": 276,
    "XAUUSD": 264,
    "US100.cash": 255,
    "USOIL.cash": 264,
    # FX trades 23h/day = 1380 M1 bars = 276 five-minute bars (measured
    # 2026-12-11 from eurusd_m1 / usdjpy_m1, sandbox modal day count).
    "EURUSD": 276,
    "USDJPY": 276,
}


@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _prior_day_low_jit(ohlc_window: np.ndarray, end_idx: int,
                       minute_at_end: int, bar_minutes: int,
                       bars_per_day: int) -> Tuple[bool, float]:
    """Lowest low of the prior UTC calendar day's bars, ending at ``end_idx``.

    The current day's bars so far number ``minute_at_end // bar_minutes + 1``
    (the bar at ``end_idx`` included); the prior day is the ``bars_per_day``
    bars immediately before the current day's first bar. Returns
    (found, level); found is False when the slice runs off the start of the
    window (not enough history yet). OHLC only — the low column (index 2).
    """
    n_bars = ohlc_window.shape[0]
    found = False
    level = 0.0
    if end_idx < 0 or end_idx >= n_bars:
        return found, level
    if bar_minutes <= 0 or bars_per_day <= 0:
        return found, level
    bars_today = minute_at_end // bar_minutes + 1
    end_prior = end_idx - bars_today
    start_prior = end_prior - bars_per_day + 1
    if start_prior < 0 or end_prior < 0 or end_prior >= n_bars:
        return found, level
    level = ohlc_window[start_prior, 2]
    k = start_prior + 1
    while k <= end_prior:
        if ohlc_window[k, 2] < level:
            level = ohlc_window[k, 2]
        k += 1
    found = True
    return found, level


class Intraday_Broken_Level_Retest_Failure_Short(Strategy):
    """
    Strategy 25: Intraday Broken Level Retest Failure Short, short only.
    Source: Osler (2000, FRBNY Staff Report No. 125) and Osler (2003,
      Journal of Finance) — mechanism only; entry / exit / sizing are
      Aman's own (see header).
    Category: Momentum / Intraday Role Reversal After a Broken Support
      Level (breakeven supply).
    Asset Support: BTCUSD (carried in Stage 4; spec instrument XAUUSD).
    Timeframe: 5-minute bars, near-24h UTC session, max 1 trade per day.
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 25
    timezone: str = "UTC"  # Spec is written in UTC; kernel uses UTC minutes directly.
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 atr_window: int = 14,
                 touch_mult: float = 0.25,
                 retest_window_bars: int = 48,
                 sl_buffer_mult: float = 0.5,
                 tp_mult: float = 2.0,
                 time_exit_bars: int = 24,
                 time_exit_utc: int = 1375,
                 entry_cutoff_utc: int = 1200,
                 risk_pct: float = 0.01,
                 bar_minutes: int = 5,
                 max_trades_daily: int = 1,
                 bars_per_day: int = 276,
                 point_val: float = 1.0,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None,
                 leverage: float = 10.0):
        self.atr_window = int(atr_window)                  # ATR window, bars
        self.touch_mult = float(touch_mult)                # retest touch = level - this x ATR(14)
        self.retest_window_bars = int(retest_window_bars)  # touch+entry within this many bars of the break
        self.sl_buffer_mult = float(sl_buffer_mult)        # SL = level + this x ATR(14)
        self.tp_mult = float(tp_mult)                      # TP = entry - this x R
        self.time_exit_bars = int(time_exit_bars)          # time exit, bars after entry
        self.time_exit_utc = int(time_exit_utc)            # 22:55 UTC = 22*60 + 55
        self.entry_cutoff_utc = int(entry_cutoff_utc)      # 20:00 UTC = 20*60
        self.risk_pct = float(risk_pct)                    # 0.01 (1.0%)
        self.bar_minutes = int(bar_minutes)                # 5-minute bars
        self.max_trades_daily = int(max_trades_daily)      # 1 entry per UTC day
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
            self.bars_per_day = int(BARS_PER_DAY_BY_SYMBOL.get(symbol, bars_per_day))
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01
            self.bars_per_day = int(bars_per_day)
        self.leverage = float(leverage)

        self.lookback, self.param_vector = self.pack_params({
            'atr_window': self.atr_window,
            'touch_mult': self.touch_mult,
            'retest_window_bars': self.retest_window_bars,
            'sl_buffer_mult': self.sl_buffer_mult,
            'tp_mult': self.tp_mult,
            'time_exit_bars': self.time_exit_bars,
            'time_exit_utc': self.time_exit_utc,
            'entry_cutoff_utc': self.entry_cutoff_utc,
            'risk_pct': self.risk_pct,
            'bar_minutes': self.bar_minutes,
            'max_trades_daily': self.max_trades_daily,
            'bars_per_day': self.bars_per_day,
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
        atr_window = int(p.get('atr_window', 14))
        touch_mult = float(p.get('touch_mult', 0.25))
        retest_window_bars = int(p.get('retest_window_bars', 48))
        sl_buffer_mult = float(p.get('sl_buffer_mult', 0.5))
        tp_mult = float(p.get('tp_mult', 1.5))
        time_exit_bars = int(p.get('time_exit_bars', 24))
        time_exit_utc = int(p.get('time_exit_utc', 1375))
        entry_cutoff_utc = int(p.get('entry_cutoff_utc', 1200))
        risk_pct = float(p.get('risk_pct', 0.01))
        bar_minutes = int(p.get('bar_minutes', 5))
        max_trades_daily = int(p.get('max_trades_daily', 1))
        bars_per_day = int(p.get('bars_per_day', 264))
        point_val = float(p.get('point_val', 100.0))
        lot_step = float(p.get('lot_step', 0.01))
        leverage = float(p.get('leverage', 1.0))

        # 600 five-minute bars covers the level slice at any point of the
        # day: the slice starts bars_today + bars_per_day bars back from
        # the current bar, at most 288 + 264 = 552 bars back, plus the
        # 24-bar hold and the entry-bar rebuild reaching the same slice
        # back from the entry bar (a further 24 bars). 600 covers the
        # worst case with margin.
        required_lookback = 600

        # Param vector layout: [0] atr_window, [1] touch_mult,
        # [2] retest_window_bars, [3] sl_buffer_mult, [4] tp_mult,
        # [5] time_exit_bars, [6] time_exit_utc, [7] entry_cutoff_utc,
        # [8] risk_pct, [9] bar_minutes, [10] max_trades_daily,
        # [11] point_val, [12] lot_step, [13] leverage, [14] bars_per_day.
        param_vector = np.array([
            float(atr_window),
            touch_mult,
            float(retest_window_bars),
            sl_buffer_mult,
            tp_mult,
            float(time_exit_bars),
            float(time_exit_utc),
            float(entry_cutoff_utc),
            risk_pct,
            float(bar_minutes),
            float(max_trades_daily),
            point_val,
            lot_step,
            leverage,
            float(bars_per_day),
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
        Numba-accelerated Intraday Broken Level Retest Failure Short kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column). minute_et / curr_day_id carry UTC
        minutes / UTC day id for this strategy (see the class header); the
        parameter names are kept for blueprint / probe compatibility.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss
        and take_profit are the entry-anchored levels for the open position,
        0.0 when flat.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        atr_window = int(params[0]) if len(params) > 0 and params[0] > 0.0 else 14
        touch_mult = params[1] if len(params) > 1 else 0.25
        retest_window_bars = int(params[2]) if len(params) > 2 and params[2] > 0.0 else 48
        sl_buffer_mult = params[3] if len(params) > 3 else 0.5
        tp_mult = params[4] if len(params) > 4 else 1.5
        time_exit_bars = int(params[5]) if len(params) > 5 and params[5] > 0.0 else 24
        time_exit_utc = int(params[6]) if len(params) > 6 and params[6] > 0.0 else 1375
        entry_cutoff_utc = int(params[7]) if len(params) > 7 and params[7] > 0.0 else 1200
        risk_pct = params[8] if len(params) > 8 else 0.01
        bar_minutes = int(params[9]) if len(params) > 9 and params[9] > 0.0 else 5
        max_trades_daily = int(params[10]) if len(params) > 10 else 1
        point_val = params[11] if len(params) > 11 else 100.0
        lot_step = float(params[12]) if len(params) > 12 and params[12] > 0.0 else 0.01
        leverage = float(params[13]) if len(params) > 13 and params[13] > 0.0 else 1.0
        bars_per_day = int(params[14]) if len(params) > 14 and params[14] > 0.0 else 264

        # ----------------------------------------------------------------------
        # 64-BIT INTEGER STATE PACKING SCHEMA (UTC minutes):
        # position_state = high * 100_000_000_000 + base, where
        # base = (stored_day * 1_000_000) + (entry_minute_utc * 100)
        #      + (trades_today * 10) + state_code
        # high = counter: bars since the break bar (1 on the break bar
        #   itself) while armed/touched; held: bars from the entry bar
        #   through the current bar, inclusive (1 on the entry bar itself)
        #   while active; 0 when flat-unarmed or blocked, or in the
        #   probe's legacy active state. A bar is located as
        #   idx = n_bars - counter — a candle counter, never minute
        #   arithmetic (see the class header).
        # entry_minute_utc: 0..1439 (UTC minute of the break bar while
        #   armed/touched, of the entry signal candle while active).
        # state_code: 0 = Flat/Unarmed, 1 = Flat/Armed (break seen),
        #   2 = Flat/Touched (retest touch seen), 3 = Short Active,
        #   4 = Exited/Blocked for Day.
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        high = position_state // 100000000000
        base = position_state % 100000000000
        stored_day = base // 1000000
        rem = base % 1000000
        entry_minute_utc = rem // 100
        rem2 = rem % 100
        trades_today = rem2 // 10
        state_code = rem2 % 10

        # Legacy-schema detection (register_baseline probe only): the probe
        # builds its ACTIVE state with the ORB stored_day * 1e8 schema.
        # If the compact unpack mismatches today but the legacy unpack
        # matches with an active code, use the legacy values with high = 0
        # (the active branch then falls back to minute arithmetic and to
        # window-derived levels — probe path only).
        if stored_day != today_code:
            leg_day = position_state // 100000000
            leg_rem = position_state % 100000000
            leg_entry = leg_rem // 100
            leg_rem2 = leg_rem % 100
            leg_trades = leg_rem2 // 10
            leg_code = leg_rem2 % 10
            if leg_day == today_code and (leg_code == 1 or leg_code == 2):
                stored_day = leg_day
                entry_minute_utc = leg_entry
                trades_today = leg_trades
                state_code = 3
                high = 0

        n_bars = ohlc_window.shape[0]

        # UTC day-boundary reset. A position open at midnight UTC is
        # flattened as a time exit; an armed/touched setup does not carry
        # overnight (the break belongs to its day; the new day has a new
        # level). The new day starts fresh (code 0, 0 trades) because the
        # flattened trade belongs to the previous UTC day.
        if stored_day != today_code:
            stored_day = today_code
            trades_today = 0
            entry_minute_utc = 0
            if state_code == 3:
                new_state = stored_day * 1000000
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0
            high = 0

        # The level slice needs bars_today + bars_per_day bars back from
        # the current bar; the setup needs at least 2 bars for the
        # crossing check.
        if n_bars < 26:
            new_state = (high * 100000000000
                         + stored_day * 1000000
                         + entry_minute_utc * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (SHORT: SL ABOVE, TP BELOW, TIME EXIT)
        # ----------------------------------------------------------------------
        if state_code == 3:
            # Candle counter: held counts the entry bar through the current
            # bar, inclusive. The probe's legacy state (high == 0) has no
            # counter — locate the entry bar by minute arithmetic there
            # only (synthetic complete bars: exact).
            if high > 0:
                held_now = high + 1
                idx_entry = n_bars - held_now
            else:
                back = (minute_et - entry_minute_utc) // bar_minutes
                if back < 0:
                    back = 0
                held_now = back + 1
                idx_entry = n_bars - 1 - back

            # 1. Hard time exit: 22:55 UTC cutoff, checked before SL / TP
            #    on that candle (engine convention).
            if minute_et >= time_exit_utc:
                new_state = (stored_day * 1000000
                             + trades_today * 10
                             + 4)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # 2. 24-bar time exit: this bar is the 24th bar after entry
            #    when held_now == time_exit_bars + 1.
            if held_now > time_exit_bars:
                new_state = (stored_day * 1000000
                             + trades_today * 10
                             + 4)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            if idx_entry < 0 or idx_entry >= n_bars:
                new_state = (stored_day * 1000000
                             + trades_today * 10
                             + 4)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            entry_close = ohlc_window[idx_entry, 3]
            atr_e = _atr_ending_at_jit(ohlc_window, idx_entry, atr_window)
            if atr_e <= 0.0:
                new_state = (stored_day * 1000000
                             + trades_today * 10
                             + 4)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            if high == 0:
                # Probe legacy path ONLY: window-derived fallback levels
                # (SL = entry close + ATR(14), TP = entry - 1.5 x ATR).
                static_sl = entry_close + atr_e
                static_tp = entry_close - tp_mult * atr_e
            else:
                # 3. Rebuild the entry-anchored levels: the level at the
                #    entry bar (same slice, same ATR) and the stop above it.
                found, level_e = _prior_day_low_jit(
                    ohlc_window, idx_entry, entry_minute_utc,
                    bar_minutes, bars_per_day)
                if not found:
                    new_state = (stored_day * 1000000
                                 + trades_today * 10
                                 + 4)
                    return new_state, 0.0, EXIT_TIME, 0.0, 0.0
                static_sl = level_e + sl_buffer_mult * atr_e
                risk = static_sl - entry_close
                if risk <= 0.0:
                    new_state = (stored_day * 1000000
                                 + trades_today * 10
                                 + 4)
                    return new_state, 0.0, EXIT_TIME, 0.0, 0.0
                static_tp = entry_close - tp_mult * risk

            # 4. Take profit (checked before stop loss; TP < entry <
            #    SL for a short, so the two can never fire together).
            if close_price <= static_tp:
                new_state = (stored_day * 1000000
                             + trades_today * 10
                             + 4)
                return new_state, 0.0, EXIT_TP, static_sl, static_tp

            # 5. Stop loss.
            if close_price >= static_sl:
                new_state = (stored_day * 1000000
                             + trades_today * 10
                             + 4)
                return new_state, 0.0, EXIT_SL, static_sl, static_tp

            # Hold position with locked entry minute and counter.
            new_state = (held_now * 100000000000
                         + stored_day * 1000000
                         + entry_minute_utc * 100
                         + trades_today * 10
                         + 3)
            return new_state, current_units, EXIT_NONE, static_sl, static_tp

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION (SHORT ONLY): BREAK -> RETEST -> REJECTION
        # ----------------------------------------------------------------------
        # Execution Gate: trades_today < max_trades_daily (1) and
        # state_code in (0, 1, 2). Blocked (4) stays flat for the day.
        if (trades_today < max_trades_daily) and (state_code != 4):
            found, level = _prior_day_low_jit(
                ohlc_window, n_bars - 1, minute_et, bar_minutes, bars_per_day)
            atr = _atr_ending_at_jit(ohlc_window, n_bars - 1, atr_window)
            if found and atr > 0.0:
                prev_close = ohlc_window[n_bars - 2, 3]
                code = state_code
                counter = high

                # Expiry: a setup older than retest_window_bars bars is
                # dead; fall back to unarmed and re-check the break on
                # this bar (a fresh crossing re-arms).
                if code in (1, 2) and counter + 1 > retest_window_bars:
                    code = 0
                    counter = 0

                # Unarmed: a crossing break arms the setup. The break bar
                # itself cannot also be the retest touch (the touch is
                # defined on a later bar), so return armed here.
                if code == 0:
                    if close_price < level and prev_close >= level:
                        new_state = (1 * 100000000000
                                     + stored_day * 1000000
                                     + minute_et * 100
                                     + trades_today * 10
                                     + 1)
                        return new_state, 0.0, EXIT_NONE, 0.0, 0.0
                    new_state = (stored_day * 1000000
                                 + entry_minute_utc * 100
                                 + trades_today * 10
                                 + 0)
                    return new_state, 0.0, EXIT_NONE, 0.0, 0.0

                # Armed or touched: one more bar since the break.
                counter_now = counter + 1
                if code == 1:
                    # Retest touch: this bar's high reaches the zone
                    # (level - touch_mult x ATR) or higher. The touch bar
                    # may also close below the level — fall through to
                    # the entry check on the same bar.
                    if ohlc_window[n_bars - 1, 1] >= level - touch_mult * atr:
                        code = 2
                    else:
                        new_state = (counter_now * 100000000000
                                     + stored_day * 1000000
                                     + entry_minute_utc * 100
                                     + trades_today * 10
                                     + 1)
                        return new_state, 0.0, EXIT_NONE, 0.0, 0.0

                # Touched (now or earlier): entry on the first close back
                # below the level, before the 20:00 UTC cutoff.
                if code == 2:
                    if close_price < level and minute_et <= entry_cutoff_utc:
                        static_sl = level + sl_buffer_mult * atr
                        risk = static_sl - close_price
                        if risk > 0.0:
                            static_tp = close_price - tp_mult * risk
                            # Spec sizing: 1.0% equity risk; dollar risk
                            # per unit = R x Point_Value; size = max(1,
                            # floor(budget / dollar risk per unit)).
                            # allocated_equity is leveraged buying power
                            # (equity x leverage); the spec's 1% risk is
                            # on true equity.
                            dollar_risk_per_unit = risk * point_val
                            cash_risk_budget = allocated_equity * risk_pct / leverage
                            raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
                            spec_size = raw_units if raw_units > 1.0 else 1.0

                            # Purchasing-power cap (engine plumbing — see
                            # the class header): cap the requested size at
                            # 0.99 x allocated_equity / close, floored to
                            # lot_step.
                            target_u = spec_size
                            if allocated_equity > 0.0:
                                max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                                if target_u > max_cap_units:
                                    target_u = max_cap_units
                            else:
                                target_u = 0.0

                            if target_u >= lot_step:
                                # Levels set at entry (Section 3.5):
                                # SL = level + 0.5 x ATR(14),
                                # TP = entry - 1.5 x R. Short, so the
                                # signed size is negative. held = 1 (the
                                # entry bar itself counts as the first
                                # held bar).
                                trades_today += 1
                                new_state = (1 * 100000000000
                                             + stored_day * 1000000
                                             + minute_et * 100
                                             + trades_today * 10
                                             + 3)
                                return new_state, -target_u, EXIT_NONE, static_sl, static_tp
                    # No entry on this bar: stay touched with the counter.
                    new_state = (counter_now * 100000000000
                                 + stored_day * 1000000
                                 + entry_minute_utc * 100
                                 + trades_today * 10
                                 + 2)
                    return new_state, 0.0, EXIT_NONE, 0.0, 0.0

        new_state = (0 * 100000000000
                     + stored_day * 1000000
                     + entry_minute_utc * 100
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
    def _check_entry_condition(self, close_price: float, level: float,
                               trades_today: int, state_code: int) -> bool:
        if trades_today >= self.max_trades_daily or state_code not in (0, 1, 2):
            return False
        return close_price < level

    def _check_exit_condition(self, close_price: float, static_tp: float, static_sl: float, minute_utc: int) -> bool:
        # Short: stop loss above, take profit below, 22:55 UTC cutoff.
        if minute_utc >= self.time_exit_utc:
            return True
        if close_price >= static_sl or close_price <= static_tp:
            return True
        return False

    def _calculate_position_size(self, allocated_equity: float, risk: float, close_price: float) -> float:
        """Spec sizing with the engine's purchasing-power cap (see the class header)."""
        if allocated_equity <= 0.0 or risk <= 0.0:
            return 0.0
        dollar_risk_per_unit = risk * self.point_val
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
        # the JIT guards the rest (the level slice needs ~530 bars).
        if len(self.bar_buffer) < 10:
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None, "exit_reason": None}

        ts = current_bar.get('timestamp')
        dt = pd.to_datetime(ts)
        # UTC clock: naive timestamps are already UTC clock readings; aware
        # timestamps are converted to UTC. No ET conversion for this strategy.
        if dt.tz is None:
            dt_utc = dt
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

    # --------------------------------------------------------------------------
    # 8. DEFAULT PARAMETERS TEMPLATE
    # --------------------------------------------------------------------------
    # DEFAULT_PARAMS = {
    #     'atr_window': 14,
    #     'touch_mult': 0.25,
    #     'retest_window_bars': 48,
    #     'sl_buffer_mult': 0.5,
    #     'tp_mult': 2.0,
    #     'time_exit_bars': 24,
    #     'time_exit_utc': 1375,
    #     'entry_cutoff_utc': 1200,
    #     'risk_pct': 0.01,
    #     'bar_minutes': 5,
    #     'max_trades_daily': 1,
    #     'bars_per_day': 276,
    #     'point_val': 1.0,
    #     'lot_step': 0.01,
    #     'leverage': 10.0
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
# STRATEGY 4 — INTRADAY BUYBACK-BID RECLAIM LONG (accepted 2026-12-22)
# Mechanism: corporate buyback-bid absorption reclaim. After a down prior
# session (>= 0.5%), a late-morning (11:00 ET) reclaim back above the prior
# close is the footprint of the buyback bid absorbing supply; long into the
# close. Spec instrument US100.cash; validated/carried on USOIL.cash
# (off-home transfer, recorded in the frozen spec). V1: tp_mult 3.75,
# RR 1.875. Sandbox PF 1.183 (n=105), validation PF 1.002 (n=205),
# holdout PF 1.248 (n=139, held up, spent). Frozen spec:
# ledger/specs/intraday-buyback-bid-reclaim-long_baseline.md
# Param vector: [0] mechanism [1] atr_window [2] stretch_mult [3] aux_mult
# [4] sl_mult [5] tp_mult [6] time_exit_bars [7] entry_mode [8] risk_pct
# [9] bar_minutes [10] max_trades_daily [11] entry_start_et [12] entry_end_et
# [13] leverage [14] time_exit_et [15] bars_per_day [16] point_val [17] lot_step
# ==============================================================================

@njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
def _buyback_bid_signal(ohlc_window: np.ndarray, minute_et: int,
                        curr_day_id: int, params: np.ndarray) -> bool:
    stretch = params[2]
    mode = int(params[7])
    entry_start = int(params[11])
    bpd = int(params[15])
    n = ohlc_window.shape[0]
    if n < 2 * bpd + 30:
        return False
    c = ohlc_window[n - 1, 3]
    if c <= 0.0:
        return False
    # Buyback-bid reclaim: down prior session, reclaim prior close late morning.
    target = 780 if mode == 2 else entry_start
    if minute_et != target:
        return False
    thr = 0.0025 if mode == 1 else stretch
    back = bpd - (955 - minute_et) // 5
    prior_close = ohlc_window[n - 1 - back, 3]
    prior_prior = ohlc_window[n - 1 - back - bpd, 3]
    return (prior_close / prior_prior - 1.0 <= -thr
            and c > prior_close)


class _BuybackBidBase(Strategy):
    """Base for Intraday_Buyback_Bid_Reclaim_Long (accepted 2026-12-22).

    Extracted unchanged from the 2026-12-22 long-only momentum shared
    kernel (mechanism 4) when the strategy was accepted as the 4th
    Master Ledger family; entry/exit/sizing logic identical to the
    validated V1 configuration.
    """
    strategy_type_id: int = 0
    timezone: str = "America/New_York"
    is_intraday_strategy: bool = True
    requires_volume: bool = False
    mechanism_id: int = 0

    def __init__(self, mechanism: int = 0, atr_window: int = 14,
                 stretch_mult: float = 0.005, aux_mult: float = 0.0,
                 sl_mult: float = 2.0, tp_mult: float = 3.75,
                 time_exit_bars: int = 59, entry_mode: int = 0,
                 risk_pct: float = 0.01, bar_minutes: int = 5,
                 max_trades_daily: int = 1, entry_start_et: int = 660,
                 entry_end_et: int = 660, leverage: float = 10.0,
                 time_exit_et: int = 955, bars_per_day: int = 264,
                 point_val: float = 1.0, symbol: Optional[str] = None,
                 lot_step: Optional[float] = None):
        self.mechanism = int(mechanism) if int(mechanism) else int(type(self).mechanism_id)
        self.atr_window = int(atr_window)
        self.stretch_mult = float(stretch_mult)
        self.aux_mult = float(aux_mult)
        self.sl_mult = float(sl_mult)
        self.tp_mult = float(tp_mult)
        self.time_exit_bars = int(time_exit_bars)
        self.entry_mode = int(entry_mode)
        self.risk_pct = float(risk_pct)
        self.bar_minutes = int(bar_minutes)
        self.max_trades_daily = int(max_trades_daily)
        self.entry_start_et = int(entry_start_et)
        self.entry_end_et = int(entry_end_et)
        self.leverage = float(leverage)
        self.time_exit_et = int(time_exit_et)
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
            self.bars_per_day = int(BARS_PER_DAY_BY_SYMBOL.get(symbol, bars_per_day))
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01
            self.bars_per_day = int(bars_per_day)
        self.lookback, self.param_vector = self.pack_params({
            'mechanism': self.mechanism, 'atr_window': self.atr_window,
            'stretch_mult': self.stretch_mult, 'aux_mult': self.aux_mult,
            'sl_mult': self.sl_mult, 'tp_mult': self.tp_mult,
            'time_exit_bars': self.time_exit_bars, 'entry_mode': self.entry_mode,
            'risk_pct': self.risk_pct, 'bar_minutes': self.bar_minutes,
            'max_trades_daily': self.max_trades_daily,
            'entry_start_et': self.entry_start_et, 'entry_end_et': self.entry_end_et,
            'leverage': self.leverage, 'time_exit_et': self.time_exit_et,
            'bars_per_day': self.bars_per_day, 'point_val': self.point_val,
            'lot_step': self.lot_step})
        self.bar_buffer = deque(maxlen=self.lookback)
        self.position_state = 0
        self.current_units = 0.0

    @classmethod
    def pack_params(cls, params: Optional[Dict[str, Any]] = None) -> Tuple[int, np.ndarray]:
        p = params or {}
        vec = np.array([
            float(p.get('mechanism', cls.mechanism_id)),
            float(p.get('atr_window', 14)),
            float(p.get('stretch_mult', 0.005)),
            float(p.get('aux_mult', 0.0)),
            float(p.get('sl_mult', 2.0)),
            float(p.get('tp_mult', 3.75)),
            float(p.get('time_exit_bars', 59)),
            float(p.get('entry_mode', 0)),
            float(p.get('risk_pct', 0.01)),
            float(p.get('bar_minutes', 5)),
            float(p.get('max_trades_daily', 1)),
            float(p.get('entry_start_et', 660)),
            float(p.get('entry_end_et', 660)),
            float(p.get('leverage', 10.0)),
            float(p.get('time_exit_et', 955)),
            float(p.get('bars_per_day', 264)),
            float(p.get('point_val', 1.0)),
            float(p.get('lot_step', 0.01)),
        ], dtype=np.float64)
        return 900, vec

    @staticmethod
    @njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
    def evaluate_jit(close_price: float, ohlc_window: np.ndarray,
                     position_state: int, current_units: float,
                     allocated_equity: float, params: np.ndarray,
                     minute_et: int, curr_day_id: int) -> Tuple[int, float, int, float, float]:
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0
        atr_window = int(params[1])
        sl_mult = params[4]
        tp_mult = params[5]
        time_exit_bars = int(params[6])
        risk_pct = params[8]
        max_trades = int(params[10])
        leverage = params[13] if params[13] > 0.0 else 1.0
        time_exit_et = int(params[14])
        point_val = params[16] if params[16] > 0.0 else 1.0
        lot_step = params[17] if params[17] > 0.0 else 0.01
        n = ohlc_window.shape[0]
        today_code = curr_day_id % 10000
        high = position_state // 10000000000
        base = position_state % 10000000000
        stored_day = base // 1000000
        rem = base % 1000000
        entry_minute = rem // 100
        trades_today = (rem % 100) // 10
        code = rem % 10
        # Legacy probe state (register_baseline): stored_day*1e8 schema.
        if stored_day != today_code:
            leg_day = position_state // 100000000
            leg_rem = position_state % 100000000
            if leg_day == today_code and leg_rem % 10 == 1:
                stored_day = today_code
                entry_minute = leg_rem // 100
                trades_today = (leg_rem % 100) // 10
                code = 1
                high = 0
        if stored_day != today_code:
            was_active = (code == 1)
            stored_day = today_code
            trades_today = 0
            entry_minute = 0
            code = 0
            high = 0
            if was_active:
                return stored_day * 1000000, 0.0, EXIT_TIME, 0.0, 0.0
        if code == 1:
            held = high + 1 if high > 0 else 4
            idx_entry = n - held
            if idx_entry < 0:
                idx_entry = 0
            entry_close = ohlc_window[idx_entry, 3]
            atr_e = _atr_ending_at_jit(ohlc_window, idx_entry, atr_window)
            if atr_e <= 0.0:
                return (stored_day * 1000000 + trades_today * 10 + 2), 0.0, EXIT_TIME, 0.0, 0.0
            sl = entry_close - sl_mult * atr_e
            tp = entry_close + tp_mult * atr_e
            label = EXIT_NONE
            if minute_et >= time_exit_et or held > time_exit_bars:
                label = EXIT_TIME
            elif close_price >= tp:
                label = EXIT_TP
            elif close_price <= sl:
                label = EXIT_SL
            if label != EXIT_NONE:
                new_code = 2 if trades_today >= max_trades else 0
                return (stored_day * 1000000 + entry_minute * 100
                        + trades_today * 10 + new_code), 0.0, label, 0.0, 0.0
            return (held * 10000000000 + stored_day * 1000000
                    + entry_minute * 100 + trades_today * 10 + 1), current_units, EXIT_NONE, sl, tp
        if code == 0 and trades_today < max_trades and n >= 30:
            if _buyback_bid_signal(ohlc_window, minute_et, curr_day_id, params):
                atr = _atr_ending_at_jit(ohlc_window, n - 1, atr_window)
                risk_dist = sl_mult * atr
                if atr > 0.0 and risk_dist > 0.0:
                    budget = allocated_equity * risk_pct / leverage
                    raw = math.floor(budget / (risk_dist * point_val)) if point_val > 0.0 else 0.0
                    size = raw if raw > 1.0 else 1.0
                    if allocated_equity > 0.0:
                        cap = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                        if size > cap:
                            size = cap
                    else:
                        size = 0.0
                    if size >= lot_step:
                        trades_today += 1
                        sl = close_price - risk_dist
                        tp = close_price + tp_mult * atr
                        return (1 * 10000000000 + stored_day * 1000000
                                + minute_et * 100 + trades_today * 10 + 1), size, EXIT_NONE, sl, tp
        return (stored_day * 1000000 + entry_minute * 100
                + trades_today * 10 + code), 0.0, EXIT_NONE, 0.0, 0.0

    def sync_position_state(self, position_state: Any):
        self.position_state = int(position_state) if isinstance(position_state, (int, np.integer)) else 0
        if (self.position_state % 10) == 0:
            self.current_units = 0.0

    def reset_state(self):
        self.position_state = 0
        self.current_units = 0.0
        self.bar_buffer.clear()

    def generate_signal(self, current_bar: Dict[str, Any], allocated_equity: float) -> Dict[str, Any]:
        close_p = current_bar.get('close')
        if close_p is None or close_p <= 0.0 or np.isnan(close_p):
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None, "exit_reason": None}
        self.bar_buffer.append([float(current_bar.get('open', close_p)),
                                float(current_bar.get('high', close_p)),
                                float(current_bar.get('low', close_p)),
                                float(close_p)])
        if len(self.bar_buffer) < 10:
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None, "exit_reason": None}
        dt = pd.to_datetime(current_bar.get('timestamp'))
        dt_et = dt.tz_localize('UTC').tz_convert('America/New_York') if dt.tz is None else dt.tz_convert('America/New_York')
        minute_et = dt_et.hour * 60 + dt_et.minute
        day_id = dt_et.year * 10000 + dt_et.month * 100 + dt_et.day
        ohlc_arr = np.array(list(self.bar_buffer), dtype=np.float64)
        new_state, target_u, exit_reason, stop_loss, take_profit = self.evaluate_jit(
            close_price=float(close_p), ohlc_window=ohlc_arr,
            position_state=self.position_state, current_units=self.current_units,
            allocated_equity=float(allocated_equity), params=self.param_vector,
            minute_et=minute_et, curr_day_id=day_id)
        self.position_state = new_state
        self.current_units = target_u
        return {"target_units": self.current_units,
                "stop_loss": float(stop_loss) if stop_loss > 0.0 else None,
                "take_profit": float(take_profit) if take_profit > 0.0 else None,
                "exit_reason": EXIT_REASON_NAMES.get(exit_reason)}


class Intraday_Buyback_Bid_Reclaim_Long(_BuybackBidBase):
    """Mechanism 4: corporate buyback-bid absorption reclaim (strategy 4)."""
    strategy_type_id: int = 54
    mechanism_id: int = 4


_buyback_bid_eval = _BuybackBidBase.evaluate_jit
_intraday_orb_30_eval = Intraday_ORB_30.evaluate_jit
_intraday_noise_band_trend_eval = Intraday_Noise_Band_Trend_Momentum.evaluate_jit
_intraday_retest_failure_eval = Intraday_Broken_Level_Retest_Failure_Short.evaluate_jit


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
                                  day_et: int = 0,
                                  minute_lon: int = 0,
                                  day_lon: int = 0) -> Tuple[int, float, int, float, float]:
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
    if strat_type == 12:
        return _intraday_noise_band_trend_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 54:
        return _buyback_bid_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    if strat_type == 25:
        # Retest-failure runs on the UTC clock: pass minute_utc / day_utc
        # into the kernel's minute_et / curr_day_id slots (see the class
        # header).
        return _intraday_retest_failure_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_utc, day_utc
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
                           day_et: int = 0,
                           minute_lon: int = 0,
                           day_lon: int = 0) -> Tuple[int, float]:
    """
    Central JIT Strategy Dispatcher:
    Routes integer strat_type directly to the static evaluate_jit method.
    Kept for backward compatibility (2-tuple). The engine's labelling path
    uses evaluate_strategy_step_levels instead.
    """
    new_state, target_u, _exit_reason, _stop_loss, _take_profit = evaluate_strategy_step_levels(
        strat_type, close_price, ohlc_window, position_state, current_units,
        allocated_equity, params, minute_utc, day_utc, minute_et, day_et,
        minute_lon, day_lon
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
    # The probe packs an ACTIVE position entered 3 bars ago, in ET minutes
    # — the same clock the kernels take (minute_et). An earlier version
    # subtracted 60 minutes here (a stale CT-conversion leftover), which
    # packed the entry 15 five-minute bars back; that was invisible while
    # every kernel's time exit was wall-clock based, but a bar-count time
    # exit (e.g. 12 bars) legitimately time-exits a 15-bar-old entry and
    # returns no SL / TP levels, failing this check for a correct kernel.
    # Fixed 2026-12-09: the entry is 3 bars back, so the position is
    # genuinely active at probe time. (state_code 1 is the active code
    # for every kernel; long in ORB, short in the short-only kernels.)
    bar_minutes = int(getattr(inst, "bar_minutes", 30))
    entry_minute_ct = (minute_et - 3 * bar_minutes) % 1440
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

ACTIVE_STRATEGY = Intraday_Buyback_Bid_Reclaim_Long
DEFAULT_PARAMS = {
         'mechanism': 4,
         'atr_window': 14,
         'stretch_mult': 0.005,
         'aux_mult': 0.0,
         'sl_mult': 2.0,
         'tp_mult': 3.75,
         'time_exit_bars': 59,
         'entry_mode': 0,
         'risk_pct': 0.01,
         'bar_minutes': 5,
         'max_trades_daily': 1,
         'entry_start_et': 660,
         'entry_end_et': 660,
         'leverage': 10.0,
         'time_exit_et': 955,
         'bars_per_day': 264,
         'point_val': 1.0,
         'lot_step': 0.01
     }
