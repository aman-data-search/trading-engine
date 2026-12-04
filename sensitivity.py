"""
Module E: Multi-Dimensional Hyperparameter Sensitivity Framework (V3.0 High-Speed JIT Core)
File Name: sensitivity.py
Role: Multi-Threaded Parameter Stability Sweeper Matrix with Direct-Memory GIL Release
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Multi-Threaded Parallel Execution
"""

import os
# Inject OS-level thread locks immediately to prevent OpenBLAS/MKL fragmentation crashes
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"

import sys
import json
import time
import itertools
import warnings
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Any, Optional
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')  # Force headless non-interactive rendering backend
import matplotlib.colors as mcolors
import seaborn as sns
import matplotlib.pyplot as plt
from dotenv import load_dotenv

import strategy
import main
from main import compile_master_hybrid_matrix, DB_PARAMS, TARGET_ASSETS, generate_production_filename_base
from execution_handler import BaseBroker
from trading_engine import CentralPortfolioEngine
import data_split

warnings.filterwarnings('ignore')
load_dotenv()

# ==============================================================================
# MASTER SENSITIVITY TESTING CONFIGURATION USER MATRIX
# ==============================================================================
# No hardcoded dates here: the validation window comes from the split
# manifest (data_split.py) — see _validation_bounds_from_manifest.

# Timeframe Configuration: Force execution interval ('1m', '5m', '15m', '1h', '4h', '1d'). Set to None to use config default.
OVERRIDE_TIMEFRAME = "1d"

TARGET_X_AXIS = "window"            # Horizontal plot variable (Strategy Class parameter)
TARGET_Y_AXIS = "vol_window"        # Vertical plot variable

# --- BASELINE ANCHORS FOR HEATMAP CENTERING ---
BASELINE_X_VAL = 50
BASELINE_Y_VAL = 20

# Manual Dictionary Grid Valuation Arrays centered around baseline (50)
GRID_VALUES_MAP = {
    "window": [10, 46, 48, 50, 52, 54, 100],
    "vol_window": [10, 16, 18, 20, 22, 24, 30],
}

# Anchor Slicing Dictionary
ANCHOR_PARAMS = {}

# Performance Metrics Router
PANEL_A_METRIC = "Net Profit %"
PANEL_B_METRIC = "Max Drawdown %"

# Multi-Threaded Worker Core Control
MAX_WORKERS = min(8, max(1, os.cpu_count() or 4))
# ==============================================================================


def _get_annualization_factor(timeframe_str: str) -> float:
    """Calculates exact periods per year based on strategy timeframe string."""
    tf = timeframe_str.strip().lower()
    mapping = {
        "1m": 525600.0, "1min": 525600.0,
        "5m": 105120.0, "5min": 105120.0,
        "15m": 35040.0, "15min": 35040.0,
        "1h": 8760.0, "1hour": 8760.0, "60m": 8760.0,
        "4h": 2190.0, "4hour": 2190.0, "240m": 2190.0,
        "1d": 365.25, "1day": 365.25, "daily": 365.25
    }
    return mapping.get(tf, 525600.0)


def _calculate_isolated_metric_np(metric_name: str, eq_curve: np.ndarray, initial_balance: float, periods_per_year: float, n_days: int) -> float:
    """High-speed vectorized metric calculation completely bypassing Pandas."""
    if len(eq_curve) == 0:
        return 0.0
        
    terminal_eq = eq_curve[-1]
    
    if metric_name == "Net Profit %": 
        return ((terminal_eq / initial_balance) - 1.0) * 100.0
        
    elif metric_name == "Max Drawdown %": 
        peaks = np.maximum.accumulate(eq_curve)
        drawdowns = (eq_curve / peaks) - 1.0
        return float(np.min(drawdowns) * 100.0)
        
    elif metric_name == "CAGR %":
        days = max(n_days, 1)
        return (((terminal_eq / initial_balance) ** (1.0 / (days / 365.25))) - 1.0) * 100.0
        
    elif metric_name == "Sharpe Ratio":
        if len(eq_curve) < 2 or eq_curve[0] <= 0:
            return 0.0
        rets = np.diff(eq_curve) / eq_curve[:-1]
        std_ret = float(np.std(rets))
        if std_ret <= 0:
            return 0.0
        rf_scaled = 0.04 / periods_per_year
        return float(((float(np.mean(rets)) - rf_scaled) / std_ret) * np.sqrt(periods_per_year))
        
    return 0.0


def _safe_two_slope_norm(center_val: float, min_val: float, max_val: float,
                         drop_yellow: float = 0.15, drop_red: float = 0.30) -> mcolors.Normalize:
    """
    Guarantees strict ascending order (vmin < vcenter < vmax) for TwoSlopeNorm
    regardless of whether center_val is positive, negative, zero, or near boundaries.
    """
    if pd.isna(center_val):
        center_val = (min_val + max_val) / 2.0 if not (pd.isna(min_val) or pd.isna(max_val)) else 0.0

    offset = abs(center_val)
    if offset < 1.0:
        data_range = abs(max_val - min_val) if not (pd.isna(min_val) or pd.isna(max_val)) else 0.0
        offset = max(data_range * 0.5, 1.0)

    vmin = center_val - (offset * drop_red)
    vcenter = center_val - (offset * drop_yellow)
    vmax = center_val + max(offset * 0.1, 1e-4)

    if not pd.isna(max_val) and max_val > vmax:
        vmax = max_val

    # Fallback bounds check to strictly enforce vmin < vcenter < vmax
    if not (vmin < vcenter < vmax):
        if not (pd.isna(min_val) or pd.isna(max_val)) and min_val < center_val < max_val:
            vmin = min_val
            vcenter = center_val
            vmax = max_val
        else:
            vmin = center_val - 1.0
            vcenter = center_val
            vmax = center_val + 1.0

    if not (vmin < vcenter < vmax):
        vmin = -1.0
        vcenter = 0.0
        vmax = 1.0

    return mcolors.TwoSlopeNorm(vmin=vmin, vcenter=vcenter, vmax=vmax)


def _run_grid_point(args) -> Optional[Dict[str, Any]]:
    """Lightweight multi-threaded worker evaluating a single parameter mesh coordinate."""
    (param_dict, sliced_matrix, target_assets, strat_cls, starting_balance,
     friction_bps, leverage, periods_per_year, n_days, vol_floor, max_weight, worker_tf) = args

    try:
        broker = BaseBroker(
            initial_capital=starting_balance,
            dynamic_friction_bps=friction_bps,
            leverage=leverage
        )
        broker.verbose = False

        engine = CentralPortfolioEngine(
            matrix_df=sliced_matrix,
            target_assets=target_assets,
            broker=broker,
            strategy_class=strat_cls,
            strategy_params=param_dict,
            timeframe=worker_tf,
            vol_floor=vol_floor,
            max_weight=max_weight,
            portfolio_mode="SINGLE"
        )
        engine.run()

        eq_curve = engine.out_strategy_eq
        if len(eq_curve) == 0:
            return None

        score_a = _calculate_isolated_metric_np(PANEL_A_METRIC, eq_curve, starting_balance, periods_per_year, n_days)
        score_b = _calculate_isolated_metric_np(PANEL_B_METRIC, eq_curve, starting_balance, periods_per_year, n_days)

        output_node = param_dict.copy()
        output_node[PANEL_A_METRIC] = score_a
        output_node[PANEL_B_METRIC] = score_b
        return output_node
    except Exception as e:
        print(f"[ERROR] Grid point failed for params {param_dict}: {e}")
        return None


def _validation_bounds_from_manifest(manifest_path=None):
    """Validation window from the split manifest (data_split.py).

    Returns (start, end) as "YYYY-MM-DD HH:MM:SS" strings covering the
    whole validation part: start of its first day to end of its last day.
    The manifest is the single source of truth for the 25/45/30 split; a
    missing manifest raises instead of falling back to hardcoded dates.
    """
    manifest = data_split.read_manifest(manifest_path)
    part = manifest["parts"]["validation"]
    return part["start"] + " 00:00:00", part["end"] + " 23:59:00"


def merge_grid_params(grid_values):
    """Merge one grid point's values with strategy DEFAULT_PARAMS.

    Grid values win on overlap; every other default survives. The sweep
    varies the grid keys only — it never replaces the defaults with the
    grid values alone, and it never picks a new value (check, not search).
    """
    merged = dict(strategy.DEFAULT_PARAMS)
    merged.update(dict(grid_values))
    return merged


def run_sensitivity_pipeline(manifest_path=None):
    print("======================================================================")
    print("   IGNITING MULTI-THREADED HYPERPARAMETER SENSITIVITY SWEEPER (V3.0)  ")
    print("======================================================================")

    t_start = time.perf_counter()

    with open('configs/config_backtest.json', 'r') as f: 
        config = json.load(f)
        
    sim_settings = config.get("simulation_settings", {})
    starting_balance = float(sim_settings.get("starting_balance", 100000.0))
    friction_bps = int(sim_settings.get("friction_per_trade_percentage", 0.05) * 100)
    leverage = float(sim_settings.get("leverage", 1.0))

    alloc_cfg = config.get("portfolio_allocation", {})
    vol_floor = float(alloc_cfg.get("vol_floor", 0.05))
    max_weight = float(alloc_cfg.get("max_weight", 0.50))

    single_cfg = config.get("single_strategy_settings", {})
    strat_name = single_cfg.get("strategy_class", strategy.ACTIVE_STRATEGY.__name__)
    strat_cls = getattr(strategy, strat_name, strategy.ACTIVE_STRATEGY)
    target_assets = single_cfg.get("target_assets", config.get("target_assets", []))
    
    if globals().get("OVERRIDE_TIMEFRAME") is not None:
        timeframe_str = str(OVERRIDE_TIMEFRAME).strip().lower()
    else:
        timeframe_str = single_cfg.get("strategy_timeframe", config.get("strategy_timeframe", "4h")).strip().lower()
        
    periods_per_year = _get_annualization_factor(timeframe_str)

    print(f"[CONFIG] Target Strategy Class : {strat_cls.__name__}")
    print(f"[CONFIG] Active Asset Universe : {target_assets}")
    print(f"[CONFIG] Execution Timeframe   : {timeframe_str.upper()}")
    print(f"[CONFIG] Multi-Threaded Pool   : {MAX_WORKERS} Threads (Numba GIL Released)")
    print("-" * 70)

    print(f"[DATA MATRIX] Compiling master matrix for timeframe {timeframe_str.upper()}... ", end="", flush=True)
    master_matrix = compile_master_hybrid_matrix(DB_PARAMS, timeframe_str, target_assets=target_assets)
    start_date, end_date = _validation_bounds_from_manifest(manifest_path)
    print(f"[SPLIT] Validation window from manifest: {start_date} to {end_date}")
    sliced_matrix = master_matrix.loc[start_date:end_date].copy()
    
    # Pre-aggregate matrix data outside the loop if required
    if timeframe_str not in ["1m", "1min"]:
        resample_rule = main._resolve_resample_rule(timeframe_str)
        sliced_matrix = sliced_matrix.resample(resample_rule).last().dropna(how='all')
        worker_tf = "1m"
    else:
        worker_tf = timeframe_str
        
    print(f"DONE ({len(sliced_matrix):,} rows)")
    
    n_days = max((sliced_matrix.index[-1] - sliced_matrix.index[0]).days, 1) if not sliced_matrix.empty else 1

    param_keys = list(GRID_VALUES_MAP.keys())
    if not param_keys:
        print("[ERROR] GRID_VALUES_MAP cannot be empty.")
        return
        
    param_grid_lists = [GRID_VALUES_MAP[k] for k in param_keys]
    grid_mesh = list(itertools.product(*param_grid_lists))

    worker_payloads = []
    for vals in grid_mesh:
        param_dict = merge_grid_params(dict(zip(param_keys, vals)))
        worker_payloads.append((
            param_dict, sliced_matrix, target_assets, strat_cls, starting_balance,
            friction_bps, leverage, periods_per_year, n_days, vol_floor, max_weight, worker_tf
        ))
    
    print(f"\n[SWEEP] Dispatching {len(grid_mesh)} parameter combinations across {MAX_WORKERS} concurrent threads...")
    
    results_records = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(_run_grid_point, p) for p in worker_payloads]
        for f in futures:
            res = f.result()
            if res is not None:
                results_records.append(res)
        
    results_df = pd.DataFrame(results_records)
    
    file_prefix = generate_production_filename_base(strat_cls.__name__, timeframe_str, target_assets)
    
    os.makedirs("logs", exist_ok=True)
    csv_out_path = f"logs/sensitivity_{file_prefix}_grid_results.csv"
    results_df.to_csv(csv_out_path, index=False)
    print(f"[SYSTEM] Grid results matrix exported to: {csv_out_path}")
    
    g_x_axis = globals().get("TARGET_X_AXIS")
    g_y_axis = globals().get("TARGET_Y_AXIS")
    
    x_axis = g_x_axis if (g_x_axis and g_x_axis in results_df.columns) else param_keys[0]
    y_axis = g_y_axis if (g_y_axis and g_y_axis in results_df.columns) else "Default_Index"
    
    if y_axis == "Default_Index":
        results_df["Default_Index"] = "Config_Base"
        
    group_cols = [y_axis, x_axis]
    pivot_df = results_df.groupby(group_cols)[[PANEL_A_METRIC, PANEL_B_METRIC]].mean().reset_index()
    
    pivot_a = pivot_df.pivot(index=y_axis, columns=x_axis, values=PANEL_A_METRIC)
    pivot_b = pivot_df.pivot(index=y_axis, columns=x_axis, values=PANEL_B_METRIC)
    
    min_a = float(np.nanmin(pivot_a.values)) if not np.isnan(pivot_a.values).all() else 0.0
    max_a = float(np.nanmax(pivot_a.values)) if not np.isnan(pivot_a.values).all() else 0.0
    min_b = float(np.nanmin(pivot_b.values)) if not np.isnan(pivot_b.values).all() else 0.0
    max_b = float(np.nanmax(pivot_b.values)) if not np.isnan(pivot_b.values).all() else 0.0

    # Extract Baseline values safely
    if BASELINE_X_VAL in pivot_a.columns and BASELINE_Y_VAL in pivot_a.index:
        raw_center_a = pivot_a.loc[BASELINE_Y_VAL, BASELINE_X_VAL]
        center_a = float(raw_center_a) if not pd.isna(raw_center_a) else max_a
    else:
        center_a = max_a

    if BASELINE_X_VAL in pivot_b.columns and BASELINE_Y_VAL in pivot_b.index:
        raw_center_b = pivot_b.loc[BASELINE_Y_VAL, BASELINE_X_VAL]
        center_b = float(raw_center_b) if not pd.isna(raw_center_b) else max_b
    else:
        center_b = max_b

    norm_a = _safe_two_slope_norm(center_a, min_a, max_a, drop_yellow=0.15, drop_red=0.30)
    norm_b = _safe_two_slope_norm(center_b, min_b, max_b, drop_yellow=0.15, drop_red=0.30)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))
    
    # Plot Panel A (Net Profit)
    sns.heatmap(pivot_a, annot=True, fmt=".2f", cmap="RdYlGn", norm=norm_a, ax=ax1)
    ax1.set_title(f"Plateau: {PANEL_A_METRIC}", fontsize=12, fontweight='bold')
    ax1.set_xlabel(x_axis, fontweight='bold')
    ax1.set_ylabel(y_axis, fontweight='bold')
    
    # Plot Panel B (Max Drawdown)
    sns.heatmap(pivot_b, annot=True, fmt=".2f", cmap="RdYlGn", norm=norm_b, ax=ax2)
    ax2.set_title(f"Plateau: {PANEL_B_METRIC}", fontsize=12, fontweight='bold')
    ax2.set_xlabel(x_axis, fontweight='bold')
    ax2.set_ylabel(y_axis, fontweight='bold')
    
    plt.tight_layout()
    os.makedirs("plots", exist_ok=True)
    plot_out_path = f"plots/sensitivity_{file_prefix}_heatmap.png"
    plt.savefig(plot_out_path, dpi=300, bbox_inches='tight')
    plt.close()

    t_elapsed = time.perf_counter() - t_start
    print(f"[SYSTEM] Sensitivity dynamic grid heatmap exported to: {plot_out_path}")
    print(f"[BENCHMARK] Sensitivity Sweep completed in: {t_elapsed:.2f} seconds.\n")


if __name__ == "__main__":
    run_sensitivity_pipeline()