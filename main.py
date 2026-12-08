"""
Module A: Master Hybrid Data Matrix Compiler & Production Execution Entry Point (V3.9 Institutional Core)
File Name: main.py
Role: Central Backtest & Forward Live Production Matrix Orchestrator Entry Point with Dynamic Burn-in Warmup,
      Multi-Strategy Routing, Two-Tier Clustering, Day-1 Anchored Passive Benchmarks, Upstream Mandate
      Capital Sizing, Clean State 1 Liquidations, and Hysteresis-Gated Recovery Governance (Tiers 1, 2, and 3).
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Complete Operational Continuity
"""
import os
import sys
import json
import time
import datetime
import warnings
from typing import Dict, List, Any, Optional, Tuple
import psycopg2
import duckdb
import pandas as pd
import numpy as np
import MetaTrader5 as mt5
from dotenv import load_dotenv

# Import framework dependencies
from core_interfaces import PortfolioStrategy, Strategy
from data_handler import StatefulStreamResampler
from execution_handler import CentralPortfolioBroker
from trading_engine import CentralPortfolioEngine, VirtualStrategyLedger, _is_rebalance_boundary
from labeled_trade_log import write_labeled_trade_log
from portfolio_allocator import InverseVolatilityBudgeter, PortfolioGovernor, DifferentialResolver, HierarchicalClusterAllocator
import strategy
from strategy import ACTIVE_STRATEGY, DEFAULT_PARAMS

warnings.filterwarnings('ignore')
load_dotenv()

# --- DYNAMIC CLI CONFIGURATION ROUTING MATRIX ---
if len(sys.argv) > 1:
    CONFIG_PATH = sys.argv[1].strip()
else:
    CONFIG_PATH = 'configs/config_backtest.json'

if not os.path.exists(CONFIG_PATH):
    raise FileNotFoundError(f"[CRITICAL] Selected configuration profile '{CONFIG_PATH}' not located inside root directory.")

# --- STAGE ARGUMENT: which date slice to run. Dates come from the
# config (backtest_dates), not from the split manifest, so main.py
# runs standalone with no run state. Keep the config dates in sync
# with the split manifest after a workflow run.
#   python main.py <config> <stage>
# stage is sandbox, validation, or full (the whole history). Default:
# full, which preserves the old behaviour (no stage = whole history).
# "holdout" is refused here on purpose: main.py reads DuckDB directly
# and does not go through the split-aware loader, so it cannot enforce
# the holdout lock — the holdout runs only through holdout.py (Stage 6).
if len(sys.argv) > 2:
    STAGE = sys.argv[2].strip().lower()
else:
    STAGE = "full"

print(f"[BOOT] Initializing system workspace architecture via profile: {CONFIG_PATH}")
with open(CONFIG_PATH, 'r') as f:
    CONFIG = json.load(f)

ENGINE_MODE = CONFIG.get("engine_mode", "BACKTEST").strip().upper()
PORTFOLIO_MODE = CONFIG.get("portfolio_mode", "SINGLE").strip().upper()

# Resolve Target Assets and Timeframes based on Portfolio Mode
if PORTFOLIO_MODE == "PORTFOLIO":
    PORTFOLIO_SETTINGS = CONFIG.get("portfolio_strategy_settings", {})
    STRATEGY_ROSTER = PORTFOLIO_SETTINGS.get("strategies", [])
    REBALANCE_FREQ = PORTFOLIO_SETTINGS.get("rebalancing_frequency", "3M")
    SPC_CONFIG = PORTFOLIO_SETTINGS.get("strategy_portfolio_construction", {})
    
    # Unified universe of all assets across all configured strategies
    roster_assets = []
    for s_cfg in STRATEGY_ROSTER:
        roster_assets.extend(s_cfg.get("target_assets") or CONFIG.get("target_assets", []))
    TARGET_ASSETS = list(dict.fromkeys(roster_assets))
    
    # Identify lowest timeframe across strategies or use fallback
    timeframe_ranks = {"1m": 1, "5m": 2, "15m": 3, "30m": 4, "1h": 5, "2h": 6, "4h": 7, "1d": 8}
    roster_tfs = [s.get("timeframe", "1d").strip().lower() for s in STRATEGY_ROSTER]
    min_tf = min(roster_tfs, key=lambda tf: timeframe_ranks.get(tf, 8)) if roster_tfs else "1d"
    STRATEGY_TIMEFRAME = min_tf
else:
    SINGLE_SETTINGS = CONFIG.get("single_strategy_settings", {})
    STRATEGY_TIMEFRAME = SINGLE_SETTINGS.get("strategy_timeframe", CONFIG.get("strategy_timeframe", "4h")).strip().lower()
    TARGET_ASSETS = SINGLE_SETTINGS.get("target_assets", CONFIG.get("target_assets", []))
    STRATEGY_ROSTER = []
    REBALANCE_FREQ = "NONE"
    SPC_CONFIG = {}

if not TARGET_ASSETS:
    raise ValueError("[CRITICAL] target_assets array inside configuration parameter profiles cannot be empty.")

# --- INSTITUTIONAL INVESTOR RISK MANDATE BOOT RESOLUTION ---
MANDATE_CFG = CONFIG.get("investor_mandate", {})
MANDATE_ENABLED = bool(MANDATE_CFG.get("enabled", False))
SELECTED_TIER = str(MANDATE_CFG.get("selected_tier", "1"))
REGISTRY_FILE = MANDATE_CFG.get("mandate_registry", "configs/risk_mandates.json")

ACTIVE_MANDATE: Optional[Dict[str, Any]] = None
MANDATE_TAG = ""

if MANDATE_ENABLED:
    if os.path.exists(REGISTRY_FILE):
        try:
            with open(REGISTRY_FILE, "r") as f:
                registry_data = json.load(f).get("tiers", {})
            if SELECTED_TIER in registry_data:
                ACTIVE_MANDATE = registry_data[SELECTED_TIER].copy()
                ACTIVE_MANDATE["enabled"] = True
                ACTIVE_MANDATE["tier_id"] = SELECTED_TIER
                MANDATE_TAG = f"TIER{SELECTED_TIER}"

                max_dd_limit = float(ACTIVE_MANDATE.get('max_peak_drawdown_limit', -0.16))
                warn_ratio = float(ACTIVE_MANDATE.get('warning_drawdown_ratio', 0.70))
                rec_ratio = float(ACTIVE_MANDATE.get('recovery_drawdown_ratio', 0.50))
                warn_thresh = max_dd_limit * warn_ratio
                rec_thresh = warn_thresh * (1.0 - rec_ratio)

                print("\n" + "-" * 70)
                print(f"[MANDATE] Active Investor Risk Mandate: {ACTIVE_MANDATE.get('name', 'Tier ' + SELECTED_TIER)}")
                print(f"          Exposure Scale Factor     : {ACTIVE_MANDATE.get('exposure_scale_factor', 1.0)}x (Target Gross: {ACTIVE_MANDATE.get('target_gross_exposure_pct', 28.7):.1f}%)")
                print(f"          Max Peak Drawdown Limit   : {max_dd_limit*100:.1f}% (Hard Cease Circuit Breaker)")
                print(f"          De-risking Warning Trigger: {warn_thresh*100:.1f}% ({warn_ratio*100:.0f}% of Limit -> Flat Liquidate & Halve Scale)")
                print(f"          Recovery Hysteresis Target: {rec_thresh*100:.1f}% ({rec_ratio*100:.0f}% Recovery Floor)")
                print(f"          Target Annual Volatility  : {ACTIVE_MANDATE.get('target_annual_vol', 0.14)*100:.1f}% (Regime: {ACTIVE_MANDATE.get('regime_filter_strictness', 'NORMAL')})")
                print("-" * 70 + "\n")
            else:
                print(f"[MANDATE WARNING] Selected tier '{SELECTED_TIER}' not located in '{REGISTRY_FILE}'. Mandate bypassed.")
        except Exception as e:
            print(f"[MANDATE ERROR] Failed to load registry '{REGISTRY_FILE}': {e}. Mandate bypassed.")
    else:
        print(f"[MANDATE WARNING] Registry file '{REGISTRY_FILE}' missing. Mandate bypassed.")
else:
    print("[MANDATE] Investor Risk Mandate: DISABLED (Unconstrained Baseline Run)")

# Database connection credentials registry - Strict Mapping directly to .env
DB_PARAMS = {
    "dbname": os.getenv("DB_NAME"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "host": os.getenv("DB_HOST"),
    "port": os.getenv("DB_PORT")
}

missing_keys = [k for k, v in DB_PARAMS.items() if v is None]


def generate_production_filename_base(strategy_name: str, timeframe: str, assets_list: List[str], 
                                     portfolio_mode: str = "SINGLE", rebal_freq: str = "",
                                     mandate_tag: str = "") -> str:
    """
    Enforces standardized file naming:
      Single Mode:    {Strategy}_{Timeframe}_{Instruments}[_{MandateTag}]
      Portfolio Mode: PORTFOLIO_{Rebal}_{StrategyIDs}_{Instruments}[_{MandateTag}]
    """
    assets_string = "_".join(assets_list).replace(".cash", "")
    suffix = f"_{mandate_tag.strip().upper()}" if mandate_tag else ""
    if str(portfolio_mode).strip().upper() == "PORTFOLIO":
        rebal_tag = rebal_freq.strip().upper() if rebal_freq else "NONE"
        return f"PORTFOLIO_{rebal_tag}_{strategy_name}_{assets_string}{suffix}"
    else:
        return f"{strategy_name}_{timeframe.upper()}_{assets_string}{suffix}"


def _resolve_resample_rule(timeframe: str) -> str:
    """Maps a strategy timeframe string to the matching pandas resample rule."""
    tf = str(timeframe).strip().lower()
    mapping = {
        "1m": "1min", "1min": "1min",
        "5m": "5min", "5min": "5min",
        "15m": "15min", "15min": "15min",
        "30m": "30min", "30min": "30min",
        "1h": "1h", "1hour": "1h", "60m": "1h",
        "2h": "2h", "2hour": "2h", "120m": "2h",
        "4h": "4h", "4hour": "4h", "240m": "4h",
        "1d": "1D", "1day": "1D", "daily": "1D"
    }
    if tf in mapping:
        return mapping[tf]

    # Generalized minutes fallback
    if tf.endswith("min") or tf.endswith("m"):
        num_str = tf.replace("min", "").replace("m", "")
        if num_str.isdigit():
            return f"{num_str}min"
    elif tf.endswith("hour") or tf.endswith("h"):
        num_str = tf.replace("hour", "").replace("h", "")
        if num_str.isdigit():
            return f"{num_str}h"

    return "1min"


def compile_master_hybrid_matrix(db_params: Dict[str, Any], timeframe: str, 
                                 start_date: Optional[str] = None, end_date: Optional[str] = None,
                                 target_assets: Optional[List[str]] = None) -> pd.DataFrame:
    """
    Queries, aligns, and builds a unified chronological database matrix across
    the target asset universe. Prioritizes local DuckDB vault, falling back to 
    Parquet or PostgreSQL if DuckDB is unavailable.
    """
    instruments_file = 'configs/instruments.json'
    if not os.path.exists(instruments_file):
        raise FileNotFoundError(f"[CRITICAL] Architecture map registry '{instruments_file}' missing.")
        
    with open(instruments_file, 'r') as f:
        instruments_meta = json.load(f).get("instruments", {})

    active_universe = target_assets if target_assets is not None else TARGET_ASSETS
    resample_rule = _resolve_resample_rule(timeframe)
    is_native_m1 = str(timeframe).strip().lower() in ["1m", "1min"]

    compiled_dfs = []
    
    duckdb_file = "quant_vault.duckdb"
    use_duckdb = os.path.exists(duckdb_file)
    
    parquet_file = 'Macro_COT_Sentiment_Master.parquet'
    use_parquet = (not use_duckdb) and os.path.exists(parquet_file)
    
    full_parquet_df = None
    conn = None

    if use_duckdb:
        print(f"[DATABASE] Prioritizing local DuckDB Vault: {duckdb_file}")
    elif use_parquet:
        print(f"[DATABASE] DuckDB missing. Bypassing PostgreSQL via local Parquet: {parquet_file}")
        try:
            full_parquet_df = pd.read_parquet(parquet_file)
        except Exception as e:
            print(f"[WARNING] Local parquet load failed: {e}. Falling back to PostgreSQL.")
            use_parquet = False
            if missing_keys:
                raise EnvironmentError(f"[CRITICAL] Missing essential database variables in local .env: {missing_keys}")
            conn = psycopg2.connect(**db_params)
    else:
        print(f"[DATABASE] Fetching historical M1 timelines from PostgreSQL for universe: {active_universe}")
        if missing_keys:
            raise EnvironmentError(f"[CRITICAL] Missing essential database variables in local .env: {missing_keys}")
        conn = psycopg2.connect(**db_params)
    
    for symbol in active_universe:
        if symbol not in instruments_meta:
            print(f"[WARNING] Ticker asset '{symbol}' not found inside instruments.json metadata registry. Skipping.")
            continue
            
        meta_routing = instruments_meta[symbol]
        table_name = meta_routing.get("table_name", "master_cfds_M1")
        db_symbol = meta_routing.get("db_symbol", symbol)
        index_col_key = meta_routing.get("index_column", "timestamp").strip()
        
        # --- BRANCH A: DUCKDB HIGH-SPEED QUERY ROUTE ---
        if use_duckdb:
            try:
                d_conn = duckdb.connect(duckdb_file, read_only=True)
                # Per-instrument DuckDB table (Section 3.11): the table IS the
                # instrument, so there is no Symbol filter and no fallback
                # query. OHLC + timestamp only (Section 3.12).
                query = f"""
                    SELECT timestamp AS "Master_Date", open, high, low, close
                    FROM "{table_name}"
                    ORDER BY timestamp ASC
                """
                df = d_conn.execute(query).df()
                    
                d_conn.close()
                
                if df.empty:
                    print(f"[WARNING] Table mapping for asset {symbol} ({db_symbol}) is empty in DuckDB. Skipping.")
                    continue
            except Exception as e:
                print(f"[CRITICAL] DuckDB query failed for {symbol}: {e}")
                continue

        # --- BRANCH B: LOCAL PARQUET FALLBACK ROUTE ---
        elif use_parquet and full_parquet_df is not None:
            try:
                symbol_col = None
                for col in ['Symbol', 'symbol', 'Ticker', 'ticker', 'asset']:
                    if col in full_parquet_df.columns:
                        symbol_col = col
                        break

                if symbol_col is not None:
                    clean_target = str(db_symbol).strip().upper()
                    clean_series = full_parquet_df[symbol_col].astype(str).str.strip().str.upper()
                    df = full_parquet_df[clean_series == clean_target].copy()
                    
                    if df.empty:
                        clean_alt_target = str(symbol).strip().upper()
                        df = full_parquet_df[clean_series == clean_alt_target].copy()
                else:
                    df = full_parquet_df.copy()
                    
                if df.empty:
                    print(f"[WARNING] Table mapping for asset {symbol} ({db_symbol}) is empty in Parquet. Skipping.")
                    continue
                    
                if index_col_key in df.columns:
                    df.rename(columns={index_col_key: 'Master_Date'}, inplace=True)
                elif 'timestamp' in df.columns:
                    df.rename(columns={'timestamp': 'Master_Date'}, inplace=True)
                elif 'Master_Date' not in df.columns:
                    if isinstance(df.index, pd.DatetimeIndex):
                        df = df.reset_index()
                        df.rename(columns={df.columns[0]: 'Master_Date'}, inplace=True)
            except Exception as e:
                print(f"[CRITICAL] Parquet slicing failed for {symbol}: {e}")
                continue

        # --- BRANCH C: POSTGRESQL FALLBACK ROUTE ---
        else:
            query = f"""
                SELECT "{index_col_key}" AS "Master_Date", open, high, low, close
                FROM "{table_name}"
                ORDER BY "{index_col_key}" ASC;
            """
            df = pd.read_sql_query(query, conn)
            
            if df.empty:
                print(f"[WARNING] Table mapping for asset {symbol} ({db_symbol}) is empty in DB. Skipping.")
                continue
            
        # DuckDB returns timestamps in the session timezone (e.g. PKT on a
        # Pakistan machine). Normalize to UTC clock readings first, or the
        # tz-naive date slicing below raises "Cannot compare tz-naive and
        # tz-aware datetime-like objects". The engine treats a naive index
        # as UTC, so this also keeps ET conversion correct.
        df['Master_Date'] = pd.to_datetime(df['Master_Date'], utc=True).dt.tz_localize(None)
        df.set_index('Master_Date', inplace=True)
        df.sort_index(inplace=True)
        df = df[~df.index.duplicated(keep='first')]

        # Early Date Boundary Slicing
        if start_date is not None:
            buffered_start = pd.to_datetime(start_date) - pd.Timedelta(days=30)
            if end_date is not None:
                df = df.loc[buffered_start:end_date].copy()
            else:
                df = df.loc[buffered_start:].copy()

        # Timeframe-Native ATR Computation
        if is_native_m1:
            atr_high_low = df['high'] - df['low']
            atr_high_cp = (df['high'] - df['close'].shift(1)).abs()
            atr_low_cp = (df['low'] - df['close'].shift(1)).abs()
            atr_tr = pd.concat([atr_high_low, atr_high_cp, atr_low_cp], axis=1).max(axis=1)
            df[f'{symbol}_ATR'] = atr_tr.rolling(window=21).mean().fillna(0.0)
        else:
            htf_ohlc = df[['open', 'high', 'low', 'close']].resample(
                resample_rule, label='right', closed='left'
            ).agg({'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'}).dropna(subset=['close'])

            htf_high_low = htf_ohlc['high'] - htf_ohlc['low']
            htf_high_cp = (htf_ohlc['high'] - htf_ohlc['close'].shift(1)).abs()
            htf_low_cp = (htf_ohlc['low'] - htf_ohlc['close'].shift(1)).abs()
            htf_tr = pd.concat([htf_high_low, htf_high_cp, htf_low_cp], axis=1).max(axis=1)
            htf_atr = htf_tr.rolling(window=21).mean()

            df[f'{symbol}_ATR'] = htf_atr.reindex(df.index, method='ffill').fillna(0.0)
        
        df = df.rename(columns={
            'open': f'{symbol}_open',
            'high': f'{symbol}_high',
            'low': f'{symbol}_low',
            'close': f'{symbol}_close'
        })
        # OHLC + timestamp only (Section 3.12): drop any volume column the
        # source still carries (e.g. the wide Parquet fallback) so it never
        # reaches the master matrix.
        df = df.drop(columns=['volume'], errors='ignore')
        df[f'{symbol}_Is_Liquid'] = 1
        compiled_dfs.append(df)
        
    if not compiled_dfs:
        if conn:
            conn.close()
        raise ValueError("[CRITICAL] Master data arrays could not be loaded. Empty datasets.")
        
    master_matrix = compiled_dfs[0]
    for next_df in compiled_dfs[1:]:
        master_matrix = master_matrix.join(next_df, how='outer')
        
    master_matrix.sort_index(inplace=True)
    
    for symbol in active_universe:
        if f'{symbol}_close' in master_matrix.columns:
            master_matrix[f'{symbol}_close'] = master_matrix[f'{symbol}_close'].ffill()
            master_matrix[f'{symbol}_open'] = master_matrix[f'{symbol}_open'].fillna(master_matrix[f'{symbol}_close'])
            master_matrix[f'{symbol}_high'] = master_matrix[f'{symbol}_high'].fillna(master_matrix[f'{symbol}_close'])
            master_matrix[f'{symbol}_low'] = master_matrix[f'{symbol}_low'].fillna(master_matrix[f'{symbol}_close'])
            master_matrix[f'{symbol}_ATR'] = master_matrix[f'{symbol}_ATR'].ffill().fillna(0.0)
            master_matrix[f'{symbol}_Is_Liquid'] = master_matrix[f'{symbol}_Is_Liquid'].fillna(0)
        
    # Append the configured opportunity-cost benchmark (config-driven).
    # CONFIG.get("benchmark_instrument") names the benchmark symbol; its
    # per-instrument table comes from instruments.json.
    # If no benchmark instrument is configured, or it has no
    # instruments.json entry or table, the benchmark is DISABLED — it is
    # never silently replaced by a flat rate (Section 3.11).
    benchmark_instrument = CONFIG.get("benchmark_instrument")
    benchmark_table = None
    if benchmark_instrument:
        _bench_meta = instruments_meta.get(benchmark_instrument)
        if _bench_meta is None:
            print(f"[BENCHMARK] Configured benchmark instrument '{benchmark_instrument}' has no instruments.json entry. Benchmark disabled.")
        else:
            benchmark_table = _bench_meta.get("table_name")
            if not benchmark_table:
                print(f"[BENCHMARK] Configured benchmark instrument '{benchmark_instrument}' has no table_name in instruments.json. Benchmark disabled.")
    if use_duckdb:
        if benchmark_table is not None:
            try:
                d_conn = duckdb.connect(duckdb_file, read_only=True)
                spy_df = d_conn.execute(f'SELECT timestamp, close FROM "{benchmark_table}" ORDER BY timestamp ASC').df()
                d_conn.close()
                if not spy_df.empty:
                    spy_df['timestamp'] = pd.to_datetime(spy_df['timestamp'])
                    spy_df.set_index('timestamp', inplace=True)
                    spy_df = spy_df[~spy_df.index.duplicated(keep='first')]
                    master_matrix = master_matrix.join(pd.DataFrame({'SP500_Raw_Close': spy_df['close']}), how='left')
                    master_matrix['SP500_Raw_Close'] = master_matrix['SP500_Raw_Close'].ffill()
            except Exception:
                pass
    elif conn is not None:
        try:
            if benchmark_table is not None:
                spy_df = pd.read_sql_query(f'SELECT timestamp, close FROM "{benchmark_table}" ORDER BY timestamp ASC;', conn)
                spy_df['timestamp'] = pd.to_datetime(spy_df['timestamp'])
                spy_df.set_index('timestamp', inplace=True)
                spy_df = spy_df[~spy_df.index.duplicated(keep='first')]
                master_matrix = master_matrix.join(pd.DataFrame({'SP500_Raw_Close': spy_df['close']}), how='left')
                master_matrix['SP500_Raw_Close'] = master_matrix['SP500_Raw_Close'].ffill()
        except Exception:
            pass
        conn.close()
    elif full_parquet_df is not None:
        if benchmark_instrument:
            try:
                symbol_col = None
                for col in ['Symbol', 'symbol', 'Ticker', 'ticker']:
                    if col in full_parquet_df.columns:
                        symbol_col = col
                        break
                if symbol_col is not None:
                    _bench_targets = {str(benchmark_instrument).strip().upper()}
                    _bench_db = instruments_meta.get(benchmark_instrument, {}).get("db_symbol")
                    if _bench_db:
                        _bench_targets.add(str(_bench_db).strip().upper())
                    spy_mask = full_parquet_df[symbol_col].astype(str).str.strip().str.upper().isin(_bench_targets)
                    spy_df = full_parquet_df[spy_mask].copy()
                else:
                    spy_df = pd.DataFrame()

                if not spy_df.empty:
                    if 'timestamp' in spy_df.columns:
                        spy_df['timestamp'] = pd.to_datetime(spy_df['timestamp'])
                        spy_df.set_index('timestamp', inplace=True)
                    elif 'Master_Date' in spy_df.columns:
                        spy_df['timestamp'] = pd.to_datetime(spy_df['Master_Date'])
                        spy_df.set_index('timestamp', inplace=True)
                    spy_df = spy_df[~spy_df.index.duplicated(keep='first')]
                    master_matrix = master_matrix.join(pd.DataFrame({'SP500_Raw_Close': spy_df['close']}), how='left')
                    master_matrix['SP500_Raw_Close'] = master_matrix['SP500_Raw_Close'].ffill()
            except Exception:
                pass

    return master_matrix.dropna(subset=[f'{asset}_close' for asset in active_universe if f'{asset}_close' in master_matrix.columns])


STAGES = ("sandbox", "validation", "full")


def resolve_stage_bounds(stage):
    """(start, end) for a stage word, from the config (backtest_dates).

    start is "YYYY-MM-DD 00:00:00", end is "YYYY-MM-DD 23:59:00" so the
    end day is fully included. "full" is the whole history in the
    config. "holdout" is refused: main.py cannot enforce the holdout
    lock, so the holdout runs only through holdout.py (Stage 6).
    Keep the config dates in sync with the split manifest after a
    workflow run, or a main.py stage will not match the workflow stage.
    """
    if stage == "holdout":
        raise ValueError(
            "stage 'holdout' is refused in main.py: main.py reads "
            "DuckDB directly and cannot enforce the holdout lock. "
            "Run the holdout only through holdout.py (Stage 6).")
    if stage not in STAGES:
        raise ValueError(
            "unknown stage %r; use one of %s" % (stage, ", ".join(STAGES)))
    dates = CONFIG.get("backtest_dates") or {}
    part = dates.get(stage) or {}
    start, end = part.get("start"), part.get("end")
    if not start or not end:
        raise ValueError(
            "config has no backtest_dates for stage %r; add it to %s"
            % (stage, CONFIG_PATH))
    return start + " 00:00:00", end + " 23:59:00"


def execute_standard_backtest_pass():
    """
    Executes a backtest pass with multi-mode and institutional risk mandate support:
      Mode A: Single-Strategy Isolated Validation (Fast-Path Numba Kernel)
      Mode B: Multi-Strategy Portfolio Allocation (Legacy Calendar Rebalance or Dynamic SPC Clustering)
    """
    print("\n" + "="*70)
    if PORTFOLIO_MODE == "PORTFOLIO":
        print("     IGNITING V3.9 HIERARCHICAL MULTI-STRATEGY PORTFOLIO BACKTEST     ")
    else:
        print("     IGNITING V3.9 SINGLE-STRATEGY HIGH-SPEED JIT PRODUCTION BACKTEST     ")
    print("="*70 + "\n")
    
    start_date, end_date = resolve_stage_bounds(STAGE)
    print(f"[STAGE] Running stage '{STAGE}': {start_date} to {end_date} "
          f"(dates from config)")

    # Dynamic Warmup Configuration Resolution
    warmup_cfg = CONFIG.get("warmup_settings", {})
    warmup_enabled = bool(warmup_cfg.get("enabled", False))
    warmup_days = int(warmup_cfg.get("warmup_days", 0)) if warmup_enabled else 0

    fetch_start = start_date
    if warmup_enabled and warmup_days > 0 and start_date:
        fetch_start = str(pd.to_datetime(start_date) - pd.Timedelta(days=warmup_days))
        print(f"[WARMUP] Burn-In Pre-Buffer Enabled: {warmup_days} days.")
        print(f"[WARMUP] Timeline: Ingesting buffer from {fetch_start} (Active Evaluation begins at {start_date})")

    raw_matrix = compile_master_hybrid_matrix(
        DB_PARAMS, STRATEGY_TIMEFRAME, 
        start_date=fetch_start, end_date=end_date, 
        target_assets=TARGET_ASSETS
    )
    
    if fetch_start and end_date:
        master_matrix = raw_matrix.loc[fetch_start:end_date].copy()
    else:
        master_matrix = raw_matrix.copy()
    
    if len(master_matrix) == 0:
        raise ValueError("[CRITICAL ERROR] Sliced validation matrix contains 0 data intervals. Verify date bounds.")
        
    sim_settings = CONFIG.get("simulation_settings", {})
    start_bal = float(sim_settings.get("starting_balance", 100000.0))
    friction_bps = float(sim_settings.get("friction_per_trade_percentage", 0.005) * 100)
    leverage = float(sim_settings.get("leverage", 1.0))

    alloc_cfg = CONFIG.get("portfolio_allocation", {})
    vol_floor = float(alloc_cfg.get("vol_floor", 0.05))
    max_weight = float(alloc_cfg.get("max_weight", 0.50))
    
    # --------------------------------------------------------------------------
    # TRUE PASSIVE BUY & HOLD BENCHMARK (ANCHORED STRICTLY TO START_DATE)
    # --------------------------------------------------------------------------
    eval_slice = master_matrix.loc[start_date:] if (start_date and start_date in master_matrix.index) else master_matrix
    if eval_slice.empty:
        eval_slice = master_matrix

    active_benchmark_cols = [f'{symbol}_close' for symbol in TARGET_ASSETS if f'{symbol}_close' in master_matrix.columns]
    if active_benchmark_cols:
        alloc_per_asset = start_bal / float(len(active_benchmark_cols))
        combined_benchmark_series = pd.Series(0.0, index=master_matrix.index)
        for col in active_benchmark_cols:
            p0 = float(eval_slice[col].iloc[0])
            if p0 > 0.0 and not np.isnan(p0):
                combined_benchmark_series += alloc_per_asset * (master_matrix[col] / p0)
            else:
                combined_benchmark_series += alloc_per_asset
        master_matrix['Combined_Benchmark'] = combined_benchmark_series
    else:
        master_matrix['Combined_Benchmark'] = start_bal
    
    # --------------------------------------------------------------------------
    # S&P 500 OPPORTUNITY COST BENCHMARK (ANCHORED STRICTLY TO START_DATE)
    # --------------------------------------------------------------------------
    # Config-driven (Section 3.11): when the benchmark instrument is not
    # configured (or has no data), the benchmark is DISABLED — no
    # SPY_Benchmark column is created and the flat-8% fallback is NOT used.
    # The equity export already handles the missing column conditionally.
    if 'SP500_Raw_Close' in master_matrix.columns and not master_matrix['SP500_Raw_Close'].isna().all():
        master_matrix['SP500_Raw_Close'] = master_matrix['SP500_Raw_Close'].ffill().bfill()
        spy_start_price = float(eval_slice['SP500_Raw_Close'].iloc[0])
        if spy_start_price > 0.0 and not np.isnan(spy_start_price):
            master_matrix['SPY_Benchmark'] = (master_matrix['SP500_Raw_Close'] / spy_start_price) * start_bal
        else:
            master_matrix['SPY_Benchmark'] = start_bal
        
    broker = CentralPortfolioBroker(
        initial_capital=start_bal,
        dynamic_friction_bps=friction_bps,
        leverage=leverage
    )

    os.makedirs("logs", exist_ok=True)

    t_start = time.perf_counter()
    warmup_end_bound = start_date if (warmup_enabled and warmup_days > 0) else None

    if PORTFOLIO_MODE == "PORTFOLIO":
        port_cfg = CONFIG.get("portfolio_strategy_settings", {})
        spc_cfg = port_cfg.get("strategy_portfolio_construction", {})
        spc_enabled = bool(spc_cfg.get("enabled", False))

        print(f"[PORTFOLIO] Active Strategy Roster ({len(STRATEGY_ROSTER)} Strategies):")
        strat_names = []
        for s in STRATEGY_ROSTER:
            print(f"  -> [{s['strategy_id']}] Class: {s['strategy_class']} | Alloc: {s.get('allocation_pct', 0.0)*100:.1f}% | TF: {s.get('timeframe', '1d')} | Assets: {s.get('target_assets')}")
            strat_names.append(s['strategy_id'])

        if spc_enabled:
            print("[PORTFOLIO] Strategy Portfolio Construction (SPC): ENABLED")
            print(f"  -> Lookback: {spc_cfg.get('lookback_days', 60)} Days | Decay (lambda): {spc_cfg.get('decay_factor', 0.94)} | Tree Cut: {spc_cfg.get('distance_cut', 0.50)}")
            target_vol_display = ACTIVE_MANDATE.get('target_annual_vol', spc_cfg.get('target_annual_vol', 0.15)) if ACTIVE_MANDATE else spc_cfg.get('target_annual_vol', 0.15)
            print(f"  -> Target Vol: {target_vol_display*100:.1f}% | Max Leverage: {spc_cfg.get('max_portfolio_leverage', 2.0):.1f}x | Drift Band: {spc_cfg.get('drift_threshold', 0.10)*100:.1f}%")
            print(f"  -> Margin Cap: {spc_cfg.get('margin_cap_pct', 0.40)*100:.1f}% | Warmup: {spc_cfg.get('warmup_days', 60)} Days")
        else:
            print(f"[PORTFOLIO] Rebalancing Frequency Cadence: {REBALANCE_FREQ}")
        
        engine = CentralPortfolioEngine(
            matrix_df=master_matrix,
            target_assets=TARGET_ASSETS,
            broker=broker,
            warmup_end_date=warmup_end_bound,
            vol_floor=vol_floor,
            max_weight=max_weight,
            portfolio_mode="PORTFOLIO",
            strategy_roster=STRATEGY_ROSTER,
            rebalance_freq=REBALANCE_FREQ,
            spc_config=spc_cfg,
            mandate_config=ACTIVE_MANDATE
        )
        engine.run()

        joined_strat_name = "_".join(strat_names)
        file_prefix = generate_production_filename_base(joined_strat_name, STRATEGY_TIMEFRAME, TARGET_ASSETS, 
                                                       portfolio_mode="PORTFOLIO", rebal_freq=REBALANCE_FREQ,
                                                       mandate_tag=MANDATE_TAG)
    else:
        # Isolated Single Strategy Mode
        single_cfg = CONFIG.get("single_strategy_settings", {})
        strat_class_name = single_cfg.get("strategy_class", ACTIVE_STRATEGY.__name__)
        strat_cls = getattr(strategy, strat_class_name, ACTIVE_STRATEGY)
        strat_params = single_cfg.get("strategy_params", getattr(strategy, "DEFAULT_PARAMS", {}))
        # The strategy's sizing cap is leverage-aware: the broker leverage
        # from simulation_settings is the single source of truth.
        strat_params = dict(strat_params)
        strat_params["leverage"] = float(leverage)

        print(f"[SINGLE] Active Isolated Strategy: {strat_cls.__name__} | Timeframe: {STRATEGY_TIMEFRAME.upper()} | Universe: {TARGET_ASSETS}")
        engine = CentralPortfolioEngine(
            matrix_df=master_matrix,
            target_assets=TARGET_ASSETS,
            broker=broker,
            warmup_end_date=warmup_end_bound,
            strategy_class=strat_cls,
            strategy_params=strat_params,
            timeframe=STRATEGY_TIMEFRAME,
            vol_floor=vol_floor,
            max_weight=max_weight,
            portfolio_mode="SINGLE",
            mandate_config=ACTIVE_MANDATE
        )
        engine.run()
        file_prefix = generate_production_filename_base(strat_cls.__name__, STRATEGY_TIMEFRAME, TARGET_ASSETS, 
                                                       portfolio_mode="SINGLE", mandate_tag=MANDATE_TAG)

    t_elapsed = time.perf_counter() - t_start
    print(f"\n[ENGINE] Simulation Completed in: {t_elapsed:.4f} seconds.")

    # Export Centralized Trade Log
    single_run_trade_file = f"logs/single_run_{file_prefix}_trade_log.csv"
    if broker.trade_ledger:
        trade_df = pd.DataFrame(broker.trade_ledger)
        if 'Date' in trade_df.columns and warmup_end_bound:
            trade_df = trade_df[pd.to_datetime(trade_df['Date']) >= pd.to_datetime(warmup_end_bound)]
        if ACTIVE_MANDATE:
            trade_df['Mandate_Tier'] = ACTIVE_MANDATE.get('tier_id', '1')
            trade_df['Mandate_Name'] = ACTIVE_MANDATE.get('name', '')
        trade_df.to_csv(single_run_trade_file, index=False)
        print(f"[SYSTEM] Centralized Single Pass Trade Log exported to {single_run_trade_file}")

    # Export the separate labelled trade log (Step 8 writer). Both logs are
    # written by the same run and share the run tag (file_prefix); the
    # original log above is untouched. In PORTFOLIO mode the multi-strategy
    # labelling is deferred (Step 7 scope), so engine.labelled_trades is
    # empty and the writer writes a header-only file.
    single_run_labeled_file = write_labeled_trade_log(
        getattr(engine, "labelled_trades", []), file_prefix, logs_dir="logs"
    )
    print(f"[SYSTEM] Labelled Trade Log exported to {single_run_labeled_file}")
    
    # Export Consolidated Equity Curve Matrix
    equity_curve_df = engine.equity_curve_records.copy()
    if not equity_curve_df.empty:
        if 'Master_Date' in equity_curve_df.columns:
            equity_curve_df.set_index('Master_Date', inplace=True)
        if warmup_end_bound:
            equity_curve_df = equity_curve_df.loc[warmup_end_bound:]
        equity_curve_df['Combined_Benchmark'] = master_matrix.loc[equity_curve_df.index, 'Combined_Benchmark']
        if 'SPY_Benchmark' in master_matrix.columns:
            equity_curve_df['SPY_Benchmark'] = master_matrix.loc[equity_curve_df.index, 'SPY_Benchmark']
        if ACTIVE_MANDATE:
            equity_curve_df['Mandate_Tier'] = ACTIVE_MANDATE.get('tier_id', '1')
            equity_curve_df['Mandate_Name'] = ACTIVE_MANDATE.get('name', '')
        equity_curve_df.reset_index(inplace=True)
    
    single_run_equity_file = f"logs/single_run_{file_prefix}_equity_curve.csv"
    equity_curve_df.to_csv(single_run_equity_file, index=False)
    print(f"[SYSTEM] Master Equity Curve Matrix exported to: {single_run_equity_file}")
    print(f"\n[SUCCESS] Backtest pass execution complete. Logs written to logs/ directory.\n")


def execute_live_forward_tracking():
    """
    Executes live forward testing loop with dual-mode support and institutional mandate governance:
      Mode A: Single-Strategy Execution
      Mode B: Hierarchical Multi-Strategy Live Execution with Physical Order Netting,
              Virtual Ledger Synchronization, Automated Periodic Macro Rebalancing,
              Dynamic Strategy Portfolio Construction (SPC), Clean State 1 Liquidations,
              and Recovery Hysteresis Gate.
    """
    print("\n" + "="*70)
    if PORTFOLIO_MODE == "PORTFOLIO":
        print("     IGNITING LIVE HIERARCHICAL MULTI-STRATEGY FORWARD TESTING (V3.9)   ")
    else:
        print("     IGNITING LIVE SINGLE-STRATEGY FORWARD TESTING EXECUTION LOOP (V3.9) ")
    print("="*70 + "\n")
    from mt5_shadow_broker import MT5ShadowBroker
    
    live_config_path = 'configs/config_live.json'
    if not os.path.exists(live_config_path):
        raise FileNotFoundError("[CRITICAL] Live production config 'configs/config_live.json' missing.")
        
    with open(live_config_path, 'r') as f:
        live_cfg = json.load(f)
        
    mt5_settings = live_cfg.get("mt5_settings", {})
    terminal_path = mt5_settings.get("terminal_path")
    magic_number = int(mt5_settings.get("magic_number", 1001))
    
    sim_settings = live_cfg.get("simulation_settings", {})
    init_cap = float(sim_settings.get("starting_balance_cfd", 100000.0))
    leverage = float(sim_settings.get("leverage", 1.0))
    friction_bps = float(sim_settings.get("friction_per_trade_percentage", 0.005) * 100)
    circuit_breaker_usd = float(sim_settings.get("equity_circuit_breaker_usd", 0.0))
    flatten_on_breach = bool(sim_settings.get("circuit_breaker_flatten_positions", True))
    
    warmup_lookback = int(live_cfg.get("warmup_lookback", 250))
    poll_interval_seconds = int(live_cfg.get("poll_interval_seconds", 5))
    sync_position_on_startup = bool(live_cfg.get("sync_position_on_startup", False))
    auto_reconcile = bool(live_cfg.get("auto_reconcile_offline_trades", True))
    lookback_hours = int(live_cfg.get("lookback_sweep_hours", 72))

    alloc_cfg = live_cfg.get("portfolio_allocation", {})
    vol_floor = float(alloc_cfg.get("vol_floor", 0.05))
    max_weight = float(alloc_cfg.get("max_weight", 0.50))

    mode = str(live_cfg.get("portfolio_mode", "SINGLE")).strip().upper()

    # Live Mandate Resolution
    live_mandate_cfg = live_cfg.get("investor_mandate", {})
    live_mandate_enabled = bool(live_mandate_cfg.get("enabled", False))
    live_selected_tier = str(live_mandate_cfg.get("selected_tier", "1"))
    live_registry_file = live_mandate_cfg.get("mandate_registry", "configs/risk_mandates.json")

    live_active_mandate = None
    live_scale = 1.0
    live_max_dd = -1.0
    live_warning_ratio = 0.70
    live_recovery_ratio = 0.50
    live_target_vol = 0.14

    if live_mandate_enabled and os.path.exists(live_registry_file):
        try:
            with open(live_registry_file, "r") as f:
                l_reg = json.load(f).get("tiers", {})
            if live_selected_tier in l_reg:
                live_active_mandate = l_reg[live_selected_tier]
                live_scale = float(live_active_mandate.get("exposure_scale_factor", 1.0))
                live_max_dd = float(live_active_mandate.get("max_peak_drawdown_limit", -0.16))
                live_warning_ratio = float(live_active_mandate.get("warning_drawdown_ratio", 0.70))
                live_recovery_ratio = float(live_active_mandate.get("recovery_drawdown_ratio", 0.50))
                live_target_vol = float(live_active_mandate.get("target_annual_vol", 0.14))

                warn_thresh_disp = live_max_dd * live_warning_ratio
                rec_thresh_disp = warn_thresh_disp * (1.0 - live_recovery_ratio)

                print(f"[LIVE MANDATE] Enforcing {live_active_mandate.get('name', 'Tier ' + live_selected_tier)}")
                print(f"               Scale: {live_scale}x | Max DD: {live_max_dd*100:.1f}% | Warning: {warn_thresh_disp*100:.1f}% | Recovery: {rec_thresh_disp*100:.1f}%")
        except Exception as e:
            print(f"[LIVE MANDATE WARNING] Failed to load mandate registry: {e}")

    shadow_broker = MT5ShadowBroker(
        db_params=DB_PARAMS, 
        terminal_path=terminal_path, 
        strategy_name="PortfolioEngine" if mode == "PORTFOLIO" else ACTIVE_STRATEGY.__name__, 
        magic_number=magic_number, 
        initial_capital=init_cap, 
        friction_bps=friction_bps,
        leverage=leverage
    )
    
    print(f"[LIVE ENVIRONMENT] Connected to MT5 Terminal instance at: {terminal_path}")
    print(f"[LIVE ENVIRONMENT] Master Magic Number Binding: {magic_number}")
    print(f"[LIVE ENVIRONMENT] Operational Mode: {mode}")
    print(f"[LIVE ENVIRONMENT] Target Universe: {TARGET_ASSETS}")
    print(f"[LIVE ENVIRONMENT] Equity circuit breaker: ${circuit_breaker_usd:.2f} (0.0 = disabled)")
    print("="*70)

    # 1. Startup Offline Reconciliation Sweep across Unified Universe
    recovered_positions = {}
    if auto_reconcile:
        recovered_positions = shadow_broker.reconcile_offline_state(TARGET_ASSETS, lookback_hours=lookback_hours)

    # 2. Structure Architecture & Strategy Instances
    if mode == "PORTFOLIO":
        port_settings = live_cfg.get("portfolio_strategy_settings", {})
        roster = port_settings.get("strategies", [])
        rebal_freq = port_settings.get("rebalancing_frequency", "3M")
        spc_cfg = port_settings.get("strategy_portfolio_construction", {})
        spc_enabled = bool(spc_cfg.get("enabled", False))

        if spc_enabled:
            print("[LIVE PORTFOLIO] Strategy Portfolio Construction (SPC): ENABLED")
            cluster_allocator = HierarchicalClusterAllocator(
                lookback_days=int(spc_cfg.get("lookback_days", 60)),
                decay_factor=float(spc_cfg.get("decay_factor", 0.94)),
                distance_cut=float(spc_cfg.get("distance_cut", 0.50)),
                target_annual_vol=live_target_vol if live_mandate_enabled else float(spc_cfg.get("target_annual_vol", 0.35)),
                max_portfolio_leverage=float(spc_cfg.get("max_portfolio_leverage", 2.0)),
                drift_threshold=float(spc_cfg.get("drift_threshold", 0.10)),
                vol_spike_delever_pct=float(spc_cfg.get("vol_spike_delever_pct", 0.20)),
                relever_cooling_days=int(spc_cfg.get("relever_cooling_days", 5)),
                margin_cap_pct=float(spc_cfg.get("margin_cap_pct", 1.00)),
                dust_threshold_usd=float(spc_cfg.get("dust_threshold_usd", 500.0)),
                exposure_scale_factor=live_scale if live_mandate_enabled else 1.0
            )
        else:
            cluster_allocator = None
            print(f"[LIVE PORTFOLIO] Rebalancing Frequency Cadence: {rebal_freq}")
        
        virtual_ledgers: Dict[str, VirtualStrategyLedger] = {}
        strat_instances: Dict[str, Any] = {}
        strat_budgeters: Dict[str, InverseVolatilityBudgeter] = {}
        strat_assets: Dict[str, List[str]] = {}
        strat_tfs: Dict[str, str] = {}
        virtual_targets: Dict[str, Dict[str, float]] = {}
        resamplers: Dict[Tuple[str, str], StatefulStreamResampler] = {}
        active_strategy_budgets: Dict[str, float] = {}
        strat_ids = [str(s["strategy_id"]) for s in roster]

        for s_cfg in roster:
            s_id = str(s_cfg["strategy_id"])
            s_cls_name = s_cfg["strategy_class"]
            s_alloc = float(s_cfg.get("allocation_pct", 0.0))
            s_tf = str(s_cfg.get("timeframe", "1d")).strip().lower()
            s_assets = list(s_cfg.get("target_assets") or live_cfg.get("target_assets", []))

            strat_cls = getattr(strategy, s_cls_name) if hasattr(strategy, s_cls_name) else ACTIVE_STRATEGY
            s_nominal_cap = init_cap * s_alloc
            virtual_ledgers[s_id] = VirtualStrategyLedger(
                strategy_id=s_id, allocation_pct=s_alloc,
                initial_capital=s_nominal_cap, leverage=leverage,
                friction_rate=friction_bps / 10000.0
            )
            strat_budgeters[s_id] = InverseVolatilityBudgeter(
                vol_floor=vol_floor, max_weight=max_weight,
                exposure_scale_factor=live_scale if live_mandate_enabled else 1.0
            )
            strat_assets[s_id] = s_assets
            strat_tfs[s_id] = s_tf
            virtual_targets[s_id] = {sym: 0.0 for sym in s_assets}
            active_strategy_budgets[s_id] = s_nominal_cap

            if issubclass(strat_cls, PortfolioStrategy):
                strat_instances[s_id] = strat_cls()
            else:
                strat_instances[s_id] = {sym: strat_cls() for sym in s_assets}

            for sym in s_assets:
                resamplers[(s_id, sym)] = StatefulStreamResampler(target_timeframe=s_tf)

        governor = PortfolioGovernor()
        resolver = DifferentialResolver()
    else:
        single_cfg = live_cfg.get("single_strategy_settings", {})
        strat_class_name = single_cfg.get("strategy_class", ACTIVE_STRATEGY.__name__)
        strat_cls = getattr(strategy, strat_class_name) if hasattr(strategy, strat_class_name) else ACTIVE_STRATEGY
        is_port_strat = issubclass(strat_cls, PortfolioStrategy)

        if is_port_strat:
            portfolio_strategy_inst = strat_cls()
            strategies = {}
        else:
            portfolio_strategy_inst = None
            strategies = {symbol: strat_cls() for symbol in TARGET_ASSETS}

        resamplers_single = {symbol: StatefulStreamResampler(target_timeframe=STRATEGY_TIMEFRAME) for symbol in TARGET_ASSETS}
        budgeter_single = InverseVolatilityBudgeter(
            vol_floor=vol_floor, max_weight=max_weight,
            exposure_scale_factor=live_scale if live_mandate_enabled else 1.0
        )

    last_bar_time: Dict[str, Optional[datetime.datetime]] = {sym: None for sym in TARGET_ASSETS}
    last_known_price: Dict[str, Optional[float]] = {sym: None for sym in TARGET_ASSETS}
    last_known_atr: Dict[str, float] = {sym: 0.0 for sym in TARGET_ASSETS}
    prev_loop_time: Optional[datetime.datetime] = None

    # Live Mandate State Trackers with Hysteresis
    live_peak_equity = init_cap
    live_mandate_state = 0
    live_warning_threshold = live_max_dd * live_warning_ratio
    live_recovery_threshold = live_warning_threshold * (1.0 - live_recovery_ratio)

    # 3. Warm-Up Historical Replay Pass
    print(f"[WARMUP] Backfilling last {warmup_lookback} completed M1 bars across universe...")
    for symbol in TARGET_ASSETS:
        mt5.symbol_select(symbol, True)
        rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M1, 1, warmup_lookback)
        if rates is None or len(rates) == 0:
            print(f"[WARMUP WARNING] No historical M1 data returned for {symbol}. Cold start.")
            continue

        for bar in rates:
            bar_time = datetime.datetime.utcfromtimestamp(bar['time'])
            last_known_price[symbol] = float(bar['close'])
            last_bar_time[symbol] = bar_time

            if mode == "PORTFOLIO":
                for s_cfg in roster:
                    strategy_id = str(s_cfg["strategy_id"])
                    if symbol in strat_assets[strategy_id]:
                        res = resamplers[(strategy_id, symbol)]
                        out = res.process_minute_tick(
                            timestamp_val=bar_time, m1_open=float(bar['open']),
                            m1_high=float(bar['high']), m1_low=float(bar['low']),
                            m1_close=float(bar['close']), m1_atr=0.0
                        )
                        if out['is_complete']:
                            c_bar = {'Symbol': symbol, 'open': out['open'], 'high': out['high'],
                                     'low': out['low'], 'close': out['close'],
                                     'ATR': out['ATR'], 'timestamp': bar_time}
                            inst = strat_instances[strategy_id]
                            if isinstance(inst, dict):
                                inst[symbol].generate_signal(c_bar, init_cap / max(1, len(TARGET_ASSETS)))
            else:
                out = resamplers_single[symbol].process_minute_tick(
                    timestamp_val=bar_time, m1_open=float(bar['open']),
                    m1_high=float(bar['high']), m1_low=float(bar['low']),
                    m1_close=float(bar['close']), m1_atr=0.0
                )
                if out['is_complete'] and not is_port_strat:
                    c_bar = {'Symbol': symbol, 'open': out['open'], 'high': out['high'],
                             'low': out['low'], 'close': out['close'],
                             'ATR': out['ATR'], 'timestamp': bar_time}
                    strategies[symbol].generate_signal(c_bar, init_cap / max(1, len(TARGET_ASSETS)))

    print("[WARMUP & STATE SYNC] Complete. Entering live polling loop.\n")
    halted = False

    # 4. Master Live Polling Execution Loop
    while True:
        try:
            now_utc = datetime.datetime.utcnow()

            # --- CIRCUIT BREAKER & MANDATE GOVERNANCE AUDIT ---
            if not halted:
                known_p = {s: p for s, p in last_known_price.items() if p is not None}
                if known_p:
                    curr_eq = shadow_broker.get_current_equity(known_p)

                    # Macro Emergency Floor
                    if circuit_breaker_usd > 0.0 and curr_eq <= circuit_breaker_usd:
                        print(f"\n[CIRCUIT BREAKER TRIPPED] Equity ${curr_eq:.2f} <= floor ${circuit_breaker_usd:.2f}.")
                        halted = True
                        if flatten_on_breach:
                            for sym, pos in list(shadow_broker.positions.items()):
                                if abs(pos.get('units', 0.0)) > 1e-8:
                                    tick = mt5.symbol_info_tick(sym)
                                    if tick:
                                        shadow_broker.execute_order(sym, 0, tick.bid, target_units=0.0, is_liquid=True, date=str(now_utc))
                        print("[CIRCUIT BREAKER] Orders halted. Intervention required.\n")
                        break

                    # Institutional Mandate Circuit Breaker Audit with Recovery Hysteresis
                    if live_mandate_enabled:
                        if curr_eq > live_peak_equity:
                            live_peak_equity = curr_eq
                        live_current_dd = (curr_eq - live_peak_equity) / live_peak_equity if live_peak_equity > 0.0 else 0.0

                        # State 2: 100% Mandate Drawdown Breach (Hard Cease & Liquidate)
                        if live_current_dd <= live_max_dd:
                            print(f"\n[MANDATE CEASE TRIPPED] Drawdown {live_current_dd*100:.2f}% breached tier limit {live_max_dd*100:.1f}%.")
                            print("[MANDATE] Liquidating all open physical positions and freezing execution permanently...")
                            halted = True
                            for sym, pos in list(shadow_broker.positions.items()):
                                if abs(pos.get('units', 0.0)) > 1e-8:
                                    tick = mt5.symbol_info_tick(sym)
                                    if tick:
                                        shadow_broker.execute_order(sym, 0, tick.bid if pos.get('units', 0.0) > 0 else tick.ask, target_units=0.0, is_liquid=True, date=str(now_utc))
                            if mode == "PORTFOLIO":
                                for s_id in virtual_ledgers:
                                    virtual_ledgers[s_id].liquidate_all_to_flat(known_p, str(now_utc))
                                    for sym in strat_assets[s_id]:
                                        virtual_targets[s_id][sym] = 0.0
                            break

                        # State 1 Entry: Breached warning threshold from State 0 -> Liquidate to flat immediately
                        elif live_mandate_state == 0 and live_current_dd <= live_warning_threshold:
                            live_mandate_state = 1
                            print(f"\n[MANDATE WARNING TRIGGERED] Drawdown {live_current_dd*100:.2f}% breached warning threshold ({live_warning_threshold*100:.1f}%).")
                            print("[MANDATE] Liquidating all open positions to flat cash and halving upstream exposure scale...")
                            for sym, pos in list(shadow_broker.positions.items()):
                                if abs(pos.get('units', 0.0)) > 1e-8:
                                    tick = mt5.symbol_info_tick(sym)
                                    if tick:
                                        p = tick.bid if pos.get('units', 0.0) > 0 else tick.ask
                                        shadow_broker.execute_order(sym, 0, p, target_units=0.0, is_liquid=True, date=str(now_utc))
                            if mode == "PORTFOLIO":
                                for s_id in virtual_ledgers:
                                    virtual_ledgers[s_id].liquidate_all_to_flat(known_p, str(now_utc))
                                    for sym in strat_assets[s_id]:
                                        virtual_targets[s_id][sym] = 0.0

                        # State 1 -> State 0 Recovery: Recovered past hysteresis floor
                        elif live_mandate_state == 1 and live_current_dd >= live_recovery_threshold:
                            live_mandate_state = 0
                            print(f"\n[MANDATE RECOVERY REACHED] Drawdown recovered to {live_current_dd*100:.2f}% (Threshold: {live_recovery_threshold*100:.1f}%).")
                            print("[MANDATE] Restoring unconstrained exposure scale...")

            # --- MACRO REBALANCING AUDIT (PORTFOLIO MODE) ---
            if mode == "PORTFOLIO" and prev_loop_time is not None and not halted:
                is_day_change = (prev_loop_time.date() != now_utc.date())

                if spc_enabled and is_day_change:
                    known_p = {s: p for s, p in last_known_price.items() if p is not None}
                    for s_id, v_ledger in virtual_ledgers.items():
                        v_ledger.record_daily_close(str(prev_loop_time), known_p)

                    min_ret_len = min(len(l.daily_returns) for l in virtual_ledgers.values()) if virtual_ledgers else 0
                    if min_ret_len >= 2:
                        look_w = min(min_ret_len, cluster_allocator.lookback_days)
                        ret_mat = np.column_stack([
                            np.array(virtual_ledgers[s_id].daily_returns[-look_w:], dtype=np.float64)
                            for s_id in strat_ids
                        ])

                        current_exps = {}
                        for s_id, v_ledger in virtual_ledgers.items():
                            e_val = 0.0
                            for sym, pos in v_ledger.positions.items():
                                u = abs(pos.get('units', 0.0))
                                p = known_p.get(sym, pos.get('sim_entry_price', 0.0))
                                e_val += u * p
                            current_exps[s_id] = e_val

                        port_eq_live = shadow_broker.get_current_equity(known_p)
                        if port_eq_live <= 0.0:
                            port_eq_live = shadow_broker.cash

                        mandate_multiplier = 0.50 if (live_mandate_enabled and live_mandate_state == 1) else 1.0
                        alloc_res = cluster_allocator.allocate_portfolio_strategy_budgets(
                            strategy_ids=strat_ids,
                            returns_history_matrix=ret_mat,
                            current_exposures=current_exps,
                            account_equity=port_eq_live,
                            periods_per_year=252.0,
                            mandate_target_annual_vol=live_target_vol if live_mandate_enabled else None,
                            mandate_exposure_scale=(live_scale * mandate_multiplier) if live_mandate_enabled else None
                        )

                        if alloc_res["rebalance_triggered"]:
                            active_strategy_budgets = alloc_res["target_budgets"]
                            for s_id in strat_ids:
                                target_c = alloc_res["target_budgets"][s_id]
                                virtual_ledgers[s_id].cash = max(100.0, target_c - sum(p['margin_reserved'] for p in virtual_ledgers[s_id].positions.values()))
                            print(f"[SPC LIVE REBALANCE] Volatility regime or drift threshold crossed. Re-anchored strategy budgets.")

                elif not spc_enabled and _is_rebalance_boundary(prev_loop_time, now_utc, rebal_freq):
                    print(f"\n[REBALANCE] Scheduled Macro Rebalance Boundary Reached ({rebal_freq}). Executing Liquidation & Re-anchoring...")
                    for sym, pos in list(shadow_broker.positions.items()):
                        if abs(pos.get('units', 0.0)) > 1e-8:
                            tick = mt5.symbol_info_tick(sym)
                            if tick:
                                shadow_broker.execute_order(sym, 0, tick.bid, target_units=0.0, is_liquid=True, date=str(now_utc))
                    
                    known_p = {s: p for s, p in last_known_price.items() if p is not None}
                    tot_cap = shadow_broker.get_current_equity(known_p)
                    for s_id, v_ledger in virtual_ledgers.items():
                        v_ledger.liquidate_all_to_flat(known_p, str(now_utc))
                        v_ledger.rebalance_capital(tot_cap * v_ledger.allocation_pct)
                        for sym in strat_assets[s_id]:
                            virtual_targets[s_id][sym] = 0.0
                    print(f"[REBALANCE] Complete. Re-anchored Capital: ${tot_cap:,.2f}\n")

            # --- INGEST NEW M1 PRINTS ACROSS UNIVERSE ---
            for symbol in TARGET_ASSETS:
                rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M1, 1, 5)
                if rates is None or len(rates) == 0:
                    continue

                for bar in rates:
                    bar_time = datetime.datetime.utcfromtimestamp(bar['time'])
                    if last_bar_time[symbol] is not None and bar_time <= last_bar_time[symbol]:
                        continue

                    last_known_price[symbol] = float(bar['close'])
                    last_bar_time[symbol] = bar_time

                    if mode == "PORTFOLIO":
                        for s_cfg in roster:
                            s_id = str(s_cfg["strategy_id"])
                            if symbol in strat_assets[s_id]:
                                res = resamplers[(s_id, symbol)]
                                out = res.process_minute_tick(
                                    timestamp_val=bar_time, m1_open=float(bar['open']),
                                    m1_high=float(bar['high']), m1_low=float(bar['low']),
                                    m1_close=float(bar['close']), m1_atr=0.0
                                )
                                if out['is_complete']:
                                    c_bar = {'Symbol': symbol, 'open': out['open'], 'high': out['high'],
                                             'low': out['low'], 'close': out['close'],
                                             'ATR': out['ATR'], 'timestamp': bar_time}
                                    known_p = {s: p for s, p in last_known_price.items() if p is not None}
                                    strat_eq = virtual_ledgers[s_id].get_equity(known_p)
                                    
                                    mandate_multiplier = 0.50 if (live_mandate_enabled and live_mandate_state == 1) else 1.0
                                    s_cap_base = active_strategy_budgets.get(s_id, strat_eq) if spc_enabled else strat_eq
                                    s_cap_live = s_cap_base * mandate_multiplier

                                    strat_budgets = strat_budgeters[s_id].allocate_budgets(
                                        total_equity=s_cap_live, leverage=1.0 if spc_enabled else leverage,
                                        asset_volatilities={symbol: strat_budgeters[s_id].calculate_asset_volatility(out['close'], out['ATR'])},
                                        exposure_scale_factor=live_scale if (live_mandate_enabled and not spc_enabled) else 1.0
                                    )
                                    inst = strat_instances[s_id]
                                    if isinstance(inst, dict):
                                        sig_payload = inst[symbol].generate_signal(c_bar, strat_budgets.get(symbol, s_cap_live))
                                        u = float(sig_payload.get("target_units", 0.0)) if isinstance(sig_payload, dict) else float(sig_payload)
                                        virtual_targets[s_id][symbol] = u
                    else:
                        out = resamplers_single[symbol].process_minute_tick(
                            timestamp_val=bar_time, m1_open=float(bar['open']),
                            m1_high=float(bar['high']), m1_low=float(bar['low']),
                            m1_close=float(bar['close']), m1_atr=0.0
                        )
                        if out['is_complete']:
                            c_bar = {'Symbol': symbol, 'open': out['open'], 'high': out['high'],
                                     'low': out['low'], 'close': out['close'],
                                     'ATR': out['ATR'], 'timestamp': bar_time}
                            known_p = {s: p for s, p in last_known_price.items() if p is not None}
                            tot_eq = shadow_broker.get_current_equity(known_p)
                            
                            mandate_multiplier = 0.50 if (live_mandate_enabled and live_mandate_state == 1) else 1.0
                            effective_live_scale = (live_scale * mandate_multiplier) if live_mandate_enabled else 1.0
                            c_i = (tot_eq / max(1, len(TARGET_ASSETS))) * effective_live_scale
                            
                            if not is_port_strat:
                                sig_payload = strategies[symbol].generate_signal(c_bar, c_i)
                                u = float(sig_payload.get("target_units", 0.0)) if isinstance(sig_payload, dict) else float(sig_payload)
                                curr_u = shadow_broker.positions.get(symbol, {}).get('units', 0.0)
                                if abs(u - curr_u) > 1e-6 and not halted:
                                    tick = mt5.symbol_info_tick(symbol)
                                    if tick:
                                        p = tick.ask if u > curr_u else tick.bid
                                        shadow_broker.execute_order(symbol, 1, p, u, True, str(now_utc))

            # --- LIVE CROSS-STRATEGY SIGNAL NETTING & PHYSICAL DISPATCH (PORTFOLIO MODE) ---
            if mode == "PORTFOLIO" and not halted:
                known_p = {s: p for s, p in last_known_price.items() if p is not None}
                net_targets: Dict[str, float] = {sym: 0.0 for sym in TARGET_ASSETS}
                for s_id, v_ts in virtual_targets.items():
                    for sym, u in v_ts.items():
                        net_targets[sym] += u

                if spc_enabled:
                    port_eq_live = shadow_broker.get_current_equity(known_p)
                    net_notionals = {sym: abs(u * known_p.get(sym, 0.0)) for sym, u in net_targets.items()}
                    margin_k = cluster_allocator.calculate_margin_gate_scaling(
                        target_asset_notionals=net_notionals,
                        account_equity=port_eq_live,
                        default_margin_rate=1.0 / max(1.0, float(leverage))
                    )
                    if margin_k < 1.0:
                        for sym in net_targets:
                            net_targets[sym] *= margin_k
                        for s_id in virtual_targets:
                            for sym in virtual_targets[s_id]:
                                virtual_targets[s_id][sym] *= margin_k

                for sym, net_u in net_targets.items():
                    curr_phys_u = shadow_broker.positions.get(sym, {}).get('units', 0.0)
                    diff_u = abs(net_u - curr_phys_u)

                    if diff_u > 1e-6:
                        p_now = known_p.get(sym, 0.0)
                        is_full_exit = abs(net_u) < 1e-6
                        delta_notional = diff_u * p_now

                        if not is_full_exit and spc_enabled and delta_notional < cluster_allocator.dust_threshold_usd:
                            continue

                        tick = mt5.symbol_info_tick(sym)
                        if tick:
                            p = tick.ask if net_u > curr_phys_u else tick.bid
                            print(f"[NET DISPATCH] [{sym}] Net Target: {net_u:+.4f} (Physical Current: {curr_phys_u:+.4f}) -> Physical Fill")
                            shadow_broker.execute_order(sym, 1, p, net_u, True, str(now_utc))
                            for s_id in virtual_targets:
                                if sym in virtual_targets[s_id]:
                                    virtual_ledgers[s_id].commit_virtual_fill(sym, p, virtual_targets[s_id][sym], str(now_utc))

            prev_loop_time = now_utc
            time.sleep(poll_interval_seconds)

        except KeyboardInterrupt:
            print("\n[LIVE MONITOR] Shutdown stream interrupted manually. Closing connections safely...")
            break
        except Exception as e:
            print(f"[CRITICAL LOOP EXCEPTION]: {e}")
            time.sleep(10)


if __name__ == "__main__":
    if ENGINE_MODE == "FORWARD_TEST" or ENGINE_MODE == "LIVE":
        execute_live_forward_tracking()
    else:
        execute_standard_backtest_pass()