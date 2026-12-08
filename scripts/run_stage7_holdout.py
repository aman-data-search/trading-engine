"""Stage 7 holdout — BASELINE ONLY. A template, NOT part of the engine.

One final run, on data the strategy has never seen and nothing was ever
tuned on, to decide if you believe it. Everything before this stage was
diagnosis and testing on data that was used to choose the variation. The
holdout (latest 30%, 2024-03-31 to 2026-12-03) was never used to make a
decision, so it is the only part that can tell you whether the result is
real or whether you just fitted the earlier data well.

This driver runs the FROZEN baseline strategy exactly ONCE on the holdout,
on USOIL.cash, and reports the holdout result side by side with the Stage 5
validation result: expectancy, profit factor, win rate, number of trades,
recall, drawdown and the largest losing run. It does NOT set a pass or fail
threshold itself. The engine only says whether the holdout held up or
collapsed against validation. Aman decides pass or fail, manually.

THE ONE-TIME LOCK — read this before you run it:
- The holdout is unlocked once, read once, and then marked used. It can
  never be used as a holdout again for this family.
- The read spends the lock even if the run crashes afterwards. A run that
  crashes after the read cannot be retried — unlock refuses afterwards.
- This driver refuses to run if the holdout is already used, BEFORE it
  touches the manifest. A second run never gets as far as unlocking.
- main.py refuses holdout by design (it reads DuckDB directly and cannot
  enforce the lock). Holdout runs only through holdout.py, at Stage 7.
- Everything is frozen before this stage. No more fixes, no more tuning,
  no more changes to code or parameters. The driver checks the parameters
  are unchanged after the run and aborts if they moved.

This strategy was KILLED at Stage 4 (no entry showed an edge after
Iteration 2 — baseline 5-bar net -1.000 R on USOIL.cash, best iteration
-0.938 R), and Stage 5 ran baseline-only (n=2883, expectancy -34.69,
profit factor 0.735, recall 0.271 — the gate FAILS for the record; no
variation was tested, none passed). Stage 6 ran baseline-only as well
and FAILED (no edge to be stable). Per the workflow the idea is done
and passes forward to Stage 7 BASELINE-ONLY for the archive record:
this driver runs the frozen baseline (not any variation) once on the
holdout. The holdout comparison tests whether the baseline's validation
result holds up or collapses on unseen data. Aman decides pass or fail,
manually.

What it does:
- Checks the strategy is registered and the holdout is still unused,
  BEFORE touching the manifest. Refuses clearly if it is already used.
- Checks the frozen baseline parameters match the config.
- Loads the Stage 5 validation report for the side-by-side comparison.
- Unlocks the holdout once, reads it once, runs the frozen baseline once
  through holdout.run_holdout (the engine's own backtest runner).
- Writes the holdout report (JSON + text) and the labelled log.
- Marks the holdout as used in the Trial Ledger and writes a Stage 7
  entry. Trial count is unchanged (a holdout run never counts a trial).

What it does not do: no tuning, no re-running, no second read, no
re-using the holdout, no pass/fail gate of its own.

Run from the repo root with the venv:
    python scripts/run_stage7_holdout.py
Outputs: runs/intraday-same-slot-periodicity-momentum/stage7/holdout_report_ssp.json,
runs/intraday-same-slot-periodicity-momentum/stage7/holdout_report_ssp.txt, and the labelled trade log
in runs/intraday-same-slot-periodicity-momentum/stage7/.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
Everything below it reads these values; nothing strategy-specific is
hardcoded in the body. (The values below are this strategy's own; the
ORB-30 defaults they replace are kept in git history.)
================================================================================
- STRATEGY_CLASS_NAME: the strategy class in strategy.py (e.g.
  "Intraday_ORB_30"). The class must follow the blueprint in strategy.py.
- SYMBOL: the instrument, exactly as named in configs/instruments.json.
- TIMEFRAME: the bar timeframe the strategy uses (e.g. "5m").
- STARTING_BALANCE: the broker starting balance, in dollars.
- FRICTION_BPS: friction, in basis points per side (e.g. 0.5).
- LEVERAGE: the broker leverage (e.g. 10.0 for 1:10).
- STRATEGY_ID: the strategy id registered at Stage 1, exactly as in the
  Trial Ledger.
- VALIDATION_REPORT_JSON: the Stage 5 report, for the side-by-side
  comparison. If it is missing, the comparison is empty.
- REPORT_JSON / REPORT_TXT: where the holdout report is written.
- LOGS_DIR / FILE_PREFIX: where the labelled trade log is written.
- LEDGER_PATH: the Trial Ledger file.
- MANIFEST_PATH: the split manifest (the holdout lock). Leave as
  "runs/intraday-same-slot-periodicity-momentum/state/split_manifest.json"
  unless your run lives elsewhere.
- CONFIG_PATH: the backtest config, for the symbol check.
- The opportunity definition (the recall re-check) lives in
  run_stage4_exploration (slot_days / build_opportunities, ET clock);
  this driver only maps it onto M1 bars. There are no strategy-specific
  opportunity constants here (the abnormal-day DAY_START_UTC / K_SIGMA /
  EWMA_HALFLIFE_DAYS / SL_MULT / TP_MULT block of the previous idea is
  gone — a new strategy must not carry it over).
================================================================================
"""

import copy
import json
import math
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root (this script lives in scripts/)

import strategy
from strategy import DEFAULT_PARAMS
from data_handler import SplitAwareDataLoader, StatefulStreamResampler
import trial_ledger
import data_split
import holdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import run_stage4_exploration as stage4  # band logic + opportunity definition (this strategy)

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY (see the instructions in the docstring above)
# --------------------------------------------------------------------------
STRATEGY_CLASS_NAME = "Intraday_Same_Slot_Periodicity"   # class in strategy.py
SYMBOL = "USOIL.cash"                     # carried instrument from Stage 4, as in instruments.json
TIMEFRAME = "5m"                          # bar timeframe the strategy uses
STARTING_BALANCE = 100000.0               # broker starting balance ($)
FRICTION_BPS = 0.5                        # friction, bps per side
LEVERAGE = 10.0                           # broker leverage (1:10)
STRATEGY_ID = "intraday-same-slot-periodicity-momentum"
VALIDATION_REPORT_JSON = "runs/intraday-same-slot-periodicity-momentum/stage5/validation_report_ssp.json"
REPORT_JSON = "runs/intraday-same-slot-periodicity-momentum/stage7/holdout_report_ssp.json"
REPORT_TXT = "runs/intraday-same-slot-periodicity-momentum/stage7/holdout_report_ssp.txt"
LOGS_DIR = "runs/intraday-same-slot-periodicity-momentum/stage7"
FILE_PREFIX = "single_run_SSP_HOLDOUT"
LEDGER_PATH = "runs/intraday-same-slot-periodicity-momentum/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-same-slot-periodicity-momentum/state/split_manifest.json"
CONFIG_PATH = "configs/config_backtest.json"
# --------------------------------------------------------------------------

STRATEGY_CLASS = getattr(strategy, STRATEGY_CLASS_NAME)


def et_frame_m1(bars):
    """ET minute-of-day and ET day id per M1 bar (vectorized)."""
    idx = pd.DatetimeIndex([b["timestamp"] for b in bars])
    idx_et = idx.tz_localize("UTC").tz_convert("America/New_York")
    minute_et = (idx_et.hour * 60 + idx_et.minute).to_numpy()
    day_id = (idx_et.year * 10000 + idx_et.month * 100 + idx_et.day).to_numpy()
    return minute_et, day_id


def build_opportunities_m1(bars, minute_et, day_id):
    """Opportunity set (Section 3.7) on M1 bars, same definition as Stage 4/5.

    The opportunity definition lives on 5m bars (the strategy's
    timeframe): one opportunity per baseline decision (a slot with a
    valid prior-day sign) whose move reached the take-profit distance
    inside the slot — from the decision-bar close, price moved at least
    TP_MULT x R in the predicted direction before the slot's last
    candle, where R is the quantized trailing 14-bar ATR at the decision
    bar. So the M1 bars are resampled to 5m with the engine's own
    resampler, the Stage 4 slot logic (run_stage4_exploration.slot_days
    / build_opportunities) builds the opportunity set in 5m index space,
    and the start/completion indices are mapped back to M1 indices by
    timestamp — a 5m bar's timestamp is the boundary M1 tick's timestamp,
    so the mapping is exact. Recall is then measured on the same M1 bars
    the backtest ran on, with the identical opportunity definition as
    Stages 4 and 5. (Lesson from idea 4: this function once took a
    parameter named minute_et but called stage4.utc_frame — a stale
    rename that crashed Stage 7 AFTER the holdout read, spending the
    lock. The names here are checked: et_frame_m1 + stage4.et_frame.)
    """
    resampler = StatefulStreamResampler(target_timeframe=TIMEFRAME)
    bars5m = []
    for b in bars:
        out = resampler.process_minute_tick(
            b["timestamp"], float(b["open"]), float(b["high"]),
            float(b["low"]), float(b["close"]), 0.0)
        if out["is_complete"]:
            bars5m.append({
                "timestamp": pd.Timestamp(out["timestamp"]).to_pydatetime(),
                "open": float(out["open"]),
                "high": float(out["high"]),
                "low": float(out["low"]),
                "close": float(out["close"]),
            })
    minute_et_5m, day_id_5m = stage4.et_frame(bars5m)
    slot_info, _incomplete = stage4.slot_days(bars5m, minute_et_5m, day_id_5m)
    opps_5m = stage4.build_opportunities(bars5m, minute_et_5m, day_id_5m, slot_info)
    index_by_time = {b["timestamp"]: i for i, b in enumerate(bars)}
    opportunities = []
    for o in opps_5m:
        start_time = bars5m[o["start_index"]]["timestamp"]
        comp_time = bars5m[o["completion_index"]]["timestamp"]
        if start_time not in index_by_time or comp_time not in index_by_time:
            continue
        opportunities.append({"start_index": int(index_by_time[start_time]),
                              "completion_index": int(index_by_time[comp_time]),
                              "direction": int(o["direction"])})
    return opportunities


def main():
    cfg = json.load(open(CONFIG_PATH))
    sim = cfg.get("simulation_settings", {})
    assert float(sim.get("leverage", 10.0)) == LEVERAGE, sim
    assert abs(float(sim.get("friction_per_trade_percentage", 0.005)) * 100
               - FRICTION_BPS) < 1e-9, sim
    print("[STAGE7] config: leverage %s, friction %s bps/side"
          % (LEVERAGE, FRICTION_BPS))

    # Frozen baseline params: DEFAULT_PARAMS deep-copied, leverage set to
    # 10.0 and lot_step 0.01 added. Must equal config strategy_params +
    # leverage. These are the exact values tested at Stage 5 — never changed.
    params = copy.deepcopy(DEFAULT_PARAMS)
    params["leverage"] = LEVERAGE
    params["lot_step"] = 0.01
    cfg_params = dict(cfg["single_strategy_settings"]["strategy_params"])
    cfg_params["leverage"] = LEVERAGE
    assert params == cfg_params, "params %r != config %r" % (params, cfg_params)
    print("[STAGE7] frozen baseline params match config + leverage 10: %s" % params)

    # Ledger: the strategy must be registered, and the holdout must NOT
    # be used yet. This check happens BEFORE the manifest is touched, so
    # a second run is refused before anything is unlocked.
    ledger = trial_ledger.load_ledger(LEDGER_PATH)
    family_id, found = trial_ledger.find_strategy(ledger, STRATEGY_ID)
    if found is None:
        raise SystemExit(
            "[STAGE7] ABORT: strategy %r is not registered in the ledger; "
            "register it at Stage 1 before running the holdout." % STRATEGY_ID)
    if ledger["families"][family_id]["holdout_used"]:
        raise SystemExit(
            "[STAGE7] ABORT: holdout for family %s is already used; it can "
            "never be used again for this family. Refusing to run."
            % family_id)
    trials_before = trial_ledger.get_trial_count(ledger, strategy_id=STRATEGY_ID)
    print("[STAGE7] ledger trials before: %d (a holdout run adds 0)" % trials_before)

    # Manifest: the holdout must still be locked. If it is already used,
    # refuse here too — the read is one-time and cannot be retried.
    manifest = data_split.read_manifest(MANIFEST_PATH)
    state = data_split.holdout_state(manifest)
    if state == data_split.HOLDOUT_USED:
        raise SystemExit(
            "[STAGE7] ABORT: holdout is already used in the manifest; it can "
            "never be read again. Refusing to run.")
    print("[STAGE7] holdout state before run: %s" % state)
    print("[STAGE7] WARNING: this run unlocks and reads the holdout once. "
          "The read spends the lock even if the run crashes afterwards.")

    # Validation report (Stage 5) for the side-by-side comparison.
    validation_report = None
    if os.path.exists(VALIDATION_REPORT_JSON):
        with open(VALIDATION_REPORT_JSON, "r", encoding="utf-8") as f:
            validation_report = json.load(f)
        print("[STAGE7] Stage 5 validation report loaded for comparison.")
    else:
        print("[STAGE7] NOTE: no Stage 5 report at %s; comparison will be empty."
              % VALIDATION_REPORT_JSON)

    # Opportunity set, computed once and cached (same definition as Stage 4/5).
    opps_cache = {}

    def opportunity_fn(bars_in):
        if "opps" not in opps_cache:
            minute_et, day_id = et_frame_m1(bars_in)
            opps_cache["opps"] = build_opportunities_m1(bars_in, minute_et, day_id)
            print("[STAGE7] opportunities (TP level reachable): %d"
                  % len(opps_cache["opps"]))
        return [dict(o) for o in opps_cache["opps"]]

    # Backtest wrapper: applies the broker friction and leverage, exactly
    # as Stage 5 did.
    import validation

    def backtest_fn(strategy_cls, p, symbol, bdf, timeframe):
        return validation.run_engine_backtest(
            strategy_cls, p, symbol, bdf, timeframe=timeframe,
            starting_balance=STARTING_BALANCE,
            friction_bps=FRICTION_BPS, leverage=LEVERAGE)

    # --- The one holdout run. ---
    # holdout.run_holdout does, in order: the ledger pre-check (already
    # done above, repeated inside), the config symbol check, the manifest
    # unlock (locked -> unlocked), the one holdout read (which spends the
    # lock), the one backtest of the frozen baseline, the metrics, recall
    # and largest losing run, the comparison against validation, and —
    # only on a completed run — marking the holdout used in the ledger
    # and writing the Stage 7 entry. The ledger is saved by this driver,
    # below, after run_holdout returns.
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=MANIFEST_PATH)
    print("[STAGE7] running the frozen baseline once on the holdout ...")
    report = holdout.run_holdout(
        loader, SYMBOL, STRATEGY_CLASS, params,
        validation_report=validation_report,
        backtest_fn=backtest_fn,
        opportunity_fn=opportunity_fn,
        ledger=ledger,
        strategy_id=STRATEGY_ID,
        config_path=CONFIG_PATH,
        manifest_path=MANIFEST_PATH,
        timeframe=TIMEFRAME,
        starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS,
        leverage=LEVERAGE,
        logs_dir=LOGS_DIR,
        file_prefix=FILE_PREFIX)

    # Save the ledger (run_holdout marked the holdout used and added the
    # Stage 7 entry in memory; this writes it to disk).
    trial_ledger.save_ledger(ledger, LEDGER_PATH)
    print("[STAGE7] ledger saved: holdout marked used, Stage 7 entry recorded.")

    # Write the report (JSON + text).
    os.makedirs(LOGS_DIR, exist_ok=True)
    holdout.write_report(report, REPORT_JSON)
    text = holdout.report_to_text(report)
    extra = [
        "",
        "Broker: starting balance $%.0f, friction %.1f bps/side "
        "(%.1f bps round trip), leverage 1:%d"
        % (STARTING_BALANCE, FRICTION_BPS, 2 * FRICTION_BPS, int(LEVERAGE)),
        "Opportunities (TP level reachable, holdout): %d"
        % len(opps_cache.get("opps", [])),
        "Killed at Stage 4 (no entry showed an edge after Iteration 2); "
        "Stage 5 baseline-only (gate FAILS for the record) and Stage 6 "
        "baseline-only (FAIL); no variation tested, none passed, so this "
        "run tests the frozen BASELINE on the holdout for the archive "
        "record. Trial count unchanged (%d). Holdout is now used and can "
        "never be read again for this family."
        % trials_before,
    ]
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text + "\n" + "\n".join(extra) + "\n")
    print(text)
    print("\n".join(extra))
    print("[STAGE7] wrote %s and %s" % (REPORT_JSON, REPORT_TXT))

    # Prove the holdout is now used and the trial count is unchanged.
    ledger_after = trial_ledger.load_ledger(LEDGER_PATH)
    trials_after = trial_ledger.get_trial_count(ledger_after, strategy_id=STRATEGY_ID)
    assert trials_after == trials_before, (
        "trial count changed: %d -> %d" % (trials_before, trials_after))
    manifest_after = data_split.read_manifest(MANIFEST_PATH)
    assert manifest_after["holdout_state"] == "used", (
        "holdout is %s, not used" % manifest_after["holdout_state"])
    assert ledger_after["families"][family_id]["holdout_used"] is True
    print("[STAGE7] ledger trials still %d; holdout now used (spent)."
          % trials_after)
    print("[STAGE7] comparison: %s" % report["comparison"]["summary"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
