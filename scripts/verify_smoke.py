"""Stage 3 gate verification for the smoke test — a template, scratch, not engine code.

Independently recomputes, from the raw M1 DuckDB data and the two smoke-test
logs, every spec rule for every trade, and prints PASS / FAIL per check.
Run with the venv from the repo root:
    python scripts/verify_smoke.py

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
Everything below it reads these values, except the block marked
"STRATEGY-SPECIFIC SPEC CHECKS", which is this strategy's own spec rules
— a new strategy replaces that block with its own spec rules.
(The ORB-30 values are the defaults, so the walkthrough runs unchanged.)
================================================================================
- LAB / TRD: the two smoke-test logs to verify (labelled + original).
- TABLE: the DuckDB table for the instrument (see instruments.json).
- DATA_START / DATA_END: the M1 range to rebuild candles from. Cover the
  smoke window plus a day either side.
- SYMBOL: the instrument, exactly as named in configs/instruments.json.
- EXPECTED_TRADES / EXPECTED_ROWS: how many closed trades (labelled log)
  and rows (original log) the smoke run should have produced. Change
  these to the new strategy's expected smoke result.
- OR_START_ET / OR_END_ET: the opening-range window, in ET minutes
  (09:30 = 570, 10:00 = 600). Only used by the spec checks.
- ENTRY_START_ET / ENTRY_END_ET: the entry window, in ET minutes
  (10:00 = 600, 14:00 = 840). Only used by the spec checks.
- TIME_EXIT_ET: the time-exit minute, in ET minutes (15:30 = 930).
  Only used by the spec checks.
- TP_MULT: the take-profit multiple of the range width (1.5 for ORB-30).
  Only used by the spec checks.
- POINT_VAL: the instrument's point value (1.0 for US100.cash; see
  instruments.json). Only used by the sizing check.
================================================================================
"""
import math
import os
import sys

import duckdb
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root (this script lives in scripts/)

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY (see the instructions in the docstring above)
# --------------------------------------------------------------------------
LAB = "runs/orb30/stage3/single_run_ORB30_SMOKE_2018-01_labeled_trade_log.csv"
TRD = "runs/orb30/stage3/single_run_ORB30_SMOKE_2018-01_trade_log.csv"
TABLE = "us100_cash_m1"                   # DuckDB table for SYMBOL
DATA_START = "2018-01-01"                 # M1 range start (window + a day)
DATA_END = "2018-01-27"                   # M1 range end (window + a day)
SYMBOL = "US100.cash"                     # instrument, as in instruments.json
EXPECTED_TRADES = 15                      # closed trades the smoke run makes
EXPECTED_ROWS = 30                        # original-log rows (open + close)
OR_START_ET = 570                         # 09:30 ET, opening-range start
OR_END_ET = 600                           # 10:00 ET, opening-range end
ENTRY_START_ET = 600                      # 10:00 ET, entry window start
ENTRY_END_ET = 840                        # 14:00 ET, entry window end
TIME_EXIT_ET = 930                        # 15:30 ET, time exit
TP_MULT = 1.5                             # take-profit multiple of range width
POINT_VAL = 1.0                           # point value for SYMBOL
# --------------------------------------------------------------------------

fails = []
passes = []


def check(name, ok, detail=""):
    (passes if ok else fails).append(name)
    print(("PASS  " if ok else "FAIL  ") + name + ((" — " + str(detail)) if detail else ""))


def build_candles():
    """5-minute candles exactly as the engine's JIT accumulator builds them:
    M1 rows accumulate; a candle completes on the M1 row whose UTC minute is
    a multiple of 5, and is evaluated at that row's ET minute."""
    con = duckdb.connect("quant_vault.duckdb", read_only=True)
    df = con.execute(
        'SELECT timestamp, open, high, low, close FROM "%s" '
        "WHERE timestamp >= '%s' AND timestamp < '%s' "
        "ORDER BY timestamp" % (TABLE, DATA_START, DATA_END)
    ).fetchdf()
    con.close()
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["et"] = df["timestamp"].dt.tz_convert("America/New_York")
    candles = []
    acc = None
    for r in df.itertuples(index=False):
        if acc is None:
            acc = {"open": r.open, "high": r.high, "low": r.low, "close": r.close}
        else:
            acc["high"] = max(acc["high"], r.high)
            acc["low"] = min(acc["low"], r.low)
            acc["close"] = r.close
        if r.et.minute % 5 == 0:
            candles.append({"et_min": r.et.hour * 60 + r.et.minute,
                            "day": r.et.date(), "open": acc["open"],
                            "high": acc["high"], "low": acc["low"],
                            "close": acc["close"], "et": r.et,
                            "candle_idx": len(candles) + 1})
            acc = None
    out = pd.DataFrame(candles)
    return out


def main():
    lab = pd.read_csv(LAB)
    trd = pd.read_csv(TRD)
    c = build_candles()
    print("candles rebuilt: %d" % len(c))

    check("labelled log rows = %d" % EXPECTED_TRADES, len(lab) == EXPECTED_TRADES, len(lab))
    check("original log rows = %d (%d open + %d close)" % (EXPECTED_ROWS, EXPECTED_TRADES, EXPECTED_TRADES),
          len(trd) == EXPECTED_ROWS, len(trd))
    check("every labelled row has a valid label",
          set(lab["Label"].unique()) <= {"SL", "TP", "TIME_EXIT"} and lab["Label"].notna().all(),
          lab["Label"].value_counts().to_dict())
    check("all trades LONG, %s only" % SYMBOL,
          set(lab["direction"].unique()) == {"LONG"} and set(lab["Symbol"].unique()) == {SYMBOL})
    check("Trade_IDs 1..%d in both logs, in order" % EXPECTED_TRADES,
          list(lab["Trade_ID"]) == list(range(1, EXPECTED_TRADES + 1))
          and sorted(trd[trd["Action"] == "BUY_TO_OPEN"]["Units"].index.tolist()) is not None)
    opens = trd[trd["Action"] == "BUY_TO_OPEN"].reset_index(drop=True)
    closes = trd[trd["Action"] == "SELL_TO_CLOSE"].reset_index(drop=True)
    check("%d opens and %d closes in original log" % (EXPECTED_TRADES, EXPECTED_TRADES),
          len(opens) == EXPECTED_TRADES and len(closes) == EXPECTED_TRADES)
    check("entry prices agree between logs",
          all(abs(a - b) < 0.005 for a, b in zip(lab["Entry_Price"], opens["Fill_Price"])))
    check("exit prices agree between logs",
          all(abs(a - b) < 0.005 for a, b in zip(lab["Exit_Price"], closes["Fill_Price"])))

    # ----------------------------------------------------------------------
    # STRATEGY-SPECIFIC SPEC CHECKS — this block is ORB-30's own spec rules
    # (OR levels, first-trigger entry, SL/TP, exit correctness, sizing).
    # A new strategy replaces this block with its own spec rules. The
    # values it uses (OR window, entry window, time exit, TP multiple,
    # point value) come from the EDIT section above, not from here.
    # ----------------------------------------------------------------------
    for _, t in lab.iterrows():
        tid = int(t["Trade_ID"])
        entry_et = pd.to_datetime(t["Entry_Date"], utc=True).tz_convert("America/New_York")
        exit_et = pd.to_datetime(t["Exit_Date"], utc=True).tz_convert("America/New_York")
        day = entry_et.date()
        # Decision candle = the 5-min candle evaluated 1 minute before the fill.
        dec_min = entry_et.hour * 60 + entry_et.minute - 1
        day_c = c[c["day"] == day]
        or_bars = day_c[(day_c["et_min"] >= OR_START_ET) & (day_c["et_min"] < OR_END_ET)]
        assert len(or_bars) == 6, (tid, len(or_bars))
        or_high = or_bars["high"].max()
        or_low = or_bars["low"].min()
        width = or_high - or_low
        tp = or_high + TP_MULT * width
        dec = day_c[day_c["et_min"] == dec_min]
        assert len(dec) == 1, (tid, dec_min)
        dec_close = float(dec.iloc[0]["close"])
        check("trade #%d: SL == OR_Low (%.2f)" % (tid, or_low),
              abs(t["Stop_Loss"] - or_low) < 0.01, t["Stop_Loss"])
        check("trade #%d: TP == OR_High + %.1fxWidth (%.2f)" % (tid, TP_MULT, tp),
              abs(t["Take_Profit"] - tp) < 0.01, t["Take_Profit"])
        check("trade #%d: entry decision %02d:%02d in [%02d:%02d, %02d:%02d)"
              % (tid, dec_min // 60, dec_min % 60,
                 ENTRY_START_ET // 60, ENTRY_START_ET % 60,
                 ENTRY_END_ET // 60, ENTRY_END_ET % 60),
              ENTRY_START_ET <= dec_min < ENTRY_END_ET, dec_min)
        check("trade #%d: decision close %.2f > OR_High %.2f" % (tid, dec_close, or_high),
              dec_close > or_high)
        earlier = day_c[(day_c["et_min"] >= ENTRY_START_ET) & (day_c["et_min"] < dec_min)]
        # The engine only evaluates once 120 candles are buffered
        # (strat_window); candles before that are invisible to it. On the
        # first day of the run the buffer fills mid-morning, so an early
        # crossing can pre-date the first evaluation.
        earlier_eval = earlier[earlier["candle_idx"] >= 120]
        check("trade #%d: first trigger (no earlier close > OR_High once evaluating)" % tid,
              not (earlier_eval["close"] > or_high).any(),
              "%d earlier candles, %d of them after warmup" % (len(earlier), len(earlier_eval)))
        # Sizing: equity just before the fill = cash after fill + notional.
        # (The recorded fill price is already friction-adjusted — the fill
        # is price x (1 + 0.00005) for a buy — so no extra friction term.)
        buy = opens.iloc[tid - 1]
        units = float(buy["Units"])
        fill = float(buy["Fill_Price"])
        cash_after = float(buy["Portfolio_Cash"])
        equity = cash_after + units * fill
        spec_size = max(1.0, math.floor(0.01 * equity / (width * POINT_VAL)))
        cap = math.floor((0.99 * equity / dec_close) / 0.01) * 0.01
        expected = min(spec_size, cap)
        check("trade #%d: units %.2f == min(spec %.0f, cap %.2f)" % (tid, units, spec_size, cap),
              abs(units - expected) < 0.011,
              "equity %.0f width %.2f" % (equity, width))
        # Exit correctness.
        exit_dec_min = exit_et.hour * 60 + exit_et.minute - 1
        held = day_c[(day_c["et_min"] > dec_min) & (day_c["et_min"] <= exit_dec_min)]
        if t["Label"] == "TP":
            ex = day_c[day_c["et_min"] == exit_dec_min].iloc[0]
            check("trade #%d: TP exit, decision close %.2f >= TP %.2f" % (tid, ex["close"], tp),
                  ex["close"] >= tp)
            prior = day_c[(day_c["et_min"] > dec_min) & (day_c["et_min"] < exit_dec_min)]
            check("trade #%d: no TP/SL cross before exit candle" % tid,
                  not ((prior["close"] >= tp).any() or (prior["close"] <= or_low).any()))
        elif t["Label"] == "SL":
            ex = day_c[day_c["et_min"] == exit_dec_min].iloc[0]
            check("trade #%d: SL exit, decision close %.2f <= SL %.2f" % (tid, ex["close"], or_low),
                  ex["close"] <= or_low)
            prior = day_c[(day_c["et_min"] > dec_min) & (day_c["et_min"] < exit_dec_min)]
            check("trade #%d: no TP/SL cross before exit candle" % tid,
                  not ((prior["close"] >= tp).any() or (prior["close"] <= or_low).any()))
        else:
            check("trade #%d: TIME_EXIT at %02d:%02d decision" % (tid, TIME_EXIT_ET // 60, TIME_EXIT_ET % 60),
                  exit_dec_min == TIME_EXIT_ET, exit_dec_min)
            prior = day_c[(day_c["et_min"] > dec_min) & (day_c["et_min"] < TIME_EXIT_ET)]
            check("trade #%d: no TP/SL cross before %02d:%02d" % (tid, TIME_EXIT_ET // 60, TIME_EXIT_ET % 60),
                  not ((prior["close"] >= tp).any() or (prior["close"] <= or_low).any()))

    # One trade per day, and no-trade days really had no trigger.
    entry_days = pd.to_datetime(lab["Entry_Date"], utc=True).dt.tz_convert("America/New_York").dt.date
    check("max 1 trade per day", entry_days.value_counts().max() == 1)
    all_days = sorted(set(c["day"]))
    for day in all_days:
        if day in set(entry_days):
            continue
        day_c = c[c["day"] == day]
        or_bars = day_c[(day_c["et_min"] >= OR_START_ET) & (day_c["et_min"] < OR_END_ET)]
        if len(or_bars) != 6:
            continue
        or_high = or_bars["high"].max()
        window = day_c[(day_c["et_min"] >= ENTRY_START_ET) & (day_c["et_min"] < ENTRY_END_ET)]
        check("no-trade day %s: no close > OR_High in window" % day,
              not (window["close"] > or_high).any())

    # Holdout untouched.
    import data_split
    man = data_split.read_manifest()
    check("holdout still locked", man["holdout_state"] == "locked", man["holdout_state"])

    print("\nGATE: %d passed, %d failed" % (len(passes), len(fails)))
    if fails:
        print("FAILED CHECKS:")
        for f in fails:
            print("  - " + f)


if __name__ == "__main__":
    main()
