"""
Module F: Quantitative Monte Carlo Diagnostic & Permutation Testing Engine (V3.6 Strategy-Agnostic Core)
File Name: monte_carlo.py
Role: Bare-Metal Compiled Multi-Strategy Monte Carlo & Timothy Masters Permutation Engine with Unified SPC,
      Mandate Tag Resolution, Passive Defensive File Resolution, and Institutional Risk Mandate Governance.
Directives: Direct JIT Kernel Dispatch, Pure NumPy Acceleration, Multi-Threaded GIL Release, Universal Vectorized Strategy Support
"""

import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"

import sys
import json
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Any, Optional, Tuple
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import seaborn as sns
from dotenv import load_dotenv

import strategy
from strategy import resolve_strategy_meta
import main
from main import compile_master_hybrid_matrix, DB_PARAMS, generate_production_filename_base
from trading_engine import (
    _fast_single_strategy_kernel,
    _fast_multi_strategy_kernel,
    _is_rebalance_boundary
)
from tearsheet import QuantTearsheet

warnings.filterwarnings('ignore')
load_dotenv()

# ==============================================================================
# MASTER MONTE CARLO DIAGNOSTIC CONFIGURATION
# ==============================================================================
NUM_SIMULATIONS = 500        # Statistically sufficient for p-value resolution (0.005)
CONFIDENCE_LEVEL = 0.95      # Tail risk evaluation cutoff (95% VaR)
PERMUTATION_P_GATE = 0.05    # Pass threshold: p < 0.05
ROLLING_WINDOW_SIZE = 20     # Rolling period horizon for tail limits
MAX_WORKERS = min(8, max(1, os.cpu_count() or 4))
# ==============================================================================


def _calculate_rolling_window_tail_drawdown(sim_eq_matrix: np.ndarray, window_size: int = 20, confidence_level: float = 0.95) -> Tuple[float, float, float, float]:
    n_intervals, num_sims = sim_eq_matrix.shape
    if n_intervals == 0:
        return 0.0, 0.0, 0.0, 0.0

    effective_window = min(n_intervals, window_size)
    sim_eq_t = sim_eq_matrix.T 
    
    windows = sliding_window_view(sim_eq_t, window_shape=effective_window, axis=1)
    sub_peaks = np.maximum.accumulate(windows, axis=2)
    
    sub_dd_dollars = windows - sub_peaks
    worst_rolling_dollars = np.min(sub_dd_dollars, axis=(1, 2))
    
    sub_dd_pct = (sub_dd_dollars / sub_peaks) * 100.0
    worst_rolling_pct = np.min(sub_dd_pct, axis=(1, 2))

    tail_percentile = (1.0 - confidence_level) * 100.0
    
    limit_95_dollars = float(np.percentile(worst_rolling_dollars, tail_percentile))
    worst_obs_dollars = float(np.min(worst_rolling_dollars))
    
    limit_95_pct = float(np.percentile(worst_rolling_pct, tail_percentile))
    worst_obs_pct = float(np.min(worst_rolling_pct))
    
    return limit_95_dollars, worst_obs_dollars, limit_95_pct, worst_obs_pct


def _run_permutation_task(args) -> float:
    """
    Direct-to-Kernel Permutation Worker with Institutional Mandate Enforcement.
    Calls compiled Numba kernels directly using universal parameter vectors, dual UTC/ET clocks,
    unified SPC signatures, clean State 1 flat liquidations, and recovery hysteresis circuit breakers.
    """
    (sim_id, data_np, utc_minutes, utc_days, et_minutes, et_days, asset_col_indices, is_portfolio_mode,
     strat_boundary_masks, rebalance_mask, is_day_boundary, strat_types, strat_allocs,
     strat_windows, strat_params_matrix, strat_asset_masks,
     single_strat_type, single_window, single_param_vector, boundary_mask_single,
     initial_bal, leverage, friction_rate, vol_floor, max_weight, ppy, close_col_indices,
     spc_enabled, spc_warmup_idx, spc_lb, spc_decay, spc_dist_cut, spc_tvol,
     spc_max_lev, spc_drift, spc_vol_spike, spc_m_cap, spc_dust,
     mandate_params) = args

    try:
        ss = np.random.SeedSequence((os.getpid() * 10000) + sim_id + int(time.time() * 1000) % 100000)
        rng = np.random.default_rng(ss)
        
        permuted_np = data_np.copy()
        n_rows = permuted_np.shape[0]

        # Shuffle return vectors on contiguous float buffer while preserving OHLC consistency
        for open_col, high_col, low_col, close_col in close_col_indices:
            prices = permuted_np[:, close_col]
            if len(prices) > 1:
                rets = np.diff(prices) / prices[:-1]
                rng.shuffle(rets)
                
                new_prices = np.empty(n_rows, dtype=np.float64)
                new_prices[0] = prices[0]
                new_prices[1:] = prices[0] * np.cumprod(1.0 + rets)
                
                permuted_np[:, close_col] = new_prices
                if open_col != -1:
                    permuted_np[:, open_col] = new_prices
                if high_col != -1:
                    permuted_np[:, high_col] = np.maximum(new_prices, permuted_np[:, high_col])
                if low_col != -1:
                    permuted_np[:, low_col] = np.minimum(new_prices, permuted_np[:, low_col])

        out_eq = np.zeros(n_rows, dtype=np.float64)
        out_mandate_state = np.zeros(n_rows, dtype=np.int64)
        trade_ledger = np.zeros((20000, 8), dtype=np.float64)
        trade_counter = np.zeros(1, dtype=np.int64)

        if is_portfolio_mode:
            num_strats = len(strat_types)
            out_per_strat = np.zeros((num_strats, n_rows), dtype=np.float64)
            out_per_strat_nav = np.ones((num_strats, n_rows), dtype=np.float64)
            _fast_multi_strategy_kernel(
                data_matrix=permuted_np,
                utc_minutes=utc_minutes,
                utc_days=utc_days,
                et_minutes=et_minutes,
                et_days=et_days,
                asset_col_indices=asset_col_indices,
                strat_boundary_masks=strat_boundary_masks,
                rebalance_mask=rebalance_mask,
                is_day_boundary=is_day_boundary,
                strat_types=strat_types,
                strat_allocations=strat_allocs,
                strat_windows=strat_windows,
                strat_params_matrix=strat_params_matrix,
                strat_asset_masks=strat_asset_masks,
                initial_cash=initial_bal,
                leverage=leverage,
                friction_rate=friction_rate,
                vol_floor=vol_floor,
                max_weight=max_weight,
                warmup_idx=0,
                spc_enabled=spc_enabled,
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
                mandate_params=mandate_params,
                out_strategy_eq=out_eq,
                out_per_strat_eq=out_per_strat,
                out_per_strat_nav=out_per_strat_nav,
                out_mandate_state=out_mandate_state,
                trade_ledger=trade_ledger,
                trade_counter=trade_counter
            )
        else:
            _fast_single_strategy_kernel(
                data_matrix=permuted_np,
                utc_minutes=utc_minutes,
                utc_days=utc_days,
                et_minutes=et_minutes,
                et_days=et_days,
                asset_col_indices=asset_col_indices,
                boundary_mask=boundary_mask_single,
                strat_type=single_strat_type,
                strat_window=single_window,
                strat_params=single_param_vector,
                initial_cash=initial_bal,
                leverage=leverage,
                friction_rate=friction_rate,
                vol_floor=vol_floor,
                max_weight=max_weight,
                warmup_idx=0,
                mandate_params=mandate_params,
                out_strategy_eq=out_eq,
                out_mandate_state=out_mandate_state,
                trade_ledger=trade_ledger,
                trade_counter=trade_counter
            )

        # Vectorized Sharpe computation
        if len(out_eq) < 2 or out_eq[0] <= 0:
            return -5.0
            
        pct_rets = np.diff(out_eq) / out_eq[:-1]
        std_ret = float(np.std(pct_rets))
        if std_ret <= 0:
            return 0.0
            
        mean_ret = float(np.mean(pct_rets))
        rf_scaled = 0.04 / ppy
        sharpe = ((mean_ret - rf_scaled) / std_ret) * np.sqrt(ppy)
        return float(sharpe)

    except Exception:
        return -5.0


class MonteCarloDiagnosticEngine:
    def __init__(self):
        print("======================================================================")
        print("     IGNITING MONTE CARLO DIAGNOSTIC SUITE (V3.6 HIGH-SPEED JIT)      ")
        print("======================================================================")
        
        if not os.path.exists('configs/config_backtest.json'):
            raise FileNotFoundError("[CRITICAL ERROR] configs/config_backtest.json missing from workspace root.")
            
        with open('configs/config_backtest.json', 'r') as f:
            self.config = json.load(f)

        self.portfolio_mode = str(self.config.get("portfolio_mode", "SINGLE")).strip().upper()
        
        sim_settings = self.config.get("simulation_settings", {})
        self.starting_balance = float(sim_settings.get("starting_balance", 100000.0))
        self.friction_bps = int(sim_settings.get("friction_per_trade_percentage", 0.05) * 100)
        self.friction_rate = float(self.friction_bps) / 10000.0
        self.leverage = float(sim_settings.get("leverage", 1.0))

        alloc_cfg = self.config.get("portfolio_allocation", {})
        self.vol_floor = float(alloc_cfg.get("vol_floor", 0.05))
        self.max_weight = float(alloc_cfg.get("max_weight", 0.50))

        # --- MANDATE PROFILE RESOLUTION ---
        self.mandate_cfg = self.config.get("investor_mandate", {})
        self.mandate_enabled = bool(self.mandate_cfg.get("enabled", False))
        self.selected_tier = str(self.mandate_cfg.get("selected_tier", "1"))
        self.mandate_tag = f"TIER{self.selected_tier}" if self.mandate_enabled else ""
        self.registry_file = self.mandate_cfg.get("mandate_registry", "configs/risk_mandates.json")
        self.active_mandate = None

        if self.mandate_enabled and os.path.exists(self.registry_file):
            try:
                with open(self.registry_file, "r") as f:
                    reg = json.load(f).get("tiers", {})
                if self.selected_tier in reg:
                    self.active_mandate = reg[self.selected_tier].copy()
                    self.active_mandate["tier_id"] = self.selected_tier
                    print(f"[MANDATE ACTIVE] Stress Testing Mandate: {self.active_mandate.get('name', 'Tier ' + self.selected_tier)}")
                    print(f"                 Scale: {self.active_mandate.get('exposure_scale_factor', 1.0)}x | Ceiling: {self.active_mandate.get('max_peak_drawdown_limit', -0.16)*100:.1f}%")
            except Exception as e:
                print(f"[MANDATE WARNING] Could not parse mandate registry: {e}")

        scale_f = float(self.active_mandate.get("exposure_scale_factor", 1.0)) if self.active_mandate else 1.0
        max_dd = float(self.active_mandate.get("max_peak_drawdown_limit", -1.0)) if self.active_mandate else -1.0
        warn_ratio = float(self.active_mandate.get("warning_drawdown_ratio", 0.70)) if self.active_mandate else 0.70
        t_vol = float(self.active_mandate.get("target_annual_vol", 0.0)) if self.active_mandate else 0.0
        rec_ratio = float(self.active_mandate.get("recovery_drawdown_ratio", 0.50)) if self.active_mandate else 0.50

        # [0: enabled, 1: scale_factor, 2: max_dd_limit, 3: warning_ratio, 4: target_vol, 5: recovery_ratio]
        self.mandate_params = np.array([
            1.0 if self.mandate_enabled else 0.0,
            scale_f,
            max_dd,
            warn_ratio,
            t_vol,
            rec_ratio
        ], dtype=np.float64)

        if self.portfolio_mode == "PORTFOLIO":
            port_cfg = self.config.get("portfolio_strategy_settings", {})
            self.strategy_roster = port_cfg.get("strategies", [])
            self.rebalance_freq = str(port_cfg.get("rebalancing_frequency", "3M")).strip().upper()
            self.spc_config = port_cfg.get("strategy_portfolio_construction", {})
            self.spc_enabled = bool(self.spc_config.get("enabled", False))

            roster_assets = []
            strat_names = []
            for s in self.strategy_roster:
                roster_assets.extend(s.get("target_assets", []))
                strat_names.append(str(s.get("strategy_id", "Strategy")))

            self.target_assets = list(dict.fromkeys(roster_assets))
            timeframe_ranks = {"1m": 1, "5m": 2, "15m": 3, "30m": 4, "1h": 5, "2h": 6, "4h": 7, "1d": 8}
            roster_tfs = [s.get("timeframe", "1d").strip().lower() for s in self.strategy_roster]
            self.timeframe = min(roster_tfs, key=lambda tf: timeframe_ranks.get(tf, 8)) if roster_tfs else "1d"

            joined_strat_name = "_".join(strat_names)
            self.strat_name = f"Multi-Strategy Portfolio ({', '.join(strat_names)})"
            self.strat_cls = None
            self.strat_params = {}

            self.file_prefix = generate_production_filename_base(
                joined_strat_name, self.timeframe, self.target_assets,
                portfolio_mode="PORTFOLIO", rebal_freq=self.rebalance_freq,
                mandate_tag=self.mandate_tag
            )
        else:
            single_cfg = self.config.get("single_strategy_settings", {})
            strat_name = single_cfg.get("strategy_class", strategy.ACTIVE_STRATEGY.__name__)
            self.strat_cls = getattr(strategy, strat_name, strategy.ACTIVE_STRATEGY)
            self.target_assets = single_cfg.get("target_assets", self.config.get("target_assets", []))
            self.timeframe = single_cfg.get("strategy_timeframe", self.config.get("strategy_timeframe", "4h")).strip().lower()
            self.strat_name = self.strat_cls.__name__
            self.strat_params = single_cfg.get("strategy_params", getattr(strategy, "DEFAULT_PARAMS", {}))
            self.strategy_roster = []
            self.rebalance_freq = "NONE"
            self.spc_config = {}
            self.spc_enabled = False

            self.file_prefix = generate_production_filename_base(
                self.strat_cls.__name__, self.timeframe, self.target_assets,
                portfolio_mode="SINGLE",
                mandate_tag=self.mandate_tag
            )
        
        self.equity_file = f"logs/single_run_{self.file_prefix}_equity_curve.csv"
        self.trade_file = f"logs/single_run_{self.file_prefix}_trade_log.csv"

        # Passive Defensive File Resolution: fallback check if mandate-tagged or untagged file exists
        if not os.path.exists(self.equity_file):
            alt_tag = "" if self.mandate_tag else f"TIER{self.selected_tier}"
            alt_name = self.strat_cls.__name__ if self.portfolio_mode != "PORTFOLIO" else joined_strat_name
            alt_prefix = generate_production_filename_base(
                alt_name, self.timeframe, self.target_assets,
                portfolio_mode=self.portfolio_mode,
                rebal_freq=self.rebalance_freq if self.portfolio_mode == "PORTFOLIO" else "",
                mandate_tag=alt_tag
            )
            alt_equity = f"logs/single_run_{alt_prefix}_equity_curve.csv"
            if os.path.exists(alt_equity):
                self.equity_file = alt_equity
                self.trade_file = f"logs/single_run_{alt_prefix}_trade_log.csv"
                self.file_prefix = alt_prefix

        self.report_txt_output = f"logs/monte_carlo_{self.file_prefix}_report.txt"
        self.reshuffle_plot_png = f"plots/monte_carlo_{self.file_prefix}_reshuffle.png"
        self.resample_plot_png = f"plots/monte_carlo_{self.file_prefix}_resample.png"
        self.permutation_plot_png = f"plots/monte_carlo_{self.file_prefix}_permutation.png"

        if not os.path.exists(self.equity_file):
            raise FileNotFoundError(
                f"[CRITICAL ERROR] Missing baseline execution log: '{self.equity_file}'.\n"
                f"Please run 'python main.py configs/config_backtest.json validation' first to generate baseline targets."
            )

        self.eq_df = pd.read_csv(self.equity_file)
        if 'Master_Date' in self.eq_df.columns:
            self.eq_df['Master_Date'] = pd.to_datetime(self.eq_df['Master_Date'])
            self.eq_df.set_index('Master_Date', inplace=True)
        else:
            self.eq_df.index = pd.to_datetime(self.eq_df.index)
        self.eq_df.sort_index(inplace=True)
        
        self.trades_df = pd.read_csv(self.trade_file) if os.path.exists(self.trade_file) else pd.DataFrame()
        if not self.trades_df.empty:
            if 'Date' in self.trades_df.columns:
                self.trades_df['Date'] = pd.to_datetime(self.trades_df['Date'])
            else:
                self.trades_df.index = pd.to_datetime(self.trades_df.index)

        self._extract_return_vectors()

    def _infer_periods_per_year(self) -> float:
        tf_map = {
            "1m": 525600.0, "1min": 525600.0, "5m": 105120.0, "5min": 105120.0,
            "15m": 35040.0, "15min": 35040.0, "30m": 17520.0, "30min": 17520.0,
            "1h": 8760.0, "1hour": 8760.0, "2h": 4380.0, "2hour": 4380.0,
            "4h": 2190.0, "4hour": 2190.0, "1d": 365.25, "1day": 365.25
        }
        return tf_map.get(self.timeframe, 525600.0)

    def _extract_return_vectors(self):
        if 'Strategy_Equity' not in self.eq_df.columns:
            raise ValueError("[CRITICAL ERROR] Equity curve lacks 'Strategy_Equity' column.")
            
        self.true_baseline_terminal = float(self.eq_df['Strategy_Equity'].iloc[-1])
        peaks = self.eq_df['Strategy_Equity'].cummax()
        drawdown_pct = (self.eq_df['Strategy_Equity'] / peaks) - 1.0
        
        self.true_baseline_dd_pct = float(drawdown_pct.min() * 100.0)
        self.true_baseline_dd_dollars = float((self.eq_df['Strategy_Equity'] - peaks).min())
            
        if self.timeframe not in ["1m", "1min"]:
            resample_rule = main._resolve_resample_rule(self.timeframe)
            working_eq = self.eq_df['Strategy_Equity'].resample(resample_rule).last().dropna()
        else:
            working_eq = self.eq_df['Strategy_Equity']
            
        extended_eq = pd.concat([pd.Series([self.starting_balance]), working_eq])
        self.pct_returns = extended_eq.pct_change().dropna().values
        self.n_intervals = len(self.pct_returns)
        
        if self.n_intervals == 0:
            self.pct_returns = np.array([0.0])
            self.n_intervals = 1
            
        print(f"[DATA LOG] Ingested {self.n_intervals} interval M2M percentage return vectors from baseline equity curve.")

    # --------------------------------------------------------------------------
    # MODULE 1: RETURN RESHUFFLING SUITE (PERMUTATION WITHOUT REPLACEMENT)
    # --------------------------------------------------------------------------
    def run_trade_reshuffling_suite(self) -> Dict[str, Any]:
        print(f"\n[MODULE 1/3] Executing {NUM_SIMULATIONS:,} Return Reshuffling simulations (Without Replacement)...")
        
        baseline_path = self.starting_balance * np.cumprod(1.0 + self.pct_returns)
        baseline_path_anchored = np.insert(baseline_path, 0, self.starting_balance)
        
        sim_matrix = np.zeros((self.n_intervals + 1, NUM_SIMULATIONS))
        sim_matrix[0, :] = self.starting_balance
        
        max_dds_pct = []
        max_dds_dollars = []

        for s in range(NUM_SIMULATIONS):
            shuffled_returns = np.random.permutation(self.pct_returns)
            path = self.starting_balance * np.cumprod(1.0 + shuffled_returns)
            path_anchored = np.insert(path, 0, self.starting_balance)
            sim_matrix[:, s] = path_anchored
            
            peaks = np.maximum.accumulate(path_anchored)
            dds_dollars = path_anchored - peaks
            dds_pct = (dds_dollars / peaks) * 100.0
            
            max_dds_pct.append(np.min(dds_pct))
            max_dds_dollars.append(np.min(dds_dollars))

        worst_dd_pct = float(np.min(max_dds_pct))
        median_dd_pct = float(np.median(max_dds_pct))
        best_dd_pct = float(np.max(max_dds_pct))
        conf_95_dd_pct = float(np.percentile(max_dds_pct, (1.0 - CONFIDENCE_LEVEL) * 100.0))
        conf_95_dd_dollars = float(np.percentile(max_dds_dollars, (1.0 - CONFIDENCE_LEVEL) * 100.0))

        lim_95_dol, w_obs_dol, lim_95_pct, w_obs_pct = _calculate_rolling_window_tail_drawdown(
            sim_matrix, window_size=ROLLING_WINDOW_SIZE, confidence_level=CONFIDENCE_LEVEL
        )

        reshuffle_results = {
            "worst_dd_pct": worst_dd_pct,
            "median_dd_pct": median_dd_pct,
            "best_dd_pct": best_dd_pct,
            "conf_95_dd_pct": conf_95_dd_pct,
            "conf_95_dd_dollars": conf_95_dd_dollars,
            "rolling_95_limit": lim_95_dol,
            "rolling_worst": w_obs_dol,
            "rolling_95_pct": lim_95_pct,
            "rolling_worst_pct": w_obs_pct,
            "terminal_equity": float(sim_matrix[-1, 0]),
            "terminal_variance": float(np.var(sim_matrix[-1, :]))
        }

        self._plot_reshuffle_curves(sim_matrix, baseline_path_anchored)
        return reshuffle_results

    # --------------------------------------------------------------------------
    # MODULE 2: RETURN RESAMPLING SUITE (BOOTSTRAP WITH REPLACEMENT)
    # --------------------------------------------------------------------------
    def run_trade_resampling_suite(self) -> Dict[str, Any]:
        print(f"[MODULE 2/3] Executing {NUM_SIMULATIONS:,} Return Resampling simulations (With Replacement)...")
        
        sim_matrix = np.zeros((self.n_intervals + 1, NUM_SIMULATIONS))
        sim_matrix[0, :] = self.starting_balance
        
        max_dds_dollars = []
        max_dds_pct = []
        
        for s in range(NUM_SIMULATIONS):
            resampled_returns = np.random.choice(self.pct_returns, size=self.n_intervals, replace=True)
            path = self.starting_balance * np.cumprod(1.0 + resampled_returns)
            path_anchored = np.insert(path, 0, self.starting_balance)
            sim_matrix[:, s] = path_anchored
            
            peaks = np.maximum.accumulate(path_anchored)
            dds_dollars = path_anchored - peaks
            max_dds_dollars.append(np.min(dds_dollars))
            max_dds_pct.append(np.min((dds_dollars / peaks) * 100.0))
            
        terminal_equities = sim_matrix[-1, :]
        baseline_path = self.starting_balance * np.cumprod(1.0 + self.pct_returns)
        
        mean_equity = float(np.mean(terminal_equities))
        median_equity = float(np.median(terminal_equities))
        worst_equity = float(np.min(terminal_equities))
        best_equity = float(np.max(terminal_equities))
        var_5th_floor = float(np.percentile(terminal_equities, (1.0 - CONFIDENCE_LEVEL) * 100.0))
        
        ruin_probability = float((np.sum(np.min(sim_matrix, axis=0) <= 0.0) / NUM_SIMULATIONS) * 100.0)
        
        conf_95_dd_dollars = float(np.percentile(max_dds_dollars, (1.0 - CONFIDENCE_LEVEL) * 100.0))
        conf_95_dd_pct = float(np.percentile(max_dds_pct, (1.0 - CONFIDENCE_LEVEL) * 100.0))
        
        lim_95_dol, w_obs_dol, lim_95_pct, w_obs_pct = _calculate_rolling_window_tail_drawdown(
            sim_matrix, window_size=ROLLING_WINDOW_SIZE, confidence_level=CONFIDENCE_LEVEL
        )

        resample_results = {
            "mean_equity": mean_equity,
            "median_equity": median_equity,
            "worst_equity": worst_equity,
            "best_equity": best_equity,
            "var_5th_floor": var_5th_floor,
            "ruin_probability": ruin_probability,
            "conf_95_dd_dollars": conf_95_dd_dollars,
            "conf_95_dd_pct": conf_95_dd_pct,
            "rolling_95_limit": lim_95_dol,
            "rolling_worst": w_obs_dol,
            "rolling_95_pct": lim_95_pct,
            "rolling_worst_pct": w_obs_pct
        }

        baseline_path_anchored = np.insert(baseline_path, 0, self.starting_balance)
        self._plot_resample_curves(sim_matrix, baseline_path_anchored)
        return resample_results

    # --------------------------------------------------------------------------
    # MODULE 3: MARKET DATA PERMUTATION TESTING SUITE (BARE-METAL JIT DISPATCH)
    # --------------------------------------------------------------------------
    def run_market_permutation_suite(self) -> Dict[str, Any]:
        print(f"[MODULE 3/3] Executing {NUM_SIMULATIONS:,} Market Return Permutations across {MAX_WORKERS} concurrent threads (Numba GIL Released)...")
        t_perm_start = time.perf_counter()

        ts_base = QuantTearsheet(
            equity_df=self.eq_df, 
            trades_df=self.trades_df, 
            risk_free_rate=0.04, 
            timeframe=self.timeframe,
            portfolio_mode=self.portfolio_mode,
            strategy_roster=self.strategy_roster,
            rebalance_freq=self.rebalance_freq
        )
        base_stats = ts_base.generate_stats()
        baseline_sharpe = float(base_stats.get("Sharpe Ratio", 0.0))

        master_matrix = compile_master_hybrid_matrix(DB_PARAMS, self.timeframe, target_assets=self.target_assets)
        
        single_bounds = self.config.get("single_run_bounds", {})
        start_date = single_bounds.get("start_date")
        end_date = single_bounds.get("end_date")
        
        if start_date and end_date:
            raw_slice = master_matrix.loc[start_date:end_date].copy()
        else:
            raw_slice = master_matrix.copy()

        # Resample once outside the loop to native resolution preserving OHLCV aggregation
        if self.timeframe not in ["1m", "1min"]:
            resample_rule = main._resolve_resample_rule(self.timeframe)
            agg_rules = {}
            for c in raw_slice.columns:
                if c.endswith("_open"):
                    agg_rules[c] = "first"
                elif c.endswith("_high"):
                    agg_rules[c] = "max"
                elif c.endswith("_low"):
                    agg_rules[c] = "min"
                elif c.endswith("_close"):
                    agg_rules[c] = "last"
                elif c.endswith("_volume"):
                    agg_rules[c] = "sum"
                else:
                    agg_rules[c] = "last"
            raw_slice = raw_slice.resample(resample_rule, label='right', closed='left').agg(agg_rules).dropna(how='all')

        col_names = list(raw_slice.columns)
        data_np = np.ascontiguousarray(raw_slice.to_numpy(), dtype=np.float64)
        
        # 1. Native UTC Coordinates (FX & European/Asian Sessions)
        utc_minutes = np.ascontiguousarray(raw_slice.index.hour * 60 + raw_slice.index.minute, dtype=np.int64)
        utc_days = np.ascontiguousarray(raw_slice.index.year * 10000 + raw_slice.index.month * 100 + raw_slice.index.day, dtype=np.int64)

        # 2. Projected US Eastern Coordinates (US RTH 09:30-16:00 Sessions)
        if raw_slice.index.tz is None:
            tz_index = raw_slice.index.tz_localize('UTC').tz_convert('America/New_York')
        else:
            tz_index = raw_slice.index.tz_convert('America/New_York')
            
        et_minutes = np.ascontiguousarray(tz_index.hour * 60 + tz_index.minute, dtype=np.int64)
        et_days = np.ascontiguousarray(tz_index.year * 10000 + tz_index.month * 100 + tz_index.day, dtype=np.int64)

        n_rows = len(raw_slice)
        dt_index = raw_slice.index

        # Pre-compute asset column indices: shape (num_assets, 7)
        asset_col_indices = np.full((len(self.target_assets), 7), -1, dtype=np.int64)
        close_col_tuples = []
        for a_idx, sym in enumerate(self.target_assets):
            op_idx = col_names.index(f"{sym}_open") if f"{sym}_open" in col_names else -1
            hi_idx = col_names.index(f"{sym}_high") if f"{sym}_high" in col_names else -1
            lo_idx = col_names.index(f"{sym}_low") if f"{sym}_low" in col_names else -1
            cp_idx = col_names.index(f"{sym}_close") if f"{sym}_close" in col_names else -1
            vo_idx = col_names.index(f"{sym}_volume") if f"{sym}_volume" in col_names else -1
            at_idx = col_names.index(f"{sym}_ATR") if f"{sym}_ATR" in col_names else -1
            lq_idx = col_names.index(f"{sym}_Is_Liquid") if f"{sym}_Is_Liquid" in col_names else -1

            asset_col_indices[a_idx, 0] = op_idx
            asset_col_indices[a_idx, 1] = hi_idx
            asset_col_indices[a_idx, 2] = lo_idx
            asset_col_indices[a_idx, 3] = cp_idx
            asset_col_indices[a_idx, 4] = vo_idx
            asset_col_indices[a_idx, 5] = at_idx
            asset_col_indices[a_idx, 6] = lq_idx

            if cp_idx != -1:
                close_col_tuples.append((op_idx, hi_idx, lo_idx, cp_idx))

        is_portfolio = (self.portfolio_mode == "PORTFOLIO")
        num_assets = len(self.target_assets)

        # Pre-compute calendar day boundaries strictly on date change
        is_day_boundary = np.zeros(n_rows, dtype=bool)
        timestamps_list = dt_index.to_pydatetime()
        for i in range(1, n_rows):
            if timestamps_list[i-1].date() != timestamps_list[i].date():
                is_day_boundary[i] = True

        if is_portfolio:
            num_strats = len(self.strategy_roster)
            strat_types = np.empty(num_strats, dtype=np.int64)
            strat_allocs = np.empty(num_strats, dtype=np.float64)
            strat_windows = np.empty(num_strats, dtype=np.int64)
            strat_asset_masks = np.zeros((num_strats, num_assets), dtype=bool)
            strat_boundary_masks = np.ones((num_strats, n_rows), dtype=bool)

            param_vectors_list = []
            for s_idx, s_cfg in enumerate(self.strategy_roster):
                cls_t = getattr(strategy, s_cfg["strategy_class"]) if isinstance(s_cfg["strategy_class"], str) else s_cfg["strategy_class"]
                s_params_override = {k: v for k, v in s_cfg.items() if k not in ["strategy_id", "strategy_class", "allocation_pct", "timeframe", "target_assets"]}
                
                s_type, s_lookback, s_pvec = resolve_strategy_meta(cls_t, s_params_override)
                strat_types[s_idx] = s_type
                strat_allocs[s_idx] = float(s_cfg.get("allocation_pct", 0.0))
                strat_windows[s_idx] = s_lookback
                param_vectors_list.append(s_pvec)

                s_assets = s_cfg.get("target_assets", [])
                for a_idx, sym in enumerate(self.target_assets):
                    if sym in s_assets:
                        strat_asset_masks[s_idx, a_idx] = True

            max_p_len = max(len(pv) for pv in param_vectors_list) if param_vectors_list else 1
            strat_params_matrix = np.zeros((num_strats, max_p_len), dtype=np.float64)
            for s_idx, pv in enumerate(param_vectors_list):
                strat_params_matrix[s_idx, :len(pv)] = pv

            rebalance_mask = np.zeros(n_rows, dtype=bool)
            if self.rebalance_freq and self.rebalance_freq not in ["NONE", "DISABLED"]:
                for i in range(1, n_rows):
                    if _is_rebalance_boundary(timestamps_list[i-1], timestamps_list[i], self.rebalance_freq):
                        rebalance_mask[i] = True

            # Extract SPC Hyperparameters
            spc_warmup_days = int(self.spc_config.get("warmup_days", 60))
            spc_warmup_idx = 0
            if self.spc_enabled and n_rows > 0:
                start_date_val = timestamps_list[0]
                for i in range(n_rows):
                    if (timestamps_list[i] - start_date_val).days >= spc_warmup_days:
                        spc_warmup_idx = i
                        break

            spc_lb = int(self.spc_config.get("lookback_days", 60))
            spc_decay = float(self.spc_config.get("decay_factor", 0.94))
            spc_dist_cut = float(self.spc_config.get("distance_cut", 0.50))
            spc_tvol = float(self.mandate_params[4]) if (self.mandate_enabled and self.mandate_params[4] > 0.0) else float(self.spc_config.get("target_annual_vol", 0.35))
            spc_max_lev = float(self.spc_config.get("max_portfolio_leverage", 2.0))
            spc_drift = float(self.spc_config.get("drift_threshold", 0.10))
            spc_vol_spike = float(self.spc_config.get("vol_spike_delever_pct", 0.20))
            spc_m_cap = float(self.spc_config.get("margin_cap_pct", 1.00))
            spc_dust = float(self.spc_config.get("dust_threshold_usd", 500.0))

            single_strat_type = 0
            single_window = 0
            single_param_vector = np.empty(0, dtype=np.float64)
            boundary_mask_single = np.ones(n_rows, dtype=bool)
        else:
            strat_types = np.empty(0, dtype=np.int64)
            strat_allocs = np.empty(0, dtype=np.float64)
            strat_windows = np.empty(0, dtype=np.int64)
            strat_params_matrix = np.zeros((0, 1), dtype=np.float64)
            strat_asset_masks = np.zeros((0, num_assets), dtype=bool)
            strat_boundary_masks = np.zeros((0, n_rows), dtype=bool)
            rebalance_mask = np.zeros(n_rows, dtype=bool)

            single_strat_type, single_window, single_param_vector = resolve_strategy_meta(self.strat_cls, self.strat_params)
            boundary_mask_single = np.ones(n_rows, dtype=bool)

            spc_warmup_idx = 0
            spc_lb = 60
            spc_decay = 0.94
            spc_dist_cut = 0.50
            spc_tvol = 0.35
            spc_max_lev = 2.0
            spc_drift = 0.10
            spc_vol_spike = 0.20
            spc_m_cap = 1.00
            spc_dust = 500.0

        ppy = self._infer_periods_per_year()

        worker_payloads = [
            (
                sim_id, data_np, utc_minutes, utc_days, et_minutes, et_days, asset_col_indices, is_portfolio,
                strat_boundary_masks, rebalance_mask, is_day_boundary, strat_types, strat_allocs,
                strat_windows, strat_params_matrix, strat_asset_masks,
                single_strat_type, single_window, single_param_vector, boundary_mask_single,
                self.starting_balance, self.leverage, self.friction_rate,
                self.vol_floor, self.max_weight, ppy, close_col_tuples,
                self.spc_enabled, spc_warmup_idx, spc_lb, spc_decay, spc_dist_cut, spc_tvol,
                spc_max_lev, spc_drift, spc_vol_spike, spc_m_cap, spc_dust,
                self.mandate_params
            )
            for sim_id in range(NUM_SIMULATIONS)
        ]

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = [executor.submit(_run_permutation_task, p) for p in worker_payloads]
            permuted_sharpes = [f.result() for f in futures]

        permuted_sharpes = np.array(permuted_sharpes)
        
        beaten_count = int(np.sum(permuted_sharpes >= baseline_sharpe))
        p_value = float(beaten_count / float(NUM_SIMULATIONS))
        is_pass = p_value < PERMUTATION_P_GATE
        verdict = "PASS" if is_pass else "FAIL"

        mean_perm_sharpe = float(np.mean(permuted_sharpes))
        std_perm_sharpe = float(np.std(permuted_sharpes))
        max_perm_sharpe = float(np.max(permuted_sharpes))

        permutation_results = {
            "baseline_sharpe": baseline_sharpe,
            "mean_perm_sharpe": mean_perm_sharpe,
            "std_perm_sharpe": std_perm_sharpe,
            "max_perm_sharpe": max_perm_sharpe,
            "beaten_count": beaten_count,
            "p_value": p_value,
            "verdict": verdict,
            "permuted_sharpes": permuted_sharpes
        }

        print(f"[BENCHMARK] Market Data Permutation suite executed in: {time.perf_counter() - t_perm_start:.2f} seconds.")
        self._plot_permutation_distribution(permuted_sharpes, baseline_sharpe, p_value, verdict)
        return permutation_results

    # --------------------------------------------------------------------------
    # VISUAL GRAPHIC PLOT GENERATORS
    # --------------------------------------------------------------------------
    def _plot_reshuffle_curves(self, sim_matrix: np.ndarray, baseline_path: np.ndarray):
        fig = plt.figure(figsize=(9, 6))
        plt.title("Monte Carlo Simulation (Reshuffled Returns)", fontsize=12, fontweight='bold')
        plt.ylabel("Equity ($)", fontsize=11, fontweight='bold')
        plt.xlabel("Timeline Intervals", fontsize=11, fontweight='bold')

        plt.plot(sim_matrix, linewidth=0.5, alpha=0.50)
        plt.plot(baseline_path, color="black", linewidth=1.5, label="Baseline Equity")
        plt.legend()

        plt.tight_layout()
        os.makedirs("plots", exist_ok=True)
        fig.savefig(self.reshuffle_plot_png, dpi=100)
        plt.close()

    def _plot_resample_curves(self, sim_matrix: np.ndarray, baseline_path: np.ndarray):
        fig = plt.figure(figsize=(9, 6))
        plt.title("Monte Carlo Simulation (Bootstrapped Returns)", fontsize=12, fontweight='bold')
        plt.ylabel("Equity ($)", fontsize=11, fontweight='bold')
        plt.xlabel("Timeline Intervals", fontsize=11, fontweight='bold')

        plt.plot(sim_matrix, linewidth=0.5, alpha=0.50)
        plt.plot(baseline_path, color="black", linewidth=1.5, label="Baseline Equity")
        plt.legend()

        plt.tight_layout()
        os.makedirs("plots", exist_ok=True)
        fig.savefig(self.resample_plot_png, dpi=100)
        plt.close()

    def _plot_permutation_distribution(self, permuted_sharpes: np.ndarray, baseline_sharpe: float, p_value: float, verdict: str):
        fig, ax = plt.subplots(figsize=(10, 6))
        sns.histplot(permuted_sharpes, kde=True, color="#3498db", ax=ax, stat="density", bins=30, alpha=0.6)
        ax.axvline(baseline_sharpe, color="#e74c3c", linestyle="--", linewidth=2.5, label=f"Baseline Sharpe ({baseline_sharpe:.2f})")
        
        color_badge = "#2ecc71" if verdict == "PASS" else "#e74c3c"
        text_str = f"Empirical p-Value: {p_value:.4f}\nGate Threshold: p < {PERMUTATION_P_GATE:.2f}\nVerdict: {verdict}"
        ax.text(0.03, 0.93, text_str, transform=ax.transAxes, fontsize=11, fontweight='bold',
                verticalalignment='top', bbox=dict(boxstyle='round', facecolor=color_badge, alpha=0.25))

        ax.set_title("Market Return Permutation Distribution (Timothy Masters Test)", fontsize=13, fontweight='bold')
        ax.set_xlabel("Sharpe Ratio Profile", fontsize=11, fontweight='bold')
        ax.set_ylabel("Probability Density", fontsize=11, fontweight='bold')
        ax.legend(loc="upper right", shadow=True)
        ax.grid(True, linestyle=":", alpha=0.6)
        
        plt.tight_layout()
        os.makedirs("plots", exist_ok=True)
        fig.savefig(self.permutation_plot_png, dpi=300, bbox_inches='tight')
        plt.close()

    # --------------------------------------------------------------------------
    # CONSOLIDATED TEXT REPORT GENERATOR
    # --------------------------------------------------------------------------
    def generate_consolidated_text_report(self, reshuffle_res: Dict[str, Any], resample_res: Dict[str, Any], permutation_res: Dict[str, Any]):
        os.makedirs("logs", exist_ok=True)
        
        rec_limit_pct = min(reshuffle_res['rolling_worst_pct'], resample_res['rolling_worst_pct'])
        rec_limit_dol = min(reshuffle_res['rolling_worst'], resample_res['rolling_worst'])
        rec_source = "Resampling" if resample_res['rolling_worst_pct'] <= reshuffle_res['rolling_worst_pct'] else "Reshuffling"
        verdict_banner = "VERDICT: STRATEGY/PORTFOLIO DEMONSTRATES STATISTICALLY VALID QUANTITATIVE EDGE" if permutation_res['verdict'] == "PASS" else "VERDICT: STRATEGY/PORTFOLIO FAILS PERMUTATION GATE — LACKS STATISTICALLY VALID EDGE"

        effective_win = min(self.n_intervals, ROLLING_WINDOW_SIZE)

        with open(self.report_txt_output, "w", encoding="utf-8") as f:
            f.write("========================================================================\n")
            f.write("     MONTE CARLO QUANTITATIVE DIAGNOSTIC SUITE REPORT (V3.6)\n")
            f.write("========================================================================\n")
            f.write(f"Operational Mode   : {self.portfolio_mode}\n")
            f.write(f"Context Target     : {self.strat_name}\n")
            f.write(f"Execution Horizon  : {self.timeframe.upper()}\n")
            f.write(f"Asset Universe     : {', '.join(self.target_assets)}\n")
            if self.portfolio_mode == "PORTFOLIO":
                f.write(f"Macro Rebalance    : {self.rebalance_freq}\n")
            if self.mandate_enabled and self.active_mandate:
                warn_threshold = self.mandate_params[2] * self.mandate_params[3]
                rec_threshold = warn_threshold * (1.0 - self.mandate_params[5])
                f.write(f"Investor Mandate   : {self.active_mandate.get('name', 'Tier ' + self.selected_tier)} (ACTIVE)\n")
                f.write(f"Exposure Scaling   : {self.mandate_params[1]:.2f}x Scale\n")
                f.write(f"Mandate Max DD Gate: {self.mandate_params[2]*100:.1f}% (Cease Trading Floor)\n")
                f.write(f"De-Risking Warning : {warn_threshold*100:.1f}% of Peak ({self.mandate_params[3]*100:.0f}% of Limit -> Flat Liquidate & Halve Scale)\n")
                f.write(f"Recovery Floor     : {rec_threshold*100:.1f}% of Peak ({self.mandate_params[5]*100:.0f}% Drawdown Recovery Target)\n")
            else:
                f.write("Investor Mandate   : DISABLED (Unconstrained Baseline Run)\n")
            f.write(f"Baseline Intervals : {self.n_intervals} Periods\n")
            f.write(f"Baseline Equity    : ${self.starting_balance:,.2f}  -->  ${self.true_baseline_terminal:,.2f}\n")
            f.write(f"Simulations Count  : {NUM_SIMULATIONS:,} Runs per Module\n")
            f.write("------------------------------------------------------------------------\n\n")

            f.write("1. RETURN RESHUFFLING SUITE (PERMUTATION WITHOUT REPLACEMENT)\n")
            f.write("------------------------------------------------------------------------\n")
            f.write("Isolates pure sequence dependency & drawdown path variance while locking\n")
            f.write("terminal PnL verbatim.\n\n")
            f.write(f"  Baseline Peak Drawdown     : {self.true_baseline_dd_pct:.2f}% (${self.true_baseline_dd_dollars:,.2f})\n")
            f.write(f"  Worst-Case Max Drawdown    : {reshuffle_res['worst_dd_pct']:.2f}%\n")
            f.write(f"  Median Max Drawdown        : {reshuffle_res['median_dd_pct']:.2f}%\n")
            f.write(f"  Best-Case Max Drawdown     : {reshuffle_res['best_dd_pct']:.2f}%\n")
            f.write(f"  95% Confidence Drawdown    : {reshuffle_res['conf_95_dd_pct']:.2f}% (${reshuffle_res['conf_95_dd_dollars']:,.2f})\n")
            f.write(f"  Terminal Equity Standard   : ${reshuffle_res['terminal_equity']:,.2f} (Variance: ${reshuffle_res['terminal_variance']:,.2f})\n\n")

            f.write("2. RETURN RESAMPLING SUITE (BOOTSTRAP WITH REPLACEMENT)\n")
            f.write("------------------------------------------------------------------------\n")
            f.write("Models outcome probability distribution, ruin risk, and expectation envelope.\n\n")
            f.write(f"  Baseline Terminal Equity   : ${self.true_baseline_terminal:,.2f}\n")
            f.write(f"  Resampled Mean Equity      : ${resample_res['mean_equity']:,.2f}\n")
            f.write(f"  Resampled Median Equity    : ${resample_res['median_equity']:,.2f}\n")
            f.write(f"  Worst-Case Terminal Equity : ${resample_res['worst_equity']:,.2f}\n")
            f.write(f"  Best-Case Terminal Equity  : ${resample_res['best_equity']:,.2f}\n")
            f.write(f"  5th Percentile Floor (VaR) : ${resample_res['var_5th_floor']:,.2f}\n")
            f.write(f"  Probability of Ruin (< $0) : {resample_res['ruin_probability']:.2f}%\n\n")

            f.write("3. MARKET DATA PERMUTATION TESTING SUITE (TIMOTHY MASTERS METHOD)\n")
            f.write("------------------------------------------------------------------------\n")
            f.write("Shuffles underlying market return vectors N times to evaluate pure edge\n")
            f.write("against synthetic market noise under active mandate constraints.\n\n")
            f.write(f"  Baseline Strategy Sharpe   : {permutation_res['baseline_sharpe']:.2f}\n")
            f.write(f"  Permuted Noise Mean Sharpe : {permutation_res['mean_perm_sharpe']:.2f}\n")
            f.write(f"  Permuted Noise Std Sharpe  : {permutation_res['std_perm_sharpe']:.2f}\n")
            f.write(f"  Max Permuted Noise Sharpe  : {permutation_res['max_perm_sharpe']:.2f}\n")
            f.write(f"  Empirical p-Value          : {permutation_res['p_value']:.4f} ({permutation_res['beaten_count']} out of {NUM_SIMULATIONS:,} runs >= Baseline)\n")
            f.write(f"  Statistical Significance   : {permutation_res['verdict']} (p < {PERMUTATION_P_GATE:.2f} Threshold Active)\n\n")

            f.write(f"4. LIVE STRATEGY RETIREMENT & CIRCUIT BREAKER RULE ({effective_win}-PERIOD ROLLING WINDOW)\n")
            f.write("------------------------------------------------------------------------\n")
            f.write("Defines quantitative thresholds to retire or pause live trading when live\n")
            f.write("drawdowns exceed realistic Monte Carlo expectation limits.\n\n")
            f.write("  A. RESHUFFLING METHOD (Sequence Permutation):\n")
            f.write(f"     Full Horizon 95% Conf. Max Drawdown      : {reshuffle_res['conf_95_dd_pct']:.2f}% (${reshuffle_res['conf_95_dd_dollars']:,.2f})\n")
            f.write(f"     Rolling {effective_win}-Period 95% Tail Drawdown Limit: {reshuffle_res['rolling_95_pct']:.2f}% (${reshuffle_res['rolling_95_limit']:,.2f})\n")
            f.write(f"     Worst {effective_win}-Period Window Observed     : {reshuffle_res['rolling_worst_pct']:.2f}% (${reshuffle_res['rolling_worst']:,.2f})\n\n")

            f.write("  B. RESAMPLING METHOD (Bootstrap Replacements):\n")
            f.write(f"     Full Horizon 95% Conf. Max Drawdown      : {resample_res['conf_95_dd_pct']:.2f}% (${resample_res['conf_95_dd_dollars']:,.2f})\n")
            f.write(f"     Rolling {effective_win}-Period 95% Tail Drawdown Limit: {resample_res['rolling_95_pct']:.2f}% (${resample_res['rolling_95_limit']:,.2f})\n")
            f.write(f"     Worst {effective_win}-Period Window Observed     : {resample_res['rolling_worst_pct']:.2f}% (${resample_res['rolling_worst']:,.2f})\n\n")

            f.write("  ----------------------------------------------------------------------\n")
            f.write("  CONSERVATIVE SELECTION (HIGHER RISK FLOOR):\n")
            f.write(f"  Recommended Live Circuit Breaker Limit      : {rec_limit_pct:.2f}% ({rec_source})\n\n")
            f.write(f"  STATUS RULE: If live rolling {effective_win}-period drawdown exceeds {rec_limit_pct:.2f}% (or ${rec_limit_dol:,.2f}), \n")
            f.write("               halt live execution immediately (Exceeds 5% tail probability).\n")
            f.write("========================================================================\n")
            f.write(f"{verdict_banner}\n")
            f.write("========================================================================\n")

        print(f"\n[SYSTEM] Complete text diagnostic report written to: {self.report_txt_output}")


def execute_monte_carlo_pipeline():
    engine = MonteCarloDiagnosticEngine()
    reshuffle_res = engine.run_trade_reshuffling_suite()
    resample_res = engine.run_trade_resampling_suite()
    permutation_res = engine.run_market_permutation_suite()
    engine.generate_consolidated_text_report(reshuffle_res, resample_res, permutation_res)


if __name__ == "__main__":
    execute_monte_carlo_pipeline()