"""
Module E: Strategy Definition - Universal Operational Alpha Blueprint (V4.3 Production Core)
File Name: strategy.py
Role: Decoupled Multi-Asset Signal Generation, 2D OHLCV Matrix Ingestion,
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
4. CLASS-ENCAPSULATED JIT NUMERICAL KERNEL (evaluate_jit @njit with 2D OHLCV)
5. STATE SYNCHRONIZATION HOOKS (sync_position_state, reset_state)
6. DEDICATED PYTHON HELPER METHODS (_check_entry, _check_exit, _calculate_position_size)
7. MASTER SIGNAL GENERATOR & ORCHESTRATOR (generate_signal with deque buffering)
8. DEFAULT PARAMETERS TEMPLATE (DEFAULT_PARAMS dict)
================================================================================
"""

import math
import sys
from typing import Dict, List, Tuple, Any, Optional
from collections import deque
import numpy as np
import pandas as pd
from numba import njit
from core_interfaces import Strategy, PortfolioStrategy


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
                 bar_minutes: int = 30):
        self.noise_mult = float(noise_mult)
        self.tp_atr_mult = float(tp_atr_mult)
        self.sl_atr_mult = float(sl_atr_mult)
        self.atr_period = int(atr_period)
        self.risk_pct = float(risk_pct)
        self.point_val = float(point_val)
        self.max_trades_daily = int(max_trades_daily)
        self.bar_minutes = int(bar_minutes)

        self.lookback, self.param_vector = self.pack_params({
            'noise_mult': self.noise_mult,
            'tp_atr_mult': self.tp_atr_mult,
            'sl_atr_mult': self.sl_atr_mult,
            'atr_period': self.atr_period,
            'risk_pct': self.risk_pct,
            'point_val': self.point_val,
            'max_trades_daily': self.max_trades_daily,
            'bar_minutes': self.bar_minutes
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

        # Ensure enough bars to retain full intraday session + ATR warmup window
        required_lookback = max(120, atr_period + 60)

        param_vector = np.array([
            noise_mult,
            tp_atr_mult,
            sl_atr_mult,
            float(atr_period),
            risk_pct,
            point_val,
            float(max_trades_daily),
            float(bar_minutes)
        ], dtype=np.float64)

        return required_lookback, param_vector

    # --------------------------------------------------------------------------
    # 4. CLASS-ENCAPSULATED JIT NUMERICAL KERNEL (BARE-METAL C-EXECUTION)
    # --------------------------------------------------------------------------
    @staticmethod
    @njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
    def evaluate_jit(close_price: float,
                     ohlcv_window: np.ndarray,
                     position_state: int,
                     current_units: float,
                     allocated_equity: float,
                     params: np.ndarray,
                     minute_et: int,
                     curr_day_id: int) -> Tuple[int, float]:
        """
        Numba-accelerated Universal ATR-Normalized Vault Break evaluation kernel
        with static entry-bar TP and SL locking.
        ohlcv_window columns: 0: Open, 1: High, 2: Low, 3: Close, 4: Volume
        minute_et: US Eastern time in minutes from midnight (0 to 1439).
                   Central Time (CT) = (minute_et - 60) % 1440.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units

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
                return new_state, 0.0
            state_code = 0

        n_bars = ohlcv_window.shape[0]
        if n_bars < max(30, atr_period + 2):
            new_state = (stored_day * 100_000_000
                         + entry_minute_ct * 100
                         + trades_today * 10
                         + state_code)
            return new_state, current_units

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (STATIC ENTRY-LOCKED TP / SL EXIT GATES)
        # ----------------------------------------------------------------------
        if state_code == 1:
            # 1. Hard Time-Stop Flatten at or after 14:00 CT (840 minutes CT) or pre-market (< 30m)
            if minute_ct >= 840 or minute_ct < 30:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0

            # Locate exact entry bar index inside ohlcv_window to lock static TP & SL
            bars_since_entry = max(0, (minute_ct - entry_minute_ct) // bar_minutes)
            entry_idx = n_bars - 1 - bars_since_entry
            if entry_idx < 1:
                entry_idx = 1
            elif entry_idx >= n_bars:
                entry_idx = n_bars - 1

            locked_entry_price = ohlcv_window[entry_idx, 3]

            # Reconstruct exact entry-bar ATR over [entry_idx - atr_period + 1 .. entry_idx]
            atr_end = entry_idx + 1
            atr_start = max(1, atr_end - atr_period)
            atr_count = atr_end - atr_start
            atr_sum_entry = 0.0
            for k in range(atr_start, atr_end):
                tr1 = ohlcv_window[k, 1] - ohlcv_window[k, 2]
                tr2 = abs(ohlcv_window[k, 1] - ohlcv_window[k - 1, 3])
                tr3 = abs(ohlcv_window[k, 2] - ohlcv_window[k - 1, 3])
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
                return new_state, 0.0

            # 3. Static Stop Loss
            if close_price <= static_sl_price:
                new_state = (stored_day * 100_000_000
                             + trades_today * 10
                             + 2)
                return new_state, 0.0

            # Hold position with locked entry_minute_ct preserved
            new_state = (stored_day * 100_000_000
                         + entry_minute_ct * 100
                         + trades_today * 10
                         + 1)
            return new_state, current_units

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
                tr1 = ohlcv_window[k, 1] - ohlcv_window[k, 2]
                tr2 = abs(ohlcv_window[k, 1] - ohlcv_window[k - 1, 3])
                tr3 = abs(ohlcv_window[k, 2] - ohlcv_window[k - 1, 3])
                atr_sum += max(tr1, max(tr2, tr3))

            atr_val = atr_sum / float(atr_period) if atr_period > 0 else (close_price * 0.005)
            atr_val = max(atr_val, close_price * 0.0005)

            # A. Intraday Session Open & Continuous Session VWAP from 00:00 CT Anchor
            bars_today = minute_ct // bar_minutes
            vwap_start_idx = max(0, n_bars - 1 - bars_today)

            session_open = ohlcv_window[vwap_start_idx, 0]

            cum_pv = 0.0
            cum_vol = 0.0
            for k in range(vwap_start_idx, n_bars):
                typ_p = (ohlcv_window[k, 1] + ohlcv_window[k, 2] + ohlcv_window[k, 3]) / 3.0
                v = ohlcv_window[k, 4]
                if v <= 0.0 or np.isnan(v):
                    v = 1.0  # Equal weight fallback if tick volume unpopulated
                cum_pv += typ_p * v
                cum_vol += v

            session_vwap = (cum_pv / cum_vol) if cum_vol > 0.0 else close_price

            # B. Daily Volatility Proxy & Noise Threshold Gate
            daily_atr_proxy = atr_val * 4.50
            noise_up = session_open + (noise_mult * daily_atr_proxy)

            # Signal Trigger: Price Pierces Noise Gate AND Holds Above Intraday VWAP
            if (close_price > noise_up) and (close_price > session_vwap):
                stop_distance = max(close_price * 0.001, sl_atr_mult * atr_val)
                dollar_risk = stop_distance * point_val

                target_dollar_risk = allocated_equity * risk_pct
                raw_u = (target_dollar_risk / dollar_risk) if dollar_risk > 0.0 else 0.01
                target_u = math.floor(raw_u * 100.0) / 100.0
                if target_u < 0.01:
                    target_u = 0.01

                # Strictly cap size to available allocated equity purchasing power
                if allocated_equity > 0.0:
                    max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) * 100.0) / 100.0
                    if target_u > max_cap_units:
                        target_u = max_cap_units
                else:
                    target_u = 0.0

                if target_u < 0.01:
                    new_state = (stored_day * 100_000_000
                                 + entry_minute_ct * 100
                                 + trades_today * 10
                                 + state_code)
                    return new_state, 0.0

                trades_today += 1
                new_state = (stored_day * 100_000_000
                             + minute_ct * 100
                             + trades_today * 10
                             + 1)
                return new_state, target_u

        new_state = (stored_day * 100_000_000
                     + entry_minute_ct * 100
                     + trades_today * 10
                     + state_code)
        return new_state, 0.0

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
        raw_u = (target_risk_dollars / stop_dollar_dist) if stop_dollar_dist > 0.0 else 0.01
        return float(max(0.01, math.floor(raw_u * 100.0) / 100.0))

    # --------------------------------------------------------------------------
    # 7. MASTER SIGNAL GENERATOR & ORCHESTRATOR
    # --------------------------------------------------------------------------
    def generate_signal(self, current_bar: Dict[str, Any], allocated_equity: float) -> Dict[str, Any]:
        close_p = current_bar.get('close')
        if close_p is None or close_p <= 0.0 or np.isnan(close_p):
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None}

        open_p = current_bar.get('open', close_p)
        high_p = current_bar.get('high', close_p)
        low_p = current_bar.get('low', close_p)
        volume = current_bar.get('volume', 0.0)

        self.bar_buffer.append([float(open_p), float(high_p), float(low_p), float(close_p), float(volume)])

        if len(self.bar_buffer) < max(30, self.atr_period + 2):
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None}

        ts = current_bar.get('timestamp')
        dt = pd.to_datetime(ts)
        dt_et = dt.tz_localize('UTC').tz_convert('America/New_York') if dt.tz is None else dt.tz_convert('America/New_York')

        minute_et = dt_et.hour * 60 + dt_et.minute
        day_id = dt_et.year * 10000 + dt_et.month * 100 + dt_et.day

        ohlcv_arr = np.array(list(self.bar_buffer), dtype=np.float64)

        new_state, target_u = self.evaluate_jit(
            close_price=float(close_p),
            ohlcv_window=ohlcv_arr,
            position_state=self.position_state,
            current_units=self.current_units,
            allocated_equity=float(allocated_equity),
            params=self.param_vector,
            minute_et=minute_et,
            curr_day_id=day_id
        )

        self.position_state = new_state
        self.current_units = target_u
        return {"target_units": self.current_units, "stop_loss": None, "take_profit": None}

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
                 point_val: float = 1.0):
        self.or_start_ct = int(or_start_ct)
        self.or_end_ct = int(or_end_ct)
        self.adx_period = int(adx_period)
        self.adx_threshold = float(adx_threshold)
        self.tp_lookback = int(tp_lookback)
        self.sl_lookback = int(sl_lookback)
        self.time_exit_ct = int(time_exit_ct)
        self.risk_pct = float(risk_pct)
        self.min_stop_clamp_pts = float(min_stop_clamp_pts)
        self.point_val = float(point_val)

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
            'point_val': self.point_val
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

        # 520 1-minute bars covers full 450-minute cash session (08:30-16:00 CT) + 70 bars for Wilder ADX warmup
        required_lookback = max(520, (time_exit_ct - or_start_ct) + (adx_period * 5) + sl_lookback)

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
            point_val
        ], dtype=np.float64)

        return required_lookback, param_vector

    # --------------------------------------------------------------------------
    # 4. CLASS-ENCAPSULATED JIT NUMERICAL KERNEL (BARE-METAL C-EXECUTION)
    # --------------------------------------------------------------------------
    @staticmethod
    @njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
    def evaluate_jit(close_price: float,
                     ohlcv_window: np.ndarray,
                     position_state: int,
                     current_units: float,
                     allocated_equity: float,
                     params: np.ndarray,
                     minute_et: int,
                     curr_day_id: int) -> Tuple[int, float]:
        """
        Numba-accelerated VWAP Pullback with Wilder ADX(14) Exhaustion Gate.
        ohlcv_window columns: 0: Open, 1: High, 2: Low, 3: Close, 4: Volume
        minute_et: US Eastern time in minutes from midnight (0 to 1439).
                   Central Time (CT) = (minute_et - 60) % 1440.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units

        # Convert US Eastern Time (ET) clock to US Central Time (CT)
        minute_ct = minute_et - 60
        if minute_ct < 0:
            minute_ct += 1440

        or_start_ct = int(params[0])          # 510 (08:30 CT)
        or_end_ct = int(params[1])            # 540 (09:00 CT)
        adx_period = int(params[2])           # 14
        adx_threshold = params[3]             # 20.0
        tp_lookback = int(params[4])          # 5
        sl_lookback = int(params[5])          # 20
        time_exit_ct = int(params[6])         # 955 (15:55 CT)
        risk_pct = params[7]                  # 0.01 (1.0%)
        min_stop_clamp_pts = params[8]        # 10.0 pts
        point_val = params[9]                 # 1.0 ($/pt on US100.cash)

        # ----------------------------------------------------------------------
        # COLLISION-FREE 64-BIT INTEGER STATE PACKING SCHEMA:
        # position_state = (stored_day * 100_000_000)
        #                + (entry_minute_ct * 100)
        #                + state_code
        # entry_minute_ct: 0..1439 (CT minute when entry signal fired)
        # state_code:
        #   0 = Unarmed (pre-09:00 CT or awaiting Close > OR_High)
        #   1 = Strategy Armed (Close > OR_High confirmed; awaiting Low <= VWAP)
        #   2 = Day-Blocked / EOD Flattened / Illiquidity Halted
        #   3 = Pullback Touched VWAP (Low <= VWAP confirmed; awaiting Close > VWAP & ADX Gate)
        #   4 = Long Active (Monitoring Static 5-Bar High TP, Static 20-Bar Low SL, 15:55 CT Exit)
        # ----------------------------------------------------------------------
        today_code = curr_day_id % 10000
        stored_day = position_state // 100_000_000
        rem = position_state % 100_000_000
        entry_minute_ct = rem // 100
        state_code = rem % 10

        # Daily session reset on calendar day boundary
        if stored_day != today_code:
            stored_day = today_code
            entry_minute_ct = 0
            if state_code == 4:
                state_code = 2
                return (stored_day * 100_000_000 + state_code), 0.0
            state_code = 0

        n_bars = ohlcv_window.shape[0]
        min_required_bars = max((adx_period * 2) + 2, sl_lookback + 2)
        if n_bars < min_required_bars:
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + state_code), current_units

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (STATIC 5-BAR HIGH TP & 20-BAR LOW SL)
        # ----------------------------------------------------------------------
        if state_code == 4:
            # 1. End-of-Day Hard Time Exit at 15:55 CT (or overnight carryover guard)
            if minute_ct >= time_exit_ct or minute_ct < or_start_ct:
                return (stored_day * 100_000_000 + 2), 0.0

            # Locate exact entry signal bar inside ohlcv_window
            bars_since_entry = max(0, minute_ct - entry_minute_ct)
            entry_idx = n_bars - 1 - bars_since_entry
            if entry_idx < 0:
                entry_idx = 0
            elif entry_idx >= n_bars:
                entry_idx = n_bars - 1

            # Static Take Profit: max(High_{entry-4 .. entry})
            tp_start = max(0, entry_idx - tp_lookback + 1)
            static_tp_price = ohlcv_window[tp_start, 1]
            for k in range(tp_start + 1, entry_idx + 1):
                if ohlcv_window[k, 1] > static_tp_price:
                    static_tp_price = ohlcv_window[k, 1]

            # Static Stop Loss: min(Low_{entry-19 .. entry})
            sl_start = max(0, entry_idx - sl_lookback + 1)
            static_sl_price = ohlcv_window[sl_start, 2]
            for k in range(sl_start + 1, entry_idx + 1):
                if ohlcv_window[k, 2] < static_sl_price:
                    static_sl_price = ohlcv_window[k, 2]

            # 2. Static Stop Loss Hit Check
            if close_price <= static_sl_price:
                # Return to State 1 (Strategy remains armed for session; requires fresh pullback touch)
                return (stored_day * 100_000_000 + 1), 0.0

            # 3. Static Take Profit Hit Check
            if close_price >= static_tp_price:
                # Return to State 1 (Strategy remains armed for session; requires fresh pullback touch)
                return (stored_day * 100_000_000 + 1), 0.0

            # Hold open long position with entry_minute_ct locked
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + 4), current_units

        # ----------------------------------------------------------------------
        # SESSION GATE & OPENING RANGE / VWAP CONSTRUCTION
        # ----------------------------------------------------------------------
        if state_code == 2 or minute_ct < or_end_ct or minute_ct >= time_exit_ct:
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + state_code), 0.0

        # Locate 08:30 CT session open bar and 09:00 CT opening range end bar in ohlcv_window
        mins_since_cash_open = minute_ct - or_start_ct
        session_start_idx = n_bars - 1 - mins_since_cash_open
        or_bar_count = or_end_ct - or_start_ct
        or_end_idx = session_start_idx + or_bar_count

        if session_start_idx < 0 or or_end_idx > n_bars:
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + state_code), 0.0

        # Opening Range High (08:30 <= t < 09:00 CT)
        or_high = ohlcv_window[session_start_idx, 1]
        for k in range(session_start_idx + 1, or_end_idx):
            if ohlcv_window[k, 1] > or_high:
                or_high = ohlcv_window[k, 1]

        # Continuous Intraday Session VWAP from 08:30 CT to current bar
        cum_pv = 0.0
        cum_vol = 0.0
        for k in range(session_start_idx, n_bars):
            typ_p = (ohlcv_window[k, 1] + ohlcv_window[k, 2] + ohlcv_window[k, 3]) / 3.0
            v = ohlcv_window[k, 4]
            if v <= 0.0 or np.isnan(v):
                v = 1.0
            cum_pv += typ_p * v
            cum_vol += v

        session_vwap = (cum_pv / cum_vol) if cum_vol > 0.0 else close_price

        # ----------------------------------------------------------------------
        # SEQUENTIAL STATE TRANSITIONS (GATES 1, 2, AND 3)
        # ----------------------------------------------------------------------
        low_price = ohlcv_window[n_bars - 1, 2]

        # Gate 1: Arm strategy on first 1-minute close strictly above Opening Range High
        if state_code == 0:
            if close_price > or_high:
                state_code = 1
            else:
                return (stored_day * 100_000_000 + 0), 0.0

        # Gate 2: While armed, detect pullback touch/breach of session VWAP
        if state_code == 1:
            if low_price <= session_vwap:
                state_code = 3
            else:
                return (stored_day * 100_000_000 + 1), 0.0

        # Gate 3: Re-acceptance close strictly above session VWAP
        if state_code == 3:
            if close_price <= session_vwap:
                # Remain in State 3 until price re-accepts above VWAP
                return (stored_day * 100_000_000 + 3), 0.0

            # ------------------------------------------------------------------
            # GATE 4: WILDER'S 14-PERIOD ADX MOMENTUM EXHAUSTION FILTER
            # Requires ADX_t > adx_threshold (20.0) AND ADX_t <= ADX_{t-1}
            # ------------------------------------------------------------------
            sm_tr = 0.0
            sm_pdm = 0.0
            sm_mdm = 0.0

            # Initial 14-period Wilder seed (bars 1 .. adx_period)
            for k in range(1, adx_period + 1):
                up_m = ohlcv_window[k, 1] - ohlcv_window[k - 1, 1]
                dn_m = ohlcv_window[k - 1, 2] - ohlcv_window[k, 2]
                pdm = up_m if (up_m > dn_m and up_m > 0.0) else 0.0
                mdm = dn_m if (dn_m > up_m and dn_m > 0.0) else 0.0

                tr1 = ohlcv_window[k, 1] - ohlcv_window[k, 2]
                tr2 = abs(ohlcv_window[k, 1] - ohlcv_window[k - 1, 3])
                tr3 = abs(ohlcv_window[k, 2] - ohlcv_window[k - 1, 3])
                tr = max(tr1, max(tr2, tr3))

                sm_tr += tr
                sm_pdm += pdm
                sm_mdm += mdm

            dx_sum = 0.0
            dx_count = 0
            adx_curr = 0.0
            adx_prev = 0.0
            inv_n = 1.0 / float(adx_period)

            # Seed first DX at k = adx_period
            if sm_tr > 0.0:
                pdi = 100.0 * (sm_pdm / sm_tr)
                mdi = 100.0 * (sm_mdm / sm_tr)
                di_sum = pdi + mdi
                dx0 = (100.0 * abs(pdi - mdi) / di_sum) if di_sum > 0.0 else 0.0
            else:
                dx0 = 0.0
            dx_sum += dx0
            dx_count = 1

            for k in range(adx_period + 1, n_bars):
                up_m = ohlcv_window[k, 1] - ohlcv_window[k - 1, 1]
                dn_m = ohlcv_window[k - 1, 2] - ohlcv_window[k, 2]
                pdm = up_m if (up_m > dn_m and up_m > 0.0) else 0.0
                mdm = dn_m if (dn_m > up_m and dn_m > 0.0) else 0.0

                tr1 = ohlcv_window[k, 1] - ohlcv_window[k, 2]
                tr2 = abs(ohlcv_window[k, 1] - ohlcv_window[k - 1, 3])
                tr3 = abs(ohlcv_window[k, 2] - ohlcv_window[k - 1, 3])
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
                        adx_prev = adx_curr
                else:
                    adx_prev = adx_curr
                    adx_curr = ((adx_prev * float(adx_period - 1)) + dx) * inv_n

            # Evaluate ADX Gate: ADX_t > 20.0 AND ADX_t <= ADX_{t-1}
            if (adx_curr > adx_threshold) and (adx_curr <= adx_prev):
                # Compute 20-bar structural low for fractional risk stop distance
                sl_start_now = max(0, n_bars - sl_lookback)
                sl_price_now = ohlcv_window[sl_start_now, 2]
                for k in range(sl_start_now + 1, n_bars):
                    if ohlcv_window[k, 2] < sl_price_now:
                        sl_price_now = ohlcv_window[k, 2]

                raw_stop_pts = close_price - sl_price_now
                effective_stop_pts = max(min_stop_clamp_pts, raw_stop_pts)
                dollar_risk_per_unit = effective_stop_pts * point_val

                target_dollar_risk = allocated_equity * risk_pct
                raw_u = (target_dollar_risk / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.01
                target_u = math.floor(raw_u * 100.0) / 100.0
                if target_u < 0.01:
                    target_u = 0.01

                # Cap position size strictly to available allocated equity purchasing power
                if allocated_equity > 0.0:
                    max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) * 100.0) / 100.0
                    if target_u > max_cap_units:
                        target_u = max_cap_units
                else:
                    target_u = 0.0

                if target_u < 0.01:
                    return (stored_day * 100_000_000 + 3), 0.0

                # Lock entry_minute_ct and transition to State 4 (Long Active)
                new_state = (stored_day * 100_000_000
                             + minute_ct * 100
                             + 4)
                return new_state, target_u

            # Remain in State 3 (Pending ADX Exhaustion Gate) while maintaining Close > VWAP
            return (stored_day * 100_000_000 + 3), 0.0

        return (stored_day * 100_000_000 + entry_minute_ct * 100 + state_code), 0.0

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
        raw_u = (target_risk / dollar_risk) if dollar_risk > 0.0 else 0.01
        return float(max(0.01, math.floor(raw_u * 100.0) / 100.0))

    # --------------------------------------------------------------------------
    # 7. MASTER SIGNAL GENERATOR & ORCHESTRATOR
    # --------------------------------------------------------------------------
    def generate_signal(self, current_bar: Dict[str, Any], allocated_equity: float) -> Dict[str, Any]:
        close_p = current_bar.get('close')
        if close_p is None or close_p <= 0.0 or np.isnan(close_p):
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None}

        open_p = current_bar.get('open', close_p)
        high_p = current_bar.get('high', close_p)
        low_p = current_bar.get('low', close_p)
        volume = current_bar.get('volume', 0.0)

        self.bar_buffer.append([float(open_p), float(high_p), float(low_p), float(close_p), float(volume)])

        if len(self.bar_buffer) < max((self.adx_period * 2) + 2, self.sl_lookback + 2):
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None}

        ts = current_bar.get('timestamp')
        dt = pd.to_datetime(ts)
        dt_et = dt.tz_localize('UTC').tz_convert('America/New_York') if dt.tz is None else dt.tz_convert('America/New_York')

        minute_et = dt_et.hour * 60 + dt_et.minute
        day_id = dt_et.year * 10000 + dt_et.month * 100 + dt_et.day

        ohlcv_arr = np.array(list(self.bar_buffer), dtype=np.float64)

        new_state, target_u = self.evaluate_jit(
            close_price=float(close_p),
            ohlcv_window=ohlcv_arr,
            position_state=self.position_state,
            current_units=self.current_units,
            allocated_equity=float(allocated_equity),
            params=self.param_vector,
            minute_et=minute_et,
            curr_day_id=day_id
        )

        self.position_state = new_state
        self.current_units = target_u
        return {"target_units": self.current_units, "stop_loss": None, "take_profit": None}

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
                 bar_minutes: int = 15):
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
        self.point_val = float(point_val)
        self.bar_minutes = int(bar_minutes)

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
            'bar_minutes': self.bar_minutes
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

        # 1800 15-minute bars (~19.5 full CME sessions) guarantees >= 15 completed daily sessions + ADX warmup
        bars_per_session = max(60, (23 * 60) // max(1, bar_minutes))
        required_lookback = max(1800, ((atr_lookback_sessions + 3) * bars_per_session) + (adx_period * 5))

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
            float(bar_minutes)
        ], dtype=np.float64)

        return required_lookback, param_vector

    # --------------------------------------------------------------------------
    # 4. CLASS-ENCAPSULATED JIT NUMERICAL KERNEL (BARE-METAL C-EXECUTION)
    # --------------------------------------------------------------------------
    @staticmethod
    @njit(nogil=True, fastmath={'reassoc', 'arcp', 'contract', 'afn'})
    def evaluate_jit(close_price: float,
                     ohlcv_window: np.ndarray,
                     position_state: int,
                     current_units: float,
                     allocated_equity: float,
                     params: np.ndarray,
                     minute_et: int,
                     curr_day_id: int) -> Tuple[int, float]:
        """
        Numba-accelerated Overnight Bias Opening Range Breakout evaluation kernel.
        ohlcv_window columns: 0: Open, 1: High, 2: Low, 3: Close, 4: Volume
        minute_et: US Eastern time in minutes from midnight (0 to 1439).
                   Central Time (CT) = (minute_et - 60) % 1440.
        """
        if minute_et < 0 or close_price <= 0.0 or np.isnan(close_price):
            return position_state, current_units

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
                return (stored_day * 100_000_000 + trades_today * 10 + state_code), 0.0
            state_code = 0

        n_bars = ohlcv_window.shape[0]
        bars_per_session = (23 * 60) // bar_minutes  # 92 15-minute bars per CME session
        min_required_bars = ((atr_lookback_sessions + 1) * bars_per_session) + 40
        if n_bars < min_required_bars:
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + trades_today * 10 + state_code), current_units

        # ----------------------------------------------------------------------
        # ACTIVE POSITION MANAGEMENT (STATIC ENTRY-LOCKED VOLATILITY TP / SL)
        # ----------------------------------------------------------------------
        if state_code == 1 or state_code == 2:
            # 1. Hard Intraday Time Exit at 14:30 CT (870) or overnight carryover guard
            if minute_ct >= time_exit_ct or minute_ct < cash_open_ct:
                return (stored_day * 100_000_000 + trades_today * 10 + 3), 0.0

            # Locate signal bar index and fill bar Open price (bar t+1 Open)
            bars_since_signal = max(0, (minute_ct - entry_minute_ct) // bar_minutes)
            signal_idx = n_bars - 1 - bars_since_signal
            if signal_idx < 0:
                signal_idx = 0
            elif signal_idx >= n_bars:
                signal_idx = n_bars - 1

            fill_idx = signal_idx + 1 if (signal_idx + 1) < n_bars else signal_idx
            locked_entry_price = ohlcv_window[fill_idx, 0] if fill_idx > signal_idx else ohlcv_window[signal_idx, 3]
            if locked_entry_price <= 0.0 or np.isnan(locked_entry_price):
                locked_entry_price = ohlcv_window[signal_idx, 3]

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

                    d_high = ohlcv_window[s_start, 1]
                    d_low = ohlcv_window[s_start, 2]
                    for k in range(s_start + 1, s_end):
                        if ohlcv_window[k, 1] > d_high:
                            d_high = ohlcv_window[k, 1]
                        if ohlcv_window[k, 2] < d_low:
                            d_low = ohlcv_window[k, 2]

                    prev_close = ohlcv_window[s_start - 1, 3] if s_start > p_start else ohlcv_window[s_start, 0]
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
                if close_price >= static_tp or close_price <= static_sl:
                    return (stored_day * 100_000_000 + trades_today * 10 + 3), 0.0
            else:
                # Short Position: TP = Entry - 0.90*ATR, SL = Entry + 0.30*ATR
                static_tp = locked_entry_price - target_distance
                static_sl = locked_entry_price + stop_distance
                if close_price <= static_tp or close_price >= static_sl:
                    return (stored_day * 100_000_000 + trades_today * 10 + 3), 0.0

            # Hold active position with entry_minute_ct locked
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + trades_today * 10 + state_code), current_units

        # ----------------------------------------------------------------------
        # ENTRY EVALUATION GATE (08:45 CT <= minute_ct < 14:30 CT)
        # ----------------------------------------------------------------------
        if state_code != 0 or trades_today >= max_trades_daily or minute_ct < or_end_ct or minute_ct >= time_exit_ct:
            return (stored_day * 100_000_000 + entry_minute_ct * 100 + trades_today * 10 + state_code), 0.0

        # Locate the 08:30-08:45 CT Opening Range bar (right-labeled at or_end_ct = 525)
        bars_since_or = (minute_ct - or_end_ct) // bar_minutes
        or_bar_idx = n_bars - 1 - bars_since_or
        on_bars = ((1440 - on_start_ct) + cash_open_ct) // bar_minutes  # 38 bars (23:00 CT to 08:30 CT)

        if or_bar_idx < on_bars:
            return (stored_day * 100_000_000 + state_code), 0.0

        # 1. Overnight Range Calculation (23:00 CT prior day to 08:30 CT current day)
        on_start_idx = or_bar_idx - on_bars
        on_high = ohlcv_window[on_start_idx, 1]
        on_low = ohlcv_window[on_start_idx, 2]
        for k in range(on_start_idx + 1, or_bar_idx):
            if ohlcv_window[k, 1] > on_high:
                on_high = ohlcv_window[k, 1]
            if ohlcv_window[k, 2] < on_low:
                on_low = ohlcv_window[k, 2]

        on_range = on_high - on_low
        if on_range <= 0.0:
            return (stored_day * 100_000_000 + 3), 0.0

        # 2. Directional Tri-Section Bias Gate evaluated at 08:30 CT Cash Open
        cash_open_price = ohlcv_window[or_bar_idx, 0]
        upper_third = on_low + ((2.0 / 3.0) * on_range)
        lower_third = on_low + ((1.0 / 3.0) * on_range)

        bias = 0
        if cash_open_price >= upper_third:
            bias = 1   # Exclusive LONG bias
        elif cash_open_price <= lower_third:
            bias = -1  # Exclusive SHORT bias
        else:
            # Middle 33.3% neutral zone: suppress all trades for the session
            return (stored_day * 100_000_000 + 3), 0.0

        # 3. Opening Range Breakout Trigger (08:30-08:45 CT High / Low)
        or_high = ohlcv_window[or_bar_idx, 1]
        or_low = ohlcv_window[or_bar_idx, 2]

        breakout_triggered = False
        if bias == 1 and close_price > or_high:
            breakout_triggered = True
        elif bias == -1 and close_price < or_low:
            breakout_triggered = True

        if not breakout_triggered:
            return (stored_day * 100_000_000 + 0), 0.0

        # 4. Wilder's 14-Period ADX Confirmation Gate (ADX_t > 20.0 on 15m bars)
        adx_win_bars = max((adx_period * 5), (adx_period * 2) + 2)
        adx_start = max(1, n_bars - adx_win_bars)
        if (n_bars - adx_start) < (adx_period * 2):
            return (stored_day * 100_000_000 + 0), 0.0

        sm_tr = 0.0
        sm_pdm = 0.0
        sm_mdm = 0.0

        for k in range(adx_start, adx_start + adx_period):
            up_m = ohlcv_window[k, 1] - ohlcv_window[k - 1, 1]
            dn_m = ohlcv_window[k - 1, 2] - ohlcv_window[k, 2]
            pdm = up_m if (up_m > dn_m and up_m > 0.0) else 0.0
            mdm = dn_m if (dn_m > up_m and dn_m > 0.0) else 0.0

            tr1 = ohlcv_window[k, 1] - ohlcv_window[k, 2]
            tr2 = abs(ohlcv_window[k, 1] - ohlcv_window[k - 1, 3])
            tr3 = abs(ohlcv_window[k, 2] - ohlcv_window[k - 1, 3])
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
            up_m = ohlcv_window[k, 1] - ohlcv_window[k - 1, 1]
            dn_m = ohlcv_window[k - 1, 2] - ohlcv_window[k, 2]
            pdm = up_m if (up_m > dn_m and up_m > 0.0) else 0.0
            mdm = dn_m if (dn_m > up_m and dn_m > 0.0) else 0.0

            tr1 = ohlcv_window[k, 1] - ohlcv_window[k, 2]
            tr2 = abs(ohlcv_window[k, 1] - ohlcv_window[k - 1, 3])
            tr3 = abs(ohlcv_window[k, 2] - ohlcv_window[k - 1, 3])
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
            return (stored_day * 100_000_000 + 0), 0.0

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

                d_high = ohlcv_window[s_start, 1]
                d_low = ohlcv_window[s_start, 2]
                for k in range(s_start + 1, s_end):
                    if ohlcv_window[k, 1] > d_high:
                        d_high = ohlcv_window[k, 1]
                    if ohlcv_window[k, 2] < d_low:
                        d_low = ohlcv_window[k, 2]

                prev_close = ohlcv_window[s_start - 1, 3] if s_start > p_start else ohlcv_window[s_start, 0]
                tr1 = d_high - d_low
                tr2 = abs(d_high - prev_close)
                tr3 = abs(d_low - prev_close)
                tr_sum += max(tr1, max(tr2, tr3))

            atr_15_daily = tr_sum / float(eff_sessions)

        atr_15_daily = max(atr_15_daily, close_price * 0.001)

        # 6. Fixed Percentage Equity Risk Position Sizing (0.01 lot step on US100.cash)
        stop_distance = max(close_price * 0.001, atr_stop_mult * atr_15_daily)
        dollar_risk = stop_distance * point_val
        target_dollar_risk = allocated_equity * risk_pct
        raw_u = (target_dollar_risk / dollar_risk) if dollar_risk > 0.0 else 0.01
        target_u = math.floor(raw_u * 100.0) / 100.0
        if target_u < 0.01:
            target_u = 0.01

        if allocated_equity > 0.0:
            max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) * 100.0) / 100.0
            if target_u > max_cap_units:
                target_u = max_cap_units
        else:
            target_u = 0.0

        if target_u < 0.01:
            return (stored_day * 100_000_000 + 0), 0.0

        trades_today += 1
        active_code = 1 if bias == 1 else 2
        signed_units = target_u if bias == 1 else -target_u
        new_state = (stored_day * 100_000_000
                     + minute_ct * 100
                     + trades_today * 10
                     + active_code)
        return new_state, signed_units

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
        raw_u = (target_risk / dollar_risk) if dollar_risk > 0.0 else 0.01
        return float(max(0.01, math.floor(raw_u * 100.0) / 100.0))

    # --------------------------------------------------------------------------
    # 7. MASTER SIGNAL GENERATOR & ORCHESTRATOR
    # --------------------------------------------------------------------------
    def generate_signal(self, current_bar: Dict[str, Any], allocated_equity: float) -> Dict[str, Any]:
        close_p = current_bar.get('close')
        if close_p is None or close_p <= 0.0 or np.isnan(close_p):
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None}

        open_p = current_bar.get('open', close_p)
        high_p = current_bar.get('high', close_p)
        low_p = current_bar.get('low', close_p)
        volume = current_bar.get('volume', 0.0)

        self.bar_buffer.append([float(open_p), float(high_p), float(low_p), float(close_p), float(volume)])

        bars_per_session = (23 * 60) // max(1, self.bar_minutes)
        if len(self.bar_buffer) < ((self.atr_lookback_sessions + 1) * bars_per_session) + 40:
            return {"target_units": 0.0, "stop_loss": None, "take_profit": None}

        ts = current_bar.get('timestamp')
        dt = pd.to_datetime(ts)
        dt_et = dt.tz_localize('UTC').tz_convert('America/New_York') if dt.tz is None else dt.tz_convert('America/New_York')

        minute_et = dt_et.hour * 60 + dt_et.minute
        day_id = dt_et.year * 10000 + dt_et.month * 100 + dt_et.day

        ohlcv_arr = np.array(list(self.bar_buffer), dtype=np.float64)

        new_state, target_u = self.evaluate_jit(
            close_price=float(close_p),
            ohlcv_window=ohlcv_arr,
            position_state=self.position_state,
            current_units=self.current_units,
            allocated_equity=float(allocated_equity),
            params=self.param_vector,
            minute_et=minute_et,
            curr_day_id=day_id
        )

        self.position_state = new_state
        self.current_units = target_u
        return {"target_units": self.current_units, "stop_loss": None, "take_profit": None}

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
def evaluate_strategy_step(strat_type: int,
                           close_price: float,
                           ohlcv_window: np.ndarray,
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
    """
    if strat_type == 1:
        return _vault_break_eval(
            close_price, ohlcv_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    elif strat_type == 2:
        return _vwap_pullback_adx_eval(
            close_price, ohlcv_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )
    elif strat_type == 3:
        return _overnight_bias_orb_eval(
            close_price, ohlcv_window, position_state, current_units,
            allocated_equity, params, minute_et, day_et
        )

    return position_state, current_units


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