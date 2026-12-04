"""
Module B: Institutional Risk Analytics & Performance Tearsheet Engine (V3.7 Multi-Strategy Core)
File Name: tearsheet.py
Role: Universal Bidirectional FIFO Trade Ledger Matching, Realized Trade Profit Factor Analytics,
      Dynamic Timeline Annualization, Duration Analytics, Dual-Mode Correlation Heatmaps, Unitized NAV Attribution,
      and Institutional Segregated Managed Account (SMA) Risk Tier Mandate Compliance Auditing with Recovery Hysteresis.
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Dynamic Timestamp Annualization
"""
import os
import json
import datetime
import itertools
from typing import Dict, List, Any, Optional, Tuple
from collections import deque
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import seaborn as sns
import warnings

warnings.simplefilter(action='ignore', category=FutureWarning)
warnings.simplefilter(action='ignore', category=RuntimeWarning)


class QuantTearsheet:
    """
    Institutional Tearsheet & Performance Analytics Suite.
    Calculates risk-adjusted metrics, processes bidirectional FIFO round-trip trades,
    computes trade durations, tracks exposure, evaluates institutional risk mandate compliance,
    audits recovery hysteresis floors, and generates mode-specific month-by-month correlation heatmaps.
    """
    def __init__(self, equity_df: pd.DataFrame, trades_df: Optional[pd.DataFrame] = None, 
                 risk_free_rate: float = 0.04, periods_per_year: Optional[float] = None, 
                 strategy_name: str = "Strategy", assets_list: Optional[List[str]] = None, 
                 timeframe: str = "4h", portfolio_mode: str = "SINGLE",
                 strategy_roster: Optional[List[Dict[str, Any]]] = None,
                 rebalance_freq: str = "",
                 mandate_config: Optional[Dict[str, Any]] = None):
        self.equity_df = equity_df.copy()
        self.trades_df = trades_df.copy() if trades_df is not None and not trades_df.empty else None
        self.rf = float(risk_free_rate)
        self.strategy_name = strategy_name
        self.timeframe = str(timeframe).strip().lower()
        self.assets_list = assets_list if assets_list else ["UNKNOWN"]
        self.portfolio_mode = str(portfolio_mode).strip().upper()
        self.strategy_roster = strategy_roster if strategy_roster is not None else []
        self.rebalance_freq = str(rebalance_freq).strip().upper()
        self.execution_timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        
        if not isinstance(self.equity_df.index, pd.DatetimeIndex):
            if 'Master_Date' in self.equity_df.columns:
                self.equity_df['Master_Date'] = pd.to_datetime(self.equity_df['Master_Date'])
                self.equity_df.set_index('Master_Date', inplace=True)
            else:
                self.equity_df.index = pd.to_datetime(self.equity_df.index)
            
        if periods_per_year is not None and periods_per_year > 0:
            self.ppy = float(periods_per_year)
        else:
            self.ppy = self._infer_periods_per_year()

        # Institutional Risk Mandate Profile Resolution
        self.mandate_config = mandate_config
        if self.mandate_config is None:
            self._resolve_mandate_from_equity_df()
            
        # Discover individual virtual strategy equity and NAV columns
        self.strat_cols = [c for c in self.equity_df.columns if c.startswith("Strategy_") and c.endswith("_Equity") and c != "Strategy_Equity"]
        self.nav_cols = [c for c in self.equity_df.columns if c.startswith("Strategy_") and c.endswith("_NAV")]
        self.is_multistrat = len(self.strat_cols) > 0 or (self.portfolio_mode == "PORTFOLIO")

        self._calculate_base_returns_and_drawdowns()

    def _resolve_mandate_from_equity_df(self):
        """Introspects equity DataFrame metadata or local registry to recover active mandate constraints."""
        tier_val = None
        tier_name = ""
        if 'Mandate_Tier' in self.equity_df.columns:
            valid_tiers = self.equity_df['Mandate_Tier'].dropna()
            if not valid_tiers.empty:
                tier_val = str(valid_tiers.iloc[0])
        if 'Mandate_Name' in self.equity_df.columns:
            valid_names = self.equity_df['Mandate_Name'].dropna()
            if not valid_names.empty:
                tier_name = str(valid_names.iloc[0])

        if tier_val and os.path.exists('configs/risk_mandates.json'):
            try:
                with open('configs/risk_mandates.json', 'r') as f:
                    reg = json.load(f).get('tiers', {})
                if tier_val in reg:
                    self.mandate_config = reg[tier_val].copy()
                    self.mandate_config['enabled'] = True
                    self.mandate_config['tier_id'] = tier_val
            except Exception:
                pass

        if self.mandate_config is None and tier_val:
            self.mandate_config = {
                'enabled': True,
                'tier_id': tier_val,
                'name': tier_name or f"Tier {tier_val}",
                'recovery_drawdown_ratio': 0.50
            }

    def _infer_periods_per_year(self) -> float:
        """
        Calculates exact annualization factor dynamically based on the median time delta
        between consecutive records in equity_df. Eliminates frequency-mismatch distortion.
        """
        if len(self.equity_df) > 2:
            sample_n = min(1000, len(self.equity_df))
            deltas = pd.Series(self.equity_df.index[:sample_n]).diff().dropna().dt.total_seconds()
            median_step = float(deltas.median()) if not deltas.empty else 0.0
            
            if median_step > 0.0:
                return float((365.25 * 86400.0) / median_step)

        # Fallback mapping based on configured timeframe
        tf = self.timeframe
        mapping = {
            "1m": 525600.0, "1min": 525600.0,
            "5m": 105120.0, "5min": 105120.0,
            "15m": 35040.0, "15min": 35040.0,
            "1h": 8760.0, "1hour": 8760.0, "60m": 8760.0,
            "4h": 2190.0, "4hour": 2190.0, "240m": 2190.0,
            "1d": 365.25, "1day": 365.25, "daily": 365.25
        }
        return mapping.get(tf, 525600.0)

    def _calculate_base_returns_and_drawdowns(self):
        self.equity_df['Returns'] = self.equity_df['Strategy_Equity'].pct_change().fillna(0.0)
        self.equity_df['Cum_Max'] = self.equity_df['Strategy_Equity'].cummax()
        self.equity_df['Drawdown'] = (self.equity_df['Strategy_Equity'] / self.equity_df['Cum_Max']) - 1.0

        if 'Combined_Benchmark' not in self.equity_df.columns:
            if 'Benchmark_Equity' in self.equity_df.columns:
                self.equity_df['Combined_Benchmark'] = self.equity_df['Benchmark_Equity']
            else:
                internal_cols = {'Strategy_Equity', 'Returns', 'Cum_Max', 'Drawdown', 'Portfolio_Cash', 'SPY_Benchmark', 'Combined_Benchmark', 'Benchmark_Equity', 'Mandate_State', 'Mandate_Drawdown', 'Peak_Equity', 'Mandate_Tier', 'Mandate_Name'}
                asset_cols = [c for c in self.assets_list if c in self.equity_df.columns]
                if not asset_cols:
                    asset_cols = [c for c in self.equity_df.columns if c not in internal_cols and pd.api.types.is_numeric_dtype(self.equity_df[c])]
                
                initial_eq = self.equity_df['Strategy_Equity'].iloc[0] if len(self.equity_df) > 0 else 1.0
                if asset_cols:
                    n_assets = len(asset_cols)
                    alloc_per_asset = initial_eq / n_assets
                    bench_series = pd.Series(0.0, index=self.equity_df.index)
                    for col in asset_cols:
                        first_val = self.equity_df[col].iloc[0]
                        if first_val > 0:
                            bench_series += alloc_per_asset * (self.equity_df[col] / first_val)
                        else:
                            bench_series += alloc_per_asset
                    self.equity_df['Combined_Benchmark'] = bench_series
                else:
                    self.equity_df['Combined_Benchmark'] = initial_eq

        for col in self.strat_cols:
            ret_col = col.replace("_Equity", "_Returns")
            self.equity_df[ret_col] = self.equity_df[col].pct_change().fillna(0.0)

    def _calculate_exposure_profile(self) -> Tuple[float, float]:
        if self.trades_df is None or self.trades_df.empty or 'Position_Units' not in self.trades_df.columns:
            self.equity_df['Gross_Exposure'] = 0.0
            self.equity_df['Net_Exposure'] = 0.0
            return 0.0, 0.0

        long_notional = pd.Series(0.0, index=self.equity_df.index)
        short_notional = pd.Series(0.0, index=self.equity_df.index)

        symbols = self.trades_df['Symbol'].unique()
        for sym in symbols:
            sym_trades = self.trades_df[self.trades_df['Symbol'] == sym].copy()
            if 'Date' in sym_trades.columns:
                sym_trades.set_index('Date', inplace=True)
            
            sym_trades = sym_trades[~sym_trades.index.duplicated(keep='last')]
            combined_index = self.equity_df.index.union(sym_trades.index).sort_values()
            
            units = sym_trades['Position_Units'].reindex(combined_index).ffill().reindex(self.equity_df.index).fillna(0.0)
            prices = sym_trades['Fill_Price'].reindex(combined_index).ffill().reindex(self.equity_df.index).fillna(0.0)
            
            notional = units * prices
            long_notional += np.where(units > 0, notional, 0.0)
            short_notional += np.where(units < 0, abs(notional), 0.0)
            
        gross_exposure = (long_notional + short_notional) / self.equity_df['Strategy_Equity']
        net_exposure = (long_notional - short_notional) / self.equity_df['Strategy_Equity']
        
        self.equity_df['Gross_Exposure'] = gross_exposure
        self.equity_df['Net_Exposure'] = net_exposure

        avg_gross = float(gross_exposure.mean() * 100.0)
        avg_net = float(net_exposure.mean() * 100.0)
        
        return avg_gross, avg_net

    def _calculate_gini_coefficient(self, returns: pd.Series) -> float:
        cleaned = returns[returns != 0].abs().values
        if len(cleaned) < 2:
            return 0.0
        sorted_cleaned = np.sort(cleaned)
        n = len(sorted_cleaned)
        index = np.arange(1, n + 1)
        return float((np.sum((2 * index - n - 1) * sorted_cleaned)) / (n * np.sum(sorted_cleaned)))

    def _calculate_max_streak(self, condition_array: np.ndarray) -> int:
        if len(condition_array) == 0:
            return 0
        bounded = np.concatenate(([False], condition_array, [False]))
        idx = np.where(bounded[1:] != bounded[:-1])[0]
        lengths = idx[1::2] - idx[::2]
        return int(lengths.max()) if len(lengths) > 0 else 0

    def _process_bidirectional_round_trips(self) -> List[Dict[str, Any]]:
        """
        FIFO Inventory Matching Engine with unit decrementing support, flat-closure anchoring,
        and rounding-dust purging. Supports partial fills, trims, and multi-entry closures
        without leaking residual dust across separate trades.
        """
        if self.trades_df is None or self.trades_df.empty:
            return []

        inventory: Dict[str, deque] = {}
        round_trips = []

        for _, row in self.trades_df.iterrows():
            symbol = str(row.get('Symbol', 'UNKNOWN'))
            action = str(row.get('Action', '')).strip().upper()
            price = float(row.get('Fill_Price', 0.0))
            units = float(row.get('Units', 0.0))
            pos_units = float(row.get('Position_Units', np.nan))
            date_val = pd.to_datetime(row.get('Date', ''))

            if symbol not in inventory:
                inventory[symbol] = deque()

            is_open_buy = action in ['BUY', 'BUY_TO_OPEN'] and units > 0
            is_open_sell = (action in ['SELL', 'SELL_TO_OPEN'] and units < 0) or action == 'SELL_TO_OPEN'
            is_close_sell = action in ['SELL_TO_CLOSE', 'SELL_SCALE_DOWN']
            is_close_buy = action in ['BUY_TO_COVER', 'BUY_SCALE_DOWN']

            is_full_flat_close = (action in ['SELL_TO_CLOSE', 'BUY_TO_COVER']) or (not np.isnan(pos_units) and abs(pos_units) < 1e-6)

            # Case A: Buy Order (May close short lots first, then accumulate long inventory)
            if is_open_buy or is_close_buy:
                remaining_buy_units = abs(units)
                while remaining_buy_units > 1e-8 and inventory[symbol] and not inventory[symbol][0]['is_long']:
                    short_lot = inventory[symbol][0]
                    short_lots_remaining = sum(1 for item in inventory[symbol] if not item['is_long'])

                    if is_close_buy and is_full_flat_close and short_lots_remaining == 1 and abs(short_lot['units'] - remaining_buy_units) < 1e-3:
                        matched_units = short_lot['units']
                    else:
                        matched_units = min(short_lot['units'], remaining_buy_units)

                    pnl = (short_lot['price'] - price) * matched_units
                    dur_hours = max(0.0, (date_val - short_lot['date']).total_seconds() / 3600.0)

                    if matched_units > 1e-7:
                        round_trips.append({
                            'Date': date_val, 'Symbol': symbol, 'Action': 'BUY_TO_COVER',
                            'Realized_PnL': pnl, 'Duration_Hours': dur_hours
                        })

                    short_lot['units'] -= matched_units
                    remaining_buy_units -= matched_units
                    if short_lot['units'] < 1e-8:
                        inventory[symbol].popleft()

                if is_close_buy and is_full_flat_close:
                    while inventory[symbol] and not inventory[symbol][0]['is_long']:
                        inventory[symbol].popleft()

                if is_open_buy and remaining_buy_units > 1e-8:
                    inventory[symbol].append({
                        'price': price, 'units': remaining_buy_units,
                        'action': action, 'date': date_val, 'is_long': True
                    })

            # Case B: Sell Order (May close long lots first, then accumulate short inventory)
            elif is_open_sell or is_close_sell:
                remaining_sell_units = abs(units)
                while remaining_sell_units > 1e-8 and inventory[symbol] and inventory[symbol][0]['is_long']:
                    long_lot = inventory[symbol][0]
                    long_lots_remaining = sum(1 for item in inventory[symbol] if item['is_long'])

                    if is_close_sell and is_full_flat_close and long_lots_remaining == 1 and abs(long_lot['units'] - remaining_sell_units) < 1e-3:
                        matched_units = long_lot['units']
                    else:
                        matched_units = min(long_lot['units'], remaining_sell_units)

                    pnl = (price - long_lot['price']) * matched_units
                    dur_hours = max(0.0, (date_val - long_lot['date']).total_seconds() / 3600.0)

                    if matched_units > 1e-7:
                        round_trips.append({
                            'Date': date_val, 'Symbol': symbol, 'Action': 'SELL_TO_CLOSE',
                            'Realized_PnL': pnl, 'Duration_Hours': dur_hours
                        })

                    long_lot['units'] -= matched_units
                    remaining_sell_units -= matched_units
                    if long_lot['units'] < 1e-8:
                        inventory[symbol].popleft()

                if is_close_sell and is_full_flat_close:
                    while inventory[symbol] and inventory[symbol][0]['is_long']:
                        inventory[symbol].popleft()

                if is_open_sell and remaining_sell_units > 1e-8:
                    inventory[symbol].append({
                        'price': price, 'units': remaining_sell_units,
                        'action': action, 'date': date_val, 'is_long': False
                    })

        return round_trips

    def generate_stats(self) -> Dict[str, Any]:
        stats = {}
        eq = self.equity_df['Strategy_Equity']
        rets = self.equity_df['Returns']
        dd = self.equity_df['Drawdown']
        
        initial_eq = float(eq.iloc[0]) if len(eq) > 0 else 1.0
        final_eq = float(eq.iloc[-1]) if len(eq) > 0 else 1.0
        
        stats['Net Profit %'] = ((final_eq / initial_eq) - 1.0) * 100.0
        stats['Max Drawdown %'] = float(dd.min() * 100.0)
        
        days_active = max((self.equity_df.index[-1] - self.equity_df.index[0]).days, 1)
        years = days_active / 365.25
        if years > 0 and initial_eq > 0 and final_eq > 0:
            stats['CAGR %'] = (((final_eq / initial_eq) ** (1.0 / years)) - 1.0) * 100.0
        else:
            stats['CAGR %'] = -100.0 if final_eq <= 0 else 0.0
        
        mean_ret = float(rets.mean())
        std_ret = float(rets.std())
        
        stats['Sharpe Ratio'] = ((mean_ret - (self.rf / self.ppy)) / std_ret) * np.sqrt(self.ppy) if std_ret > 0 else 0.0
        
        downside_rets = rets[rets < 0]
        downside_std = float(downside_rets.std())
        stats['Sortino Ratio'] = ((mean_ret - (self.rf / self.ppy)) / downside_std) * np.sqrt(self.ppy) if downside_std > 0 else 0.0
        stats['Calmar Ratio'] = stats['CAGR %'] / abs(stats['Max Drawdown %']) if stats['Max Drawdown %'] != 0 else 0.0

        bench_eq = self.equity_df['Combined_Benchmark']
        bench_rets = bench_eq.pct_change().fillna(0.0)
        bench_cum_max = bench_eq.cummax()
        bench_dd = (bench_eq / bench_cum_max) - 1.0 if (bench_cum_max > 0).all() else pd.Series(0.0, index=bench_eq.index)
        
        bench_initial = float(bench_eq.iloc[0]) if len(bench_eq) > 0 else 1.0
        bench_final = float(bench_eq.iloc[-1]) if len(bench_eq) > 0 else 1.0
        
        stats['Benchmark Net Profit %'] = ((bench_final / bench_initial) - 1.0) * 100.0 if bench_initial > 0 else 0.0
        stats['Benchmark Max Drawdown %'] = float(bench_dd.min() * 100.0)
        stats['Benchmark CAGR %'] = (((bench_final / bench_initial) ** (1.0 / years)) - 1.0) * 100.0 if years > 0 and bench_initial > 0 and bench_final > 0 else 0.0
        
        bench_mean_ret = float(bench_rets.mean())
        bench_std_ret = float(bench_rets.std())
        stats['Benchmark Sharpe'] = ((bench_mean_ret - (self.rf / self.ppy)) / bench_std_ret) * np.sqrt(self.ppy) if bench_std_ret > 0 else 0.0
        
        bench_downside_rets = bench_rets[bench_rets < 0]
        bench_downside_std = float(bench_downside_rets.std())
        stats['Benchmark Sortino'] = ((bench_mean_ret - (self.rf / self.ppy)) / bench_downside_std) * np.sqrt(self.ppy) if bench_downside_std > 0 else 0.0
        stats['Benchmark Calmar'] = stats['Benchmark CAGR %'] / abs(stats['Benchmark Max Drawdown %']) if stats['Benchmark Max Drawdown %'] != 0 else 0.0
        
        avg_gross, avg_net = self._calculate_exposure_profile()
        stats['Avg Gross Exposure %'] = avg_gross
        stats['Avg Net Exposure %'] = avg_net

        stats['95% Parametric VaR'] = (mean_ret - 1.645 * std_ret) * 100.0
        stats['99% Intraday VaR'] = (mean_ret - 2.326 * std_ret) * 100.0
        
        sorted_rets = np.sort(rets.values)
        if len(sorted_rets) > 0:
            var_idx_99 = int(0.01 * len(sorted_rets))
            stats['CVaR (99%)'] = float(sorted_rets[:max(1, var_idx_99)].mean() * 100.0)
        else:
            stats['CVaR (99%)'] = 0.0
            
        stats['Skewness'] = float(rets.skew())
        stats['Kurtosis'] = float(rets.kurt())
        stats['Gini_Coefficient'] = self._calculate_gini_coefficient(rets)
        
        gain_sum = float(rets[rets > 0].sum())
        loss_sum = float(abs(rets[rets < 0].sum()))
        stats['Daily Return GPR'] = (gain_sum / loss_sum) if loss_sum > 0 else 1.0
        stats['GPR'] = stats['Daily Return GPR']
        
        is_underwater = dd < 0
        if is_underwater.any():
            step_divisor = self.ppy / 365.25
            stats['Max Recovery Time (Days)'] = float((is_underwater.groupby((~is_underwater).cumsum()).sum().max()) / step_divisor)
        else:
            stats['Max Recovery Time (Days)'] = 0.0
            
        # Trade Duration & FIFO Ledger Processing
        round_trips = self._process_bidirectional_round_trips()
        total_closed_trades = len(round_trips)
        stats['Total Closed Trades'] = total_closed_trades

        if total_closed_trades > 0:
            pnls = np.array([t['Realized_PnL'] for t in round_trips], dtype=np.float64)
            durations_h = np.array([t.get('Duration_Hours', 0.0) for t in round_trips], dtype=np.float64)
            wins = pnls[pnls > 0]
            losses = pnls[pnls < 0]
            
            win_count = len(wins)
            loss_count = len(losses)
            
            win_rate = (win_count / total_closed_trades) * 100.0
            gross_win = float(wins.sum()) if win_count > 0 else 0.0
            gross_loss = float(abs(losses.sum())) if loss_count > 0 else 0.0
            
            stats['Profit Factor'] = (gross_win / gross_loss) if gross_loss > 0 else (999.0 if gross_win > 0 else 1.0)
            
            avg_win = float(wins.mean()) if win_count > 0 else 0.0
            avg_loss = float(abs(losses.mean())) if loss_count > 0 else 0.0
            avg_rr = (avg_win / avg_loss) if avg_loss > 0 else 0.0
            
            wr_dec = win_rate / 100.0
            expectancy_r = (wr_dec * avg_rr) - (1.0 - wr_dec) if avg_loss > 0 else 0.0
            
            avg_dur_hours = float(durations_h.mean())
            avg_dur_days = avg_dur_hours / 24.0
            
            stats['Win Rate %'] = win_rate
            stats['Avg Win Amt'] = avg_win
            stats['Avg Loss Amt'] = -avg_loss
            stats['Avg RR Ratio'] = avg_rr
            stats['Expectancy R'] = expectancy_r
            stats['Max Win Single'] = float(wins.max()) if win_count > 0 else 0.0
            stats['Max Loss Single'] = float(losses.min()) if loss_count > 0 else 0.0
            stats['Max Consecutive Wins'] = self._calculate_max_streak(pnls > 0)
            stats['Max Consecutive Losses'] = self._calculate_max_streak(pnls < 0)
            stats['Avg Trade Duration (Days)'] = avg_dur_days
            stats['Avg Trade Duration (Hours)'] = avg_dur_hours
        else:
            stats['Profit Factor'] = 1.0
            self._fill_empty_trade_stats(stats)
            
        stats['ECR'] = stats['Net Profit %'] / abs(stats['Max Drawdown %']) if stats['Max Drawdown %'] != 0 else 0.0
        stats['Martin Ratio'] = stats['CAGR %'] / (abs(stats['Max Drawdown %']) + 1e-6)
        stats['Darwinex Ratio'] = stats['CAGR %'] / abs(stats['Max Drawdown %']) if stats['Max Drawdown %'] != 0 else 0.0
        stats['Rolling VaR Volatility'] = float(rets.rolling(window=min(240, len(rets))).std().std() * np.sqrt(self.ppy))
        
        # Individual Strategy Capital & Performance Attribution
        if self.strat_cols:
            stats['Individual_Strategies'] = {}
            for col in self.strat_cols:
                s_id = col.replace("Strategy_", "").replace("_Equity", "")
                s_eq = self.equity_df[col]
                s_init = float(s_eq.iloc[0]) if len(s_eq) > 0 and s_eq.iloc[0] > 0 else 1.0
                s_final = float(s_eq.iloc[-1]) if len(s_eq) > 0 else 1.0
                s_net_pct = ((s_final / s_init) - 1.0) * 100.0
                
                nav_col = f"Strategy_{s_id}_NAV"
                if nav_col in self.equity_df.columns:
                    s_perf_series = self.equity_df[nav_col]
                else:
                    s_perf_series = s_eq
                
                s_cum_max = s_perf_series.cummax()
                s_dd = ((s_perf_series / s_cum_max) - 1.0).min() * 100.0
                s_rets = s_perf_series.pct_change().fillna(0.0)
                s_mean = float(s_rets.mean())
                s_std = float(s_rets.std())
                s_sharpe = ((s_mean - (self.rf / self.ppy)) / s_std) * np.sqrt(self.ppy) if s_std > 0 else 0.0
                
                stats['Individual_Strategies'][s_id] = {
                    'Initial_Equity': s_init,
                    'Ending_Equity': s_final,
                    'Net_Profit_%': s_net_pct,
                    'Max_Drawdown_%': s_dd,
                    'Sharpe_Ratio': s_sharpe
                }

        # Institutional Mandate Compliance & Risk Tier Audit
        if self.mandate_config and self.mandate_config.get('enabled'):
            tier_name = str(self.mandate_config.get('name', 'Tier ' + str(self.mandate_config.get('tier_id', '1'))))
            scale_factor = float(self.mandate_config.get('exposure_scale_factor', 1.0))
            max_dd_limit = float(self.mandate_config.get('max_peak_drawdown_limit', -0.16))
            warn_ratio = float(self.mandate_config.get('warning_drawdown_ratio', 0.70))
            rec_ratio = float(self.mandate_config.get('recovery_drawdown_ratio', 0.50))
            target_vol = float(self.mandate_config.get('target_annual_vol', 0.14))
            target_gross = float(self.mandate_config.get('target_gross_exposure_pct', 28.7))

            max_dd_limit_pct = max_dd_limit * 100.0
            warn_thresh_pct = max_dd_limit_pct * warn_ratio
            rec_thresh_pct = warn_thresh_pct * (1.0 - rec_ratio)
            actual_dd_pct = stats['Max Drawdown %']
            safety_cushion_pct = actual_dd_pct - max_dd_limit_pct

            warn_count = 0
            cease_count = 0
            final_state = 0
            state_1_liquidations = 0

            if 'Mandate_State' in self.equity_df.columns:
                m_states = self.equity_df['Mandate_State'].values
                warn_count = int(np.sum(m_states == 1))
                cease_count = int(np.sum(m_states == 2))
                final_state = int(m_states[-1]) if len(m_states) > 0 else 0

                # Calculate explicit State 0 -> State 1 entry transition events
                if len(m_states) > 1:
                    transitions_to_state_1 = (m_states[:-1] == 0) & (m_states[1:] == 1)
                    state_1_liquidations = int(np.sum(transitions_to_state_1))
                    if m_states[0] == 1:
                        state_1_liquidations += 1
                elif len(m_states) == 1 and m_states[0] == 1:
                    state_1_liquidations = 1
            else:
                warn_count = int(np.sum(self.equity_df['Drawdown'] <= (max_dd_limit * warn_ratio)))
                cease_count = int(np.sum(self.equity_df['Drawdown'] <= max_dd_limit))
                final_state = 2 if cease_count > 0 else (1 if warn_count > 0 else 0)
                state_1_liquidations = 1 if warn_count > 0 else 0

            stats['Mandate_Audit'] = {
                'Active': True,
                'Name': tier_name,
                'Tier_ID': str(self.mandate_config.get('tier_id', '1')),
                'Exposure_Scale': scale_factor,
                'Target_Gross_Exp_%': target_gross,
                'Max_DD_Limit_%': max_dd_limit_pct,
                'Warning_Threshold_%': warn_thresh_pct,
                'Recovery_Threshold_%': rec_thresh_pct,
                'Recovery_Ratio_%': rec_ratio * 100.0,
                'Target_Annual_Vol_%': target_vol * 100.0,
                'Safety_Cushion_%': safety_cushion_pct,
                'Warning_Count_Bars': warn_count,
                'State_1_Liquidations': state_1_liquidations,
                'Cease_Breached': cease_count > 0,
                'Final_State_Code': final_state,
                'Final_State_Str': "STATE 0: NORMAL" if final_state == 0 else ("STATE 1: WARNING (DE-RISKED)" if final_state == 1 else "STATE 2: CEASED (FROZEN)")
            }

        return stats

    def _fill_empty_trade_stats(self, stats: Dict[str, Any]):
        stats['Total Closed Trades'] = 0
        stats['Win Rate %'] = 0.0
        stats['Avg Win Amt'] = 0.0
        stats['Avg Loss Amt'] = 0.0
        stats['Avg RR Ratio'] = 0.0
        stats['Expectancy R'] = 0.0
        stats['Max Win Single'] = 0.0
        stats['Max Loss Single'] = 0.0
        stats['Max Consecutive Wins'] = 0
        stats['Max Consecutive Losses'] = 0
        stats['Avg Trade Duration (Days)'] = 0.0
        stats['Avg Trade Duration (Hours)'] = 0.0

    def generate_filename_base(self) -> str:
        assets_string = "_".join(self.assets_list).replace(".cash", "")
        if self.portfolio_mode == "PORTFOLIO":
            rebal_tag = self.rebalance_freq if self.rebalance_freq else "NONE"
            return f"PORTFOLIO_{rebal_tag}_{self.strategy_name}_{assets_string}"
        else:
            return f"{self.strategy_name}_{self.timeframe.upper()}_{assets_string}"

    def plot_institutional_curves(self):
        if len(self.equity_df) > 25000:
            render_df = self.equity_df.resample('1h').last().dropna()
        else:
            render_df = self.equity_df.copy()

        fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(14, 12), gridspec_kw={'height_ratios': [3, 1, 1]}, sharex=True)
        mode_label = "Multi-Strategy Portfolio" if self.portfolio_mode == "PORTFOLIO" else self.strategy_name
        fig.suptitle(f"Institutional Capital Profile | {mode_label} ({self.timeframe.upper()})", fontsize=14, fontweight='bold')

        ax1_strat = ax1.twinx()
        strat_base = render_df['Strategy_Equity'].iloc[0]
        strat_pct_return = ((render_df['Strategy_Equity'] / strat_base) - 1.0) * 100.0
        
        line1 = ax1_strat.plot(render_df.index, strat_pct_return, label='Strategy Engine M2M (%)', color='#1f77b4', linewidth=2.0)
        max_deviation = max(abs(strat_pct_return.min()), abs(strat_pct_return.max())) * 1.1
        if max_deviation == 0: 
            max_deviation = 1.0
        ax1_strat.set_ylim(-max_deviation, max_deviation)
        ax1_strat.set_ylabel('Strategy Return (%)', color='#1f77b4', fontsize=11, fontweight='bold')
        ax1_strat.tick_params(axis='y', labelcolor='#1f77b4')
        
        lines_bench = []
        if 'Combined_Benchmark' in render_df.columns:
            bench_base = render_df['Combined_Benchmark'].iloc[0]
            bench_pct_return = ((render_df['Combined_Benchmark'] / bench_base) - 1.0) * 100.0
            l2 = ax1.plot(render_df.index, bench_pct_return, label='Buy & Hold Universe Benchmark (1/N) (%)', color='#ff7f0e', linewidth=1.5, alpha=0.85)
            lines_bench.extend(l2)
            
        if 'SPY_Benchmark' in render_df.columns:
            spy_base = render_df['SPY_Benchmark'].iloc[0]
            spy_pct_return = ((render_df['SPY_Benchmark'] / spy_base) - 1.0) * 100.0
            l3 = ax1.plot(render_df.index, spy_pct_return, label='S&P 500 Opportunity Cost (SPY) (%)', color='#2ca02c', linewidth=1.5, linestyle='--', alpha=0.85)
            lines_bench.extend(l3)

        all_bench_data = []
        if 'Combined_Benchmark' in render_df.columns: 
            all_bench_data.append(((render_df['Combined_Benchmark'] / render_df['Combined_Benchmark'].iloc[0]) - 1.0) * 100.0)
        if 'SPY_Benchmark' in render_df.columns: 
            all_bench_data.append(((render_df['SPY_Benchmark'] / render_df['SPY_Benchmark'].iloc[0]) - 1.0) * 100.0)
        
        if all_bench_data:
            combined_bench_series = pd.concat(all_bench_data)
            max_bench_dev = max(abs(combined_bench_series.min()), abs(combined_bench_series.max())) * 1.1
            ax1.set_ylim(-max_bench_dev, max_bench_dev)

        ax1.set_ylabel('Benchmark Return (%)', fontsize=11, fontweight='bold')
        ax1.grid(True, linestyle=':', alpha=0.6)
        
        all_lines = line1 + lines_bench
        all_labels = [l.get_label() for l in all_lines]
        ax1.legend(all_lines, all_labels, loc='upper left', shadow=True)

        render_dd = render_df['Drawdown'] * 100.0
        ax2.fill_between(render_df.index, render_dd, 0, color='#d62728', alpha=0.25)
        ax2.plot(render_df.index, render_dd, color='#d62728', linewidth=1.0)
        ax2.set_ylabel('Peak Drawdown (%)', fontsize=11, fontweight='bold')
        ax2.grid(True, linestyle=':', alpha=0.6)

        # Plot Institutional Mandate Governance Thresholds & Recovery Floor if active
        if self.mandate_config and self.mandate_config.get('enabled'):
            max_dd_limit_pct = float(self.mandate_config.get('max_peak_drawdown_limit', -0.16)) * 100.0
            warn_ratio = float(self.mandate_config.get('warning_drawdown_ratio', 0.70))
            rec_ratio = float(self.mandate_config.get('recovery_drawdown_ratio', 0.50))
            warn_thresh_pct = max_dd_limit_pct * warn_ratio
            rec_thresh_pct = warn_thresh_pct * (1.0 - rec_ratio)

            ax2.axhline(rec_thresh_pct, color='#27ae60', linestyle=':', linewidth=1.4, label=f"Mandate Recovery Target ({rec_thresh_pct:.1f}%)")
            ax2.axhline(warn_thresh_pct, color='#f39c12', linestyle='--', linewidth=1.3, label=f"Mandate Warning 70% ({warn_thresh_pct:.1f}%)")
            ax2.axhline(max_dd_limit_pct, color='#c0392b', linestyle='-', linewidth=1.5, label=f"Mandate Cease 100% ({max_dd_limit_pct:.1f}%)")
            ax2.legend(loc='lower left', fontsize=9, shadow=True)
            min_cur_dd = min(render_dd.min(), max_dd_limit_pct * 1.15)
            ax2.set_ylim(min_cur_dd, 2.0)

        if 'Gross_Exposure' in render_df.columns and 'Net_Exposure' in render_df.columns:
            ax3.plot(render_df.index, render_df['Gross_Exposure'] * 100.0, label='Gross Exposure (%)', color='purple', linewidth=1.2)
            ax3.plot(render_df.index, render_df['Net_Exposure'] * 100.0, label='Net Exposure (%)', color='teal', linewidth=1.2, linestyle='--')
            ax3.set_ylabel('Exposure %', fontsize=11, fontweight='bold')
            ax3.legend(loc='upper left', shadow=True)
        else:
            ax3.text(0.5, 0.5, "Exposure Data Unavailable", horizontalalignment='center', verticalalignment='center', transform=ax3.transAxes)

        ax3.set_xlabel('Timeline Intervals', fontsize=11, fontweight='bold')
        ax3.grid(True, linestyle=':', alpha=0.6)
        ax3.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))
        plt.xticks(rotation=30)

        plt.tight_layout()
        os.makedirs("plots", exist_ok=True)
        out_name = f"plots/eq_profile_{self.generate_filename_base()}.png"
        plt.savefig(out_name, dpi=300, bbox_inches='tight')
        plt.close()

    def plot_monthly_heatmaps(self):
        initial_eq = self.equity_df['Strategy_Equity'].iloc[0]
        monthly_eq = self.equity_df['Strategy_Equity'].resample('ME').last() if hasattr(pd.Series, 'resample') else self.equity_df['Strategy_Equity'].resample('M').last()
        
        extended_eq = pd.concat([pd.Series([initial_eq], index=[self.equity_df.index[0] - pd.Timedelta(days=1)]), monthly_eq])
        monthly_ret = extended_eq.pct_change().iloc[1:] * 100.0
        monthly_ret.index = monthly_eq.index
        
        monthly_dd = self.equity_df['Drawdown'].resample('ME').min().fillna(0.0) * 100.0 if hasattr(pd.Series, 'resample') else self.equity_df['Drawdown'].resample('M').min().fillna(0.0) * 100.0
        
        ret_df = pd.DataFrame({'Returns': monthly_ret, 'Year': monthly_ret.index.year, 'Month': monthly_ret.index.month})
        ret_pivot = ret_df.pivot_table(index='Year', columns='Month', values='Returns', aggfunc='last').reindex(columns=range(1, 13))
        
        dd_df = pd.DataFrame({'Drawdown': monthly_dd, 'Year': monthly_dd.index.year, 'Month': monthly_dd.index.month})
        dd_pivot = dd_df.pivot_table(index='Year', columns='Month', values='Drawdown', aggfunc='min').reindex(columns=range(1, 13))

        mask = ret_pivot.isna()
        ret_pivot = ret_pivot.fillna(0.0)
        dd_pivot = dd_pivot.fillna(0.0)

        month_labels = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 10))
        
        sns.heatmap(ret_pivot, annot=True, fmt=".2f", cmap="RdYlGn", center=0, ax=ax1, cbar_kws={'label': 'Return %'}, linewidths=.5, mask=mask)
        ax1.set_title('Monthly Returns (%)', fontsize=12, fontweight='bold')
        ax1.set_xticklabels(month_labels)
        
        sns.heatmap(dd_pivot, annot=True, fmt=".2f", cmap="Reds_r", vmax=0, ax=ax2, cbar_kws={'label': 'Drawdown %'}, linewidths=.5, mask=mask)
        ax2.set_title('Maximum Monthly Drawdown (%)', fontsize=12, fontweight='bold')
        ax2.set_xticklabels(month_labels)
        
        plt.tight_layout()
        out_name = f"plots/heatmap_{self.generate_filename_base()}.png"
        plt.savefig(out_name, dpi=300, bbox_inches='tight')
        plt.close()

    def plot_yearly_performance(self):
        years = sorted(self.equity_df.index.year.unique())
        yearly_stats = []
        
        prev_end_strat = self.equity_df['Strategy_Equity'].iloc[0]
        has_bench = 'Combined_Benchmark' in self.equity_df.columns
        prev_end_bench = self.equity_df['Combined_Benchmark'].iloc[0] if has_bench else prev_end_strat
        
        for yr in years:
            yr_slice = self.equity_df[self.equity_df.index.year == yr]
            if yr_slice.empty: 
                continue
            
            yr_end_strat = yr_slice['Strategy_Equity'].iloc[-1]
            strat_ret = ((yr_end_strat / prev_end_strat) - 1.0) * 100.0
            prev_end_strat = yr_end_strat
            
            strat_peak = yr_slice['Strategy_Equity'].cummax()
            strat_dd = ((yr_slice['Strategy_Equity'] / strat_peak) - 1.0).min() * 100.0
            
            if has_bench:
                yr_end_bench = yr_slice['Combined_Benchmark'].iloc[-1]
                bench_ret = ((yr_end_bench / prev_end_bench) - 1.0) * 100.0
                prev_end_bench = yr_end_bench
                
                bench_peak = yr_slice['Combined_Benchmark'].cummax()
                bench_dd = ((yr_slice['Combined_Benchmark'] / bench_peak) - 1.0).min() * 100.0
            else:
                bench_ret = 0.0
                bench_dd = 0.0
            
            yearly_stats.append({
                'Year': str(yr),
                'Strat_Return_%': strat_ret,
                'Bench_Return_%': bench_ret,
                'Strat_Max_DD_%': strat_dd,
                'Bench_Max_DD_%': bench_dd
            })
            
        yearly_df = pd.DataFrame(yearly_stats)
        if yearly_df.empty: 
            return
        
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10))
        fig.suptitle(f"Yearly Performance Breakdown | {self.strategy_name} ({self.timeframe.upper()})", fontsize=14, fontweight='bold')
        
        years_str = yearly_df['Year'].values
        x = np.arange(len(years_str))
        width = 0.35
        
        s_rets = yearly_df['Strat_Return_%'].values
        b_rets = yearly_df['Bench_Return_%'].values
        s_dds = yearly_df['Strat_Max_DD_%'].values
        b_dds = yearly_df['Bench_Max_DD_%'].values
        
        s_ret_colors = ['#2ecc71' if r >= 0 else '#e74c3c' for r in s_rets]
        bars_s_ret = ax1.bar(x - width/2, s_rets, width, label='Strategy Return', color=s_ret_colors, edgecolor='black')
        bars_b_ret = ax1.bar(x + width/2, b_rets, width, label='Buy & Hold Benchmark', color='#ff7f0e', edgecolor='black', alpha=0.85)
        
        ax1.axhline(0, color='black', linewidth=0.8)
        ax1.set_title("Yearly Return (%)", fontsize=12, fontweight='bold')
        ax1.set_ylabel("Return (%)", fontsize=11, fontweight='bold')
        ax1.set_xticks(x)
        ax1.set_xticklabels(years_str)
        ax1.grid(axis='y', linestyle=':', alpha=0.6)
        ax1.legend(loc='upper left')
        
        all_rets = np.concatenate([s_rets, b_rets])
        min_r, max_r = all_rets.min(), all_rets.max()
        y_bottom_1 = min_r - abs(min_r)*0.25 if min_r < 0 else -15.0
        y_top_1 = max_r + abs(max_r)*0.25 if max_r > 0 else 15.0
        ax1.set_ylim(y_bottom_1, y_top_1)
        
        for bar in bars_s_ret:
            yval = bar.get_height()
            offset = (y_top_1 - y_bottom_1) * 0.025
            va = 'bottom' if yval >= 0 else 'top'
            y_pos = yval + offset if yval >= 0 else yval - offset
            ax1.text(bar.get_x() + bar.get_width()/2.0, y_pos, f"{yval:+.1f}%", ha='center', va=va, fontweight='bold', fontsize=9)
            
        for bar in bars_b_ret:
            yval = bar.get_height()
            offset = (y_top_1 - y_bottom_1) * 0.025
            va = 'bottom' if yval >= 0 else 'top'
            y_pos = yval + offset if yval >= 0 else yval - offset
            ax1.text(bar.get_x() + bar.get_width()/2.0, y_pos, f"{yval:+.1f}%", ha='center', va=va, fontweight='bold', fontsize=9)

        bars_s_dd = ax2.bar(x - width/2, s_dds, width, label='Strategy Max DD', color='#e74c3c', edgecolor='black')
        bars_b_dd = ax2.bar(x + width/2, b_dds, width, label='Buy & Hold Benchmark Max DD', color='#d35400', edgecolor='black', alpha=0.85)
        
        ax2.axhline(0, color='black', linewidth=0.8)
        ax2.set_title("Maximum Drawdown per Year (%)", fontsize=12, fontweight='bold')
        ax2.set_ylabel("Max Drawdown (%)", fontsize=11, fontweight='bold')
        ax2.set_xlabel("Year", fontsize=11, fontweight='bold')
        ax2.set_xticks(x)
        ax2.set_xticklabels(years_str)
        ax2.grid(axis='y', linestyle=':', alpha=0.6)
        ax2.legend(loc='lower left')
        
        all_dds = np.concatenate([s_dds, b_dds])
        min_dd = all_dds.min()
        y_bottom_2 = min_dd * 1.35 if min_dd < 0 else -20.0
        y_top_2 = 10.0
        ax2.set_ylim(y_bottom_2, y_top_2)
        
        for bar in bars_s_dd:
            yval = bar.get_height()
            offset = abs(y_bottom_2) * 0.03
            ax2.text(bar.get_x() + bar.get_width()/2.0, yval - offset, f"{yval:.1f}%", ha='center', va='top', fontweight='bold', fontsize=9)
            
        for bar in bars_b_dd:
            yval = bar.get_height()
            offset = abs(y_bottom_2) * 0.03
            ax2.text(bar.get_x() + bar.get_width()/2.0, yval - offset, f"{yval:.1f}%", ha='center', va='top', fontweight='bold', fontsize=9)
            
        plt.tight_layout()
        os.makedirs("plots", exist_ok=True)
        out_name = f"plots/yearly_perf_{self.generate_filename_base()}.png"
        plt.savefig(out_name, dpi=300, bbox_inches='tight')
        plt.close()

    def plot_multistrategy_attribution(self):
        if not self.strat_cols:
            return

        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10), gridspec_kw={'height_ratios': [2, 1]}, sharex=True)
        fig.suptitle(f"Multi-Strategy Attribution Breakdown | {self.strategy_name}", fontsize=14, fontweight='bold')

        ax1.plot(self.equity_df.index, self.equity_df['Strategy_Equity'], label='Consolidated Portfolio M2M ($)', color='black', linewidth=2.2)

        color_palette = sns.color_palette("tab10", len(self.strat_cols))
        for idx, col in enumerate(self.strat_cols):
            s_id = col.replace("Strategy_", "").replace("_Equity", "")
            ax1.plot(self.equity_df.index, self.equity_df[col], label=f"Strategy: {s_id}", color=color_palette[idx], linewidth=1.5, alpha=0.85)

        if 'Combined_Benchmark' in self.equity_df.columns:
            ax1.plot(self.equity_df.index, self.equity_df['Combined_Benchmark'], label='Combined Benchmark ($)', color='#ff7f0e', linewidth=1.2, linestyle='--', alpha=0.7)

        ax1.set_ylabel("Mark-to-Market Equity ($)", fontsize=11, fontweight='bold')
        ax1.grid(True, linestyle=':', alpha=0.6)
        ax1.legend(loc='upper left', shadow=True)

        tot_eq = self.equity_df['Strategy_Equity'].replace(0, np.nan)
        for idx, col in enumerate(self.strat_cols):
            s_id = col.replace("Strategy_", "").replace("_Equity", "")
            alloc_share = (self.equity_df[col] / tot_eq) * 100.0
            ax2.plot(self.equity_df.index, alloc_share, label=f"{s_id} Share %", color=color_palette[idx], linewidth=1.3)

        ax2.set_ylabel("Portfolio Capital Share (%)", fontsize=11, fontweight='bold')
        ax2.set_xlabel("Timeline Intervals", fontsize=11, fontweight='bold')
        ax2.set_ylim(0, 100)
        ax2.grid(True, linestyle=':', alpha=0.6)
        ax2.legend(loc='upper right', shadow=True)
        ax2.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))
        plt.xticks(rotation=30)

        plt.tight_layout()
        os.makedirs("plots", exist_ok=True)
        out_name = f"plots/attribution_{self.generate_filename_base()}.png"
        plt.savefig(out_name, dpi=300, bbox_inches='tight')
        plt.close()
        print(f"[SYSTEM] Multi-Strategy Attribution plot exported to: {out_name}")

    def plot_monthly_correlation_matrix(self):
        """
        Renders mode-specific month-by-month correlation heatmaps:
        - Single Mode: Strategy Returns vs. Buy & Hold Benchmark Returns.
        - Portfolio Mode: Pairwise Cross-Strategy Returns for all active roster combinations.
        Color mapping enforces: 1.0 = RED, <= 0.20 = GREEN (using reversed colormap 'RdYlGn_r').
        """
        eq_copy = self.equity_df.copy()
        eq_copy['Year_Month'] = eq_copy.index.to_period('M')
        months = sorted(eq_copy['Year_Month'].unique())

        if len(months) < 1:
            return

        month_labels = [str(m) for m in months]
        corr_cmap = 'RdYlGn_r'

        if self.portfolio_mode == "PORTFOLIO" or self.is_multistrat:
            strat_ids = [c.replace("Strategy_", "").replace("_Equity", "") for c in self.strat_cols]
            if not strat_ids and self.strategy_roster:
                strat_ids = [str(s.get("strategy_id")) for s in self.strategy_roster]

            strat_pairs = list(itertools.combinations(strat_ids, 2))
            if not strat_pairs:
                print("[WARNING] Less than 2 strategies found in portfolio roster. Cross-strategy correlation skipped.")
                return

            pair_labels = [f"{p[0]} vs {p[1]}" for p in strat_pairs]
            pair_corr = pd.DataFrame(index=pair_labels, columns=month_labels, dtype=float)

            for p, p_lbl in zip(strat_pairs, pair_labels):
                col_a = f"Strategy_{p[0]}_Returns"
                col_b = f"Strategy_{p[1]}_Returns"

                nav_a = f"Strategy_{p[0]}_NAV"
                nav_b = f"Strategy_{p[1]}_NAV"

                if nav_a in eq_copy.columns:
                    eq_copy[col_a] = eq_copy[nav_a].pct_change().fillna(0.0)
                elif col_a not in eq_copy.columns and f"Strategy_{p[0]}_Equity" in eq_copy.columns:
                    eq_copy[col_a] = eq_copy[f"Strategy_{p[0]}_Equity"].pct_change().fillna(0.0)

                if nav_b in eq_copy.columns:
                    eq_copy[col_b] = eq_copy[nav_b].pct_change().fillna(0.0)
                elif col_b not in eq_copy.columns and f"Strategy_{p[1]}_Equity" in eq_copy.columns:
                    eq_copy[col_b] = eq_copy[f"Strategy_{p[1]}_Equity"].pct_change().fillna(0.0)

                for m, m_lbl in zip(months, month_labels):
                    mask_m = eq_copy['Year_Month'] == m
                    r_a = eq_copy.loc[mask_m, col_a].values if col_a in eq_copy.columns else np.array([])
                    r_b = eq_copy.loc[mask_m, col_b].values if col_b in eq_copy.columns else np.array([])

                    if len(r_a) < 3 or len(r_b) < 3 or np.std(r_a) < 1e-8 or np.std(r_b) < 1e-8:
                        pair_corr.loc[p_lbl, m_lbl] = np.nan
                    else:
                        c_val = np.corrcoef(r_a, r_b)[0, 1]
                        pair_corr.loc[p_lbl, m_lbl] = c_val if not np.isnan(c_val) else np.nan

            fig_height = max(5.0, 2.5 + len(strat_pairs) * 0.8)
            fig_width = max(14.0, len(months) * 0.45)
            fig, ax = plt.subplots(figsize=(fig_width, fig_height))

            ax.set_facecolor('#e0e0e0')
            sns.heatmap(
                pair_corr, cmap=corr_cmap, vmin=-1.0, vmax=1.0, center=0.20,
                annot=(len(months) <= 36), fmt=".2f", ax=ax,
                cbar_kws={'label': 'Correlation (Red = High/Coupled | Green = Low/Diversified)'},
                linewidths=0.5, mask=pair_corr.isna()
            )

            ax.set_title("Portfolio Mode: Cross-Strategy Month-by-Month Correlation Matrix", fontsize=13, fontweight='bold')
            ax.set_ylabel("Strategy Pairs", fontsize=11, fontweight='bold')
            ax.set_xlabel("Chronological Months", fontsize=11, fontweight='bold')

            tick_step = max(1, len(months) // 24)
            ax.set_xticks(np.arange(0.5, len(months), tick_step))
            ax.set_xticklabels([month_labels[i] for i in range(0, len(months), tick_step)], rotation=45, ha='right', fontsize=9)

        else:
            strat_rets = eq_copy['Returns'].values
            bench_rets = eq_copy['Combined_Benchmark'].pct_change().fillna(0.0).values
            eq_copy['Bench_Returns'] = bench_rets

            row_label = f"{self.strategy_name} vs Benchmark"
            single_corr = pd.DataFrame(index=[row_label], columns=month_labels, dtype=float)

            for m, m_lbl in zip(months, month_labels):
                mask_m = eq_copy['Year_Month'] == m
                s_r = eq_copy.loc[mask_m, 'Returns'].values
                b_r = eq_copy.loc[mask_m, 'Bench_Returns'].values

                if len(s_r) < 3 or np.std(s_r) < 1e-8 or np.std(b_r) < 1e-8:
                    single_corr.loc[row_label, m_lbl] = np.nan
                else:
                    c_val = np.corrcoef(s_r, b_r)[0, 1]
                    single_corr.loc[row_label, m_lbl] = c_val if not np.isnan(c_val) else np.nan

            fig_width = max(14.0, len(months) * 0.45)
            fig, ax = plt.subplots(figsize=(fig_width, 4.5))

            ax.set_facecolor('#e0e0e0')
            sns.heatmap(
                single_corr, cmap=corr_cmap, vmin=-1.0, vmax=1.0, center=0.20,
                annot=(len(months) <= 36), fmt=".2f", ax=ax,
                cbar_kws={'label': 'Correlation (Red = High Beta | Green = Low Beta / Alpha)'},
                linewidths=0.5, mask=single_corr.isna()
            )

            ax.set_title(f"Single Mode: Strategy vs. Buy & Hold Benchmark Month-by-Month Correlation | {self.strategy_name}", fontsize=13, fontweight='bold')
            ax.set_ylabel("Pairing", fontsize=11, fontweight='bold')
            ax.set_xlabel("Chronological Months", fontsize=11, fontweight='bold')

            tick_step = max(1, len(months) // 24)
            ax.set_xticks(np.arange(0.5, len(months), tick_step))
            ax.set_xticklabels([month_labels[i] for i in range(0, len(months), tick_step)], rotation=45, ha='right', fontsize=9)

        plt.tight_layout()
        os.makedirs("plots", exist_ok=True)
        out_name = f"plots/correlation_{self.generate_filename_base()}.png"
        plt.savefig(out_name, dpi=300, bbox_inches='tight')
        plt.close()
        print(f"[SYSTEM] Month-by-month correlation heatmap exported to: {out_name}")

    def generate_text_report(self):
        m = self.generate_stats()
        base_str = self.generate_filename_base()
        out_txt = f"logs/report_{base_str}.txt"
        os.makedirs("logs", exist_ok=True)
        
        diff_net_profit = m['Net Profit %'] - m['Benchmark Net Profit %']
        diff_cagr = m['CAGR %'] - m['Benchmark CAGR %']
        diff_max_dd = m['Max Drawdown %'] - m['Benchmark Max Drawdown %']
        diff_sharpe = m['Sharpe Ratio'] - m['Benchmark Sharpe']
        diff_sortino = m['Sortino Ratio'] - m['Benchmark Sortino']
        diff_calmar = m['Calmar Ratio'] - m['Benchmark Calmar']

        with open(out_txt, "w", encoding="utf-8") as f:
            f.write("="*78 + "\n")
            f.write("     QUANT INSTITUTIONAL TEARSHEET REPORT PROFILE (V3.7)\n")
            f.write("="*78 + "\n")
            f.write(f"Operational Mode : {self.portfolio_mode}\n")
            f.write(f"Strategy Context : {self.strategy_name}\n")
            f.write(f"Running Intervals: {self.timeframe.upper()}\n")
            f.write(f"Asset Map Core   : {', '.join(self.assets_list)}\n")
            if self.portfolio_mode == "PORTFOLIO":
                f.write(f"Macro Rebalance  : {self.rebalance_freq}\n")
            if m.get('Mandate_Audit', {}).get('Active'):
                f.write(f"Investor Mandate : {m['Mandate_Audit']['Name']} (ACTIVE)\n")
            else:
                f.write("Investor Mandate : DISABLED (Unconstrained Strategy Run)\n")
            f.write("\n")
            
            f.write("-" * 78 + "\n")
            f.write("1. PERFORMANCE COMPARISON MATRIX (PORTFOLIO vs BENCHMARK):\n")
            f.write("-" * 78 + "\n")
            f.write(f"{'Metric':<25} | {'Portfolio':<14} | {'Benchmark':<14} | {'Outperformance':<12}\n")
            f.write("-" * 78 + "\n")
            f.write(f"{'Net Profit %':<25} | {m['Net Profit %']:>13.2f}% | {m['Benchmark Net Profit %']:>13.2f}% | {diff_net_profit:>+11.2f}%\n")
            f.write(f"{'CAGR %':<25} | {m['CAGR %']:>13.2f}% | {m['Benchmark CAGR %']:>13.2f}% | {diff_cagr:>+11.2f}%\n")
            f.write(f"{'Max Peak Drawdown %':<25} | {m['Max Drawdown %']:>13.2f}% | {m['Benchmark Max Drawdown %']:>13.2f}% | {diff_max_dd:>+11.2f}%\n")
            f.write(f"{'Sharpe Ratio':<25} | {m['Sharpe Ratio']:>14.2f} | {m['Benchmark Sharpe']:>14.2f} | {diff_sharpe:>+12.2f}\n")
            f.write(f"{'Sortino Ratio':<25} | {m['Sortino Ratio']:>14.2f} | {m['Benchmark Sortino']:>14.2f} | {diff_sortino:>+12.2f}\n")
            f.write(f"{'Calmar Ratio':<25} | {m['Calmar Ratio']:>14.2f} | {m['Benchmark Calmar']:>14.2f} | {diff_calmar:>+12.2f}\n")
            f.write("-" * 78 + "\n\n")

            section_idx = 2

            # Section: Institutional Mandate Compliance & Risk Tier Audit
            if m.get('Mandate_Audit', {}).get('Active'):
                ma = m['Mandate_Audit']
                f.write("-" * 78 + "\n")
                f.write(f"{section_idx}. INSTITUTIONAL MANDATE COMPLIANCE & RISK TIER AUDIT:\n")
                f.write("-" * 78 + "\n")
                f.write(f"   Assigned Client Mandate   : {ma['Name']}\n")
                f.write(f"   Exposure Scaling Factor   : {ma['Exposure_Scale']:.2f}x Scale (Target Gross: ~{ma['Target_Gross_Exp_%']:.1f}%)\n")
                f.write(f"   Contractual Drawdown Limit: {ma['Max_DD_Limit_%']:.2f}% (Hard Stop Circuit Breaker)\n")
                f.write(f"   De-risking Warning Trigger: {ma['Warning_Threshold_%']:.2f}% (Liquidate Flat & Halve Scale Upstream)\n")
                f.write(f"   Recovery Hysteresis Target: {ma['Recovery_Threshold_%']:.2f}% ({ma['Recovery_Ratio_%']:.0f}% Recovery Floor)\n")
                f.write(f"   Target Annualized Vol     : {ma['Target_Annual_Vol_%']:.2f}%\n\n")
                f.write(f"   Observed Peak Drawdown    : {m['Max Drawdown %']:.2f}%\n")
                f.write(f"   Mandate Safety Cushion    : {ma['Safety_Cushion_%']:+.2f}% ({'Remained Within Limits' if ma['Safety_Cushion_%'] >= 0 else 'LIMIT BREACHED'})\n")
                f.write(f"   Warning Cut Events (70%)  : {ma['Warning_Count_Bars']} Bars Active\n")
                f.write(f"   Emergency Liquidations    : {ma['State_1_Liquidations']} Events (State 1 Flat Closes)\n")
                f.write(f"   Cease Breaches (100%)     : {'YES (CIRCUIT BREAKER TRIGGERED)' if ma['Cease_Breached'] else 'NO (Full Mandate Compliance)'}\n")
                f.write(f"   Observed Gross Exposure   : {m.get('Avg Gross Exposure %', 0.0):.2f}% (Target: ~{ma['Target_Gross_Exp_%']:.1f}%)\n")
                realized_ann_vol = float(self.equity_df['Returns'].std() * np.sqrt(self.ppy) * 100.0) if self.ppy > 0 else 0.0
                f.write(f"   Realized Annual Volatility: {realized_ann_vol:.2f}% (Target: {ma['Target_Annual_Vol_%']:.2f}%)\n")
                f.write(f"   Final Governance State    : {ma['Final_State_Str']}\n")
                f.write("-" * 78 + "\n\n")
                section_idx += 1

            if 'Individual_Strategies' in m and m['Individual_Strategies']:
                f.write("-" * 78 + "\n")
                f.write(f"{section_idx}. INDIVIDUAL STRATEGY CAPITAL ATTRIBUTION & CONTRIBUTION:\n")
                f.write("-" * 78 + "\n")
                f.write(f"{'Strategy ID':<22} | {'Initial ($)':<12} | {'Ending ($)':<12} | {'Net PnL %':<11} | {'Max DD %':<10} | {'Sharpe':<8}\n")
                f.write("-" * 78 + "\n")
                for s_id, s_data in m['Individual_Strategies'].items():
                    f.write(f"{s_id:<22} | ${s_data['Initial_Equity']:>10,.2f} | ${s_data['Ending_Equity']:>10,.2f} | {s_data['Net_Profit_%']:>10.2f}% | {s_data['Max_Drawdown_%']:>9.2f}% | {s_data['Sharpe_Ratio']:>7.2f}\n")
                f.write("-" * 78 + "\n\n")
                section_idx += 1

            f.write(f"{section_idx}. EXPOSURE & DEVIATION FIREWALLS:\n")
            f.write(f"   Avg Gross Exposure % : {m.get('Avg Gross Exposure %', 0.0):.2f}%\n")
            f.write(f"   Avg Net Exposure %   : {m.get('Avg Net Exposure %', 0.0):.2f}%\n")
            f.write(f"   Max Peak Drawdown %  : {m['Max Drawdown %']:.2f}%\n")
            f.write(f"   95% Parametric VaR   : {m['95% Parametric VaR']:.2f}%\n")
            f.write(f"   99% Intraday VaR     : {m['99% Intraday VaR']:.2f}%\n")
            f.write(f"   Conditional VaR (99%): {m['CVaR (99%)']:.2f}%\n")
            f.write(f"   Max Recovery (Days)  : {m['Max Recovery Time (Days)']:.1f} Days\n\n")
            section_idx += 1

            f.write(f"{section_idx}. TRADE LEDGER RUNTIME PARAMETERS (BIDIRECTIONAL FIFO):\n")
            f.write(f"   Total Closed Trades  : {m['Total Closed Trades']}\n")
            f.write(f"   Win Rate %           : {m['Win Rate %']:.1f}%\n")
            f.write(f"   Profit Factor        : {m['Profit Factor']:.2f}\n")
            f.write(f"   Expectancy R / Trade : {m['Expectancy R']:.2f} R\n")
            f.write(f"   Avg Trade Duration   : {m.get('Avg Trade Duration (Days)', 0.0):.2f} Days ({m.get('Avg Trade Duration (Hours)', 0.0):.1f} Hours)\n")
            f.write(f"   Gini Coefficient     : {m['Gini_Coefficient']:.2f}\n")
            f.write(f"   Consecutive Wins/Loss: {m['Max Consecutive Wins']} / {m['Max Consecutive Losses']}\n")
            f.write(f"   Avg Win / Loss Amt   : ${m['Avg Win Amt']:.2f} / ${m['Avg Loss Amt']:.2f}\n")
            f.write(f"   Avg RR Ratio per Trade: {m['Avg RR Ratio']:.2f}\n")
            f.write(f"   Max Win Single       : ${m['Max Win Single']:.2f}\n")
            f.write(f"   Max Loss Single      : ${m['Max Loss Single']:.2f}\n")
            f.write("="*78 + "\n")