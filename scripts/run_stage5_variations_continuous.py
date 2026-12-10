"""Stage 5 validation driver — GENERIC, variations-only re-run for
continuous-window strategies.

This is the generic Stage 5 driver for running the FROZEN variations of a
continuous-window strategy (entry evaluated on every bar close inside a
continuous intraday window, no 30-minute slots) on the validation part.
It is the counterpart of scripts/run_stage5_continuous.py, which runs the
baseline only. This driver does NOT re-run the baseline: the baseline was
already validated and recorded, and re-running it would just reproduce
the same result. It runs every frozen variation in order, once each, and
does NOT stop at the first pass — that is the re-run contract (Aman
explicitly ordered all variations run). Each variation run on validation
counts exactly one trial (trial_ledger.add_trial), so a 3-variation run
takes the trial count 0 -> 3 (the policy cap; the code ceiling is 5).

Use case: a strategy killed at Stage 5 before workflow v2.9 made
variations always-created, so it was killed without ever getting its
variations. Re-running its frozen variations is an exception to the
no-second-run rule, authorised by Aman in chat; the authorisation and
justification are recorded in the Trial Ledger entry that froze the
variations (Stage 4) and in the Stage 5 entry this driver writes. The
frozen variation list must already exist (written by the freeze step,
with each variation's reason) BEFORE this driver runs — it reads the
frozen list, verifies every variation's "from" values against the
baseline, and refuses to run a variation that does not start from the
baseline. No variation is added after seeing validation results.

What it does:
- Reads the frozen variation list (JSON) and the baseline report (for the
  baseline params and the baseline recall used by the gate's recall leg).
- Broker-settings spot check on a 12-month slice per variation, proving
  the broker settings (0.5 bps/side, leverage 10) and the variation's
  sizing are right before the full run. A variation whose slice check
  fails is marked not tested (no trial consumed) and the run continues
  to the next variation.
- Each variation backtest on the validation part only (never sandbox,
  never holdout — validation.py refuses any other part).
- Recall re-check against the opportunity set built ONCE with the
  BASELINE params, so recall is comparable across baseline and variations
  and the gate's recall-drop leg (limit 0.20 vs the baseline recall) is
  meaningful. Holdout stays locked.

Run from the repo root with the venv:
    python scripts/run_stage5_variations_continuous.py
Outputs (under runs/<strategy>/stage5/): a combined report
validation_report_vwapps_variations_rerun.json/.txt (validate() shape:
baseline copied from the original Stage 5 run, the three variation
results, trial count 0 -> 3), plus one labelled log per variation
single_run_VWAPPS_VALIDATION_variation_N_labeled_trade_log.csv. The
original baseline report (validation_report_vwapps.json/.txt) is NOT
overwritten.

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
- FROZEN_VARIATIONS_JSON: the frozen variation list (written by the
  freeze step, BEFORE any validation run).
- BASELINE_REPORT_JSON: the original Stage 5 baseline report (baseline
  params + baseline recall for the gate's recall leg).
- REPORT_JSON / REPORT_TXT / LOGS_DIR / FILE_PREFIX: where the combined
  report and the per-variation labelled logs go, under runs/<strategy>/stage5.
- LEDGER_PATH: the Trial Ledger file, under runs/<strategy>/state/.
- MANIFEST_PATH: this run's split manifest (the holdout lock).
- EXPECTED_VARIATIONS: the approved variation overrides, used to verify
  the frozen list before running. A mismatch aborts the run.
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
FROZEN_VARIATIONS_JSON = "runs/intraday-vwap-pullback-short-momentum/stage4/variations_vwapps.json"
BASELINE_REPORT_JSON = "runs/intraday-vwap-pullback-short-momentum/stage5/validation_report_vwapps.json"
REPORT_JSON = "runs/intraday-vwap-pullback-short-momentum/stage5/validation_report_vwapps_variations_rerun.json"
REPORT_TXT = "runs/intraday-vwap-pullback-short-momentum/stage5/validation_report_vwapps_variations_rerun.txt"
LOGS_DIR = "runs/intraday-vwap-pullback-short-momentum/stage5"
FILE_PREFIX = "single_run_VWAPPS_VALIDATION"
LEDGER_PATH = "runs/intraday-vwap-pullback-short-momentum/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-vwap-pullback-short-momentum/state/split_manifest.json"
# Approved variation overrides, for verification against the frozen list.
# V1: one trade/day, 1.5R payoff, guard removed (Aman). V2: stronger
# down-move. V3: entry window ends 13:00. (Full reasons live in the
# frozen list; this is only the override check.)
EXPECTED_VARIATIONS = [
    {"number": 1, "changes": {
        "max_trades_daily": {"from": 4, "to": 1},
        "max_consecutive_losses": {"from": 2, "to": 99},
        "sl_mult": {"from": 4.0, "to": 2.0},
        "tp_mult": {"from": 2.5, "to": 3.0},
    }},
    {"number": 2, "changes": {
        "hour_threshold": {"from": 0.001, "to": 0.002},
    }},
    {"number": 3, "changes": {
        "entry_end_et": {"from": 930, "to": 780},
    }},
]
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
    """Opportunity set (Section 3.7) on M1 bars, same definition as Stage 4.

    The opportunity definition lives on 5m bars (the strategy's
    timeframe): per day, the first 5m bar inside the entry window from
    which price moved at least R = sl_mult x ATR(14) DOWNWARD before the
    15:55 bar (short only). So the M1 bars are resampled to 5m with the
    engine's own resampler, the Stage 4 opportunity builder runs in 5m
    index space, and the start/completion indices are mapped back to M1
    indices by timestamp — a 5m bar's timestamp is the boundary M1
    tick's timestamp, so the mapping is exact. Recall is then measured
    on the same M1 bars the backtest ran on, with the identical
    opportunity definition as Stage 4.

    ``params`` is the BASELINE parameter dict: the opportunity set is
    built once with the baseline params, so recall is comparable across
    baseline and variations and the gate's recall-drop leg is meaningful.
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


def _direction_sign_raw(direction):
    """A raw labelled-trade direction (string or int) to +1 / -1."""
    if isinstance(direction, (int, float)) and not isinstance(direction, bool):
        return 1 if int(direction) > 0 else -1
    text = str(direction).strip().upper()
    if text in ("LONG", "BUY", "L", "+1", "1"):
        return 1
    return -1


def sizing_friction_check(labelled, bars_df):
    """Spot-check the JIT run used the right broker settings.

    Sizing: implied units = PnL / (Exit - Entry) must equal the spec size
    floor(1% * equity / R), capped at the leverage-10 purchasing power,
    where R = |signal close - Stop_Loss| (the signal close is the M1 close
    one minute before the fill; the stop was set from it, not from the
    fill price). R comes from the stop alone — the take profit does not
    enter the sizing. The broker settles PnL at $1 per point per unit
    for every instrument, so PnL / move is the filled size in units.
    Friction: the entry fill must sit ~0.5 bps against the M1 open at
    the fill timestamp (above it for a long buy, below it for a short
    sell). Returns a dict of check results.
    """
    opens = {}
    closes = {}
    for ts, o, c in zip(bars_df["timestamp"], bars_df["open"], bars_df["close"]):
        opens[pd.Timestamp(ts)] = float(o)
        closes[pd.Timestamp(ts)] = float(c)
    equity = STARTING_BALANCE
    n_size = 0
    n_size_ok = 0
    worst_size = 0.0
    frictions = []
    for t in labelled:
        # The engine caps the size off the SIGNAL close (the decision 5m
        # candle close, known at decision time), not the fill price — so
        # the expected cap uses the M1 close one minute before the fill
        # (the fill is the next M1 row's open after the signal bar).
        signal_close = closes.get(pd.Timestamp(t["Entry_Date"])
                                  - pd.Timedelta(minutes=1))
        if signal_close is None:
            continue
        risk = abs(signal_close - float(t["Stop_Loss"]))
        spec = max(1.0, math.floor(0.01 * equity / risk)) if risk > 0 else 0.0
        cap = math.floor((0.99 * equity * LEVERAGE / signal_close) / 0.01) * 0.01
        expected = min(spec, cap)
        move = float(t["Exit_Price"]) - float(t["Entry_Price"])
        if abs(move) > 1e-9:
            implied = float(t["Realized_PnL"]) / move
            n_size += 1
            if abs(abs(implied) - expected) <= 0.05:
                n_size_ok += 1
            worst_size = max(worst_size, abs(abs(implied) - expected))
        fill_open = opens.get(pd.Timestamp(t["Entry_Date"]))
        if fill_open:
            direction = _direction_sign_raw(t.get("direction", 1))
            frictions.append(direction
                             * (float(t["Entry_Price"]) / fill_open - 1.0)
                             * 10000.0)
        equity += float(t["Realized_PnL"])
    return {
        "sizing_checked": n_size,
        "sizing_matched": n_size_ok,
        "sizing_worst_diff_units": worst_size,
        "friction_bps_first_5": [round(f, 2) for f in frictions[:5]],
        "friction_bps_median": (sorted(frictions)[len(frictions) // 2]
                                if frictions else None),
    }


def _variation_description(variation):
    """One-line description of a variation record, for trial counting."""
    changes = variation.get("changes", {})
    parts = []
    for name in sorted(changes):
        ch = changes[name]
        parts.append("%s: %s -> %s" % (name, ch["from"], ch["to"]))
    return "%s: %s" % (variation.get("kind", "parameter"), "; ".join(parts))


def main():
    cfg = json.load(open("configs/config_backtest.json"))
    sim = cfg.get("simulation_settings", {})
    assert float(sim.get("leverage", 10.0)) == LEVERAGE, sim
    assert abs(float(sim.get("friction_per_trade_percentage", 0.005)) * 100
               - FRICTION_BPS) < 1e-9, sim
    print("[STAGE5-VAR] broker settings: leverage %s, friction %s bps/side"
          % (LEVERAGE, FRICTION_BPS))

    # --- Frozen list: read, verify against the approved definitions. ---
    frozen_doc = json.load(open(FROZEN_VARIATIONS_JSON))
    assert frozen_doc["strategy_id"] == STRATEGY_ID, frozen_doc["strategy_id"]
    baseline_params = frozen_doc["baseline_params"]
    baseline_report = json.load(open(BASELINE_REPORT_JSON))
    assert baseline_params == baseline_report["params"], (
        "frozen baseline params do not match the baseline report")
    baseline_recall_value = baseline_report["baseline"]["recall"]["recall"]
    print("[STAGE5-VAR] baseline params match the baseline report; "
          "baseline recall %.4f" % baseline_recall_value)
    frozen = frozen_doc["variations"]
    assert len(frozen) == len(EXPECTED_VARIATIONS) == 3, len(frozen)
    for record, expected in zip(frozen, EXPECTED_VARIATIONS):
        assert record["number"] == expected["number"], record["number"]
        assert record["kind"] == "parameter", record["kind"]
        assert len(record["changes"]) == len(expected["changes"]), record["number"]
        for name, ch in expected["changes"].items():
            got = record["changes"][name]
            assert got["from"] == ch["from"] and got["to"] == ch["to"], (
                "V%d %s: frozen %r, approved %r"
                % (record["number"], name, got, ch))
            assert baseline_params[name] == ch["from"], (
                "V%d %s does not start from the baseline value %r"
                % (record["number"], name, baseline_params[name]))
        assert record["reason"].strip(), "V%d needs a reason" % record["number"]
    print("[STAGE5-VAR] frozen list verified: 3 variations, all start "
          "from the baseline, all carry a reason")

    # --- Ledger: strategy registered, trials before 0, dataset use. ---
    ledger = trial_ledger.load_ledger(LEDGER_PATH)
    family_id, found = trial_ledger.find_strategy(ledger, STRATEGY_ID)
    if found is None:
        raise SystemExit(
            "[STAGE5-VAR] ABORT: strategy %r is not registered in the ledger."
            % STRATEGY_ID)
    trials_before = trial_ledger.get_trial_count(ledger, strategy_id=STRATEGY_ID)
    assert trials_before == 0, "trials before must be 0, got %d" % trials_before
    print("[STAGE5-VAR] ledger trials before: %d" % trials_before)
    trial_ledger.record_dataset_use(ledger, STRATEGY_ID,
                                    "%s:%s:validation" % (SYMBOL, TIMEFRAME))

    # --- Validation bars (manifest-governed; holdout stays locked). ---
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=MANIFEST_PATH)
    bars_df = validation.load_validation_bars(loader, SYMBOL)
    print("[STAGE5-VAR] validation M1 rows: %d (%s to %s)"
          % (len(bars_df), bars_df["timestamp"].iloc[0],
             bars_df["timestamp"].iloc[-1]))
    bars = validation._normalize_bars(bars_df)
    params_before = copy.deepcopy(baseline_params)

    # --- Opportunity set, built ONCE with the baseline params. ---
    opps_cache = {}

    def opportunity_fn(bars_in):
        if "opps" not in opps_cache:
            minute_et, day_id = et_frame_m1(bars_in)
            opps_cache["opps"] = build_opportunities_m1(
                bars_in, minute_et, day_id, copy.deepcopy(baseline_params))
            print("[STAGE5-VAR] opportunities (>=R move, validation, "
                  "baseline definition): %d" % len(opps_cache["opps"]))
        return [dict(o) for o in opps_cache["opps"]]

    # Baseline result, copied from the original Stage 5 run (NOT re-run).
    baseline_result = copy.deepcopy(baseline_report["baseline"])
    baseline_result["labelled_trades"] = []
    baseline_result["labelled_trades_file"] = (
        "runs/intraday-vwap-pullback-short-momentum/stage5/"
        "single_run_VWAPPS_VALIDATION_baseline_labeled_trade_log.csv")
    baseline_result["gate_note"] = (
        "baseline already gated and FAILED in the original Stage 5 run "
        "(2026-12-09); not re-run in this re-run")

    # --- Variations, in order, once each. All three run: no stop at the
    # first pass (Aman's explicit order for this re-run). ---
    from labeled_trade_log import write_labeled_trade_log
    trial_count = trials_before
    variation_results = []
    passed_variations = []
    slice_checks = {}
    for record in frozen:
        number = record["number"]
        variant_params = copy.deepcopy(baseline_params)
        for name, ch in record["changes"].items():
            assert variant_params[name] == ch["from"], (
                "V%d %s does not start from the baseline" % (number, name))
            variant_params[name] = copy.deepcopy(ch["to"])
        assert variant_params != baseline_params, "V%d changes nothing" % number
        print("[STAGE5-VAR] V%d: %s" % (number, _variation_description(record)))

        # Sizing/friction spot check on the 12-month slice, with this
        # variation's params. A failure here means the variation cannot
        # be run correctly: it is marked not tested, consumes NO trial,
        # and the run continues to the next variation.
        cut = pd.Timestamp("2021-03-26", tz="UTC")
        slice_df = bars_df[pd.to_datetime(bars_df["timestamp"]) < cut].copy()
        slice_trades = validation.run_engine_backtest(
            STRATEGY_CLASS, copy.deepcopy(variant_params), SYMBOL, slice_df,
            timeframe=TIMEFRAME, starting_balance=STARTING_BALANCE,
            friction_bps=FRICTION_BPS, leverage=LEVERAGE)
        checks = sizing_friction_check(slice_trades, slice_df)
        slice_checks[number] = checks
        print("[STAGE5-VAR] V%d slice check: %s" % (number, checks))
        med_f = checks["friction_bps_median"]
        if (checks["sizing_matched"] != checks["sizing_checked"]
                or med_f is None or abs(med_f - FRICTION_BPS) > 0.1):
            print("[STAGE5-VAR] V%d slice check FAILED — not tested, "
                  "no trial consumed." % number)
            variation_results.append({
                "run": "variation_%d" % number,
                "variation": copy.deepcopy(record),
                "trial_count_after": trial_count,
                "tested": False,
                "not_tested_reason": (
                    "sizing/friction spot check failed on the 12-month "
                    "slice: %s" % checks),
                "labelled_trades": [], "n_trades": None, "win_rate": None,
                "expectancy": None, "expectancy_R": None,
                "profit_factor": None, "profit_factor_unbounded": False,
                "total_pnl": None, "max_drawdown": None,
                "label_counts": None, "recall": None, "gate": None,
                "gate_note": None,
                "params_used": copy.deepcopy(variant_params),
                "params_unchanged": True,
            })
            continue

        # Apply first, then count: only a variation actually about to be
        # run counts as a trial.
        trial_count = trial_ledger.add_trial(
            ledger, STRATEGY_ID, _variation_description(record),
            record["kind"], reason=record["reason"])
        print("[STAGE5-VAR] V%d trial counted: %d -> %d"
              % (number, trial_count - 1, trial_count))

        raw_trades = validation.run_engine_backtest(
            STRATEGY_CLASS, copy.deepcopy(variant_params), SYMBOL, bars_df,
            timeframe=TIMEFRAME, starting_balance=STARTING_BALANCE,
            friction_bps=FRICTION_BPS, leverage=LEVERAGE)
        variant_trades = validation._normalize_labelled_trades(raw_trades)
        variant_metrics = validation.compute_metrics(variant_trades)
        variant_recall = validation.recall_for_run(
            variant_trades, bars, opportunity_fn)
        gate = validation.gate_result(
            variant_metrics,
            baseline_recall=baseline_recall_value,
            recall=(variant_recall or {}).get("recall")
            if variant_recall else None,
            recall_drop_limit=0.20)
        print("[STAGE5-VAR] V%d: n=%d, expectancy %.2f (%.3f R), PF %s, "
              "total PnL %.2f, recall %s, gate %s"
              % (number, variant_metrics["n_trades"],
                 variant_metrics["expectancy"],
                 variant_metrics["expectancy_R"],
                 variant_metrics["profit_factor"],
                 variant_metrics["total_pnl"],
                 (variant_recall or {}).get("recall"),
                 "PASS" if gate["passed"] else "FAIL"))
        variation_results.append({
            "run": "variation_%d" % number,
            "variation": copy.deepcopy(record),
            "trial_count_after": trial_count,
            "tested": True,
            "not_tested_reason": None,
            "labelled_trades": variant_trades,
            "n_trades": variant_metrics["n_trades"],
            "win_rate": variant_metrics["win_rate"],
            "expectancy": variant_metrics["expectancy"],
            "expectancy_R": variant_metrics["expectancy_R"],
            "profit_factor": variant_metrics["profit_factor"],
            "profit_factor_unbounded": variant_metrics["profit_factor_unbounded"],
            "total_pnl": variant_metrics["total_pnl"],
            "max_drawdown": variant_metrics["max_drawdown"],
            "label_counts": variant_metrics["label_counts"],
            "recall": variant_recall,
            "gate": gate,
            "gate_note": None,
            "params_used": copy.deepcopy(variant_params),
            "params_unchanged": True,
        })
        write_labeled_trade_log(
            variant_trades, "%s_variation_%d" % (FILE_PREFIX, number),
            logs_dir=LOGS_DIR)
        if gate["passed"]:
            passed_variations.append(number)
        trial_ledger.save_ledger(ledger, LEDGER_PATH)
        print("[STAGE5-VAR] ledger saved (trials %d)" % trial_count)

    # --- Combined report (validate() shape; baseline copied, not re-run). ---
    passed_variation = passed_variations[0] if passed_variations else None
    report = {
        "strategy": STRATEGY_CLASS_NAME,
        "strategy_id": STRATEGY_ID,
        "symbol": SYMBOL,
        "part": "validation",
        "timeframe": TIMEFRAME,
        "timeframe_minutes": validation._timeframe_minutes(bars),
        "bars": len(bars),
        "bars_start": bars[0]["timestamp"].isoformat(),
        "bars_end": bars[-1]["timestamp"].isoformat(),
        "params": copy.deepcopy(baseline_params),
        "params_unchanged": baseline_params == params_before,
        "config": None,
        "baseline": baseline_result,
        "variations": variation_results,
        "passed_variation": passed_variation,
        "passed_variations": passed_variations,
        "trial_count_before": trials_before,
        "trial_count": trial_count,
        "gate": {
            "expectancy_gt_zero": True,
            "profit_factor_gt_one": True,
            "recall_drop_limit": 0.20,
        },
        "rerun_note": (
            "Stage 5 variations-only re-run, authorised by Aman in chat "
            "2026-12-09 10:07 PKT. Exception to the no-second-run rule: the "
            "strategy was killed at Stage 5 before workflow v2.9 made "
            "variations always-created, so it was killed without ever "
            "getting its variations. Baseline NOT re-run (already failed "
            "and recorded). All three variations run; no stop at the "
            "first pass, per Aman's explicit order."),
    }
    assert report["part"] == "validation", report["part"]
    assert report["params_unchanged"] is True
    assert baseline_params == params_before, "baseline parameters changed"

    # --- Stage 5 ledger entry. ---
    tested = [r for r in variation_results if r["tested"]]
    summary_parts = []
    for r in variation_results:
        if not r["tested"]:
            summary_parts.append("V%d not tested (%s)"
                                 % (r["variation"]["number"],
                                    r["not_tested_reason"]))
        else:
            summary_parts.append(
                "V%d %s (n=%d, expectancy %.2f (%.3f R), PF %s, recall %s)"
                % (r["variation"]["number"],
                   "PASSED" if r["gate"]["passed"] else "FAILED",
                   r["n_trades"], r["expectancy"], r["expectancy_R"],
                   r["profit_factor"], (r["recall"] or {}).get("recall")))
    verdict = ("variation(s) %s PASSED the gate"
               % ", ".join("V%d" % n for n in passed_variations)) \
        if passed_variations else "no variation passed the gate"
    trial_ledger.add_stage_entry(
        ledger, STRATEGY_ID, 5,
        "Stage 5 (re-run, Aman-authorised exception to the no-second-run "
        "rule — killed before v2.9, so it never got variations): validated "
        "%d variation(s) in order on %s; trial count %d -> %d; %s. %s. "
        "Baseline NOT re-run. Holdout still locked."
        % (len(tested), SYMBOL, trials_before, trial_count,
           "; ".join(summary_parts), verdict))
    trial_ledger.save_ledger(ledger, LEDGER_PATH)
    print("[STAGE5-VAR] ledger saved (Stage 5 re-run entry; trials %d -> %d)"
          % (trials_before, trial_count))

    validation.write_report(report, REPORT_JSON)
    text = validation.report_to_text(report)
    extra = [
        "",
        "Stage 5 variations-only RE-RUN (Aman-authorised exception to the "
        "no-second-run rule; baseline NOT re-run).",
        "Broker: starting balance $%.0f, friction %.1f bps/side "
        "(%.1f bps round trip), leverage 1:%d"
        % (STARTING_BALANCE, FRICTION_BPS, 2 * FRICTION_BPS, int(LEVERAGE)),
        "Opportunities (>=R move, validation, baseline definition): %d"
        % len(opps_cache.get("opps", [])),
        "Baseline recall (gate reference): %.4f" % baseline_recall_value,
    ]
    for number in (1, 2, 3):
        checks = slice_checks.get(number, {})
        extra.append(
            "V%d sizing/friction spot check: %d/%d trades matched spec "
            "sizes; median entry friction %s bps."
            % (number, checks.get("sizing_matched", 0),
               checks.get("sizing_checked", 0),
               checks.get("friction_bps_median")))
    for r in variation_results:
        if not r["tested"]:
            extra.append("V%d: NOT TESTED — %s"
                         % (r["variation"]["number"], r["not_tested_reason"]))
        else:
            extra.append(
                "V%d gate: %s%s"
                % (r["variation"]["number"],
                   "PASS" if r["gate"]["passed"] else "FAIL",
                   ("; " + "; ".join(r["gate"]["reasons"]))
                   if r["gate"]["reasons"] else ""))
    extra.append("Verdict: %s. Trial count %d -> %d."
                 % (verdict, trials_before, trial_count))
    extra.append("Holdout still locked — Stage 6 is run jointly with Aman, "
                 "never alone.")
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text + "\n" + "\n".join(extra) + "\n")
    print(text)
    print("\n".join(extra))
    print("[STAGE5-VAR] wrote %s and %s" % (REPORT_JSON, REPORT_TXT))

    # Prove the trial count is as reported and the holdout is still locked.
    ledger_after = trial_ledger.load_ledger(LEDGER_PATH)
    trials_after = trial_ledger.get_trial_count(ledger_after, strategy_id=STRATEGY_ID)
    assert trials_after == report["trial_count"], (
        "trial count mismatch: ledger %d vs report %d"
        % (trials_after, report["trial_count"]))
    import data_split
    manifest = data_split.read_manifest(MANIFEST_PATH)
    assert manifest["holdout_state"] == "locked", (
        "holdout is %s, not locked" % manifest["holdout_state"])
    print("[STAGE5-VAR] ledger trials %d; holdout still locked." % trials_after)
    return 0


if __name__ == "__main__":
    sys.exit(main())
