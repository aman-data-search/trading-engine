"""
Module D: Systematic Ablation Split-Sample Testing Harness (V3.0 High-Speed JIT Core)
File Name: ablation_test.py
Role: Enforces In-Sample / Out-of-Sample Sharpe & Max Drawdown Pass/Fail Gates Across Single & Multi-Strategy Variants with Multi-Threaded Parallel Execution
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Multi-Threaded GIL Release, Dynamic Strategy Resolution
"""
import os
import json
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Any, Optional, Tuple
import pandas as pd
import numpy as np

# Import core framework orchestration blocks
from main import compile_master_hybrid_matrix, DB_PARAMS, TARGET_ASSETS
from execution_handler import CentralPortfolioBroker
from trading_engine import CentralPortfolioEngine
from tearsheet import QuantTearsheet

# Import testing candidates namespace
import strategy

# ==============================================================================
# MASTER ABLATION CONFIGURATION MATRIX USER CONSTANTS
# ==============================================================================
TRAIN_START = "2018-01-01 22:00:00"
TRAIN_END   = "2021-07-02 11:00:00"

TEST_START  = "2021-07-02 11:00:00"
TEST_END    = "2024-12-31 23:59:00"

INITIAL_BALANCE = 100000.0
FRICTION_BPS    = 10  # 10 BPS total friction (5 bps fee + 5 bps slippage)

# Single-Mode Fallback Configuration (Target class names inside strategy.py)
BASELINE_STRATEGY  = "SMA50_TSMOM"
VARIANT_STRATEGIES = "SMA50_TSMOM_VolSizing"

# Multi-Threaded Worker Core Control
MAX_WORKERS = min(8, max(1, os.cpu_count() or 4))


def run_isolated_pass(matrix_slice: pd.DataFrame, 
                      target_assets: List[str],
                      strategy_class: Optional[Any] = None, 
                      strategy_params: Optional[Dict[str, Any]] = None, 
                      timeframe: str = "4h", 
                      leverage: float = 1.0,
                      vol_floor: float = 0.05, 
                      max_weight: float = 0.50,
                      portfolio_mode: str = "SINGLE",
                      strategy_roster: Optional[List[Dict[str, Any]]] = None,
                      rebalance_freq: Optional[str] = "3M") -> Dict[str, float]:
    """Executes a single processing pass over a specific time-slice dataframe."""
    try:
        broker = CentralPortfolioBroker(initial_capital=INITIAL_BALANCE, dynamic_friction_bps=FRICTION_BPS, leverage=leverage)
        broker.verbose = False
        
        if strategy_params is None and strategy_class is not None:
            strategy_params = getattr(strategy, "DEFAULT_PARAMS", {})
            
        engine = CentralPortfolioEngine(
            matrix_df=matrix_slice,
            target_assets=target_assets,
            broker=broker,
            strategy_class=strategy_class,
            strategy_params=strategy_params,
            timeframe=timeframe,
            vol_floor=vol_floor,
            max_weight=max_weight,
            portfolio_mode=portfolio_mode,
            strategy_roster=strategy_roster,
            rebalance_freq=rebalance_freq
        )
        engine.run()
            
        equity_df = engine.equity_curve_records.copy()
        if equity_df.empty:
            return {"Sharpe Ratio": -5.0, "Max Drawdown %": -100.0}
            
        if 'Master_Date' in equity_df.columns:
            equity_df.set_index('Master_Date', inplace=True)
            
        ts = QuantTearsheet(
            equity_df=equity_df, 
            trades_df=None, 
            risk_free_rate=0.04, 
            timeframe=timeframe,
            portfolio_mode=portfolio_mode,
            strategy_roster=strategy_roster,
            rebalance_freq=rebalance_freq if rebalance_freq else ""
        )
        stats = ts.generate_stats()
        
        return {
            "Sharpe Ratio": float(stats.get("Sharpe Ratio", -5.0)),
            "Max Drawdown %": float(stats.get("Max Drawdown %", -100.0))
        }
    except Exception as e:
        print(f"[ERROR] Simulation pass failed: {e}")
        return {"Sharpe Ratio": -5.0, "Max Drawdown %": -100.0}


def execute_ablation_matrix():
    print("======================================================================")
    print("     LAUNCHING SYSTEMATIC ABLATION SPLIT-SAMPLE VALIDATION HARNESS (V3.0)     ")
    print("======================================================================")
    
    t_start = time.perf_counter()
    portfolio_mode = "SINGLE"
    timeframe = "1d"
    leverage = 1.0
    vol_floor = 0.05
    max_weight = 0.50
    roster = []
    rebal_freq = "3M"

    if os.path.exists("config_backtest.json"):
        with open("config_backtest.json", "r") as f:
            cfg = json.load(f)
            portfolio_mode = str(cfg.get("portfolio_mode", "SINGLE")).strip().upper()
            leverage = cfg.get("simulation_settings", {}).get("leverage", 1.0)
            alloc_cfg = cfg.get("portfolio_allocation", {})
            vol_floor = float(alloc_cfg.get("vol_floor", 0.05))
            max_weight = float(alloc_cfg.get("max_weight", 0.50))

            if portfolio_mode == "PORTFOLIO":
                port_cfg = cfg.get("portfolio_strategy_settings", {})
                roster = port_cfg.get("strategies", [])
                rebal_freq = str(port_cfg.get("rebalancing_frequency", "3M")).strip().upper()
                timeframe_ranks = {"1m": 1, "5m": 2, "15m": 3, "1h": 4, "4h": 5, "1d": 6}
                roster_tfs = [s.get("timeframe", "1d").strip().lower() for s in roster]
                timeframe = min(roster_tfs, key=lambda tf: timeframe_ranks.get(tf, 6)) if roster_tfs else "1d"
            else:
                single_cfg = cfg.get("single_strategy_settings", {})
                timeframe = single_cfg.get("strategy_timeframe", cfg.get("strategy_timeframe", "1d")).strip().lower()

    print(f"[SYSTEM MODE] Active Execution Mode: {portfolio_mode}")
    print(f"[PARALLEL] Dispatching split passes across {MAX_WORKERS} concurrent threads (Numba GIL Released)...")

    # ==========================================================================
    # BRANCH A: HIERARCHICAL MULTI-STRATEGY PORTFOLIO ABLATION GATES
    # ==========================================================================
    if portfolio_mode == "PORTFOLIO" and len(roster) >= 2:
        universe_assets = []
        for s in roster:
            universe_assets.extend(s.get("target_assets", []))
        active_assets = list(dict.fromkeys(universe_assets))

        master_matrix = compile_master_hybrid_matrix(DB_PARAMS, timeframe, target_assets=active_assets)
        train_matrix = master_matrix.loc[TRAIN_START:TRAIN_END].copy()
        test_matrix  = master_matrix.loc[TEST_START:TEST_END].copy()

        if train_matrix.empty or test_matrix.empty:
            raise ValueError(f"[CRITICAL ABORT] Train ({len(train_matrix)}) or Test ({len(test_matrix)}) split lacks rows.")

        print(f"[DATA MATRIX] Train Window: {TRAIN_START} to {TRAIN_END} | Rows: {len(train_matrix)}")
        print(f"[DATA MATRIX] Test Window:  {TEST_START} to {TEST_END} | Rows: {len(test_matrix)}")
        print(f"[DATA MATRIX] Active Asset Universe: {active_assets}")
        print("-" * 70)

        # Build candidate profiles
        tasks = []

        # 1. Baseline Anchor
        anchor_cfg = roster[0]
        anchor_id = str(anchor_cfg.get("strategy_id", "Anchor_Strat"))
        anchor_roster = [{
            "strategy_id": anchor_id,
            "strategy_class": anchor_cfg.get("strategy_class"),
            "timeframe": anchor_cfg.get("timeframe", timeframe),
            "allocation_pct": 1.00,
            "target_assets": anchor_cfg.get("target_assets", active_assets)
        }]
        tasks.append({
            "name": f"BASELINE_{anchor_id}_Standalone",
            "roster": anchor_roster,
            "rebal": "NONE",
            "is_control": True
        })

        # 2. Combined Portfolio
        full_strat_ids = "_".join([str(s.get("strategy_id", "Strat")) for s in roster])
        candidate_name = f"PORTFOLIO_COMBINED_{full_strat_ids}"
        tasks.append({
            "name": candidate_name,
            "roster": roster,
            "rebal": rebal_freq,
            "is_control": False
        })

        # 3. Individual Component Strategies
        for cand_cfg in roster[1:]:
            cand_id = str(cand_cfg.get("strategy_id", "Candidate"))
            cand_roster = [{
                "strategy_id": cand_id,
                "strategy_class": cand_cfg.get("strategy_class"),
                "timeframe": cand_cfg.get("timeframe", timeframe),
                "allocation_pct": 1.00,
                "target_assets": cand_cfg.get("target_assets", active_assets)
            }]
            tasks.append({
                "name": f"COMPONENT_{cand_id}_Standalone",
                "roster": cand_roster,
                "rebal": "NONE",
                "is_control": False
            })

        # Parallelize all split passes concurrently across thread pool
        futures_map = {}
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            for task in tasks:
                f_train = executor.submit(
                    run_isolated_pass, train_matrix, active_assets, timeframe=timeframe,
                    leverage=leverage, vol_floor=vol_floor, max_weight=max_weight,
                    portfolio_mode="PORTFOLIO", strategy_roster=task["roster"], rebalance_freq=task["rebal"]
                )
                f_test = executor.submit(
                    run_isolated_pass, test_matrix, active_assets, timeframe=timeframe,
                    leverage=leverage, vol_floor=vol_floor, max_weight=max_weight,
                    portfolio_mode="PORTFOLIO", strategy_roster=task["roster"], rebalance_freq=task["rebal"]
                )
                futures_map[task["name"]] = (task, f_train, f_test)

        baseline_res = None
        flat_records = []

        # Process baseline first to establish comparison gate
        for task_name, (task, f_train, f_test) in futures_map.items():
            if task["is_control"]:
                res_train = f_train.result()
                res_test = f_test.result()
                baseline_res = (res_train, res_test)
                flat_records.append({
                    "Model_Allocation": task_name,
                    "Train_Sharpe_Ratio": round(res_train["Sharpe Ratio"], 2),
                    "Train_Max_Drawdown_Pct": round(res_train["Max Drawdown %"], 2),
                    "Test_Sharpe_Ratio": round(res_test["Sharpe Ratio"], 2),
                    "Test_Max_Drawdown_Pct": round(res_test["Max Drawdown %"], 2),
                    "Independent_Train_Win": "CONTROL",
                    "Independent_Test_Win": "CONTROL",
                    "Final_Ablation_Verdict": "CONTROL_BASE"
                })
                break

        base_train, base_test = baseline_res

        # Evaluate candidate gates against baseline
        for task_name, (task, f_train, f_test) in futures_map.items():
            if task["is_control"]:
                continue
            res_train = f_train.result()
            res_test = f_test.result()

            train_beats = (res_train["Sharpe Ratio"] > base_train["Sharpe Ratio"]) and (res_train["Max Drawdown %"] > base_train["Max Drawdown %"])
            test_beats  = (res_test["Sharpe Ratio"] > base_test["Sharpe Ratio"]) and (res_test["Max Drawdown %"] > base_test["Max Drawdown %"])
            verdict = "SURVIVE" if (train_beats and test_beats) else "KILL"

            flat_records.append({
                "Model_Allocation": task_name,
                "Train_Sharpe_Ratio": round(res_train["Sharpe Ratio"], 2),
                "Train_Max_Drawdown_Pct": round(res_train["Max Drawdown %"], 2),
                "Test_Sharpe_Ratio": round(res_test["Sharpe Ratio"], 2),
                "Test_Max_Drawdown_Pct": round(res_test["Max Drawdown %"], 2),
                "Independent_Train_Win": str(train_beats).upper(),
                "Independent_Test_Win": str(test_beats).upper(),
                "Final_Ablation_Verdict": verdict
            })

    # ==========================================================================
    # BRANCH B: ISOLATED SINGLE-STRATEGY VARIANT ABLATION GATES
    # ==========================================================================
    else:
        active_assets = list(TARGET_ASSETS)
        master_matrix = compile_master_hybrid_matrix(DB_PARAMS, timeframe, target_assets=active_assets)
        
        train_matrix = master_matrix.loc[TRAIN_START:TRAIN_END].copy()
        test_matrix  = master_matrix.loc[TEST_START:TEST_END].copy()
        
        if train_matrix.empty or test_matrix.empty:
            raise ValueError(f"[CRITICAL ABORT] Train ({len(train_matrix)}) or Test ({len(test_matrix)}) split lacks rows.")
            
        print(f"[DATA MATRIX] Train Window: {TRAIN_START} to {TRAIN_END} | Rows: {len(train_matrix)}")
        print(f"[DATA MATRIX] Test Window:  {TEST_START} to {TEST_END} | Rows: {len(test_matrix)}")
        print("-" * 70)

        baseline_name = BASELINE_STRATEGY.strip()
        if not hasattr(strategy, baseline_name):
            raise AttributeError(f"[CRITICAL ABORT] Baseline strategy class '{baseline_name}' not found in strategy.py")
        baseline_class = getattr(strategy, baseline_name)

        tasks = [{
            "name": f"BASELINE_{baseline_name}",
            "class": baseline_class,
            "is_control": True
        }]

        variant_names = [v.strip() for v in VARIANT_STRATEGIES.split(",") if v.strip()]
        for v_name in variant_names:
            if hasattr(strategy, v_name):
                tasks.append({
                    "name": v_name,
                    "class": getattr(strategy, v_name),
                    "is_control": False
                })
            else:
                print(f"[WARNING] Variant strategy class '{v_name}' not found inside strategy.py. Skipping.")

        futures_map = {}
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            for task in tasks:
                f_train = executor.submit(
                    run_isolated_pass, train_matrix, active_assets, strategy_class=task["class"],
                    timeframe=timeframe, leverage=leverage, vol_floor=vol_floor, max_weight=max_weight
                )
                f_test = executor.submit(
                    run_isolated_pass, test_matrix, active_assets, strategy_class=task["class"],
                    timeframe=timeframe, leverage=leverage, vol_floor=vol_floor, max_weight=max_weight
                )
                futures_map[task["name"]] = (task, f_train, f_test)

        baseline_res = None
        flat_records = []

        for task_name, (task, f_train, f_test) in futures_map.items():
            if task["is_control"]:
                res_train = f_train.result()
                res_test = f_test.result()
                baseline_res = (res_train, res_test)
                flat_records.append({
                    "Model_Allocation": task_name,
                    "Train_Sharpe_Ratio": round(res_train["Sharpe Ratio"], 2),
                    "Train_Max_Drawdown_Pct": round(res_train["Max Drawdown %"], 2),
                    "Test_Sharpe_Ratio": round(res_test["Sharpe Ratio"], 2),
                    "Test_Max_Drawdown_Pct": round(res_test["Max Drawdown %"], 2),
                    "Independent_Train_Win": "CONTROL",
                    "Independent_Test_Win": "CONTROL",
                    "Final_Ablation_Verdict": "CONTROL_BASE"
                })
                break

        base_train, base_test = baseline_res

        for task_name, (task, f_train, f_test) in futures_map.items():
            if task["is_control"]:
                continue
            res_train = f_train.result()
            res_test = f_test.result()

            train_beats = (res_train["Sharpe Ratio"] > base_train["Sharpe Ratio"]) and (res_train["Max Drawdown %"] > base_train["Max Drawdown %"])
            test_beats  = (res_test["Sharpe Ratio"] > base_test["Sharpe Ratio"]) and (res_test["Max Drawdown %"] > base_test["Max Drawdown %"])
            verdict = "SURVIVE" if (train_beats and test_beats) else "KILL"

            flat_records.append({
                "Model_Allocation": task_name,
                "Train_Sharpe_Ratio": round(res_train["Sharpe Ratio"], 2),
                "Train_Max_Drawdown_Pct": round(res_train["Max Drawdown %"], 2),
                "Test_Sharpe_Ratio": round(res_test["Sharpe Ratio"], 2),
                "Test_Max_Drawdown_Pct": round(res_test["Max Drawdown %"], 2),
                "Independent_Train_Win": str(train_beats).upper(),
                "Independent_Test_Win": str(test_beats).upper(),
                "Final_Ablation_Verdict": verdict
            })

    t_elapsed = time.perf_counter() - t_start
    df_report = pd.DataFrame(flat_records)

    print("\n" + "=" * 105)
    print("                                SYSTEMATIC ABLATION MATRIX PERFORMANCE EVALUATION                             ")
    print("=" * 105)
    print(df_report.to_string(index=False))
    print("=" * 105)
    print(f"[BENCHMARK] Complete Ablation Suite executed in: {t_elapsed:.2f} seconds.\n")
    
    os.makedirs("logs", exist_ok=True)
    csv_out_path = "logs/ablation_performance_matrix.csv"
    df_report.to_csv(csv_out_path, index=False)
    print(f"[SYSTEM] Consolidated performance matrix cleanly exported to: {csv_out_path}")


if __name__ == "__main__":
    execute_ablation_matrix()