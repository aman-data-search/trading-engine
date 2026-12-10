"""Stage 6 holdout driver — GENERIC, variation V1 for continuous-window
strategies.

Runs the FROZEN variation V1 of a continuous-window strategy exactly
ONCE on the locked holdout (latest 30%, 2024-03-31 to 2026-12-03) and
reports the holdout result side by side with the Stage 5 validation
result. It is the counterpart of scripts/run_stage6_holdout.py, which
runs the frozen BASELINE of a slot-based strategy; this driver runs the
frozen VARIATION that passed Stage 5 and that Aman chose for the
holdout, on a continuous-window strategy (entry evaluated on every bar
close inside a continuous intraday window, no 30-minute slots).

This is the one-shot holdout, run JOINTLY with Aman (he authorised it
in chat, "Take V1 to Stage 6 holdout"). The rules:
- Run it ONCE, cleanly. The read spends the lock even if the run
  crashes afterwards, so everything is verified BEFORE the holdout is
  touched: the driver first runs a sanity check that reproduces V1's
  validation result (n=837, expectancy +$6.48, recall 0.529) on the
  validation part with the exact code path the holdout will use. If
  the sanity check fails, the driver aborts before unlocking.
- A technical failure (crash/bug) BEFORE the holdout read is not a look
  at the data — fix it and re-run. Once the holdout read runs cleanly,
  the result STANDS: do not re-run it, even if the result is bad.
- No pass/fail gate in the holdout. The comparison only says whether
  the holdout held up or collapsed against validation. Aman decides
  pass/fail after he sees the result. Nothing is archived here.
- The holdout does NOT consume a trial (trials stay at 3, the cap).
- The opportunity set for the recall re-check is built with the
  BASELINE params, exactly as Stage 5 did, so recall is comparable
  across validation and holdout.
- Never run main.py, never push to GitHub, never edit MEMORY.md.

What it does:
- Verifies the frozen variation list and that V1's params equal the
  params_used recorded in the Stage 5 variations report (the ground
  truth of what passed validation).
- Sanity check on the validation part (V1, full validation window).
- Unlocks the holdout once, reads it once, runs V1 once through
  holdout.run_holdout (the engine's own backtest runner), with the
  broker settings injected (starting balance $100,000, 0.5 bps/side,
  leverage 1:10).
- Writes the holdout report (JSON + TXT) and the labelled log under
  runs/<strategy>/stage6/, marks the holdout used in the Trial Ledger,
  and writes a Stage 6 entry.

Run from the repo root with the venv:
    python scripts/run_stage6_continuous.py
Outputs (under runs/<strategy>/stage6/): holdout_report_vwapps_v1.json /
.txt, plus single_run_VWAPPS_HOLDOUT_variation_1_labeled_trade_log.csv.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
Everything below it reads these values; nothing strategy-specific is
hardcoded in the body.
================================================================================
- STRATEGY_CLASS_NAME: the strategy class in strategy.py.
- SYMBOL: the instrument carried from Stage 4.
- TIMEFRAME: the bar timeframe the strategy is defined on ("5m").
- STARTING_BALANCE / FRICTION_BPS / LEVERAGE: the broker settings. They
  are checked against configs/config_backtest.json simulation_settings
  (broker-level only — the config's strategy_params may belong to
  another strategy and are NOT used here).
- STRATEGY_ID: the registered strategy id (Stage 1).
- VARIATION_NUMBER: the frozen variation to run (Aman's choice).
- FROZEN_VARIATIONS_JSON: the frozen variation list (written by the
  freeze step, BEFORE any validation run).
- VALIDATION_REPORT_JSON: the Stage 5 variations report (it carries
  passed_variation, so the comparison uses the variation that passed).
- REPORT_JSON / REPORT_TXT / LOGS_DIR / FILE_PREFIX: where the holdout
  report and the labelled log go, under runs/<strategy>/stage6.
  FILE_PREFIX must NOT start with "single_run_" — the labelled-log
  writer prepends it.
- LEDGER_PATH: the Trial Ledger file, under runs/<strategy>/state/.
- MANIFEST_PATH: this run's split manifest (the holdout lock).
- CONFIG_PATH: the backtest config, for the symbol check (top-level
  target_assets only — the config's strategy_params may belong to
  another strategy).
- EXPECTED_V1: the approved V1 overrides, used to verify the frozen
  list before running. A mismatch aborts the run.
- SANITY_*: the V1 validation numbers the sanity check must reproduce.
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
from data_handler import SplitAwareDataLoader, StatefulStreamResampler
import trial_ledger
import data_split
import holdout
import validation

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import run_stage4_continuous as stage4  # opportunity definition (this strategy)

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY (see the instructions in the docstring above)
# --------------------------------------------------------------------------
STRATEGY_CLASS_NAME = "Intraday_VWAP_Pullback_Short_Momentum"   # class in strategy.py
SYMBOL = "US100.cash"                     # carried instrument from Stage 4, as in instruments.json
TIMEFRAME = "5m"                          # bar timeframe the strategy uses
STARTING_BALANCE = 100000.0               # broker starting balance ($)
FRICTION_BPS = 0.5                        # friction, bps per side
LEVERAGE = 10.0                           # broker leverage (1:10)
STRATEGY_ID = "intraday-vwap-pullback-short-momentum"
VARIATION_NUMBER = 1                      # frozen variation Aman chose for the holdout
FROZEN_VARIATIONS_JSON = "runs/intraday-vwap-pullback-short-momentum/stage4/variations_vwapps.json"
VALIDATION_REPORT_JSON = "runs/intraday-vwap-pullback-short-momentum/stage5/validation_report_vwapps_variations_rerun.json"
REPORT_JSON = "runs/intraday-vwap-pullback-short-momentum/stage6/holdout_report_vwapps_v1.json"
REPORT_TXT = "runs/intraday-vwap-pullback-short-momentum/stage6/holdout_report_vwapps_v1.txt"
LOGS_DIR = "runs/intraday-vwap-pullback-short-momentum/stage6"
FILE_PREFIX = "VWAPPS_HOLDOUT_variation_1"  # writer prepends "single_run_"
LEDGER_PATH = "runs/intraday-vwap-pullback-short-momentum/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-vwap-pullback-short-momentum/state/split_manifest.json"
CONFIG_PATH = "configs/config_backtest.json"
# Approved V1 overrides, for verification against the frozen list.
# V1: one trade/day, 1.5R payoff, guard removed (Aman).
EXPECTED_V1 = {"number": 1, "changes": {
    "max_trades_daily": {"from": 4, "to": 1},
    "max_consecutive_losses": {"from": 2, "to": 99},
    "sl_mult": {"from": 4.0, "to": 2.0},
    "tp_mult": {"from": 2.5, "to": 3.0},
}}
# V1 validation numbers the sanity check must reproduce exactly.
SANITY_N_TRADES = 837
SANITY_EXPECTANCY = 6.478666224005915
SANITY_RECALL = 0.5292207792207793
# --------------------------------------------------------------------------

STRATEGY_CLASS = getattr(strategy, STRATEGY_CLASS_NAME)


def et_frame_m1(bars):
    """ET minute-of-day and ET day id per M1 bar (vectorized)."""
    idx = pd.DatetimeIndex([b["timestamp"] for b in bars])
    idx_et = idx.tz_localize("UTC").tz_convert("America/New_York")
    minute_et = (idx_et.hour * 60 + idx_et.minute).to_numpy()
    day_id = (idx_et.year * 10000 + idx_et.month * 100 + idx_et.day).to_numpy()
    return minute_et, day_id


def build_opportunities_m1(bars, minute_et, day_id, params):
    """Opportunity set (Section 3.7) on M1 bars, same definition as Stage 4/5.

    The opportunity definition lives on 5m bars: per day, the first 5m
    bar inside the entry window from which price moved at least
    R = sl_mult x ATR(14) DOWNWARD before the 15:55 bar (short only).
    M1 bars are resampled to 5m with the engine's own resampler, the
    Stage 4 opportunity builder runs in 5m index space, and the
    start/completion indices are mapped back to M1 indices by
    timestamp. ``params`` is the BASELINE parameter dict: the
    opportunity set is built once with the baseline params, so recall
    is comparable across baseline, variations and holdout.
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
    opps_5m = stage4.build_opportunities(bars5m, minute_et_5m, day_id_5m, params)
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


def backtest_fn(strategy_cls, p, symbol, bdf, timeframe):
    """Single backtest with the broker settings injected, as Stage 5 did.

    validation.run_engine_backtest defaults leverage to 1 — the
    broker leverage (1:10) must be passed explicitly, or sizing would
    differ from Stage 5.
    """
    return validation.run_engine_backtest(
        strategy_cls, p, symbol, bdf, timeframe=timeframe,
        starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS, leverage=LEVERAGE)


def per_year_breakdown(labelled_trades):
    """Per-exit-year PnL breakdown from the labelled trades."""
    years = {}
    for t in labelled_trades:
        year = int(pd.Timestamp(t["Exit_Date"]).year)
        bucket = years.setdefault(year, {"n": 0, "pnl": 0.0,
                                         "gross_win": 0.0, "gross_loss": 0.0,
                                         "wins": 0})
        bucket["n"] += 1
        pnl = float(t["Realized_PnL"])
        bucket["pnl"] += pnl
        if pnl > 0:
            bucket["gross_win"] += pnl
            bucket["wins"] += 1
        elif pnl < 0:
            bucket["gross_loss"] += -pnl
    out = {}
    for year in sorted(years):
        b = years[year]
        pf = (b["gross_win"] / b["gross_loss"]) if b["gross_loss"] > 0 else None
        out[str(year)] = {
            "n_trades": b["n"],
            "win_rate": b["wins"] / b["n"] if b["n"] else None,
            "total_pnl": round(b["pnl"], 2),
            "profit_factor": (round(pf, 4) if pf is not None else None),
        }
    return out


def load_variation_params():
    """Frozen V1 params, verified against the Stage 5 report.

    Returns (v1_params, baseline_params, v1_record). Aborts on any
    mismatch: the holdout must run exactly the params that passed
    validation.
    """
    frozen_doc = json.load(open(FROZEN_VARIATIONS_JSON))
    assert frozen_doc["strategy_id"] == STRATEGY_ID, frozen_doc["strategy_id"]
    baseline_params = frozen_doc["baseline_params"]
    validation_report = json.load(open(VALIDATION_REPORT_JSON))
    assert validation_report["strategy_id"] == STRATEGY_ID
    assert baseline_params == validation_report["params"], (
        "frozen baseline params do not match the Stage 5 report")
    assert validation_report.get("passed_variation") == VARIATION_NUMBER, (
        "Stage 5 report passed_variation is %r, not V%d"
        % (validation_report.get("passed_variation"), VARIATION_NUMBER))
    frozen = frozen_doc["variations"]
    record = None
    for rec in frozen:
        if rec["number"] == VARIATION_NUMBER:
            record = rec
            break
    assert record is not None, "V%d not in the frozen list" % VARIATION_NUMBER
    assert record["kind"] == "parameter", record["kind"]
    assert len(record["changes"]) == len(EXPECTED_V1["changes"]), record["number"]
    for name, ch in EXPECTED_V1["changes"].items():
        got = record["changes"][name]
        assert got["from"] == ch["from"] and got["to"] == ch["to"], (
            "V%d %s: frozen %r, approved %r"
            % (record["number"], name, got, ch))
        assert baseline_params[name] == ch["from"], (
            "V%d %s does not start from the baseline value %r"
            % (record["number"], name, baseline_params[name]))
    assert record["reason"].strip(), "V%d needs a reason" % VARIATION_NUMBER
    # V1 params, and they must equal what Stage 5 actually ran.
    v1_params = copy.deepcopy(baseline_params)
    for name, ch in record["changes"].items():
        v1_params[name] = copy.deepcopy(ch["to"])
    v1_validation = None
    for result in validation_report["variations"]:
        if result["run"] == "variation_%d" % VARIATION_NUMBER and result["tested"]:
            v1_validation = result
            break
    assert v1_validation is not None, "V%d has no tested Stage 5 result" % VARIATION_NUMBER
    assert v1_params == v1_validation["params_used"], (
        "V%d params %r != Stage 5 params_used %r"
        % (VARIATION_NUMBER, v1_params, v1_validation["params_used"]))
    assert v1_validation["gate"]["passed"], "V%d did not pass Stage 5" % VARIATION_NUMBER
    print("[STAGE6] frozen V%d verified: params equal the Stage 5 "
          "params_used; gate passed at Stage 5" % VARIATION_NUMBER)
    return v1_params, baseline_params, record, validation_report


def sanity_check(v1_params, baseline_params):
    """Reproduce V1's validation result before touching the holdout.

    Runs V1 on the full validation part with the exact code path the
    holdout will use (same backtest_fn, same opportunity_fn with
    baseline params) and asserts the trade count, expectancy and
    recall match the Stage 5 report. A failure here aborts the run
    BEFORE the holdout is unlocked — a technical failure before the
    read is not a look at the data.
    """
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=MANIFEST_PATH)
    bars_df = validation.load_validation_bars(loader, SYMBOL)
    print("[STAGE6-SANITY] validation M1 rows: %d (%s to %s)"
          % (len(bars_df), bars_df["timestamp"].iloc[0],
             bars_df["timestamp"].iloc[-1]))
    bars = validation._normalize_bars(bars_df)
    opps_cache = {}

    def opportunity_fn(bars_in):
        if "opps" not in opps_cache:
            minute_et, day_id = et_frame_m1(bars_in)
            opps_cache["opps"] = build_opportunities_m1(
                bars_in, minute_et, day_id, copy.deepcopy(baseline_params))
            print("[STAGE6-SANITY] opportunities (>=R move, validation, "
                  "baseline definition): %d" % len(opps_cache["opps"]))
        return [dict(o) for o in opps_cache["opps"]]

    raw = backtest_fn(STRATEGY_CLASS, copy.deepcopy(v1_params), SYMBOL,
                      bars_df, TIMEFRAME)
    trades = validation._normalize_labelled_trades(raw)
    metrics = validation.compute_metrics(trades)
    recall = validation.recall_for_run(trades, bars, opportunity_fn)
    recall_value = (recall or {}).get("recall")
    print("[STAGE6-SANITY] V%d validation: n=%d, expectancy %.4f, "
          "recall %s" % (VARIATION_NUMBER, metrics["n_trades"],
                         metrics["expectancy"], recall_value))
    assert metrics["n_trades"] == SANITY_N_TRADES, (
        "sanity: n_trades %d != Stage 5 %d"
        % (metrics["n_trades"], SANITY_N_TRADES))
    assert abs(metrics["expectancy"] - SANITY_EXPECTANCY) < 0.05, (
        "sanity: expectancy %.4f != Stage 5 %.4f"
        % (metrics["expectancy"], SANITY_EXPECTANCY))
    assert recall_value is not None and abs(recall_value - SANITY_RECALL) < 0.002, (
        "sanity: recall %s != Stage 5 %.4f" % (recall_value, SANITY_RECALL))
    print("[STAGE6-SANITY] PASS: V%d validation reproduced exactly "
          "(n=%d, expectancy %.2f, recall %.4f)"
          % (VARIATION_NUMBER, metrics["n_trades"],
             metrics["expectancy"], recall_value))


def main():
    os.makedirs(LOGS_DIR, exist_ok=True)

    # Broker settings from the config (broker-level only — the config's
    # strategy_params may belong to another strategy and are NOT used).
    cfg = json.load(open(CONFIG_PATH))
    sim = cfg.get("simulation_settings", {})
    assert float(sim.get("leverage", 10.0)) == LEVERAGE, sim
    assert abs(float(sim.get("friction_per_trade_percentage", 0.005)) * 100
               - FRICTION_BPS) < 1e-9, sim
    print("[STAGE6] broker settings: leverage %s, friction %s bps/side"
          % (LEVERAGE, FRICTION_BPS))

    # Ledger pre-check: registered, holdout not used, trials read (a
    # holdout run adds 0). This happens BEFORE the manifest is touched.
    ledger = trial_ledger.load_ledger(LEDGER_PATH)
    family_id, found = trial_ledger.find_strategy(ledger, STRATEGY_ID)
    if found is None:
        raise SystemExit(
            "[STAGE6] ABORT: strategy %r is not registered in the ledger."
            % STRATEGY_ID)
    if ledger["families"][family_id]["holdout_used"]:
        raise SystemExit(
            "[STAGE6] ABORT: holdout for family %s is already used; it can "
            "never be used again for this family. Refusing to run."
            % family_id)
    trials_before = trial_ledger.get_trial_count(ledger, strategy_id=STRATEGY_ID)
    print("[STAGE6] ledger trials before: %d (a holdout run adds 0)"
          % trials_before)

    # Manifest pre-check: the holdout must still be locked.
    manifest = data_split.read_manifest(MANIFEST_PATH)
    state = data_split.holdout_state(manifest)
    if state == data_split.HOLDOUT_USED:
        raise SystemExit(
            "[STAGE6] ABORT: holdout is already used in the manifest; it can "
            "never be read again. Refusing to run.")
    print("[STAGE6] holdout state before run: %s" % state)
    print("[STAGE6] WARNING: this run unlocks and reads the holdout once. "
          "The read spends the lock even if the run crashes afterwards.")

    # Frozen V1 params, verified against the Stage 5 report.
    v1_params, baseline_params, v1_record, validation_report = load_variation_params()

    # Sanity check BEFORE the holdout is touched.
    sanity_check(v1_params, baseline_params)

    # Opportunity set, computed once and cached (baseline definition,
    # same as Stage 4/5).
    opps_cache = {}

    def opportunity_fn(bars_in):
        if "opps" not in opps_cache:
            minute_et, day_id = et_frame_m1(bars_in)
            opps_cache["opps"] = build_opportunities_m1(
                bars_in, minute_et, day_id, copy.deepcopy(baseline_params))
            print("[STAGE6] opportunities (>=R move, holdout, baseline "
                  "definition): %d" % len(opps_cache["opps"]))
        return [dict(o) for o in opps_cache["opps"]]

    # --- The one holdout run. ---
    # holdout.run_holdout does, in order: the ledger pre-check (already
    # done above, repeated inside), the config symbol check, the
    # manifest unlock (locked -> unlocked), the one holdout read (which
    # spends the lock), the one backtest of frozen V1, the metrics,
    # recall and largest losing run, the comparison against V1's
    # validation result, and — only on a completed run — marking the
    # holdout used in the ledger and writing the Stage 6 entry. The
    # ledger is saved by this driver, below, after run_holdout returns.
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=MANIFEST_PATH)
    print("[STAGE6] running frozen V%d once on the holdout ..."
          % VARIATION_NUMBER)
    report = holdout.run_holdout(
        loader, SYMBOL, STRATEGY_CLASS, v1_params,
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

    # Annotate: this holdout tested V1, not the baseline.
    report["variation"] = copy.deepcopy(v1_record)
    report["variation_number"] = VARIATION_NUMBER
    report["result"]["variation"] = copy.deepcopy(v1_record)
    report["per_year"] = per_year_breakdown(report["result"]["labelled_trades"])
    report["labelled_trades_file"] = os.path.join(
        LOGS_DIR, "single_run_%s_labeled_trade_log.csv" % FILE_PREFIX)

    # Second Stage 6 entry: which variation ran, and the comparison.
    # (run_holdout already wrote the generic Stage 6 entry above.)
    comparison = report["comparison"]
    trial_ledger.add_stage_entry(
        ledger, STRATEGY_ID, 6,
        "Stage 6 (variation V%d — Aman's choice, 1 trade/day, 1.5R "
        "payoff, guard removed): holdout run once on %s (%d bars, %d "
        "closed trades, expectancy %s (%s R), profit factor %s, recall "
        "%s); validation V1 was n=%d, expectancy %s (%s R), PF %s, "
        "recall %s. Comparison: %s. Trial count unchanged (%d). "
        "Holdout is now used and can never be read again for this family. "
        "Aman decides pass / fail."
        % (VARIATION_NUMBER, SYMBOL, report["bars"],
           report["result"]["n_trades"],
           holdout._fmt(report["result"]["expectancy"]),
           holdout._fmt(report["result"]["expectancy_R"]),
           holdout._fmt(report["result"]["profit_factor"]),
           holdout._fmt((report["result"]["recall"] or {}).get("recall")),
           comparison["n_trades_validation"],
           holdout._fmt(comparison["expectancy_validation"]),
           holdout._fmt(validation_report["variations"][0]["expectancy_R"]),
           holdout._fmt(comparison["profit_factor_validation"]),
           holdout._fmt(comparison["recall_validation"]),
           comparison["summary"], trials_before))

    # Save the ledger (run_holdout marked the holdout used and added the
    # Stage 6 entry in memory; this writes it to disk).
    trial_ledger.save_ledger(ledger, LEDGER_PATH)
    print("[STAGE6] ledger saved: holdout marked used, Stage 6 entries recorded.")

    # Write the report (JSON + text).
    holdout.write_report(report, REPORT_JSON)
    text = holdout.report_to_text(report)
    extra = [
        "",
        "Variation tested: V%d — %s" % (VARIATION_NUMBER, v1_record["name"]),
        "V%d changes: %s" % (VARIATION_NUMBER, "; ".join(
            "%s: %s -> %s" % (name, ch["from"], ch["to"])
            for name, ch in sorted(v1_record["changes"].items()))),
        "Broker: starting balance $%.0f, friction %.1f bps/side "
        "(%.1f bps round trip), leverage 1:%d"
        % (STARTING_BALANCE, FRICTION_BPS, 2 * FRICTION_BPS, int(LEVERAGE)),
        "Opportunities (>=R move, holdout, baseline definition): %d"
        % len(opps_cache.get("opps", [])),
        "Per-year breakdown (holdout, by exit year):",
    ]
    for year in sorted(report["per_year"]):
        y = report["per_year"][year]
        extra.append(
            "  %s: n=%d, win rate %s, total PnL %s, profit factor %s"
            % (year, y["n_trades"], holdout._fmt(y["win_rate"]),
               holdout._fmt(y["total_pnl"]),
               holdout._fmt(y["profit_factor"])))
    extra.append("Trial count unchanged (%d). Holdout is now used and can "
                 "never be read again for this family." % trials_before)
    extra.append("Gate: not gated — Aman decides pass / fail from the "
                 "comparison.")
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text + "\n" + "\n".join(extra) + "\n")
    print(text)
    print("\n".join(extra))
    print("[STAGE6] wrote %s and %s" % (REPORT_JSON, REPORT_TXT))

    # Prove the holdout is now used and the trial count is unchanged.
    ledger_after = trial_ledger.load_ledger(LEDGER_PATH)
    trials_after = trial_ledger.get_trial_count(ledger_after, strategy_id=STRATEGY_ID)
    assert trials_after == trials_before, (
        "trial count changed: %d -> %d" % (trials_before, trials_after))
    manifest_after = data_split.read_manifest(MANIFEST_PATH)
    assert manifest_after["holdout_state"] == "used", (
        "holdout is %s, not used" % manifest_after["holdout_state"])
    assert ledger_after["families"][family_id]["holdout_used"] is True
    assert report["params_unchanged"] is True
    print("[STAGE6] ledger trials still %d; holdout now used (spent)."
          % trials_after)
    print("[STAGE6] comparison: %s" % comparison["summary"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
