"""
Module C: Standalone M2M Trade Log Reconstruction Engine (V2.0 Core)
File Name: m2m_generator.py
Role: Queries M1 database records to reconstruct granular mark-to-market equity curves from bidirectional trade ledgers.
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Complete Operational Continuity
"""
import os
import json
import warnings
from typing import Tuple, Optional
import pandas as pd
import numpy as np
import psycopg2
import duckdb

import strategy
import data_split
from main import generate_production_filename_base, DB_PARAMS

warnings.filterwarnings('ignore', category=UserWarning)

DEFAULT_REGISTRY = "configs/instruments.json"


def db_symbol_for(symbol, registry_path=DEFAULT_REGISTRY):
    """Return the db_symbol for an instrument, from instruments.json.

    The registry is the only source of truth for the symbol mapping
    (master plan v2.4, Step 21, Section 3.10). There is no hardcoded
    ticker map in this file: a symbol with no registry entry falls back
    to itself, as the old map's .get(symbol, symbol) did.
    """
    with open(registry_path, "r", encoding="utf-8") as f:
        registry = json.load(f)
    entry = registry.get("instruments", {}).get(symbol)
    if entry is None:
        return symbol
    return entry.get("db_symbol", symbol)


def _resolve_m2m_range(config, manifest_path=None):
    """Date range for the M2M price query: the split manifest first,
    then the config's single_run_bounds. No hardcoded dates anywhere.

    The manifest is the single source of truth for the data range (same
    pattern as sensitivity.py): if the data range changes and the split is
    rebuilt, the new manifest range is picked up automatically. The config
    bounds are only a fallback for when no manifest exists yet. If neither
    source has the range, raise naming what is missing - never silently
    fall back to a hardcoded range.
    """
    try:
        manifest = data_split.read_manifest(manifest_path)
    except FileNotFoundError:
        manifest = None
    if manifest is not None:
        history = manifest.get("history") or {}
        start, end = history.get("start"), history.get("end")
        if start and end:
            return start + " 00:00:00", end + " 23:59:00"
    single_bounds = config.get("single_run_bounds", {})
    start = single_bounds.get("start_date")
    end = single_bounds.get("end_date")
    if start and end:
        return start, end
    raise ValueError(
        "Cannot resolve the M2M date range: no split manifest found at %s "
        "and config has no single_run_bounds start_date/end_date - run the "
        "split first or set single_run_bounds in the config"
        % (manifest_path or data_split.default_manifest_path())
    )


def generate_m2m_equity(symbol: str, strategy_name: Optional[str] = None, 
                        config_path: str = 'configs/config_backtest.json',
                        manifest_path: Optional[str] = None) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Reconstructs continuous high-resolution M2M equity curves from discrete trade ledgers
    using universal signed-unit valuation:
    Equity = Cash + Margin_Reserved + Unrealized_PnL
    """
    print(f"[{symbol}] Ingesting Trade Log and Reconstructing Bidirectional M2M States...")
    
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Configuration file '{config_path}' not found.")
        
    with open(config_path, 'r') as f:
        config = json.load(f)
        
    strat_name = strategy_name if strategy_name else strategy.ACTIVE_STRATEGY.__name__
    timeframe = config.get("strategy_timeframe", "4h").strip().lower()
    target_assets = config.get("target_assets", [symbol])
    sim_settings = config.get("simulation_settings", {})
    master_capital = float(sim_settings.get("starting_balance", 100000.0))
    leverage = max(1.0, float(sim_settings.get("leverage", 1.0)))
    
    start_date, end_date = _resolve_m2m_range(config, manifest_path)
    
    # 1. Fetch High-Resolution Price Data (DuckDB Vault -> PostgreSQL Fallback)
    table_name = "master_cfds_M1"
    db_query_symbol = db_symbol_for(symbol)
    prices_df = pd.DataFrame()
    
    duckdb_file = "quant_vault.duckdb"
    if os.path.exists(duckdb_file):
        try:
            d_conn = duckdb.connect(duckdb_file, read_only=True)
            # UTC rule: pin the session to UTC so the naive date strings
            # in the query below mean UTC, and returned timestamps are UTC.
            d_conn.execute("SET TimeZone = 'UTC';")
            query = f"""
                SELECT timestamp AS "Master_Date", close 
                FROM master_data
                WHERE (Symbol = '{db_query_symbol}' OR Symbol = '{symbol}')
                  AND timestamp >= '{start_date}' AND timestamp <= '{end_date}'
                ORDER BY timestamp ASC
            """
            prices_df = d_conn.execute(query).df()
            d_conn.close()
            if not prices_df.empty:
                prices_df['Master_Date'] = pd.to_datetime(prices_df['Master_Date'], utc=True).dt.tz_localize(None)
                prices_df.set_index('Master_Date', inplace=True)
        except Exception as e:
            print(f"[WARNING] DuckDB query fallback to PostgreSQL: {e}")

    if prices_df.empty:
        try:
            conn = psycopg2.connect(**DB_PARAMS)
            query = f"""
                SELECT "timestamp" AS "Master_Date", close FROM "{table_name}"
                WHERE ("Symbol" = '{db_query_symbol}' OR "Symbol" = '{symbol}')
                  AND "timestamp" >= '{start_date}' AND "timestamp" <= '{end_date}'
                ORDER BY "timestamp" ASC
            """
            prices_df = pd.read_sql(query, conn, index_col="Master_Date", parse_dates=["Master_Date"])
            conn.close()
        except Exception as e:
            raise ConnectionError(f"Database query failure for {symbol}: {e}")

    if prices_df.empty:
        raise ValueError(f"[CRITICAL ERROR] No price history located for {symbol} between {start_date} and {end_date}.")

    prices_df = prices_df[~prices_df.index.duplicated(keep='first')]

    # 2. Locate Trade Log CSV
    file_prefix = generate_production_filename_base(strat_name, timeframe, target_assets)
    primary_csv = os.path.join("logs", f"single_run_{file_prefix}_trade_log.csv")
    legacy_csv = os.path.join("logs", f"single_run_{symbol}_{strat_name}_trade_log.csv")
    portfolio_csv = os.path.join("logs", f"portfolio_trade_log_{strat_name}.csv")

    if os.path.exists(primary_csv):
        csv_file = primary_csv
    elif os.path.exists(legacy_csv):
        csv_file = legacy_csv
    elif os.path.exists(portfolio_csv):
        csv_file = portfolio_csv
    else:
        raise FileNotFoundError(f"Trade log '{primary_csv}' not found. Please run backtest pass first.")

    trades_raw = pd.read_csv(csv_file)
    if 'Date' in trades_raw.columns:
        trades_raw['Date'] = pd.to_datetime(trades_raw['Date'])
        trades_raw.set_index('Date', inplace=True)
    else:
        trades_raw.index = pd.to_datetime(trades_raw.index)

    # Filter trades for this specific symbol if central multi-asset log
    if 'Symbol' in trades_raw.columns:
        trades_df = trades_raw[trades_raw['Symbol'] == symbol].copy()
    else:
        trades_df = trades_raw.copy()

    # 3. Stepwise Signed M2M State Reconstruction
    m2m_df = pd.DataFrame(index=prices_df.index)
    m2m_df['Close_Price'] = prices_df['close']

    # Initialize State Series
    units_series = pd.Series(0.0, index=trades_df.index)
    entry_price_series = pd.Series(0.0, index=trades_df.index)
    margin_series = pd.Series(0.0, index=trades_df.index)
    cash_series = trades_df['Portfolio_Cash'] if 'Portfolio_Cash' in trades_df.columns else pd.Series(master_capital, index=trades_df.index)

    if 'Position_Units' in trades_df.columns:
        units_series = trades_df['Position_Units'].astype(float)
    elif 'Units' in trades_df.columns:
        units_series = trades_df['Units'].cumsum().astype(float)

    if 'Fill_Price' in trades_df.columns:
        entry_price_series = trades_df['Fill_Price'].astype(float)

    state_df = pd.DataFrame({
        'Units': units_series,
        'Entry_Price': entry_price_series,
        'Portfolio_Cash': cash_series
    }, index=trades_df.index)

    # Combine initial state at timeline start
    initial_row = pd.DataFrame({
        'Units': [0.0],
        'Entry_Price': [0.0],
        'Portfolio_Cash': [master_capital]
    }, index=[m2m_df.index[0]])

    state_combined = pd.concat([initial_row, state_df])
    state_combined = state_combined[~state_combined.index.duplicated(keep='last')]

    m2m_df = m2m_df.join(state_combined, how='left')
    m2m_df['Units'] = m2m_df['Units'].ffill().fillna(0.0)
    m2m_df['Entry_Price'] = m2m_df['Entry_Price'].ffill().fillna(0.0)
    m2m_df['Portfolio_Cash'] = m2m_df['Portfolio_Cash'].ffill().fillna(master_capital)

    # Calculate dynamic margin reserved across timeline
    m2m_df['Margin_Reserved'] = (m2m_df['Units'].abs() * m2m_df['Entry_Price']) / leverage

    # Calculate Universal Signed Unrealized PnL:
    # Long:  (Close - Entry) * Units
    # Short: (Entry - Close) * |Units|
    is_long = m2m_df['Units'] > 0.0
    is_short = m2m_df['Units'] < 0.0
    
    unrealized_pnl = pd.Series(0.0, index=m2m_df.index)
    unrealized_pnl[is_long] = (m2m_df['Close_Price'][is_long] - m2m_df['Entry_Price'][is_long]) * m2m_df['Units'][is_long]
    unrealized_pnl[is_short] = (m2m_df['Entry_Price'][is_short] - m2m_df['Close_Price'][is_short]) * m2m_df['Units'][is_short].abs()
    
    m2m_df['Unrealized_PnL'] = unrealized_pnl
    m2m_df['Strategy_Equity'] = m2m_df['Portfolio_Cash'] + m2m_df['Margin_Reserved'] + m2m_df['Unrealized_PnL']
    m2m_df['Net_PnL'] = m2m_df['Strategy_Equity'] - master_capital

    # 4. Benchmark Buy & Hold Curve
    bench_start_price = float(m2m_df['Close_Price'].iloc[0])
    if bench_start_price > 0:
        m2m_df['Benchmark_Equity'] = (master_capital / bench_start_price) * m2m_df['Close_Price']
    else:
        m2m_df['Benchmark_Equity'] = master_capital
    m2m_df['Bench_Net_PnL'] = m2m_df['Benchmark_Equity'] - master_capital

    return m2m_df, trades_df


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        try:
            with open(DEFAULT_REGISTRY, "r", encoding="utf-8") as _f:
                _available = ", ".join(sorted(json.load(_f).get("instruments", {})))
        except Exception:
            _available = "(registry unreadable)"
        print("[USAGE] python m2m_generator.py <symbol>")
        print(f"[USAGE] Available instruments: {_available}")
        sys.exit(1)
    target_sym = sys.argv[1]
    m2m, tr = generate_m2m_equity(target_sym)
    print(f"[SUCCESS] Reconstructed {len(m2m)} M2M intervals for {target_sym}.")
    print(f"Final Strategy Equity: ${m2m['Strategy_Equity'].iloc[-1]:,.2f} | Final Benchmark Equity: ${m2m['Benchmark_Equity'].iloc[-1]:,.2f}")