"""Smoke test for Stage 3 — a template, NOT part of the engine.

Runs one strategy on one small sandbox window only, to prove the code
runs, the signals fire when the spec says they should, and the trade logs
are written correctly. This is NOT a judgement on whether the strategy
makes money — the window is one month, and the result is a diagnosis, not
proof. Proof comes later, on validation and holdout.

How it works: it replicates main.py's SINGLE backtest path
(execute_standard_backtest_pass) for the window below, because main.py
cannot run on this Linux venv (it imports MetaTrader5 at module level,
Windows-only). Everything below mirrors main.py: same DuckDB query, same
5-minute ATR, same broker (100k, friction and leverage from config), same
engine constructor arguments, same log writers. The only differences are
the narrowed dates (an in-memory override — config_backtest.json is never
touched) and the smoke file_prefix.

Window: sandbox only; holdout is never read, never unlocked. Warmup
pre-buffer 30 days, warmup_end_date = START.
Run from the repo root with the venv:
    python scripts/smoke_test.py

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
Everything below it reads these values; nothing strategy-specific is
hardcoded in the body. (The ORB-30 values are the defaults, so the
walkthrough runs unchanged.)
================================================================================
- STRATEGY_CLASS_NAME: the strategy class in strategy.py (e.g.
  "Intraday_ORB_30"). The class must follow the blueprint in strategy.py.
- SYMBOL: the instrument, exactly as named in configs/instruments.json.
- TABLE: the DuckDB table for that instrument (see instruments.json).
- START / END: the smoke window, inside the sandbox part only. One month
  is enough — this is a smoke test, not a backtest.
- TIMEFRAME: the bar timeframe the strategy is defined on ("5m" for
  ORB-30). The ATR resample and the engine both use this.
- FILE_PREFIX: the prefix for the two log files this run writes.
- RUN_FOLDER: where the logs go, under runs/<strategy>/stage3.
- CONFIG_STRATEGY_CLASS: the class name config_backtest.json must name
  under single_strategy_settings (it must match STRATEGY_CLASS_NAME).
================================================================================
"""
import json
import os
import sys

import duckdb
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root (this script lives in scripts/)

import strategy
from execution_handler import CentralPortfolioBroker
from trading_engine import CentralPortfolioEngine
from labeled_trade_log import write_labeled_trade_log

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY (see the instructions in the docstring above)
# --------------------------------------------------------------------------
STRATEGY_CLASS_NAME = "Intraday_First_Hour_Momentum_Continuation_Short"   # class in strategy.py
SYMBOL = "US100.cash"                      # instrument, as in instruments.json
TABLE = "us100_cash_m1"                    # DuckDB table for SYMBOL
START = "2019-05-27"                      # smoke window start (sandbox only)
END = "2019-06-27"                        # smoke window end (sandbox only)
TIMEFRAME = "5m"                          # bar timeframe the strategy uses
FILE_PREFIX = "FIRSTHOUR_SMOKE"    # prefix for the two log files
RUN_FOLDER = "runs/intraday-first-hour-momentum-continuation-short/stage3"  # where the logs go
# --------------------------------------------------------------------------

STRATEGY_CLASS = getattr(strategy, STRATEGY_CLASS_NAME)
# Derived from TIMEFRAME: pandas resample wants "5min", the engine wants "5m".
RESAMPLE_RULE = TIMEFRAME[:-1] + "min" if TIMEFRAME.endswith("m") else TIMEFRAME


def build_matrix():
    """Master matrix for one asset, mirroring compile_master_hybrid_matrix."""
    fetch_start = str(pd.to_datetime(START) - pd.Timedelta(days=30))
    con = duckdb.connect("quant_vault.duckdb", read_only=True)
    df = con.execute(
        'SELECT timestamp AS "Master_Date", open, high, low, close FROM "%s" '
        "ORDER BY timestamp ASC" % TABLE
    ).df()
    con.close()
    # DuckDB returns timestamps in the session timezone (e.g. PKT when
    # TZ=Asia/Karachi). Normalize to UTC clock readings first, or the
    # engine's ET conversion shifts by the session offset and the OR scan
    # reads the wrong session window.
    df["Master_Date"] = pd.to_datetime(df["Master_Date"], utc=True).dt.tz_localize(None)
    df.set_index("Master_Date", inplace=True)
    df.sort_index(inplace=True)
    df = df[~df.index.duplicated(keep="first")]
    buffered_start = pd.to_datetime(fetch_start) - pd.Timedelta(days=30)
    df = df.loc[buffered_start:END].copy()

    # Timeframe-native ATR, exactly as main.py computes it.
    htf_ohlc = df[["open", "high", "low", "close"]].resample(
        RESAMPLE_RULE, label="right", closed="left"
    ).agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna(subset=["close"])
    tr = pd.concat([
        htf_ohlc["high"] - htf_ohlc["low"],
        (htf_ohlc["high"] - htf_ohlc["close"].shift(1)).abs(),
        (htf_ohlc["low"] - htf_ohlc["close"].shift(1)).abs(),
    ], axis=1).max(axis=1)
    df["%s_ATR" % SYMBOL] = tr.rolling(window=21).mean().reindex(df.index, method="ffill").fillna(0.0)

    df = df.rename(columns={
        "open": "%s_open" % SYMBOL,
        "high": "%s_high" % SYMBOL,
        "low": "%s_low" % SYMBOL,
        "close": "%s_close" % SYMBOL,
    })
    df["%s_Is_Liquid" % SYMBOL] = 1
    return df


def main():
    cfg = json.load(open("configs/config_backtest.json"))
    single_cfg = cfg["single_strategy_settings"]
    assert single_cfg["strategy_class"] == STRATEGY_CLASS_NAME, single_cfg
    strat_params = single_cfg["strategy_params"]

    matrix = build_matrix()
    print("[SMOKE] matrix rows: %d  (%s to %s)" % (len(matrix), matrix.index[0], matrix.index[-1]))

    lev = float(cfg.get("simulation_settings", {}).get("leverage", 1.0))
    friction_bps = float(float(cfg.get("simulation_settings", {}).get("friction_per_trade_percentage", 0.005)) * 100)
    strat_params = dict(strat_params)
    strat_params["leverage"] = lev
    broker = CentralPortfolioBroker(
        initial_capital=100000.0, dynamic_friction_bps=friction_bps, leverage=lev
    )
    engine = CentralPortfolioEngine(
        matrix_df=matrix,
        target_assets=[SYMBOL],
        broker=broker,
        warmup_end_date=START,
        strategy_class=STRATEGY_CLASS,
        strategy_params=strat_params,
        timeframe=TIMEFRAME,
        vol_floor=0.05,
        max_weight=0.50,
        portfolio_mode="SINGLE",
        mandate_config=None,
    )
    engine.run()
    print("[SMOKE] engine run complete")

    os.makedirs(RUN_FOLDER, exist_ok=True)
    trade_file = "%s/single_run_%s_trade_log.csv" % (RUN_FOLDER, FILE_PREFIX)
    trades = [t for t in broker.trade_ledger
              if pd.to_datetime(t["Date"]) >= pd.to_datetime(START)]
    if trades:
        pd.DataFrame(trades).to_csv(trade_file, index=False)
    print("[SMOKE] original trade log: %s (%d rows)" % (trade_file, len(trades)))

    labelled_file = write_labeled_trade_log(
        getattr(engine, "labelled_trades", []), FILE_PREFIX, logs_dir=RUN_FOLDER
    )
    print("[SMOKE] labelled trade log: %s (%d rows)"
          % (labelled_file, len(getattr(engine, "labelled_trades", []))))

    # --- Diagnostics (smoke test only; no performance judgement) ---
    lab = pd.read_csv(labelled_file) if os.path.exists(labelled_file) else pd.DataFrame()
    if not lab.empty:
        print("[SMOKE] labels:", lab["Label"].value_counts().to_dict())
        print("[SMOKE] directions:", lab["direction"].value_counts().to_dict())
        print("[SMOKE] symbols:", lab["Symbol"].unique().tolist())
        print("[SMOKE] entry dates (ET):")
        et_entry = pd.to_datetime(lab["Entry_Date"], utc=True).dt.tz_convert("America/New_York")
        et_exit = pd.to_datetime(lab["Exit_Date"], utc=True).dt.tz_convert("America/New_York")
        for i, r in lab.iterrows():
            print("  #%d %s -> %s | entry %.2f SL %.2f TP %.2f | label %s | PnL %.2f"
                  % (r["Trade_ID"], et_entry.loc[i], et_exit.loc[i],
                     r["Entry_Price"], r["Stop_Loss"], r["Take_Profit"],
                     r["Label"], r["Realized_PnL"]))
        bad = lab[~lab["Label"].isin(["SL", "TP", "TIME_EXIT"])]
        print("[SMOKE] rows with a bad/missing label:", len(bad))
        print("[SMOKE] entry minutes (ET):", sorted(set(et_entry.dt.hour * 60 + et_entry.dt.minute)))
        print("[SMOKE] exit minutes (ET):", sorted(set(et_exit.dt.hour * 60 + et_exit.dt.minute)))
        print("[SMOKE] trades per day (max):", et_entry.dt.date.value_counts().max())
    else:
        print("[SMOKE] labelled log is header-only (zero closed trades)")

    tr = pd.read_csv(trade_file) if (trades and os.path.exists(trade_file)) else pd.DataFrame()
    if not tr.empty:
        print("[SMOKE] original log rows:", len(tr), "| columns:", list(tr.columns))
        print("[SMOKE] original log actions:", tr["Action"].value_counts().to_dict()
              if "Action" in tr.columns else "n/a")


if __name__ == "__main__":
    main()
