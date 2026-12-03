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
# STRATEGY 1: Vault_Break (STATIC-LOCKED ATR BREAKOUT & POSITIVE DRIFT)
# ==============================================================================
class Vault_Break(Strategy):
    """
    Strategy 1: Vault Break (Universal Asset-Agnostic Model with Static Entry TP/SL)
    Source: Matio Kanti / Brandon - IQ Capital Interview
    Category: Momentum / Intraday Volatility Breakout & Positive Drift
    Asset Support: Fully normalized for US100.cash, XAUUSD, BTCUSD, USOIL.cash, etc.
    Timeframe: 30-minute bars
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 1
    timezone: str = "America/Chicago"  # US Central Time (CT)
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9. True = the signal
    # needs volume / spread / fundamentals, so it is rejected as a baseline.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 noise_mult: float = 0.30,
                 tp_atr_mult: float = 1.20,
                 sl_atr_mult: float = 2.00,
                 atr_period: int = 30,
                 risk_pct: float = 0.01,
                 point_val: float = 1.0,
                 max_trades_daily: int = 3,
                 bar_minutes: int = 30,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None):
        self.noise_mult = float(noise_mult)
        self.tp_atr_mult = float(tp_atr_mult)
        self.sl_atr_mult = float(sl_atr_mult)
        self.atr_period = int(atr_period)
        self.risk_pct = float(risk_pct)
        self.max_trades_daily = int(max_trades_daily)
        self.bar_minutes = int(bar_minutes)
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

        self.lookback, self.param_vector = self.pack_params({
            'noise_mult': self.noise_mult,
            'tp_atr_mult': self.tp_atr_mult,
            'sl_atr_mult': self.sl_atr_mult,
            'atr_period': self.atr_period,
            'risk_pct': self.risk_pct,
            'point_val': self.point_val,
            'max_trades_daily': self.max_trades_daily,
            'bar_minutes': self.bar_minutes,
            'lot_step': self.lot_step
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
        noise_mult = float(p.get('noise_mult', 0.30))
        tp_atr_mult = float(p.get('tp_atr_mult', 1.20))
        sl_atr_mult = float(p.get('sl_atr_mult', 2.00))
        atr_period = int(p.get('atr_period', 30))
        risk_pct = float(p.get('risk_pct', 0.01))
        point_val = float(p.get('point_val', 1.0))
        max_trades_daily = int(p.get('max_trades_daily', 3))
        bar_minutes = int(p.get('bar_minutes', 30))
        lot_step = float(p.get('lot_step', 0.01))

        # Ensure enough bars to retain full intraday session + ATR warmup window
        required_lookback = max(120, atr_period + 60)

        # Param vector layout: [0] noise_mult, [1] tp_atr_mult,
        # [2] sl_atr_mult, [3] atr_period, [4] risk_pct, [5] point_val,
        # [6] max_trades_daily, [7] bar_minutes, [8] lot_step.
        param_vector = np.array([
            noise_mult,
            tp_atr_mult,
            sl_atr_mult,
            float(atr_period),
            risk_pct,
            point_val,
            float(max_trades_daily),
            float(bar_minutes),
            lot_step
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
        Numba-accelerated Universal ATR-Normalized Vault Break evaluation kernel
        with static entry-bar TP and SL locking.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column).
        minute_et: US Eastern time in minutes from midnight (0 to 1439).
                   Central Time (CT) = (minute_et - 60) % 1440.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        exit_reason is EXIT_NONE / EXIT_SL / EXIT_TP / EXIT_TIME; stop_loss and
        take_profit are the levels for the open position, 0.0 when flat.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        # Convert clock to US Central Time (CT)
        minute_ct = minute_et - 60
        if minute_ct < 0:
            minute_ct += 1440

        noise_mult = params[0]
        tp_atr_mult = params[1]
        sl_atr_mult = params[2]
        atr_period = int(params[3])
        risk_pct = params[4]
        point_val = params[5]
        max_trades_daily = int(params[6])
        bar_minutes = int(params[7]) if len(params) > 7 and params[7] > 0.0 else 30
        lot_step = float(params[8]) if len(params) > 8 and params[8] > 0.0 else 0.01

        # ----------------------------------------------------------------------
        # COLLISION-FREE 64-BIT INTEGER STATE PACKING SCHEMA:
        # position_state = (stored_day * 100_000_000)
        #                + (entry_minute_ct * 100)
        #                + (trades_today * 10)
        #                + state_code
        # entry_minute_ct: 0..1439 (CT minute of entry bar)
        # state_code: 0 = Flat/Ready, 1 = Long Active, 2 = Exited/Blocked for Day
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        stored_day = position_state // 100_000_000
        rem = position_state % 100_000_000
        entry_minute_ct = rem // 100
        rem2 = rem % 100
        trades_today = rem2 // 10
        state_code = rem2 % 10

        # Session reset on calendar day boundary with forced liquidation of open positions
        if stored_day != today_code:
            stored_day = today_code
            trades_today = 0
            entry_minute_ct = 0
            if state_code == 1:
                state_code = 2
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + state_code)
                # Overnight carry flattened at the day boundary: a time exit.
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0

        n_bars = ohlc_window.shape[0]
        if n_bars < max(30, atr_period + 2):
            new_state = (stored_day * 100_000_000
                         + entry_minute_ct * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (STATIC ENTRY-LOCKED TP / SL EXIT GATES)
        # ----------------------------------------------------------------------
        if state_code == 1:
            # 1. Hard Time-Stop Flatten at or after 14:00 CT (840 minutes CT) or pre-market (< 30m)
            if minute_ct >= 840 or minute_ct < 30:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TIME, 0.0, 0.0

            # Locate exact entry bar index inside ohlc_window to lock static TP & SL
            bars_since_entry = max(0, (minute_ct - entry_minute_ct) // bar_minutes)
            entry_idx = n_bars - 1 - bars_since_entry
            if entry_idx < 1:
                entry_idx = 1
            elif entry_idx >= n_bars:
                entry_idx = n_bars - 1

            locked_entry_price = ohlc_window[entry_idx, 3]

            # Reconstruct exact entry-bar ATR over [entry_idx - atr_period + 1 .. entry_idx]
            atr_end = entry_idx + 1
            atr_start = max(1, atr_end - atr_period)
            atr_count = atr_end - atr_start
            atr_sum_entry = 0.0
            for k in range(atr_start, atr_end):
                tr1 = ohlc_window[k, 1] - ohlc_window[k, 2]
                tr2 = abs(ohlc_window[k, 1] - ohlc_window[k - 1, 3])
                tr3 = abs(ohlc_window[k, 2] - ohlc_window[k - 1, 3])
                atr_sum_entry += max(tr1, max(tr2, tr3))

            locked_atr = (atr_sum_entry / float(atr_count)) if atr_count > 0 else (locked_entry_price * 0.005)
            locked_atr = max(locked_atr, locked_entry_price * 0.0005)

            static_tp_price = locked_entry_price + (tp_atr_mult * locked_atr)
            static_sl_price = locked_entry_price - (sl_atr_mult * locked_atr)

            # 2. Static Take Profit
            if close_price >= static_tp_price:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_TP, static_sl_price, static_tp_price

            # 3. Static Stop Loss
            if close_price <= static_sl_price:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0, EXIT_SL, static_sl_price, static_tp_price

            # Hold position with locked entry_minute_ct preserved
            new_state = (stored_day * 100_000_000
                         + entry_minute_ct * 100
                         + trades_today * 10
                         + 1)
            return new_state, current_units, EXIT_NONE, static_sl_price, static_tp_price

        # ----------------------------------------------------------------------
        # ENTRY SIGNAL GENERATION
        # ----------------------------------------------------------------------
        # Time Window Gate: 10:00 CT <= minute_ct < 14:00 CT (600 <= minute_ct < 840)
        # Execution Gate: trades_today < max_trades_daily (3) and state_code == 0
        if (600 <= minute_ct < 840) and (trades_today < max_trades_daily) and (state_code == 0):
            # Current rolling ATR for entry noise threshold and initial risk sizing
            atr_sum = 0.0
            start_atr_idx = n_bars - atr_period
            for k in range(start_atr_idx, n_bars):
                tr1 = ohlc_window[k, 1] - ohlc_window[k, 2]
                tr2 = abs(ohlc_window[k, 1] - ohlc_window[k - 1, 3])
                tr3 = abs(ohlc_window[k, 2] - ohlc_window[k - 1, 3])
                atr_sum += max(tr1, max(tr2, tr3))

            atr_val = atr_sum / float(atr_period) if atr_period > 0 else (close_price * 0.005)
            atr_val = max(atr_val, close_price * 0.0005)

            # A. Intraday Session Open & session mean of typical price from 00:00 CT.
            # Stage 3 (Step 6, Section 3.9): VWAP is not a baseline input — the
            # volume-weighted session VWAP is replaced by the equal-weight mean
            # of typical price, which uses OHLC only. When tick volume was
            # unpopulated the old code computed exactly this (the v = 1.0
            # fallback); with populated volume the filter value changes.
            bars_today = minute_ct // bar_minutes
            session_start_idx = max(0, n_bars - 1 - bars_today)

            session_open = ohlc_window[session_start_idx, 0]

            cum_typ = 0.0
            cum_n = 0
            for k in range(session_start_idx, n_bars):
                typ_p = (ohlc_window[k, 1] + ohlc_window[k, 2] + ohlc_window[k, 3]) / 3.0
                cum_typ += typ_p
                cum_n += 1

            session_mean = (cum_typ / cum_n) if cum_n > 0 else close_price

            # B. Daily Volatility Proxy & Noise Threshold Gate
            daily_atr_proxy = atr_val * 4.50
            noise_up = session_open + (noise_mult * daily_atr_proxy)

            # Signal Trigger: Price Pierces Noise Gate AND Holds Above Session Mean
            if (close_price > noise_up) and (close_price > session_mean):
                stop_distance = max(close_price * 0.001, sl_atr_mult * atr_val)
                dollar_risk = stop_distance * point_val

                target_dollar_risk = allocated_equity * risk_pct
                raw_u = (target_dollar_risk / dollar_risk) if dollar_risk > 0.0 else lot_step
                target_u = math.floor(raw_u / lot_step) * lot_step
                if target_u < lot_step:
                    target_u = lot_step

                # Strictly cap size to available allocated equity purchasing power
                if allocated_equity > 0.0:
                    max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
                    if target_u > max_cap_units:
                        target_u = max_cap_units
                else:
                    target_u = 0.0

                if target_u < lot_step:
                    new_state = (stored_day * 100_000_000
                                 + entry_minute_ct * 100
                                 + trades_today * 10
                                 + state_code)
                    return new_state, 0.0, EXIT_NONE, 0.0, 0.0

                # Levels set at entry (Section 3.5): the management section
                # locks the same levels from the entry bar close and its ATR.
                entry_sl = close_price - (sl_atr_mult * atr_val)
                entry_tp = close_price + (tp_atr_mult * atr_val)

                trades_today += 1
                new_state = (stored_day * 100_000_000
                             + minute_ct * 100
                             + trades_today * 10
                             + 1)
                return new_state, target_u, EXIT_NONE, entry_sl, entry_tp

        new_state = (stored_day * 100_000_000
                     + entry_minute_ct * 100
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
    def _check_entry_condition(self, close_price: float, noise_up: float, vwap: float,
                               minute_ct: int, trades_today: int, state_code: int) -> bool:
        if trades_today >= self.max_trades_daily or state_code != 0:
            return False
        if minute_ct < 600 or minute_ct >= 840:
            return False
        return (close_price > noise_up) and (close_price > vwap)

    def _check_exit_condition(self, close_price: float, entry_price: float, locked_atr: float, minute_ct: int) -> bool:
        if minute_ct >= 840 or minute_ct < 30:
            return True
        if close_price >= (entry_price + (self.tp_atr_mult * locked_atr)):
            return True
        if close_price <= (entry_price - (self.sl_atr_mult * locked_atr)):
            return True
        return False

    def _calculate_position_size(self, allocated_equity: float, atr_val: float) -> float:
        if allocated_equity <= 0.0 or atr_val <= 0.0:
            return 0.0
        stop_dist = max(0.0001, self.sl_atr_mult * atr_val)
        target_risk_dollars = allocated_equity * self.risk_pct
        stop_dollar_dist = stop_dist * self.point_val
        raw_u = (target_risk_dollars / stop_dollar_dist) if stop_dollar_dist > 0.0 else self.lot_step
        return float(max(self.lot_step, math.floor(raw_u / self.lot_step) * self.lot_step))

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

        if len(self.bar_buffer) < max(30, self.atr_period + 2):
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
    #     'noise_mult': 0.30,
    #     'tp_atr_mult': 1.20,
    #     'sl_atr_mult': 2.00,
    #     'atr_period': 30,
    #     'risk_pct': 0.01,
    #     'point_val': 1.0,
    #     'max_trades_daily': 3,
    #     'bar_minutes': 30
    # }


# ==============================================================================
# STRATEGY 2: VWAP_Pullback_ADX (OPENING RANGE + SESSION VWAP + WILDER ADX GATE)
# ==============================================================================
class VWAP_Pullback_ADX(Strategy):
    """
    Strategy 2: VWAP Pullback with ADX Gate (Long-Only Intraday Microstructure Alpha)
    Source: Matio Kanti / Brandon - IQ Capital Interview
    Category: Momentum & Microstructure / VWAP Pullback with Directional Trend Filter
    Asset Support: CME NQ / MNQ / US100.cash (1-Minute Intraday Bars)
    Timeframe: 1-minute bars (08:30 CT Cash Open to 15:55 CT Hard Time Exit)
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 2
    timezone: str = "America/Chicago"  # US Central Time (CT)
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): True — the entry signal needs volume (session VWAP),
    # so this strategy is REJECTED as a baseline under Section 3.9 and its
    # JIT kernel is disabled (Section 3.12). It belongs as a classifier
    # feature, or it is deleted in a separate step.
    requires_volume: bool = True

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 or_start_ct: int = 510,
                 or_end_ct: int = 540,
                 adx_period: int = 14,
                 adx_threshold: float = 20.0,
                 tp_lookback: int = 5,
                 sl_lookback: int = 20,
                 time_exit_ct: int = 955,
                 risk_pct: float = 0.01,
                 min_stop_clamp_pts: float = 10.0,
                 point_val: float = 1.0,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None):
        self.or_start_ct = int(or_start_ct)
        self.or_end_ct = int(or_end_ct)
        self.adx_period = int(adx_period)
        self.adx_threshold = float(adx_threshold)
        self.tp_lookback = int(tp_lookback)
        self.sl_lookback = int(sl_lookback)
        self.time_exit_ct = int(time_exit_ct)
        self.risk_pct = float(risk_pct)
        self.min_stop_clamp_pts = float(min_stop_clamp_pts)
        # Stage 3 (Step 6, Section 3.10): economics from instruments.json
        # when a symbol is given (registry wins); else the arguments.
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01

        self.lookback, self.param_vector = self.pack_params({
            'or_start_ct': self.or_start_ct,
            'or_end_ct': self.or_end_ct,
            'adx_period': self.adx_period,
            'adx_threshold': self.adx_threshold,
            'tp_lookback': self.tp_lookback,
            'sl_lookback': self.sl_lookback,
            'time_exit_ct': self.time_exit_ct,
            'risk_pct': self.risk_pct,
            'min_stop_clamp_pts': self.min_stop_clamp_pts,
            'point_val': self.point_val,
            'lot_step': self.lot_step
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
        or_start_ct = int(p.get('or_start_ct', 510))              # 08:30 CT = 8*60 + 30
        or_end_ct = int(p.get('or_end_ct', 540))                  # 09:00 CT = 9*60 + 0
        adx_period = int(p.get('adx_period', 14))
        adx_threshold = float(p.get('adx_threshold', 20.0))
        tp_lookback = int(p.get('tp_lookback', 5))
        sl_lookback = int(p.get('sl_lookback', 20))
        time_exit_ct = int(p.get('time_exit_ct', 955))            # 15:55 CT = 15*60 + 55
        risk_pct = float(p.get('risk_pct', 0.01))
        min_stop_clamp_pts = float(p.get('min_stop_clamp_pts', 10.0))
        point_val = float(p.get('point_val', 1.0))
        lot_step = float(p.get('lot_step', 0.01))

        # 520 1-minute bars covers full 450-minute cash session (08:30-16:00 CT) + 70 bars for Wilder ADX warmup
        required_lookback = max(520, (time_exit_ct - or_start_ct) + (adx_period * 5) + sl_lookback)

        # Param vector layout: [0] or_start_ct, [1] or_end_ct, [2] adx_period,
        # [3] adx_threshold, [4] tp_lookback, [5] sl_lookback, [6] time_exit_ct,
        # [7] risk_pct, [8] min_stop_clamp_pts, [9] point_val, [10] lot_step.
        param_vector = np.array([
            float(or_start_ct),
            float(or_end_ct),
            float(adx_period),
            adx_threshold,
            float(tp_lookback),
            float(sl_lookback),
            float(time_exit_ct),
            risk_pct,
            min_stop_clamp_pts,
            point_val,
            lot_step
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
        VWAP Pullback with Wilder ADX(14) — DISABLED as a JIT baseline.
        Stage 3 (Step 6, Sections 3.9 and 3.12): this strategy's edge lives in
        volume (session VWAP), so it cannot be a baseline and cannot run in the
        JIT after the OHLC-only change. The kernel never opens a position and
        never returns levels. The class, its Python helpers, and its metadata
        stay for classifier-feature use; deleting the class outright is a
        separate step. register_baseline() rejects it (requires_volume).
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        """
        return position_state, current_units, EXIT_NONE, 0.0, 0.0
    # --------------------------------------------------------------------------
    # 5. STATE SYNCHRONIZATION HOOKS (MT5 RECOVERY)
    # --------------------------------------------------------------------------
    def sync_position_state(self, position_state: Any):
        if isinstance(position_state, (int, np.integer)):
            self.position_state = int(position_state)
        else:
            self.position_state = 0
        if (self.position_state % 10) != 4:
            self.current_units = 0.0

    def reset_state(self):
        self.position_state = 0
        self.current_units = 0.0
        self.bar_buffer.clear()

    # --------------------------------------------------------------------------
    # 6. DEDICATED PYTHON HELPER METHODS
    # --------------------------------------------------------------------------
    def _check_entry_condition(self, close_price: float, vwap: float, adx_curr: float,
                               adx_prev: float, state_code: int, minute_ct: int) -> bool:
        if state_code != 3:
            return False
        if minute_ct < self.or_end_ct or minute_ct >= self.time_exit_ct:
            return False
        return (close_price > vwap) and (adx_curr > self.adx_threshold) and (adx_curr <= adx_prev)

    def _check_exit_condition(self, close_price: float, static_tp: float, static_sl: float, minute_ct: int) -> bool:
        if minute_ct >= self.time_exit_ct or minute_ct < self.or_start_ct:
            return True
        if close_price >= static_tp or close_price <= static_sl:
            return True
        return False

    def _calculate_position_size(self, allocated_equity: float, close_price: float, sl_price: float) -> float:
        if allocated_equity <= 0.0 or close_price <= 0.0:
            return 0.0
        stop_pts = max(self.min_stop_clamp_pts, close_price - sl_price)
        dollar_risk = stop_pts * self.point_val
        target_risk = allocated_equity * self.risk_pct
        raw_u = (target_risk / dollar_risk) if dollar_risk > 0.0 else self.lot_step
        return float(max(self.lot_step, math.floor(raw_u / self.lot_step) * self.lot_step))

    # --------------------------------------------------------------------------
    # 7. MASTER SIGNAL GENERATOR & ORCHESTRATOR
    # --------------------------------------------------------------------------
    def generate_signal(self, current_bar: Dict[str, Any], allocated_equity: float) -> Dict[str, Any]:
        # Stage 3 (Step 6): this strategy is rejected as a baseline — its JIT
        # kernel never opens a position, so generate_signal always returns flat
        # with no levels. The 4-column buffer is kept for blueprint parity.
        close_p = current_bar.get('close')
        if close_p is None or close_p <= 0.0 or np.isnan(close_p):
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None, "exit_reason": None}

        open_p = current_bar.get('open', close_p)
        high_p = current_bar.get('high', close_p)
        low_p = current_bar.get('low', close_p)

        self.bar_buffer.append([float(open_p), float(high_p), float(low_p), float(close_p)])

        if len(self.bar_buffer) < max((self.adx_period * 2) + 2, self.sl_lookback + 2):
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
        return {"target_units": self.current_units,
                "stop_loss": float(stop_loss) if stop_loss > 0.0 else None,
                "take_profit": float(take_profit) if take_profit > 0.0 else None,
                "exit_reason": EXIT_REASON_NAMES.get(exit_reason)}

    # --------------------------------------------------------------------------
    # 8. DEFAULT PARAMETERS TEMPLATE
    # --------------------------------------------------------------------------
    # DEFAULT_PARAMS = {
    #     'or_start_ct': 510,
    #     'or_end_ct': 540,
    #     'adx_period': 14,
    #     'adx_threshold': 20.0,
    #     'tp_lookback': 5,
    #     'sl_lookback': 20,
    #     'time_exit_ct': 955,
    #     'risk_pct': 0.01,
    #     'min_stop_clamp_pts': 10.0,
    #     'point_val': 1.0
    # }


# ==============================================================================
# STRATEGY 3: Overnight_Bias_ORB (OVERNIGHT TRI-SECTION BIAS + 15M ORB + ADX)
# ==============================================================================
class Overnight_Bias_ORB(Strategy):
    """
    Strategy 3: Overnight Bias Opening Range Breakout (Overnight Bias ORB)
    Source: Matio Kanti / Brandon - IQ Capital Interview
    Category: Momentum & Directional Breakout / Overnight Inventory Drift & Opening Range Expansion
    Asset Support: CME NQ / MNQ / US100.cash (15-Minute Intraday Bars)
    Timeframe: 15-minute bars (23:00-08:30 CT Overnight Range, 08:30-08:45 CT OR, 14:30 CT Hard Exit)
    """
    # --------------------------------------------------------------------------
    # 1. CLASS DECLARATION & METADATA
    # --------------------------------------------------------------------------
    strategy_type_id: int = 3
    timezone: str = "America/Chicago"  # US Central Time (CT)
    is_intraday_strategy: bool = True
    # Stage 3 (Step 6): False = the entry signal uses OHLC + time only, so
    # this strategy may be a baseline under Section 3.9.
    requires_volume: bool = False

    # --------------------------------------------------------------------------
    # 2. INITIALIZATION
    # --------------------------------------------------------------------------
    def __init__(self,
                 atr_lookback_sessions: int = 15,
                 atr_stop_mult: float = 0.30,
                 rr_ratio: float = 3.0,
                 on_start_ct: int = 1380,
                 cash_open_ct: int = 510,
                 or_end_ct: int = 525,
                 adx_period: int = 14,
                 adx_threshold: float = 20.0,
                 time_exit_ct: int = 870,
                 max_trades_daily: int = 1,
                 risk_pct: float = 0.01,
                 point_val: float = 1.0,
                 bar_minutes: int = 15,
                 symbol: Optional[str] = None,
                 lot_step: Optional[float] = None):
        self.atr_lookback_sessions = int(atr_lookback_sessions)
        self.atr_stop_mult = float(atr_stop_mult)
        self.rr_ratio = float(rr_ratio)
        self.on_start_ct = int(on_start_ct)
        self.cash_open_ct = int(cash_open_ct)
        self.or_end_ct = int(or_end_ct)
        self.adx_period = int(adx_period)
        self.adx_threshold = float(adx_threshold)
        self.time_exit_ct = int(time_exit_ct)
        self.max_trades_daily = int(max_trades_daily)
        self.risk_pct = float(risk_pct)
        self.bar_minutes = int(bar_minutes)
        # Stage 3 (Step 6, Section 3.10): economics from instruments.json
        # when a symbol is given (registry wins); else the arguments.
        self.symbol = symbol
        if symbol is not None:
            reg_point_val, reg_lot_step = resolve_instrument_economics(symbol)
            self.point_val = float(reg_point_val)
            self.lot_step = float(reg_lot_step)
        else:
            self.point_val = float(point_val)
            self.lot_step = float(lot_step) if lot_step is not None else 0.01

        self.lookback, self.param_vector = self.pack_params({
            'atr_lookback_sessions': self.atr_lookback_sessions,
            'atr_stop_mult': self.atr_stop_mult,
            'rr_ratio': self.rr_ratio,
            'on_start_ct': self.on_start_ct,
            'cash_open_ct': self.cash_open_ct,
            'or_end_ct': self.or_end_ct,
            'adx_period': self.adx_period,
            'adx_threshold': self.adx_threshold,
            'time_exit_ct': self.time_exit_ct,
            'max_trades_daily': self.max_trades_daily,
            'risk_pct': self.risk_pct,
            'point_val': self.point_val,
            'bar_minutes': self.bar_minutes,
            'lot_step': self.lot_step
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
        atr_lookback_sessions = int(p.get('atr_lookback_sessions', 15))
        atr_stop_mult = float(p.get('atr_stop_mult', 0.30))
        rr_ratio = float(p.get('rr_ratio', 3.0))
        on_start_ct = int(p.get('on_start_ct', 1380))            # 23:00 CT = 23*60
        cash_open_ct = int(p.get('cash_open_ct', 510))           # 08:30 CT = 8*60 + 30
        or_end_ct = int(p.get('or_end_ct', 525))                 # 08:45 CT = 8*60 + 45 (right-labeled bar close)
        adx_period = int(p.get('adx_period', 14))
        adx_threshold = float(p.get('adx_threshold', 20.0))
        time_exit_ct = int(p.get('time_exit_ct', 870))           # 14:30 CT = 14*60 + 30
        max_trades_daily = int(p.get('max_trades_daily', 1))
        risk_pct = float(p.get('risk_pct', 0.01))
        point_val = float(p.get('point_val', 1.0))
        bar_minutes = int(p.get('bar_minutes', 15))
        lot_step = float(p.get('lot_step', 0.01))

        # 1800 15-minute bars (~19.5 full CME sessions) guarantees >= 15 completed daily sessions + ADX warmup
        bars_per_session = max(60, (23 * 60) // max(1, bar_minutes))
        required_lookback = max(1800, ((atr_lookback_sessions + 3) * bars_per_session) + (adx_period * 5))

        # Param vector layout: [0] atr_lookback_sessions, [1] atr_stop_mult,
        # [2] rr_ratio, [3] on_start_ct, [4] cash_open_ct, [5] or_end_ct,
        # [6] adx_period, [7] adx_threshold, [8] time_exit_ct,
        # [9] max_trades_daily, [10] risk_pct, [11] point_val,
        # [12] bar_minutes, [13] lot_step.
        param_vector = np.array([
            float(atr_lookback_sessions),
            atr_stop_mult,
            rr_ratio,
            float(on_start_ct),
            float(cash_open_ct),
            float(or_end_ct),
            float(adx_period),
            adx_threshold,
            float(time_exit_ct),
            float(max_trades_daily),
            risk_pct,
            point_val,
            float(bar_minutes),
            lot_step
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
        Numba-accelerated Overnight Bias Opening Range Breakout evaluation kernel.
        ohlc_window columns: 0: Open, 1: High, 2: Low, 3: Close (OHLC only,
        Section 3.9 — no volume column).
        minute_et: US Eastern time in minutes from midnight (0 to 1439).
                   Central Time (CT) = (minute_et - 60) % 1440.
        Returns: (new_state, target_units, exit_reason, stop_loss, take_profit).
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units, EXIT_NONE, 0.0, 0.0

        # Convert US Eastern Time (ET) clock to US Central Time (CT)
        minute_ct = minute_et - 60
        if minute_ct < 0:
            minute_ct += 1440

        atr_lookback_sessions = int(params[0])      # 15 daily sessions
        atr_stop_mult = params[1]                   # 0.30
        rr_ratio = params[2]                        # 3.0
        on_start_ct = int(params[3])                # 1380 (23:00 CT)
        cash_open_ct = int(params[4])               # 510  (08:30 CT)
        or_end_ct = int(params[5])                  # 525  (08:45 CT bar close)
        adx_period = int(params[6])                 # 14
        adx_threshold = params[7]                   # 20.0
        time_exit_ct = int(params[8])               # 870  (14:30 CT)
        max_trades_daily = int(params[9])           # 1
        risk_pct = params[10]                       # 0.01 (1.0%)
        point_val = params[11]                      # 1.0 ($/pt on US100.cash)
        bar_minutes = int(params[12]) if len(params) > 12 and params[12] > 0.0 else 15
        lot_step = float(params[13]) if len(params) > 13 and params[13] > 0.0 else 0.01

        # ----------------------------------------------------------------------
        # COLLISION-FREE 64-BIT INTEGER STATE PACKING SCHEMA:
        # position_state = (stored_day * 100_000_000)
        #                + (entry_minute_ct * 100)
        #                + (trades_today * 10)
        #                + state_code
        # entry_minute_ct: 0..1439 (CT minute of entry signal bar)
        # state_code:
        #   0 = Flat / Ready
        #   1 = Long Active
        #   2 = Short Active
        #   3 = Day-Blocked / Neutral Bias / Exited for Day
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        stored_day = position_state // 100_000_000
        rem = position_state % 100_000_000
        entry_minute_ct = rem // 100
        rem2 = rem % 100
        trades_today = rem2 // 10
        state_code = rem2 % 10

        # Session reset on calendar day boundary with forced liquidation of open positions
        if stored_day != today_code:
            stored_day = today_code
            trades_today = 0
            entry_minute_ct = 0
            if state_code == 1 or state_code == 2:
                state_code = 3
                # Overnight carry flattened at the day boundary: a time exit.
                return (stored_day * 100_000_000 + trades_today * 10 + state_code), 0.0, EXIT_TIME, 0.0, 0.0
            state_code = 0

        n_bars = ohlc_window.shape[0]
        bars_per_session = (23 * 60) // bar_minutes  # 92 15-minute bars per CME session
        min_required_bars = ((atr_lookback_sessions + 1) * bars_per_session) + 40
        if n_bars < min_required_bars:
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + trades_today * 10 + state_code), current_units, EXIT_NONE, 0.0, 0.0

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (STATIC ENTRY-LOCKED VOLATILITY TP / SL)
        # ----------------------------------------------------------------------
        if state_code == 1 or state_code == 2:
            # 1. Hard Intraday Time Exit at 14:30 CT (870) or overnight carryover guard
            if minute_ct >= time_exit_ct or minute_ct < cash_open_ct:
                return (stored_day * 100_000_000 + trades_today * 10 + 3), 0.0, EXIT_TIME, 0.0, 0.0

            # Locate signal bar index and fill bar Open price (bar t+1 Open)
            bars_since_signal = max(0, (minute_ct - entry_minute_ct) // bar_minutes)
            signal_idx = n_bars - 1 - bars_since_signal
            if signal_idx < 0:
                signal_idx = 0
            elif signal_idx >= n_bars:
                signal_idx = n_bars - 1

            fill_idx = signal_idx + 1 if (signal_idx + 1) < n_bars else signal_idx
            locked_entry_price = ohlc_window[fill_idx, 0] if fill_idx > signal_idx else ohlc_window[signal_idx, 3]
            if locked_entry_price <= 0.0 or np.isnan(locked_entry_price):
                locked_entry_price = ohlc_window[signal_idx, 3]

            # Reconstruct exact entry-day ATR_15_Daily anchored strictly prior to today's session
            bars_since_or_sig = max(0, (entry_minute_ct - or_end_ct) // bar_minutes)
            or_idx_sig = signal_idx - bars_since_or_sig
            bars_today_before_or = cash_open_ct // bar_minutes  # 34 bars (00:00 CT to 08:30 CT)
            hist_end_idx = max(0, or_idx_sig - bars_today_before_or)

            avail_sessions = hist_end_idx // bars_per_session
            eff_sessions = min(atr_lookback_sessions, avail_sessions - 1)
            atr_15_daily = locked_entry_price * 0.012
            if eff_sessions >= 1:
                tr_sum = 0.0
                for d in range(eff_sessions):
                    s_end = hist_end_idx - (d * bars_per_session)
                    s_start = s_end - bars_per_session
                    p_start = s_start - bars_per_session

                    d_high = ohlc_window[s_start, 1]
                    d_low = ohlc_window[s_start, 2]
                    for k in range(s_start + 1, s_end):
                        if ohlc_window[k, 1] > d_high:
                            d_high = ohlc_window[k, 1]
                        if ohlc_window[k, 2] < d_low:
                            d_low = ohlc_window[k, 2]

                    prev_close = ohlc_window[s_start - 1, 3] if s_start > p_start else ohlc_window[s_start, 0]
                    tr1 = d_high - d_low
                    tr2 = abs(d_high - prev_close)
                    tr3 = abs(d_low - prev_close)
                    tr_sum += max(tr1, max(tr2, tr3))

                atr_15_daily = tr_sum / float(eff_sessions)

            atr_15_daily = max(atr_15_daily, locked_entry_price * 0.001)
            stop_distance = atr_stop_mult * atr_15_daily
            target_distance = rr_ratio * stop_distance

            if state_code == 1:
                # Long Position: TP = Entry + 0.90*ATR, SL = Entry - 0.30*ATR
                static_tp = locked_entry_price + target_distance
                static_sl = locked_entry_price - stop_distance
                if close_price >= static_tp:
                    return (stored_day * 100_000_000 + trades_today * 10 + 3), 0.0, EXIT_TP, static_sl, static_tp
                if close_price <= static_sl:
                    return (stored_day * 100_000_000 + trades_today * 10 + 3), 0.0, EXIT_SL, static_sl, static_tp
            else:
                # Short Position: TP = Entry - 0.90*ATR, SL = Entry + 0.30*ATR
                static_tp = locked_entry_price - target_distance
                static_sl = locked_entry_price + stop_distance
                if close_price <= static_tp:
                    return (stored_day * 100_000_000 + trades_today * 10 + 3), 0.0, EXIT_TP, static_sl, static_tp
                if close_price >= static_sl:
                    return (stored_day * 100_000_000 + trades_today * 10 + 3), 0.0, EXIT_SL, static_sl, static_tp

            # Hold active position with entry_minute_ct locked
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + trades_today * 10 + state_code), current_units, EXIT_NONE, static_sl, static_tp

        # ----------------------------------------------------------------------
        # ENTRY EVALUATION GATE (08:45 CT <= minute_ct < 14:30 CT)
        # ----------------------------------------------------------------------
        if state_code != 0 or trades_today >= max_trades_daily or minute_ct < or_end_ct or minute_ct >= time_exit_ct:
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + trades_today * 10 + state_code), 0.0, EXIT_NONE, 0.0, 0.0

        # Locate the 08:30-08:45 CT Opening Range bar (right-labeled at or_end_ct = 525)
        bars_since_or = (minute_ct - or_end_ct) // bar_minutes
        or_bar_idx = n_bars - 1 - bars_since_or
        on_bars = ((1440 - on_start_ct) + cash_open_ct) // bar_minutes  # 38 bars (23:00 CT to 08:30 CT)

        if or_bar_idx < on_bars:
            return (stored_day * 100_000_000 + state_code), 0.0, EXIT_NONE, 0.0, 0.0

        # 1. Overnight Range Calculation (23:00 CT prior day to 08:30 CT current day)
        on_start_idx = or_bar_idx - on_bars
        on_high = ohlc_window[on_start_idx, 1]
        on_low = ohlc_window[on_start_idx, 2]
        for k in range(on_start_idx + 1, or_bar_idx):
            if ohlc_window[k, 1] > on_high:
                on_high = ohlc_window[k, 1]
            if ohlc_window[k, 2] < on_low:
                on_low = ohlc_window[k, 2]

        on_range = on_high - on_low
        if on_range <= 0.0:
            return (stored_day * 100_000_000 + 3), 0.0, EXIT_NONE, 0.0, 0.0

        # 2. Directional Tri-Section Bias Gate evaluated at 08:30 CT Cash Open
        cash_open_price = ohlc_window[or_bar_idx, 0]
        upper_third = on_low + ((2.0 / 3.0) * on_range)
        lower_third = on_low + ((1.0 / 3.0) * on_range)

        bias = 0
        if cash_open_price >= upper_third:
            bias = 1   # Exclusive LONG bias
        elif cash_open_price <= lower_third:
            bias = -1  # Exclusive SHORT bias
        else:
            # Middle 33.3% neutral zone: suppress all trades for the session
            return (stored_day * 100_000_000 + 3), 0.0, EXIT_NONE, 0.0, 0.0

        # 3. Opening Range Breakout Trigger (08:30-08:45 CT High / Low)
        or_high = ohlc_window[or_bar_idx, 1]
        or_low = ohlc_window[or_bar_idx, 2]

        breakout_triggered = False
        if bias == 1 and close_price > or_high:
            breakout_triggered = True
        elif bias == -1 and close_price < or_low:
            breakout_triggered = True

        if not breakout_triggered:
            return (stored_day * 100_000_000 + 0), 0.0, EXIT_NONE, 0.0, 0.0

        # 4. Wilder's 14-Period ADX Confirmation Gate (ADX_t > 20.0 on 15m bars)
        adx_win_bars = max((adx_period * 5), (adx_period * 2) + 2)
        adx_start = max(1, n_bars - adx_win_bars)
        if (n_bars - adx_start) < (adx_period * 2):
            return (stored_day * 100_000_000 + 0), 0.0, EXIT_NONE, 0.0, 0.0

        sm_tr = 0.0
        sm_pdm = 0.0
        sm_mdm = 0.0

        for k in range(adx_start, adx_start + adx_period):
            up_m = ohlc_window[k, 1] - ohlc_window[k - 1, 1]
            dn_m = ohlc_window[k - 1, 2] - ohlc_window[k, 2]
            pdm = up_m if (up_m > dn_m and up_m > 0.0) else 0.0
            mdm = dn_m if (dn_m > up_m and dn_m > 0.0) else 0.0

            tr1 = ohlc_window[k, 1] - ohlc_window[k, 2]
            tr2 = abs(ohlc_window[k, 1] - ohlc_window[k - 1, 3])
            tr3 = abs(ohlc_window[k, 2] - ohlc_window[k - 1, 3])
            tr = max(tr1, max(tr2, tr3))

            sm_tr += tr
            sm_pdm += pdm
            sm_mdm += mdm

        dx_sum = 0.0
        dx_count = 0
        adx_curr = 0.0
        inv_n = 1.0 / float(adx_period)

        if sm_tr > 0.0:
            pdi = 100.0 * (sm_pdm / sm_tr)
            mdi = 100.0 * (sm_mdm / sm_tr)
            di_sum = pdi + mdi
            dx0 = (100.0 * abs(pdi - mdi) / di_sum) if di_sum > 0.0 else 0.0
        else:
            dx0 = 0.0
        dx_sum += dx0
        dx_count = 1

        for k in range(adx_start + adx_period, n_bars):
            up_m = ohlc_window[k, 1] - ohlc_window[k - 1, 1]
            dn_m = ohlc_window[k - 1, 2] - ohlc_window[k, 2]
            pdm = up_m if (up_m > dn_m and up_m > 0.0) else 0.0
            mdm = dn_m if (dn_m > up_m and dn_m > 0.0) else 0.0

            tr1 = ohlc_window[k, 1] - ohlc_window[k, 2]
            tr2 = abs(ohlc_window[k, 1] - ohlc_window[k - 1, 3])
            tr3 = abs(ohlc_window[k, 2] - ohlc_window[k - 1, 3])
            tr = max(tr1, max(tr2, tr3))

            sm_tr = sm_tr - (sm_tr * inv_n) + tr
            sm_pdm = sm_pdm - (sm_pdm * inv_n) + pdm
            sm_mdm = sm_mdm - (sm_mdm * inv_n) + mdm

            if sm_tr > 0.0:
                pdi = 100.0 * (sm_pdm / sm_tr)
                mdi = 100.0 * (sm_mdm / sm_tr)
                di_sum = pdi + mdi
                dx = (100.0 * abs(pdi - mdi) / di_sum) if di_sum > 0.0 else 0.0
            else:
                dx = 0.0

            if dx_count < adx_period:
                dx_sum += dx
                dx_count += 1
                if dx_count == adx_period:
                    adx_curr = dx_sum * inv_n
            else:
                adx_curr = ((adx_curr * float(adx_period - 1)) + dx) * inv_n

        if adx_curr <= adx_threshold:
            return (stored_day * 100_000_000 + 0), 0.0, EXIT_NONE, 0.0, 0.0

        # 5. Compute ATR_15_Daily across prior 15 completed daily sessions
        bars_today_before_or = cash_open_ct // bar_minutes
        hist_end_idx = max(0, or_bar_idx - bars_today_before_or)
        avail_sessions = hist_end_idx // bars_per_session
        eff_sessions = min(atr_lookback_sessions, avail_sessions - 1)

        atr_15_daily = close_price * 0.012
        if eff_sessions >= 1:
            tr_sum = 0.0
            for d in range(eff_sessions):
                s_end = hist_end_idx - (d * bars_per_session)
                s_start = s_end - bars_per_session
                p_start = s_start - bars_per_session

                d_high = ohlc_window[s_start, 1]
                d_low = ohlc_window[s_start, 2]
                for k in range(s_start + 1, s_end):
                    if ohlc_window[k, 1] > d_high:
                        d_high = ohlc_window[k, 1]
                    if ohlc_window[k, 2] < d_low:
                        d_low = ohlc_window[k, 2]

                prev_close = ohlc_window[s_start - 1, 3] if s_start > p_start else ohlc_window[s_start, 0]
                tr1 = d_high - d_low
                tr2 = abs(d_high - prev_close)
                tr3 = abs(d_low - prev_close)
                tr_sum += max(tr1, max(tr2, tr3))

            atr_15_daily = tr_sum / float(eff_sessions)

        atr_15_daily = max(atr_15_daily, close_price * 0.001)

        # 6. Fixed Percentage Equity Risk Position Sizing (lot step from the
        # instrument registry, Section 3.10 — not a hardcoded 0.01).
        stop_distance = max(close_price * 0.001, atr_stop_mult * atr_15_daily)
        dollar_risk = stop_distance * point_val
        target_dollar_risk = allocated_equity * risk_pct
        raw_u = (target_dollar_risk / dollar_risk) if dollar_risk > 0.0 else lot_step
        target_u = math.floor(raw_u / lot_step) * lot_step
        if target_u < lot_step:
            target_u = lot_step

        if allocated_equity > 0.0:
            max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
            if target_u > max_cap_units:
                target_u = max_cap_units
        else:
            target_u = 0.0

        if target_u < lot_step:
            return (stored_day * 100_000_000 + 0), 0.0, EXIT_NONE, 0.0, 0.0

        # Levels set at entry (Section 3.5). The management section locks the
        # same distances from the fill-bar open; the entry bar close is used
        # here, so the stored levels can differ from the locked ones by the
        # one-bar open/close gap. The label always comes from the exit reason.
        target_distance = rr_ratio * stop_distance
        if bias == 1:
            entry_sl = close_price - stop_distance
            entry_tp = close_price + target_distance
        else:
            entry_sl = close_price + stop_distance
            entry_tp = close_price - target_distance

        trades_today += 1
        active_code = 1 if bias == 1 else 2
        signed_units = target_u if bias == 1 else -target_u
        new_state = (stored_day * 100_000_000
                     + minute_ct * 100
                     + trades_today * 10
                     + active_code)
        return new_state, signed_units, EXIT_NONE, entry_sl, entry_tp

    # --------------------------------------------------------------------------
    # 5. STATE SYNCHRONIZATION HOOKS (MT5 RECOVERY)
    # --------------------------------------------------------------------------
    def sync_position_state(self, position_state: Any):
        if isinstance(position_state, (int, np.integer)):
            self.position_state = int(position_state)
        else:
            self.position_state = 0
        s_code = self.position_state % 10
        if s_code not in (1, 2):
            self.current_units = 0.0

    def reset_state(self):
        self.position_state = 0
        self.current_units = 0.0
        self.bar_buffer.clear()

    # --------------------------------------------------------------------------
    # 6. DEDICATED PYTHON HELPER METHODS
    # --------------------------------------------------------------------------
    def _check_entry_condition(self, close_price: float, cash_open: float, on_low: float,
                               on_high: float, or_low: float, or_high: float,
                               adx_curr: float, minute_ct: int, trades_today: int) -> int:
        if trades_today >= self.max_trades_daily or minute_ct < self.or_end_ct or minute_ct >= self.time_exit_ct:
            return 0
        on_range = on_high - on_low
        if on_range <= 0.0 or adx_curr <= self.adx_threshold:
            return 0
        if cash_open >= (on_low + (2.0 / 3.0) * on_range) and close_price > or_high:
            return 1
        if cash_open <= (on_low + (1.0 / 3.0) * on_range) and close_price < or_low:
            return -1
        return 0

    def _check_exit_condition(self, close_price: float, entry_price: float, atr_15_daily: float,
                              is_long: bool, minute_ct: int) -> bool:
        if minute_ct >= self.time_exit_ct or minute_ct < self.cash_open_ct:
            return True
        stop_dist = self.atr_stop_mult * atr_15_daily
        target_dist = self.rr_ratio * stop_dist
        if is_long:
            return (close_price >= entry_price + target_dist) or (close_price <= entry_price - stop_dist)
        return (close_price <= entry_price - target_dist) or (close_price >= entry_price + stop_dist)

    def _calculate_position_size(self, allocated_equity: float, atr_15_daily: float) -> float:
        if allocated_equity <= 0.0 or atr_15_daily <= 0.0:
            return 0.0
        stop_dist = max(0.0001, self.atr_stop_mult * atr_15_daily)
        dollar_risk = stop_dist * self.point_val
        target_risk = allocated_equity * self.risk_pct
        raw_u = (target_risk / dollar_risk) if dollar_risk > 0.0 else self.lot_step
        return float(max(self.lot_step, math.floor(raw_u / self.lot_step) * self.lot_step))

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

        bars_per_session = (23 * 60) // max(1, self.bar_minutes)
        if len(self.bar_buffer) < ((self.atr_lookback_sessions + 1) * bars_per_session) + 40:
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
        return {"target_units": self.current_units,
                "stop_loss": float(stop_loss) if stop_loss > 0.0 else None,
                "take_profit": float(take_profit) if take_profit > 0.0 else None,
                "exit_reason": EXIT_REASON_NAMES.get(exit_reason)}

    # --------------------------------------------------------------------------
    # 8. DEFAULT PARAMETERS TEMPLATE
    # --------------------------------------------------------------------------
    # DEFAULT_PARAMS = {
    #     'atr_lookback_sessions': 15,
    #     'atr_stop_mult': 0.30,
    #     'rr_ratio': 3.0,
    #     'on_start_ct': 1380,
    #     'cash_open_ct': 510,
    #     'or_end_ct': 525,
    #     'adx_period': 14,
    #     'adx_threshold': 20.0,
    #     'time_exit_ct': 870,
    #     'max_trades_daily': 1,
    #     'risk_pct': 0.01,
    #     'point_val': 1.0,
    #     'bar_minutes': 15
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
_vault_break_eval = Vault_Break.evaluate_jit
_vwap_pullback_adx_eval = VWAP_Pullback_ADX.evaluate_jit
_overnight_bias_orb_eval = Overnight_Bias_ORB.evaluate_jit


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
    strat_type 2 (VWAP_Pullback_ADX) never trades via the JIT: it needs volume
    as a signal, so it is rejected as a baseline (Sections 3.9 and 3.12).
    """
    if strat_type == 1:
        return _vault_break_eval(
            close_price, ohlc_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    elif strat_type == 2:
        return position_state, current_units, EXIT_NONE, 0.0, 0.0
    elif strat_type == 3:
        return _overnight_bias_orb_eval(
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
# fundamentals as a signal (e.g. VWAP_Pullback_ADX) and a strategy that opens
# a position without returning real SL / TP levels. It does NOT write to the
# Trial Ledger — Stage 1 intake owns ledger registration.


class BaselineRegistrationError(ValueError):
    """Raised when a strategy class cannot be registered as a baseline."""


def _instruments_registry_path():
    """instruments.json next to this module (repo root when run from the repo)."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "instruments.json")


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
    day_id % 10000. state_code 1 is the active-long code for Vault_Break and
    Overnight_Bias_ORB."""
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
Vault_Break = Vault_Break
VWAP_Pullback_ADX = VWAP_Pullback_ADX
Overnight_Bias_ORB = Overnight_Bias_ORB

ACTIVE_STRATEGY = Vault_Break
DEFAULT_PARAMS = {
         'noise_mult': 0.30,
         'tp_atr_mult': 1.20,
         'sl_atr_mult': 2.00,
         'atr_period': 30,
         'risk_pct': 0.01,
         'point_val': 1.0,
         'max_trades_daily': 3,
         'bar_minutes': 30
     }