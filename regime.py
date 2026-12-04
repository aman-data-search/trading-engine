"""
Module A: Market Regime Robustness Testing Framework (V2.1 Multi-Strategy Core)
File Name: regime.py
Role: Standalone Quantitative Regime-Conditioned Performance Diagnostic Asset for Single & Multi-Strategy Portfolios
Directives: Zero-Boilerplate, Passive Defensive Logging, Strict Decoupling, Verbatim Complete-File Rule
"""
import os
import sys
import json
from typing import Dict, Any, List
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

import strategy
from main import generate_production_filename_base

# MARKET REGIME PARAMS
REGIME_SMA_WINDOW_DAYS = 200   # 200-day Simple Moving Average threshold rule
TRADING_DAYS_PER_YEAR = 252    # Sharpe annualization basis (trading-day convention)


class MarketRegimeEngine:
    def __init__(self):
        print("[INIT] Igniting Standalone Market Regime Testing Suite (V2.1 Multi-Strategy Core)...")

        if not os.path.exists('configs/config_backtest.json'):
            print("[CRITICAL] configs/config_backtest.json missing from root workspace context.")
            sys.exit(1)

        with open('configs/config_backtest.json', 'r') as f:
            config = json.load(f)

        self.portfolio_mode = str(config.get("portfolio_mode", "SINGLE")).strip().upper()

        if self.portfolio_mode == "PORTFOLIO":
            port_settings = config.get("portfolio_strategy_settings", {})
            roster = port_settings.get("strategies", [])
            self.rebal_freq = str(port_settings.get("rebalancing_frequency", "3M")).strip().upper()

            roster_assets = []
            strat_names = []
            for s in roster:
                roster_assets.extend(s.get("target_assets", []))
                strat_names.append(str(s.get("strategy_id", "Strategy")))

            self.target_assets = list(dict.fromkeys(roster_assets))
            timeframe_ranks = {"1m": 1, "5m": 2, "15m": 3, "1h": 4, "4h": 5, "1d": 6}
            roster_tfs = [s.get("timeframe", "1d").strip().lower() for s in roster]
            self.timeframe = min(roster_tfs, key=lambda tf: timeframe_ranks.get(tf, 6)) if roster_tfs else "1d"

            joined_strat_name = "_".join(strat_names)
            self.display_strat_name = f"Multi-Strategy Portfolio ({', '.join(strat_names)})"
            file_prefix = generate_production_filename_base(
                joined_strat_name, self.timeframe, self.target_assets,
                portfolio_mode="PORTFOLIO", rebal_freq=self.rebal_freq
            )
        else:
            single_cfg = config.get("single_strategy_settings", {})
            strat_class_name = single_cfg.get("strategy_class", strategy.ACTIVE_STRATEGY.__name__)
            self.target_assets = single_cfg.get("target_assets", config.get("target_assets", []))
            self.timeframe = single_cfg.get("strategy_timeframe", config.get("strategy_timeframe", "4h")).strip().lower()
            self.rebal_freq = "NONE"
            self.display_strat_name = strat_class_name

            file_prefix = generate_production_filename_base(
                strat_class_name, self.timeframe, self.target_assets,
                portfolio_mode="SINGLE"
            )

        # Synchronized Target Execution Path Mappings
        self.equity_file = f"logs/single_run_{file_prefix}_equity_curve.csv"
        self.regime_matrix_csv = f"logs/portfolio_{file_prefix}_regime_matrix.csv"
        self.regime_plot_png = f"plots/portfolio_{file_prefix}_regime_performance.png"

        if not os.path.exists(self.equity_file):
            print(f"[CRITICAL ERROR] Portfolio Equity file missing: '{self.equity_file}'.")
            print("Please ensure you have executed a backtest pass first (python main.py configs/config_backtest.json validation).")
            sys.exit(1)

        try:
            self.eq_df = pd.read_csv(self.equity_file)
            if 'Master_Date' in self.eq_df.columns:
                self.eq_df['Master_Date'] = pd.to_datetime(self.eq_df['Master_Date'])
                self.eq_df.set_index('Master_Date', inplace=True)
            else:
                self.eq_df.index = pd.to_datetime(self.eq_df.index)
            self.eq_df.sort_index(inplace=True)

            print(f"[INGESTION SUCCESS] Loaded {len(self.eq_df)} steps from synchronized target: {self.equity_file}")
        except Exception as e:
            print(f"[CRITICAL INGESTION ERROR] Broken data stream schema detected: {e}")
            sys.exit(1)

        self.starting_balance = float(self.eq_df['Strategy_Equity'].iloc[0])

        if 'Benchmark_Equity' not in self.eq_df.columns:
            if 'Combined_Benchmark' in self.eq_df.columns:
                self.eq_df['Benchmark_Equity'] = self.eq_df['Combined_Benchmark']
            else:
                self.eq_df['Benchmark_Equity'] = self.starting_balance

    def execute_regime_matrix_analysis(self) -> pd.DataFrame:
        """
        Evaluates portfolio performance across Bull and Bear market regimes
        using a 200-day Simple Moving Average benchmark threshold filter.
        """
        print(f"[REGIME] Slicing Matrix for {self.display_strat_name} into Multi-Regime Performance cohorts...")
        if len(self.eq_df) < 2:
            return pd.DataFrame()

        time_delta_hours = (self.eq_df.index[1] - self.eq_df.index[0]).total_seconds() / 3600.0
        intervals_per_day = int(24.0 / time_delta_hours) if time_delta_hours > 0 else 24
        if intervals_per_day <= 0:
            intervals_per_day = 1
            
        sma_lookback_intervals = REGIME_SMA_WINDOW_DAYS * intervals_per_day
        annualization_factor = np.sqrt(intervals_per_day * TRADING_DAYS_PER_YEAR)

        benchmark_series = self.eq_df['Benchmark_Equity']
        benchmark_200_sma = benchmark_series.rolling(window=max(1, sma_lookback_intervals)).mean().bfill()

        self.eq_df['Market_Regime'] = np.where(benchmark_series >= benchmark_200_sma, "BULL", "BEAR")

        regime_records = []
        total_intervals = len(self.eq_df)
        plot_data = {
            'BULL': {'strat_ret': 0.0, 'bench_ret': 0.0, 'days': 0},
            'BEAR': {'strat_ret': 0.0, 'bench_ret': 0.0, 'days': 0}
        }

        for regime in ["BULL", "BEAR"]:
            regime_slice = self.eq_df[self.eq_df['Market_Regime'] == regime]
            if regime_slice.empty or len(regime_slice) < 2:
                continue

            time_share_pct = (len(regime_slice) / total_intervals) * 100.0
            day_count = int(len(regime_slice) / float(intervals_per_day)) if len(regime_slice) >= intervals_per_day else 1

            strat_ret = ((regime_slice['Strategy_Equity'].iloc[-1] / regime_slice['Strategy_Equity'].iloc[0]) - 1.0) * 100.0
            bench_ret = ((regime_slice['Benchmark_Equity'].iloc[-1] / regime_slice['Benchmark_Equity'].iloc[0]) - 1.0) * 100.0

            plot_data[regime]['strat_ret'] = strat_ret
            plot_data[regime]['bench_ret'] = bench_ret
            plot_data[regime]['days'] = day_count

            r_rets = regime_slice['Strategy_Equity'].pct_change().fillna(0.0)
            max_drawdown_pct = ((regime_slice['Strategy_Equity'] / regime_slice['Strategy_Equity'].cummax()) - 1.0).min() * 100.0

            std_ret = float(r_rets.std())
            sharpe = (float(r_rets.mean()) / std_ret) * annualization_factor if std_ret > 0 else 0.0

            gain_sum = float(r_rets[r_rets > 0].sum())
            loss_sum = float(abs(r_rets[r_rets < 0].sum()))
            profit_factor = (gain_sum / loss_sum) if loss_sum > 0 else 1.0

            regime_records.append({
                "Regime_Cohort": regime,
                "Days_Active": day_count,
                "Time_Share_Pct": round(time_share_pct, 2),
                "Strategy_Return_Pct": round(strat_ret, 2),
                "Benchmark_Return_Pct": round(bench_ret, 2),
                "Max_Drawdown_Pct": round(max_drawdown_pct, 2),
                "Sharpe_Ratio": round(sharpe, 2),
                "Profit_Factor": round(profit_factor, 2)
            })

        regime_df = pd.DataFrame(regime_records)
        os.makedirs("logs", exist_ok=True)
        regime_df.to_csv(self.regime_matrix_csv, index=False)
        print(f"[SYSTEM] Regime performance matrix exported to: {self.regime_matrix_csv}")

        self._plot_grouped_regime_comparison(plot_data)
        return regime_df

    def _plot_grouped_regime_comparison(self, data: Dict[str, Any]):
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 8), sharex=False)
        categories = ['System Portfolio', 'Market Buy & Hold']

        # --- SUBPLOT 1: BULL REGIME ---
        bull_vals = [data['BULL']['strat_ret'], data['BULL']['bench_ret']]
        ax1.bar(categories, bull_vals, color=['#2c3e50', '#4682B4'], edgecolor='black', width=0.35)
        ax1.axhline(0, color='black', linewidth=0.8)
        ax1.set_title(f"Bull Regime Performance ({data['BULL']['days']} Days)", fontsize=11, fontweight='bold')
        ax1.set_ylabel("Return (%)", fontsize=10, fontweight='bold')

        min_b1, max_b1 = min(bull_vals), max(bull_vals)
        range1 = max(max_b1 - min_b1, 10.0)
        y_bottom1 = min_b1 - range1 * 0.25 if min_b1 < 0 else -10.0
        y_top1 = max_b1 + range1 * 0.35 if max_b1 > 0 else 10.0
        ax1.set_ylim(y_bottom1, y_top1)

        for i, v in enumerate(bull_vals):
            offset1 = range1 * 0.03
            y_pos = v + offset1 if v >= 0 else v - offset1
            va = 'bottom' if v >= 0 else 'top'
            ax1.text(i, y_pos, f"{v:+.2f}%", ha='center', va=va, fontweight='bold', fontsize=10)

        # --- SUBPLOT 2: BEAR REGIME ---
        bear_vals = [data['BEAR']['strat_ret'], data['BEAR']['bench_ret']]
        ax2.bar(categories, bear_vals, color=['#2c3e50', '#4682B4'], edgecolor='black', width=0.35)
        ax2.axhline(0, color='black', linewidth=0.8)
        ax2.set_title(f"Bear Regime Performance ({data['BEAR']['days']} Days)", fontsize=11, fontweight='bold')
        ax2.set_ylabel("Return (%)", fontsize=10, fontweight='bold')

        min_b2, max_b2 = min(bear_vals), max(bear_vals)
        range2 = max(max_b2 - min_b2, 10.0)
        y_bottom2 = min_b2 - range2 * 0.25 if min_b2 < 0 else -10.0
        y_top2 = max_b2 + range2 * 0.35 if max_b2 > 0 else 10.0
        ax2.set_ylim(y_bottom2, y_top2)

        for i, v in enumerate(bear_vals):
            offset2 = range2 * 0.03
            y_pos = v + offset2 if v >= 0 else v - offset2
            va = 'bottom' if v >= 0 else 'top'
            ax2.text(i, y_pos, f"{v:+.2f}%", ha='center', va=va, fontweight='bold', fontsize=10)

        for ax in [ax1, ax2]:
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.grid(axis='y', linestyle=':', alpha=0.6)

        title_label = f"Market Regime Allocation Matrix Performance (200-SMA Threshold) | {self.display_strat_name}"
        fig.suptitle(title_label, fontsize=12, fontweight='bold', y=0.98)
        plt.tight_layout()
        os.makedirs("plots", exist_ok=True)
        plt.savefig(self.regime_plot_png, dpi=300, bbox_inches='tight')
        plt.close()
        print(f"[SYSTEM] Regime performance plot exported to: {self.regime_plot_png}")


if __name__ == "__main__":
    engine = MarketRegimeEngine()
    engine.execute_regime_matrix_analysis()