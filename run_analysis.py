"""
Module C: Analysis Pipeline Interface Linkage (V3.3 Multi-Strategy Core)
File Name: run_analysis.py
Role: Unified Presentation Execution Anchor with Terminal Stream, Institutional Tearsheet,
      Mandate Tag Resolution, and Dual-Mode Month-by-Month Correlation Analytics.
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Console Output Stream
"""
import os
import json
from typing import Optional, List, Dict, Any
import matplotlib
matplotlib.use('Agg')  # Force headless non-interactive rendering backend
import pandas as pd

from tearsheet import QuantTearsheet
import strategy
from strategy import ACTIVE_STRATEGY
from main import generate_production_filename_base


def analyze_central_portfolio():
    """
    Executes end-to-end institutional tearsheet analytics, visual plot exports,
    multi-strategy attribution, and month-by-month correlation heatmaps based on configured portfolio mode.
    """
    if not os.path.exists('configs/config_backtest.json'):
        print("[CRITICAL] Execution Aborted: configs/config_backtest.json missing from workspace root.")
        return
        
    with open('configs/config_backtest.json', 'r') as f:
        config = json.load(f)

    portfolio_mode = str(config.get("portfolio_mode", "SINGLE")).strip().upper()

    # Mandate Tag Boot Resolution
    mandate_cfg = config.get("investor_mandate", {})
    mandate_enabled = bool(mandate_cfg.get("enabled", False))
    selected_tier = str(mandate_cfg.get("selected_tier", "1"))
    mandate_tag = f"TIER{selected_tier}" if mandate_enabled else ""

    if portfolio_mode == "PORTFOLIO":
        port_settings = config.get("portfolio_strategy_settings", {})
        roster = port_settings.get("strategies", [])
        rebal_freq = str(port_settings.get("rebalancing_frequency", "3M")).strip().upper()

        roster_assets = []
        strat_names = []
        for s in roster:
            roster_assets.extend(s.get("target_assets", []))
            strat_names.append(str(s.get("strategy_id", "Strategy")))
            
        target_assets = list(dict.fromkeys(roster_assets))
        timeframe_ranks = {"1m": 1, "5m": 2, "15m": 3, "1h": 4, "4h": 5, "1d": 6}
        roster_tfs = [s.get("timeframe", "1d").strip().lower() for s in roster]
        timeframe = min(roster_tfs, key=lambda tf: timeframe_ranks.get(tf, 6)) if roster_tfs else "1d"

        joined_strat_name = "_".join(strat_names)
        file_prefix = generate_production_filename_base(
            joined_strat_name, timeframe, target_assets, 
            portfolio_mode="PORTFOLIO", rebal_freq=rebal_freq,
            mandate_tag=mandate_tag
        )
        display_name = f"Multi-Strategy Portfolio ({', '.join(strat_names)})"
    else:
        single_cfg = config.get("single_strategy_settings", {})
        strat_name = single_cfg.get("strategy_class", ACTIVE_STRATEGY.__name__)
        target_assets = single_cfg.get("target_assets", config.get("target_assets", []))
        timeframe = single_cfg.get("strategy_timeframe", config.get("strategy_timeframe", "4h")).strip().lower()
        rebal_freq = "NONE"
        roster = []

        file_prefix = generate_production_filename_base(
            strat_name, timeframe, target_assets, 
            portfolio_mode="SINGLE",
            mandate_tag=mandate_tag
        )
        display_name = strat_name

    equity_file = f"logs/single_run_{file_prefix}_equity_curve.csv"
    trade_file = f"logs/single_run_{file_prefix}_trade_log.csv"

    # Passive Defensive File Resolution: fallback to untagged baseline if tagged file is missing
    if not os.path.exists(equity_file):
        alt_prefix = generate_production_filename_base(
            strat_name if portfolio_mode != "PORTFOLIO" else joined_strat_name,
            timeframe, target_assets,
            portfolio_mode=portfolio_mode,
            rebal_freq=rebal_freq if portfolio_mode == "PORTFOLIO" else "",
            mandate_tag="" if mandate_tag else f"TIER{selected_tier}"
        )
        alt_equity = f"logs/single_run_{alt_prefix}_equity_curve.csv"
        if os.path.exists(alt_equity):
            equity_file = alt_equity
            trade_file = f"logs/single_run_{alt_prefix}_trade_log.csv"
            file_prefix = alt_prefix

    if not os.path.exists(equity_file):
        print(f"[CRITICAL] Execution Aborted: Expected curves file '{equity_file}' missing.")
        print("Please run 'python main.py configs/config_backtest.json validation' first to generate simulation logs.")
        return
        
    equity_df = pd.read_csv(equity_file)
    if 'Master_Date' in equity_df.columns:
        equity_df['Master_Date'] = pd.to_datetime(equity_df['Master_Date'])
        equity_df.set_index('Master_Date', inplace=True)
    else:
        equity_df.index = pd.to_datetime(equity_df.index)
    equity_df.sort_index(inplace=True)

    trades_df: Optional[pd.DataFrame] = None
    if os.path.exists(trade_file):
        trades_df = pd.read_csv(trade_file)
        if not trades_df.empty and 'Date' in trades_df.columns:
            trades_df['Date'] = pd.to_datetime(trades_df['Date'])

    tearsheet = QuantTearsheet(
        equity_df=equity_df, 
        trades_df=trades_df, 
        strategy_name=display_name,
        assets_list=target_assets,
        timeframe=timeframe,
        portfolio_mode=portfolio_mode,
        strategy_roster=roster,
        rebalance_freq=rebal_freq
    )
    
    # 1. Generate Core Performance Metrics & Baseline Institutional Plots
    tearsheet.generate_stats()
    tearsheet.plot_institutional_curves()
    tearsheet.plot_monthly_heatmaps()
    tearsheet.plot_yearly_performance()
    
    # 2. Portfolio-Specific Multi-Strategy Attribution Stack
    if portfolio_mode == "PORTFOLIO" or tearsheet.is_multistrat:
        print("[ANALYTICS] Decomposing Multi-Strategy Attribution Curves & Capital Allocation Shares...")
        tearsheet.plot_multistrategy_attribution()

    # 3. Mode-Specific Month-by-Month Correlation Heatmaps (Red = +1.0, Green <= 0.20)
    print("[ANALYTICS] Generating Month-by-Month Correlation Heatmap...")
    tearsheet.plot_monthly_correlation_matrix()

    # 4. Export Formatted Plain Text Institutional Tearsheet (Includes Avg Trade Duration)
    tearsheet.generate_text_report()
    
    report_path = f"logs/report_{tearsheet.generate_filename_base()}.txt"
    if os.path.exists(report_path):
        print("\n" + "=" * 78)
        print(f"      CONSOLIDATED PERFORMANCE RESULTS: {file_prefix}")
        print("=" * 78)
        with open(report_path, 'r', encoding='utf-8') as f:
            print(f.read())
    else:
        print(f"[SUCCESS] Complete performance statistics profiles written for {file_prefix}")


if __name__ == "__main__":
    analyze_central_portfolio()