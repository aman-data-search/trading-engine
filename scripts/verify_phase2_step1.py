"""Phase 2 Step 1 check: each new variant class, run through the JIT path
on the validation window, must reproduce its Stage 5 numbers exactly —
trade by trade against the Stage 5 labelled logs, plus n / PnL /
expectancy / profit factor / label counts against validation_report_orb30.

Run from ~/workspace/trading-engine with the venv:
    ~/workspace/venvs/trading-engine/bin/python scripts/verify_phase2_step1.py
Exit code 0 only if every variant matches. Writes nothing.
"""
import copy
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root (this script lives in scripts/)

from data_handler import SplitAwareDataLoader
from strategy import (Intraday_ORB_30, Intraday_ORB_30_TP1x,
                      Intraday_ORB_30_Confirm, Intraday_ORB_30_Entry1200,
                      Intraday_ORB_30_NarrowOR, Intraday_ORB_30_OR15,
                      DEFAULT_PARAMS)
import validation
from validation import run_engine_backtest

SYMBOL = "US100.cash"
TIMEFRAME = "5m"
STARTING_BALANCE = 100000.0
FRICTION_BPS = 0.5
LEVERAGE = 10.0

VARIANTS = [
    ("baseline", Intraday_ORB_30, "baseline"),
    ("V1 TP1x", Intraday_ORB_30_TP1x, "variation_1"),
    ("V2 Confirm", Intraday_ORB_30_Confirm, "variation_2"),
    ("V3 Entry1200", Intraday_ORB_30_Entry1200, "variation_3"),
    ("V4 NarrowOR", Intraday_ORB_30_NarrowOR, "variation_4"),
    ("V5 OR15", Intraday_ORB_30_OR15, "variation_5"),
]

FLOAT_COLS = ["Entry_Price", "Exit_Price", "Stop_Loss", "Take_Profit"]
# Realized_PnL is compared separately: the Stage 5 logs store it rounded
# to 2 decimals, so a per-trade difference up to 0.005 is rounding, not
# a different trade. Prices in the logs are rounded to 5 decimals
# (diff up to 5e-06). Dates in the logs are naive strings while the
# engine's labelled trades carry tz-aware UTC timestamps, and direction
# is written to CSV as an int but held in memory as a float — all three
# are normalised below instead of compared raw.
EXACT_COLS = ["Trade_ID", "Symbol", "Label", "duration"]


def stats(trades_df):
    pnl = trades_df["Realized_PnL"]
    gross_profit = float(pnl[pnl > 0].sum())
    gross_loss = float(-pnl[pnl < 0].sum())
    pf = gross_profit / gross_loss if gross_loss > 0 else float("inf")
    return {
        "n_trades": int(len(trades_df)),
        "total_pnl": float(pnl.sum()),
        "expectancy": float(pnl.mean()) if len(pnl) else 0.0,
        "profit_factor": float(pf),
        "label_counts": trades_df["Label"].value_counts().to_dict(),
    }


def main():
    report = json.load(open("runs/orb30/stage5/validation_report_orb30.json"))
    expected = {"baseline": report["baseline"]}
    for v in report["variations"]:
        expected[v["run"]] = v

    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb")
    bars_df = validation.load_validation_bars(loader, SYMBOL)
    print("[CHECK] validation M1 rows: %d" % len(bars_df))

    params = copy.deepcopy(DEFAULT_PARAMS)
    params["leverage"] = LEVERAGE
    params["lot_step"] = 0.01

    failures = []
    for name, cls, run_key in VARIANTS:
        trades = run_engine_backtest(
            cls, copy.deepcopy(params), SYMBOL, bars_df,
            timeframe=TIMEFRAME, starting_balance=STARTING_BALANCE,
            friction_bps=FRICTION_BPS, leverage=LEVERAGE)
        new_df = pd.DataFrame(trades)
        log_path = ("runs/orb30/stage5/single_run_single_run_ORB30_VALIDATION_%s_"
                    "labeled_trade_log.csv" % run_key)
        old_df = pd.read_csv(log_path)
        exp = expected[run_key]

        problems = []
        # --- Summary numbers vs the report ---
        got = stats(new_df)
        if got["n_trades"] != exp["n_trades"]:
            problems.append("n_trades %d != %d" % (got["n_trades"], exp["n_trades"]))
        if abs(got["total_pnl"] - exp["total_pnl"]) > 0.10:
            # Per-trade PnL is rounded to 2dp in the log; summing the
            # rounded values accumulates a few cents over hundreds of
            # trades, so the total is compared to 10 cents, not 1 cent.
            problems.append("total_pnl %.2f != %.2f" % (got["total_pnl"], exp["total_pnl"]))
        if abs(got["expectancy"] - exp["expectancy"]) > 0.01:
            problems.append("expectancy %.2f != %.2f" % (got["expectancy"], exp["expectancy"]))
        if abs(got["profit_factor"] - exp["profit_factor"]) > 0.001:
            problems.append("PF %.3f != %.3f" % (got["profit_factor"], exp["profit_factor"]))
        if got["label_counts"] != exp["label_counts"]:
            problems.append("labels %s != %s" % (got["label_counts"], exp["label_counts"]))

        # --- Trade-by-trade vs the Stage 5 log ---
        if len(new_df) != len(old_df):
            problems.append("row count %d != log %d" % (len(new_df), len(old_df)))
        else:
            new_df = new_df.sort_values("Trade_ID").reset_index(drop=True)
            old_df = old_df.sort_values("Trade_ID").reset_index(drop=True)
            for col in EXACT_COLS:
                if not (new_df[col].astype(str) == old_df[col].astype(str)).all():
                    problems.append("column %s differs" % col)
            # direction: "LONG" in memory, 1 in the CSV — compare numerically.
            def _dir_to_int(v):
                s = str(v).strip().upper()
                if s == "LONG":
                    return 1
                if s == "SHORT":
                    return -1
                return int(float(v))
            if not (new_df["direction"].map(_dir_to_int)
                    == old_df["direction"].map(_dir_to_int)).all():
                problems.append("column direction differs")
            for col in ("Entry_Date", "Exit_Date"):
                # Compare wall-clock strings: the log is naive, the engine
                # carries tz-aware UTC. strftime drops the tz on both.
                a = pd.to_datetime(new_df[col]).dt.strftime("%Y-%m-%d %H:%M:%S")
                b = pd.to_datetime(old_df[col]).dt.strftime("%Y-%m-%d %H:%M:%S")
                if not (a == b).all():
                    problems.append("column %s differs" % col)
            for col in FLOAT_COLS:
                diff = np.abs(new_df[col].astype(float) - old_df[col].astype(float))
                if diff.max() > 1e-5:
                    problems.append("column %s max diff %.6g" % (col, diff.max()))
            pnl_diff = np.abs(new_df["Realized_PnL"].astype(float)
                              - old_df["Realized_PnL"].astype(float))
            if pnl_diff.max() > 0.01:
                problems.append("column Realized_PnL max diff %.6g" % pnl_diff.max())

        status = "PASS" if not problems else "FAIL"
        print("[CHECK] %s (%s): n=%d PnL=%.2f exp=%.2f PF=%.3f labels=%s -> %s"
              % (name, cls.__name__, got["n_trades"], got["total_pnl"],
                 got["expectancy"], got["profit_factor"],
                 got["label_counts"], status))
        for p in problems:
            print("        !! %s" % p)
            failures.append("%s: %s" % (name, p))

    if failures:
        print("[CHECK] FAILED (%d problem(s))" % len(failures))
        return 1
    print("[CHECK] ALL VARIANTS REPRODUCE THEIR STAGE 5 NUMBERS EXACTLY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
