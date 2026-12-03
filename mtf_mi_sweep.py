"""
Module F: Multi-Timeframe & Multi-Instrument Parallel Sweep & Stage 3 Ablation Engine (V3.1 High-Speed JIT Core)
File Name: mtf_mi_sweep.py
Role: High-Speed Multi-Threaded Backtest Sweeper & SSVP Stage 3 Ablation Gater with Lightweight Resampled Memory Matrices
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Zero Look-Ahead Bias Preservation, Multi-Threaded GIL Release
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
import warnings
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Any, Optional, Tuple
import matplotlib
matplotlib.use('Agg')  # Force headless non-interactive rendering backend

import duckdb
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from dotenv import load_dotenv

# Import framework dependencies
import main
from main import DB_PARAMS, compile_master_hybrid_matrix
from execution_handler import CentralPortfolioBroker
from trading_engine import CentralPortfolioEngine
from tearsheet import QuantTearsheet
import strategy

warnings.filterwarnings('ignore')
load_dotenv()

# ==============================================================================
# MASTER PARALLEL SWEEP & ABLATION CONFIGURATION MATRIX
# ==============================================================================
# 1. Timeline Split Boundaries (SSVP Stage 6 & Stage 3 Data Architecture)
TRAIN_START = "2018-01-01 22:00:00"
TRAIN_END   = "2024-12-31 23:59:00"

SUB_A_START = "2018-01-01 22:00:00"
SUB_A_END   = "2021-12-31 23:59:00"

SUB_B_START = "2022-01-01 00:00:00"
SUB_B_END   = "2024-12-31 23:59:00"

# 2. Asset Universe & Timeframe Grid (Stage 6 Multi-Instrument / Multi-Timeframe)
# ------------------------------------------------------------------------------
# PRESET ASSET CLASSIFICATIONS (Uncomment or copy-paste into TARGET_INSTRUMENTS):
# MOMENTUM_ASSETS       = ["BTCUSD", "ETHUSD", "US100.cash", "US500.cash", "GER40.cash", "NATGAS.cash", "USOIL.cash", "XAUUSD", "USDJPY"]
# MEAN_REVERSION_ASSETS = ["EURUSD", "GBPUSD", "AUDUSD", "USDJPY"]
# ------------------------------------------------------------------------------
TARGET_INSTRUMENTS = ["BTCUSD", "ETHUSD", "US100.cash", "US500.cash", "GER40.cash", "NATGAS.cash", "USOIL.cash", "XAUUSD", "USDJPY"]
TARGET_TIMEFRAMES  = ["4h", "1d"]

# 3. Target Strategy & Friction Profile
STRATEGY_NAME  = "SMA50_TSMOM_VolSizing"  # Target strategy class name inside strategy.py
FRICTION_BPS   = 10                        # 10 BPS total friction (fee + slippage)
INITIAL_BAL    = 100000.0
LEVERAGE       = 1.0

# 4. Multi-Threaded Hardware Resource Control (Numba GIL Released)
MAX_WORKERS = min(8, max(1, os.cpu_count() or 4))

# 5. Control Baseline Profile (SSVP Stage 3 Anchor)
BASELINE_INSTRUMENT = "BTCUSD"
BASELINE_TIMEFRAME  = "1d"

# 6. Portfolio Allocation Safeguards (Harvey et al., 2018)
VOL_FLOOR  = 0.05
MAX_WEIGHT = 0.50
# ==============================================================================


def _run_isolated_single_asset_pass(matrix_slice: pd.DataFrame, instrument: str, timeframe: str,
                                    strat_class: Any, strat_params: Dict[str, Any],
                                    friction_bps: int, initial_bal: float, leverage: float,
                                    vol_floor: float, max_weight: float) -> Dict[str, Any]:
    """Executes single instrument x timeframe backtest pass over an in-memory matrix slice."""
    try:
        broker = CentralPortfolioBroker(
            initial_capital=initial_bal,
            dynamic_friction_bps=friction_bps,
            leverage=leverage
        )
        broker.verbose = False

        engine = CentralPortfolioEngine(
            matrix_df=matrix_slice,
            target_assets=[instrument],
            broker=broker,
            strategy_class=strat_class,
            strategy_params=strat_params,
            timeframe=timeframe,
            vol_floor=vol_floor,
            max_weight=max_weight,
            portfolio_mode="SINGLE"
        )
        engine.run()

        equity_df = engine.equity_curve_records.copy()
        if equity_df.empty:
            return {"instrument": instrument, "timeframe": timeframe, "sharpe": -5.0, "calmar": -5.0, "survived": False, "returns": None, "error": "Empty equity curve"}

        if 'Master_Date' in equity_df.columns:
            equity_df.set_index('Master_Date', inplace=True)

        ts = QuantTearsheet(equity_df=equity_df, trades_df=None, risk_free_rate=0.04, timeframe=timeframe)
        stats = ts.generate_stats()

        sharpe = float(stats.get("Sharpe Ratio", -5.0))
        calmar = float(stats.get("Calmar Ratio", -5.0))
        survived = (sharpe > 0.0) and (calmar > 0.0)

        returns_series = equity_df['Strategy_Equity'].pct_change().fillna(0.0)

        return {
            "instrument": instrument,
            "timeframe": timeframe,
            "sharpe": sharpe,
            "calmar": calmar,
            "survived": survived,
            "returns": returns_series if survived else None,
            "error": None
        }
    except Exception as e:
        return {
            "instrument": instrument,
            "timeframe": timeframe,
            "sharpe": -5.0,
            "calmar": -5.0,
            "survived": False,
            "returns": None,
            "error": str(e)
        }


def _run_isolated_ablation_pass(matrix_slice: pd.DataFrame, target_assets: List[str],
                                strategy_class: Any, strategy_params: Dict[str, Any],
                                timeframe: str, friction_bps: int, initial_bal: float,
                                leverage: float, vol_floor: float, max_weight: float) -> Dict[str, float]:
    """Executes a multi-asset processing pass over a specific in-memory time-slice dataframe."""
    try:
        broker = CentralPortfolioBroker(
            initial_capital=initial_bal,
            dynamic_friction_bps=friction_bps,
            leverage=leverage
        )
        broker.verbose = False

        engine = CentralPortfolioEngine(
            matrix_df=matrix_slice,
            target_assets=target_assets,
            broker=broker,
            strategy_class=strategy_class,
            strategy_params=strategy_params,
            timeframe=timeframe,
            vol_floor=vol_floor,
            max_weight=max_weight,
            portfolio_mode="SINGLE"
        )
        engine.run()

        equity_df = engine.equity_curve_records.copy()
        if equity_df.empty:
            return {"sharpe": -5.0, "max_dd": -100.0}

        if 'Master_Date' in equity_df.columns:
            equity_df.set_index('Master_Date', inplace=True)

        ts = QuantTearsheet(equity_df=equity_df, trades_df=None, risk_free_rate=0.04, timeframe=timeframe)
        stats = ts.generate_stats()

        return {
            "sharpe": float(stats.get("Sharpe Ratio", -5.0)),
            "max_dd": float(stats.get("Max Drawdown %", -100.0))
        }
    except Exception as e:
        print(f"[ERROR] Ablation slice pass failed: {e}")
        return {"sharpe": -5.0, "max_dd": -100.0}


def _generate_sweep_heatmap(results_df: pd.DataFrame, output_png_path: str):
    """Generates a dual-panel heatmap visualizing single-asset sweep results with highlight borders for survivors."""
    pivot_sharpe = results_df.pivot(index="instrument", columns="timeframe", values="sharpe")
    pivot_calmar = results_df.pivot(index="instrument", columns="timeframe", values="calmar")
    pivot_survived = results_df.pivot(index="instrument", columns="timeframe", values="survived")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))

    sns.heatmap(pivot_sharpe, annot=True, fmt=".2f", cmap="RdYlGn", center=0.0, ax=ax1, cbar_kws={'label': 'Sharpe Ratio'})
    ax1.set_title("Phase 1 Grid: Sharpe Ratio Profile", fontsize=12, fontweight='bold')
    ax1.set_xlabel("Timeframe", fontweight='bold')
    ax1.set_ylabel("Instrument", fontweight='bold')

    sns.heatmap(pivot_calmar, annot=True, fmt=".2f", cmap="RdYlGn", center=0.0, ax=ax2, cbar_kws={'label': 'Calmar Ratio'})
    ax2.set_title("Phase 1 Grid: Calmar Ratio Profile", fontsize=12, fontweight='bold')
    ax2.set_xlabel("Timeframe", fontweight='bold')
    ax2.set_ylabel("Instrument", fontweight='bold')

    for ax, pivot_val in [(ax1, pivot_sharpe), (ax2, pivot_calmar)]:
        for y_idx, inst in enumerate(pivot_val.index):
            for x_idx, tf in enumerate(pivot_val.columns):
                if bool(pivot_survived.loc[inst, tf]):
                    rect = plt.Rectangle((x_idx, y_idx), 1, 1, fill=False, edgecolor='#00FF00', lw=3.5)
                    ax.add_patch(rect)

    plt.tight_layout()
    os.makedirs(os.path.dirname(output_png_path), exist_ok=True)
    plt.savefig(output_png_path, dpi=300, bbox_inches='tight')
    plt.close()


def execute_mtf_mi_sweep():
    print("======================================================================")
    print("    IGNITING MULTI-TIMEFRAME & MULTI-INSTRUMENT PARALLEL SWEEP (V3.1) ")
    print("======================================================================")

    t_suite_start = time.perf_counter()

    strat_class_name = STRATEGY_NAME.strip()
    if not hasattr(strategy, strat_class_name):
        raise AttributeError(f"[CRITICAL ABORT] Target strategy class '{strat_class_name}' not found in strategy.py")

    strategy_class = getattr(strategy, strat_class_name)
    strategy_params = getattr(strategy, "DEFAULT_PARAMS", {})

    instruments_meta = {}
    if os.path.exists('instruments.json'):
        with open('instruments.json', 'r') as f:
            instruments_meta = json.load(f).get("instruments", {})

    duckdb_file = "quant_vault.duckdb"
    db_symbols_set = set()
    if os.path.exists(duckdb_file):
        try:
            conn = duckdb.connect(duckdb_file, read_only=True)
            db_symbols_set = {r[0].strip().upper() for r in conn.execute("SELECT DISTINCT Symbol FROM master_data").fetchall()}
            conn.close()
        except Exception as e:
            print(f"[WARNING] Could not query symbols from DuckDB vault: {e}")

    available_symbols = []
    missing_symbols = []
    for inst in TARGET_INSTRUMENTS:
        meta_routing = instruments_meta.get(inst, {})
        db_symbol = meta_routing.get("db_symbol", inst).strip().upper()
        if db_symbol in db_symbols_set or inst.strip().upper() in db_symbols_set:
            available_symbols.append(inst)
        else:
            missing_symbols.append(inst)

    if missing_symbols:
        print(f"[DATA NOTICE] Target instruments missing in DuckDB vault skipped: {missing_symbols}")

    if not available_symbols:
        raise ValueError(f"[CRITICAL ABORT] None of the requested TARGET_INSTRUMENTS exist in DuckDB vault: {db_symbols_set}")

    print(f"[CONFIG] Target Strategy Class : {strat_class_name}")
    print(f"[CONFIG] Target Asset Universe : {available_symbols}")
    print(f"[CONFIG] Target Timeframes     : {TARGET_TIMEFRAMES}")
    print(f"[CONFIG] Train Window Bounds   : {TRAIN_START} -> {TRAIN_END}")
    print(f"[CONFIG] Sub-Split A Window    : {SUB_A_START} -> {SUB_A_END}")
    print(f"[CONFIG] Sub-Split B Window    : {SUB_B_START} -> {SUB_B_END}")
    print(f"[CONFIG] Baseline Profile      : {BASELINE_INSTRUMENT} @ {BASELINE_TIMEFRAME}")
    print(f"[CONFIG] Multi-Threaded Workers: {MAX_WORKERS} Threads (Numba GIL Released)")
    print("-" * 70)

    # --------------------------------------------------------------------------
    # ZERO-REDUNDANCY I/O: PRE-COMPILE AND DOWNSAMPLE MASTER MATRICES PER TIMEFRAME
    # --------------------------------------------------------------------------
    print("\n[DATA CACHE] Pre-compiling and downsampling shared in-memory master matrices...")
    master_matrices: Dict[str, pd.DataFrame] = {}
    for tf in TARGET_TIMEFRAMES:
        t_load = time.perf_counter()
        print(f"  -> Compiling matrix for timeframe {tf.upper()}... ", end="", flush=True)
        raw_df = compile_master_hybrid_matrix(DB_PARAMS, tf, start_date=TRAIN_START, end_date=TRAIN_END, target_assets=available_symbols)
        
        # DOWN-SAMPLE TO TIMEFRAME HORIZON IMMEDIATELY TO PREVENT 1.06 GB MEMORY BLOWUP
        sliced_df = raw_df.loc[TRAIN_START:TRAIN_END].copy()
        if tf not in ["1m", "1min"]:
            resample_rule = main._resolve_resample_rule(tf)
            sliced_df = sliced_df.resample(resample_rule).last().dropna(how='all')

        master_matrices[tf] = sliced_df
        print(f"DONE ({len(master_matrices[tf]):,} downsampled rows in {time.perf_counter() - t_load:.2f}s)")

    # --------------------------------------------------------------------------
    # PHASE 1: MULTI-THREADED SINGLE-ASSET GRID SWEEPER (STAGE 6)
    # --------------------------------------------------------------------------
    phase1_tasks = []
    for inst in available_symbols:
        for tf in TARGET_TIMEFRAMES:
            phase1_tasks.append((inst, tf))

    print(f"\n[PHASE 1] Launching {len(phase1_tasks)} single-asset grid tasks across {MAX_WORKERS} concurrent threads...")
    t_phase1_start = time.perf_counter()

    raw_phase1_results = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = []
        for inst, tf in phase1_tasks:
            matrix_view = master_matrices[tf]
            f = executor.submit(
                _run_isolated_single_asset_pass,
                matrix_view, inst, tf, strategy_class, strategy_params,
                FRICTION_BPS, INITIAL_BAL, LEVERAGE, VOL_FLOOR, MAX_WEIGHT
            )
            futures.append(f)

        for f in futures:
            raw_phase1_results.append(f.result())

    results_df = pd.DataFrame(raw_phase1_results)
    results_df['survived'] = (results_df['sharpe'] > 0.0) & (results_df['calmar'] > 0.0)
    results_df['status_reason'] = np.where(results_df['survived'], "SURVIVED", "KILLED_PERF")

    print("\n" + "=" * 85)
    print("                    PHASE 1 GRID SWEEP PERFORMANCE SUMMARY                    ")
    print("=" * 85)
    for _, row in results_df.iterrows():
        status = "[SURVIVED]" if row['survived'] else "[KILLED: LOW_PERF]"
        err_msg = f" (Error: {row['error']})" if row.get('error') else ""
        print(f"  {row['instrument']:<12} | {row['timeframe']:<5} | Sharpe: {row['sharpe']:>6.2f} | Calmar: {row['calmar']:>6.2f} | {status}{err_msg}")
    print("=" * 85)
    print(f"[BENCHMARK] Phase 1 Grid completed in: {time.perf_counter() - t_phase1_start:.2f} seconds.")

    heatmap_path = "plots/sweep_matrix_heatmap.png"
    _generate_sweep_heatmap(results_df, heatmap_path)
    print(f"[SYSTEM] Phase 1 heatmap exported to: {heatmap_path}")

    survivors_df = results_df[results_df['survived'] == True]
    print(f"[PHASE 1] Final surviving combinations: {len(survivors_df)} / {len(results_df)}")

    # --------------------------------------------------------------------------
    # PHASE 2: FORWARD STEPWISE SELECTION (GREEDY EXPANSION ABLATION GATES)
    # --------------------------------------------------------------------------
    print("\n======================================================================")
    print("    PHASE 2: EXECUTING FORWARD STEPWISE ABLATION EXPANSION GATES       ")
    print("======================================================================")

    if survivors_df.empty:
        print("[WARNING] Zero combinations survived Phase 1. Skipping Phase 2 Ablation pass.")
        return

    t_phase2_start = time.perf_counter()
    ablation_records = []

    # 1. Simulate Baseline Control Profile using pre-loaded, downsampled master matrix
    base_matrix = master_matrices[BASELINE_TIMEFRAME]
    base_subA_matrix = base_matrix.loc[SUB_A_START:SUB_A_END].copy()
    base_subB_matrix = base_matrix.loc[SUB_B_START:SUB_B_END].copy()

    if base_subA_matrix.empty or base_subB_matrix.empty:
        raise ValueError("[CRITICAL ABORT] Baseline Sub-Split A or Sub-Split B dataset split lacks rows.")

    print(f"\n[CONTROL] Simulating Control Baseline ({BASELINE_INSTRUMENT} @ {BASELINE_TIMEFRAME})...")
    base_subA = _run_isolated_ablation_pass(base_subA_matrix, [BASELINE_INSTRUMENT], strategy_class, strategy_params, BASELINE_TIMEFRAME, FRICTION_BPS, INITIAL_BAL, LEVERAGE, VOL_FLOOR, MAX_WEIGHT)
    base_subB = _run_isolated_ablation_pass(base_subB_matrix, [BASELINE_INSTRUMENT], strategy_class, strategy_params, BASELINE_TIMEFRAME, FRICTION_BPS, INITIAL_BAL, LEVERAGE, VOL_FLOOR, MAX_WEIGHT)

    print(f"  -> Baseline Sub-Split A: Sharpe = {base_subA['sharpe']:.2f} | Max DD = {base_subA['max_dd']:.2f}%")
    print(f"  -> Baseline Sub-Split B: Sharpe = {base_subB['sharpe']:.2f} | Max DD = {base_subB['max_dd']:.2f}%")

    ablation_records.append({
        "Model_Allocation": f"BASELINE_{BASELINE_INSTRUMENT}_{BASELINE_TIMEFRAME}",
        "Timeframe": BASELINE_TIMEFRAME,
        "Candidate_Tested": "ANCHOR_CONTROL",
        "SubA_Sharpe_Ratio": round(base_subA["sharpe"], 2),
        "SubA_Max_Drawdown_Pct": round(base_subA["max_dd"], 2),
        "SubB_Sharpe_Ratio": round(base_subB["sharpe"], 2),
        "SubB_Max_Drawdown_Pct": round(base_subB["max_dd"], 2),
        "SubA_Win": "CONTROL",
        "SubB_Win": "CONTROL",
        "Ablation_Verdict": "CONTROL_BASE",
        "Combined_Sharpe_Gain": 0.0
    })

    # 2. Hierarchical Forward Stepwise Expansion per Timeframe Group
    for tf, group in survivors_df.groupby("timeframe"):
        surviving_assets = group["instrument"].tolist()
        anchor = BASELINE_INSTRUMENT
        candidate_pool = [a for a in surviving_assets if a != anchor]

        if not candidate_pool:
            print(f"\n[STEPWISE] Timeframe {tf.upper()}: Baseline '{anchor}' is sole survivor. No expansion candidates.")
            continue

        active_basket = [anchor]
        step_round = 1

        print(f"\n----------------------------------------------------------------------")
        print(f" [TIMEFRAME {tf.upper()}] Initiating Forward Stepwise Expansion...")
        print(f" Anchor Asset: {anchor} | Candidate Pool ({len(candidate_pool)}): {candidate_pool}")
        print(f"----------------------------------------------------------------------")

        tf_full_matrix = master_matrices[tf]
        subA_slice = tf_full_matrix.loc[SUB_A_START:SUB_A_END].copy()
        subB_slice = tf_full_matrix.loc[SUB_B_START:SUB_B_END].copy()

        while candidate_pool:
            print(f"[ROUND {step_round}] Multi-threaded testing {len(candidate_pool)} candidate additions on basket {active_basket}...")

            round_futures = {}
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                for cand in candidate_pool:
                    test_basket = active_basket + [cand]
                    v_name = f"VAR_{tf}_R{step_round}_(" + "_".join([a.replace('.cash', '') for a in test_basket]) + ")"

                    f_subA = executor.submit(
                        _run_isolated_ablation_pass, subA_slice, test_basket, strategy_class, strategy_params,
                        tf, FRICTION_BPS, INITIAL_BAL, LEVERAGE, VOL_FLOOR, MAX_WEIGHT
                    )
                    f_subB = executor.submit(
                        _run_isolated_ablation_pass, subB_slice, test_basket, strategy_class, strategy_params,
                        tf, FRICTION_BPS, INITIAL_BAL, LEVERAGE, VOL_FLOOR, MAX_WEIGHT
                    )
                    round_futures[cand] = (v_name, f_subA, f_subB)

            round_records = []
            for cand, (v_name, f_subA, f_subB) in round_futures.items():
                v_subA = f_subA.result()
                v_subB = f_subB.result()

                subA_beats = (v_subA["sharpe"] > base_subA["sharpe"]) and (v_subA["max_dd"] > base_subA["max_dd"])
                subB_beats = (v_subB["sharpe"] > base_subB["sharpe"]) and (v_subB["max_dd"] > base_subB["max_dd"])
                verdict = "SURVIVE" if (subA_beats and subB_beats) else "KILL"
                combined_sharpe_gain = ((v_subA["sharpe"] - base_subA["sharpe"]) + (v_subB["sharpe"] - base_subB["sharpe"])) / 2.0

                rec = {
                    "Model_Allocation": v_name,
                    "Timeframe": tf,
                    "Candidate_Tested": cand,
                    "SubA_Sharpe_Ratio": round(v_subA["sharpe"], 2),
                    "SubA_Max_Drawdown_Pct": round(v_subA["max_dd"], 2),
                    "SubB_Sharpe_Ratio": round(v_subB["sharpe"], 2),
                    "SubB_Max_Drawdown_Pct": round(v_subB["max_dd"], 2),
                    "SubA_Win": str(subA_beats).upper(),
                    "SubB_Win": str(subB_beats).upper(),
                    "Ablation_Verdict": verdict,
                    "Combined_Sharpe_Gain": round(combined_sharpe_gain, 4)
                }
                round_records.append(rec)
                ablation_records.append(rec)
                print(f"   -> Candidate '{cand}': SubA Sharpe={rec['SubA_Sharpe_Ratio']} (Win:{rec['SubA_Win']}) | SubB Sharpe={rec['SubB_Sharpe_Ratio']} (Win:{rec['SubB_Win']}) => {verdict}")

            surviving_round_records = [r for r in round_records if r["Ablation_Verdict"] == "SURVIVE"]

            if not surviving_round_records:
                print(f"   👉 STOPPING CONDITION REACHED: Zero candidate additions passed Stage 3 ablation gate in Round {step_round}.")
                break

            surviving_round_records.sort(key=lambda x: x["Combined_Sharpe_Gain"], reverse=True)
            best_addition = surviving_round_records[0]["Candidate_Tested"]

            active_basket.append(best_addition)
            candidate_pool.remove(best_addition)

            print(f"   ✅ STEPWISE EXPANSION PASSED: Added '{best_addition}' to basket.")
            print(f"   👉 Current Multi-Asset Survivor Basket: {active_basket}")
            step_round += 1

    df_ablation = pd.DataFrame(ablation_records)
    print("\n" + "=" * 115)
    print("                                STAGE 3 STEPWISE ABLATION EVALUATION MATRIX                                ")
    print("=" * 115)
    output_cols = ["Model_Allocation", "Timeframe", "Candidate_Tested", "SubA_Sharpe_Ratio", "SubA_Max_Drawdown_Pct", "SubB_Sharpe_Ratio", "SubB_Max_Drawdown_Pct", "SubA_Win", "SubB_Win", "Ablation_Verdict"]
    print(df_ablation[output_cols].to_string(index=False))
    print("=" * 115)
    print(f"[BENCHMARK] Phase 2 Stepwise Ablation completed in: {time.perf_counter() - t_phase2_start:.2f} seconds.")
    print(f"[BENCHMARK] Total Suite Execution Time: {time.perf_counter() - t_suite_start:.2f} seconds.\n")

    os.makedirs("logs", exist_ok=True)
    csv_out_path = "logs/sweep_ablation_results.csv"
    df_ablation.to_csv(csv_out_path, index=False)
    print(f"[SYSTEM] Complete stepwise ablation results cleanly exported to: {csv_out_path}")


if __name__ == "__main__":
    execute_mtf_mi_sweep()