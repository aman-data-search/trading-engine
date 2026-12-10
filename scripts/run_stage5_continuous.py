"""Stage 5 validation driver — GENERIC, for continuous-window strategies.

This is the generic Stage 5 driver for strategies whose entry is evaluated
on every bar close inside a continuous intraday window (no 30-minute slots).
It is the counterpart of scripts/run_stage5_validation.py, which is
slot-based and cannot serve a continuous-window strategy. Each run edits
only the EDIT FOR YOUR STRATEGY section below; everything else is shared
machinery. The opportunity definition comes from the generic continuous
Stage 4 driver (run_stage4_continuous.py).

Current run: Intraday VWAP Pullback Short Momentum (strategy 13), US100.cash.

Runs the baseline once on the validation part (2020-03-26 to 2024-03-30),
gates it (expectancy > 0 and profit factor > 1.0, net of costs). This run
has NO frozen variations: the baseline showed no edge in Stage 4, so per
v2.8 no variations were created and Stage 5 runs the baseline ONLY. If
the baseline fails the gate, the idea is KILLED at Stage 5 (the only kill
point) — no variation is invented to rescue it, no re-tune, no second run.

What it does:
- Baseline backtest on the validation part only (never sandbox, never
  holdout — validation.py refuses any other part).
- A sizing/friction spot check on a 12-month slice first, proving the
  broker settings (0.5 bps/side, leverage 10) are right before the full run.
- The baseline gate, applied with validation.gate_result.
- Recall re-check against the opportunity set (same definition as Stage 4).
- Holdout stays locked.

Run from the repo root with the venv:
    python scripts/run_stage5_continuous.py
Outputs: runs/intraday-vwap-pullback-short-momentum/stage5/validation_report_vwapps.json,
runs/intraday-vwap-pullback-short-momentum/stage5/validation_report_vwapps.txt,
runs/intraday-vwap-pullback-short-momentum/stage5/single_run_VWAPPS_VALIDATION_*_labeled_trade_log.csv

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
Everything below it reads these values; nothing strategy-specific is
hardcoded in the body.
================================================================================
- STRATEGY_CLASS_NAME: the strategy class in strategy.py.
- SYMBOL: the instrument carried from Stage 4 (US100.cash — the best
  performer by 20-bar net mean R, +0.025 R; no edge anywhere).
- TIMEFRAME: the bar timeframe the strategy is defined on ("5m").
- STARTING_BALANCE / FRICTION_BPS / LEVERAGE: the broker settings. They
  must match configs/config_backtest.json (checked at the start).
- STRATEGY_ID: the registered strategy id (Stage 1).
- REPORT_JSON / REPORT_TXT / LOGS_DIR / FILE_PREFIX: where the report
  and the labelled logs go, under runs/<strategy>/stage5.
- LEDGER_PATH: the Trial Ledger file, under runs/<strategy>/state/.
- MANIFEST_PATH: this run's split manifest (the holdout lock).
- DEFAULT_PARAMS: the baseline parameter dict, defined in strategy.py.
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
REPORT_JSON = "runs/intraday-vwap-pullback-short-momentum/stage5/validation_report_vwapps.json"
REPORT_TXT = "runs/intraday-vwap-pullback-short-momentum/stage5/validation_report_vwapps.txt"
LOGS_DIR = "runs/intraday-vwap-pullback-short-momentum/stage5"
FILE_PREFIX = "single_run_VWAPPS_VALIDATION"
LEDGER_PATH = "runs/intraday-vwap-pullback-short-momentum/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-vwap-pullback-short-momentum/state/split_manifest.json"
# No VARIATIONS_PATH: no variations were frozen in Stage 4 (baseline had
# no edge), so Stage 5 runs the baseline only.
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
    """Opportunity set (Section 3.7) on M1 bars, same definition as Stage 4.

    The opportunity definition lives on 5m bars (the strategy's
    timeframe): per day, the first 5m bar inside the entry window from
    which price moved at least R = 4 x ATR(14) DOWNWARD before the
    15:55 bar (short only). So the M1 bars are resampled to 5m with the
    engine's own resampler, the Stage 4 opportunity builder runs in 5m
    index space, and the start/completion indices are mapped back to M1
    indices by timestamp — a 5m bar's timestamp is the boundary M1
    tick's timestamp, so the mapping is exact. Recall is then measured
    on the same M1 bars the backtest ran on, with the identical
    opportunity definition as Stage 4.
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
    params = copy.deepcopy(DEFAULT_PARAMS)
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
    """Spot-check the JIT baseline run used the right broker settings.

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


def main():
    cfg = json.load(open("configs/config_backtest.json"))
    sim = cfg.get("simulation_settings", {})
    assert float(sim.get("leverage", 10.0)) == LEVERAGE, sim
    assert abs(float(sim.get("friction_per_trade_percentage", 0.005)) * 100
               - FRICTION_BPS) < 1e-9, sim
    print("[STAGE5] config: leverage %s, friction %s bps/side"
          % (LEVERAGE, FRICTION_BPS))

    # Baseline params: DEFAULT_PARAMS deep-copied, leverage set to 10.0.
    # Must equal config strategy_params + leverage.
    params = copy.deepcopy(DEFAULT_PARAMS)
    params["leverage"] = LEVERAGE
    cfg_params = dict(cfg["single_strategy_settings"]["strategy_params"])
    cfg_params["leverage"] = LEVERAGE
    assert params == cfg_params, "params %r != config %r" % (params, cfg_params)
    print("[STAGE5] baseline params match config + leverage 10")

    # Ledger: read the trial count before (must be 0 — entry search does
    # not count) and confirm the strategy is registered.
    ledger = trial_ledger.load_ledger(LEDGER_PATH)
    family_id, found = trial_ledger.find_strategy(ledger, STRATEGY_ID)
    if found is None:
        raise SystemExit(
            "[STAGE5] ABORT: strategy %r is not registered in the ledger; "
            "register it at Stage 1 before validating it." % STRATEGY_ID)
    trials_before = trial_ledger.get_trial_count(ledger, strategy_id=STRATEGY_ID)
    print("[STAGE5] ledger trials before: %d (baseline adds 0)" % trials_before)
    trial_ledger.record_dataset_use(ledger, STRATEGY_ID,
                                    "%s:%s:validation" % (SYMBOL, TIMEFRAME))

    # Config check: the symbol must be in the config target_assets list.
    config = validation.load_validation_config("configs/config_backtest.json")
    if SYMBOL not in config["target_assets"]:
        raise SystemExit(
            "[STAGE5] ABORT: symbol %r is not in the config target_assets "
            "list %s" % (SYMBOL, config["target_assets"]))

    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=MANIFEST_PATH)
    bars_df = validation.load_validation_bars(loader, SYMBOL)
    print("[STAGE5] validation M1 rows: %d (%s to %s)"
          % (len(bars_df), bars_df["timestamp"].iloc[0],
             bars_df["timestamp"].iloc[-1]))
    bars = validation._normalize_bars(bars_df)
    params_before = copy.deepcopy(params)

    # --- Broker-settings spot check on the JIT baseline, 12-month slice. ---
    cut = pd.Timestamp("2021-03-26", tz="UTC")
    slice_df = bars_df[pd.to_datetime(bars_df["timestamp"]) < cut].copy()
    print("[STAGE5] sizing slice: %d M1 rows" % len(slice_df))
    jit_trades = validation.run_engine_backtest(
        STRATEGY_CLASS, copy.deepcopy(params), SYMBOL, slice_df,
        timeframe=TIMEFRAME, starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS, leverage=LEVERAGE)
    print("[STAGE5] sizing slice: %d trades" % len(jit_trades))
    checks = sizing_friction_check(jit_trades, slice_df)
    print("[STAGE5] sizing/friction check: %s" % checks)
    if checks["sizing_matched"] != checks["sizing_checked"]:
        raise SystemExit("[STAGE5] ABORT: sizing does not match the spec; "
                         "broker settings are wrong.")
    med_f = checks["friction_bps_median"]
    if med_f is None or abs(med_f - FRICTION_BPS) > 0.1:
        raise SystemExit("[STAGE5] ABORT: median entry friction %.2f bps, "
                         "expected ~%.1f bps." % (med_f or -1, FRICTION_BPS))
    print("[STAGE5] sizing + friction confirmed (0.5 bps/side, leverage 10)")

    # --- Opportunity set, computed once and cached. ---
    opps_cache = {}

    def opportunity_fn(bars_in):
        if "opps" not in opps_cache:
            minute_et, day_id = et_frame_m1(bars_in)
            opps_cache["opps"] = build_opportunities_m1(bars_in, minute_et, day_id)
            print("[STAGE5] opportunities (>=R move, validation): %d"
                  % len(opps_cache["opps"]))
        return [dict(o) for o in opps_cache["opps"]]

    # --- Baseline backtest, direct (no validate() yet: the baseline is
    # gated first, and variations run only if it fails). ---
    print("[STAGE5] running baseline on validation ...")
    raw_trades = validation.run_engine_backtest(
        STRATEGY_CLASS, copy.deepcopy(params), SYMBOL, bars_df,
        timeframe=TIMEFRAME, starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS, leverage=LEVERAGE)
    baseline_trades = validation._normalize_labelled_trades(raw_trades)
    baseline_metrics = validation.compute_metrics(baseline_trades)
    baseline_recall = validation.recall_for_run(baseline_trades, bars,
                                                opportunity_fn)
    assert params == params_before, "baseline parameters changed during validation"
    print("[STAGE5] baseline: n=%d, expectancy %.2f (%.3f R), PF %s, "
          "total PnL %.2f, recall %s"
          % (baseline_metrics["n_trades"], baseline_metrics["expectancy"],
             baseline_metrics["expectancy_R"],
             baseline_metrics["profit_factor"],
             baseline_metrics["total_pnl"],
             (baseline_recall or {}).get("recall")))
    baseline_gate = validation.gate_result(
        baseline_metrics,
        baseline_recall=(baseline_recall or {}).get("recall"),
        recall=(baseline_recall or {}).get("recall"))
    print("[STAGE5] baseline gate: %s%s"
          % ("PASS" if baseline_gate["passed"] else "FAIL",
             ("; " + "; ".join(baseline_gate["reasons"]))
             if baseline_gate["reasons"] else ""))

    from labeled_trade_log import write_labeled_trade_log
    write_labeled_trade_log(baseline_trades, "%s_baseline" % FILE_PREFIX,
                            logs_dir=LOGS_DIR)

    if baseline_gate["passed"]:
        # --- Baseline passes: the first pass. No variation is run, no
        # trial is consumed. Report in validate()'s shape. ---
        baseline_result = {
            "run": "baseline",
            "variation": None,
            "trial_count_after": trials_before,
            "tested": True,
            "not_tested_reason": None,
            "labelled_trades": baseline_trades,
            "n_trades": baseline_metrics["n_trades"],
            "win_rate": baseline_metrics["win_rate"],
            "expectancy": baseline_metrics["expectancy"],
            "expectancy_R": baseline_metrics["expectancy_R"],
            "profit_factor": baseline_metrics["profit_factor"],
            "profit_factor_unbounded": baseline_metrics["profit_factor_unbounded"],
            "total_pnl": baseline_metrics["total_pnl"],
            "max_drawdown": baseline_metrics["max_drawdown"],
            "label_counts": baseline_metrics["label_counts"],
            "recall": baseline_recall,
            "gate": baseline_gate,
            "gate_note": "baseline gated and PASSED; variations not tested",
            "params_used": copy.deepcopy(params),
            "params_unchanged": params == params_before,
        }
        frozen = []  # No variations exist for this run (none frozen in Stage 4).
        variation_results = []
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
            "params": copy.deepcopy(params),
            "params_unchanged": params == params_before,
            "config": config,
            "baseline": baseline_result,
            "variations": variation_results,
            "passed_variation": None,
            "passed_baseline": True,
            "trial_count_before": trials_before,
            "trial_count": trials_before,
            "gate": {
                "expectancy_gt_zero": True,
                "profit_factor_gt_one": True,
                "recall_drop_limit": 0.20,
            },
        }
        trial_ledger.add_stage_entry(
            ledger, STRATEGY_ID, 5,
            "Stage 5: baseline PASSED the gate on %s validation (count 0, no variation tested): "
            "n=%d, expectancy %.2f (%.3f R), profit factor %s, total PnL %.2f, recall %s. "
            "Trial count %d -> %d. Holdout still locked; Stage 6 is joint with Aman."
            % (SYMBOL, baseline_metrics["n_trades"], baseline_metrics["expectancy"],
               baseline_metrics["expectancy_R"], baseline_metrics["profit_factor"],
               baseline_metrics["total_pnl"], (baseline_recall or {}).get("recall"),
               trials_before, trials_before))
        trial_ledger.save_ledger(ledger, LEDGER_PATH)
        print("[STAGE5] ledger saved (baseline passed; trials %d -> %d)"
              % (trials_before, trials_before))
        outcome_lines = [
            "Baseline PASSED the Stage 5 gate (expectancy %.2f, profit factor %s, recall %s)."
            % (baseline_metrics["expectancy"], baseline_metrics["profit_factor"],
               (baseline_recall or {}).get("recall")),
            "No variation was tested (baseline is the first pass). Trial count %d -> %d."
            % (trials_before, trials_before),
            "Holdout still locked — Stage 6 is run jointly with Aman, never alone.",
        ]
    else:
        # --- Baseline failed: no variations exist for this run (none
        # frozen in Stage 4 — the baseline had no edge there), so there
        # is nothing to test. validation.validate() requires 3-5 frozen
        # variations and must not be called with an empty list; the
        # killed report is built here in validate()'s shape instead. No
        # trial is consumed (no variation was tested). ---
        print("[STAGE5] baseline FAILED the gate; no variations exist — "
              "idea KILLED at Stage 5 (the only kill point).")
        baseline_result = {
            "run": "baseline",
            "variation": None,
            "trial_count_after": trials_before,
            "tested": True,
            "not_tested_reason": None,
            "labelled_trades": baseline_trades,
            "n_trades": baseline_metrics["n_trades"],
            "win_rate": baseline_metrics["win_rate"],
            "expectancy": baseline_metrics["expectancy"],
            "expectancy_R": baseline_metrics["expectancy_R"],
            "profit_factor": baseline_metrics["profit_factor"],
            "profit_factor_unbounded": baseline_metrics["profit_factor_unbounded"],
            "total_pnl": baseline_metrics["total_pnl"],
            "max_drawdown": baseline_metrics["max_drawdown"],
            "label_counts": baseline_metrics["label_counts"],
            "recall": baseline_recall,
            "gate": baseline_gate,
            "gate_note": "baseline gated and FAILED; no variations exist, so none tested",
            "params_used": copy.deepcopy(params),
            "params_unchanged": params == params_before,
        }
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
            "params": copy.deepcopy(params),
            "params_unchanged": params == params_before,
            "config": config,
            "baseline": baseline_result,
            "variations": [],
            "passed_variation": None,
            "passed_baseline": False,
            "trial_count_before": trials_before,
            "trial_count": trials_before,
            "gate": {
                "expectancy_gt_zero": True,
                "profit_factor_gt_one": True,
                "recall_drop_limit": 0.20,
            },
        }
        trial_ledger.add_stage_entry(
            ledger, STRATEGY_ID, 5,
            "Stage 5: baseline FAILED the gate on %s validation (count 0, no variation tested — none exist): "
            "n=%d, expectancy %.2f (%.3f R), profit factor %s, total PnL %.2f, recall %s. "
            "Idea KILLED at Stage 5 (the only kill point). Trial count %d -> %d. Holdout still locked."
            % (SYMBOL, baseline_metrics["n_trades"], baseline_metrics["expectancy"],
               baseline_metrics["expectancy_R"], baseline_metrics["profit_factor"],
               baseline_metrics["total_pnl"], (baseline_recall or {}).get("recall"),
               trials_before, trials_before))
        trial_ledger.save_ledger(ledger, LEDGER_PATH)
        print("[STAGE5] ledger saved (baseline failed, idea killed; trials %d -> %d)"
              % (trials_before, trials_before))
        outcome_lines = [
            "Baseline FAILED the gate — idea KILLED at Stage 5 (the only kill point).",
            "No variations existed (none frozen in Stage 4), so none were tested. Trial count %d -> %d. No re-tune, no new variation, no second run."
            % (trials_before, trials_before),
            "Holdout still locked.",
        ]

    # --- Verify the guardrails held. ---
    assert report["part"] == "validation", report["part"]
    assert report["params_unchanged"] is True
    print("[STAGE5] guardrails verified: part=%s, params unchanged, "
          "trials %d -> %d"
          % (report["part"], trials_before, report["trial_count"]))

    validation.write_report(report, REPORT_JSON)
    text = validation.report_to_text(report)
    extra = [
        "",
        "Broker: starting balance $%.0f, friction %.1f bps/side "
        "(%.1f bps round trip), leverage 1:%d"
        % (STARTING_BALANCE, FRICTION_BPS, 2 * FRICTION_BPS, int(LEVERAGE)),
        "Sizing/friction spot check: %d/%d trades matched spec sizes; "
        "median entry friction %.2f bps."
        % (checks["sizing_matched"], checks["sizing_checked"], med_f),
        "Opportunities (>=R move, validation): %d"
        % len(opps_cache.get("opps", [])),
        "Baseline gate: %s%s"
        % ("PASS" if baseline_gate["passed"] else "FAIL",
           ("; " + "; ".join(baseline_gate["reasons"]))
           if baseline_gate["reasons"] else ""),
    ] + outcome_lines
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text + "\n" + "\n".join(extra) + "\n")
    print(text)
    print("\n".join(extra))
    print("[STAGE5] wrote %s and %s" % (REPORT_JSON, REPORT_TXT))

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
    print("[STAGE5] ledger trials %d; holdout still locked." % trials_after)
    return 0


if __name__ == "__main__":
    sys.exit(main())
