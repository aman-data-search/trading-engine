"""Stage 5 validation driver — BASELINE ONLY. A template, NOT part of the engine.

Runs the baseline strategy once on the validation part (2020-03-26 to
2024-03-30). No variations: this idea was KILLED at Stage 4 (no entry
showed an edge after Iteration 2 — baseline 5-bar net -1.000 R on
USOIL.cash, best iteration -0.938 R), so per the workflow it is passed
forward through Stages 5-7 baseline-only for the archive record. No
variation is created, no trial is consumed, the trial count stays 0.

This driver does NOT call validation.validate(): validate() refuses a
variation list with fewer than 3 entries, and there are no variations
here. Instead it runs the baseline backtest directly through
validation.run_engine_backtest (with the broker settings applied
explicitly — 0.5 bps/side, leverage 10), computes metrics and recall
with validation.compute_metrics / validation.recall_for_run, checks the
gate for the record only (the baseline is the reference; it is not
gated), writes the labelled log and the report, and adds the Stage 5
ledger entry manually.

What it does:
- Baseline backtest on the validation part only (never sandbox, never
  holdout — validation.py refuses any other part).
- A sizing/friction spot check on a 12-month slice first, proving the
  broker settings (0.5 bps/side, leverage 10) are right before the full run.
- Recall re-check against the opportunity set (same definition as Stage 4).
- Holdout stays locked.

Run from the repo root with the venv:
    python scripts/run_stage5_validation.py
Outputs: runs/intraday-same-slot-periodicity-momentum/stage5/validation_report_ssp.json,
runs/intraday-same-slot-periodicity-momentum/stage5/validation_report_ssp.txt,
runs/intraday-same-slot-periodicity-momentum/stage5/single_run_SSP_VALIDATION_baseline_labeled_trade_log.csv

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
Everything below it reads these values; nothing strategy-specific is
hardcoded in the body.
================================================================================
- STRATEGY_CLASS_NAME: the strategy class in strategy.py (e.g.
  "Intraday_ORB_30"). The class must follow the blueprint in strategy.py.
- SYMBOL: the instrument, exactly as named in configs/instruments.json.
  Here USOIL.cash — the carried instrument from Stage 4 (best performer
  by 5-bar net mean R; spec instrument US100.cash showed no edge).
- TIMEFRAME: the bar timeframe the strategy is defined on ("5m").
- STARTING_BALANCE / FRICTION_BPS / LEVERAGE: the broker settings. They
  must match configs/config_backtest.json (checked at the start).
- STRATEGY_ID: the registered strategy id (Stage 1). The ledger entry
  is recorded under this id.
- REPORT_JSON / REPORT_TXT / LOGS_DIR / FILE_PREFIX: where the report
  and the labelled log go, under runs/<strategy>/stage5.
- LEDGER_PATH: the Trial Ledger file, under runs/<strategy>/state/.
- SL_MULT / TP_MULT / POINT_VAL: the strategy-specific constants for
  the sizing spot check (see the EDIT section above). POINT_VAL is the
  USOIL.cash registry value (100.0); the broker settles PnL at $1/pt/unit,
  so for USOIL.cash the registry point value is 100x the settlement —
  dollar expectancy/PnL are 1/100th of real-contract dollars, profit
  factor and gate verdicts unaffected.
- MANIFEST_PATH: this run's split manifest (the holdout lock). The
  loader and the holdout-state check must read THIS manifest, not the
  default (runs/orb30, whose holdout is already used).
- DEFAULT_PARAMS: the baseline parameter dict, defined in strategy.py.
  A new strategy defines its own there.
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
import run_stage4_exploration as stage4  # slot logic + opportunity definition (this strategy)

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
REPORT_JSON = "runs/intraday-same-slot-periodicity-momentum/stage5/validation_report_ssp.json"
REPORT_TXT = "runs/intraday-same-slot-periodicity-momentum/stage5/validation_report_ssp.txt"
LOGS_DIR = "runs/intraday-same-slot-periodicity-momentum/stage5"
FILE_PREFIX = "single_run_SSP_VALIDATION"
LEDGER_PATH = "runs/intraday-same-slot-periodicity-momentum/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-same-slot-periodicity-momentum/state/split_manifest.json"

SL_MULT = 1.0             # stop distance, x R
TP_MULT = 1.5             # take-profit distance, x R
POINT_VAL = 1.0           # point value the KERNEL sizes with (the frozen baseline params carry point_val 1.0, the US100 registry value). The sizing check must use the same value the kernel uses: dollar risk per unit = SL_MULT x R x POINT_VAL. The broker settles PnL at $1/pt/unit, so with POINT_VAL 1.0 the realized risk is 1% of equity in settlement dollars. The USOIL.cash REGISTRY point value is 100.0 — a contract-notional figure that does not enter settlement — so dollar expectancy/PnL are 1/100th of real-contract dollars (profit factor and gate verdicts unaffected). Using the registry 100.0 here would expect a size 100x smaller than the kernel fills and fail the check on a correct run; the first run of this driver did exactly that (0/1969 matched) and was aborted before any validation backtest ran, so nothing was measured and nothing needs voiding.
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
    Stage 4.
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
    floor(1% * equity / (SL_MULT x |R| x POINT_VAL)), capped at the
    leverage-10 purchasing power, where |R| = (Take_Profit - Stop_Loss) /
    (sl_mult + tp_mult). The broker settles PnL at $1 per point per
    unit for every instrument, so PnL / move is the filled size in units;
    POINT_VAL enters only through the spec size (the strategy's dollar
    risk per unit), not through the settlement. Friction: the entry fill
    must sit ~0.5 bps against the M1 open at the fill timestamp (above it
    for a long buy, below it for a short sell). This strategy trades both
    directions, so both checks are signed by the trade direction: implied
    units are compared in absolute value, and the friction is flipped for
    shorts. Returns a dict of check results.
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
        width = abs(float(t["Take_Profit"]) - float(t["Stop_Loss"])) / (SL_MULT + TP_MULT)
        dollar_risk = SL_MULT * width * POINT_VAL
        spec = max(1.0, math.floor(0.01 * equity / dollar_risk)) if dollar_risk > 0 else 0.0
        # The engine caps the size off the SIGNAL close (the decision 5m
        # candle close, known at decision time), not the fill price — so
        # the expected cap uses the M1 close one minute before the fill
        # (the fill is the next M1 row's open after the signal bar).
        signal_close = closes.get(pd.Timestamp(t["Entry_Date"])
                                  - pd.Timedelta(minutes=1))
        cap_price = signal_close if signal_close else float(t["Entry_Price"])
        cap = math.floor((0.99 * equity * LEVERAGE / cap_price) / 0.01) * 0.01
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

    # Baseline params: DEFAULT_PARAMS deep-copied, leverage set to 10.0 and
    # lot_step 0.01 added. Must equal config strategy_params + leverage.
    params = copy.deepcopy(DEFAULT_PARAMS)
    params["leverage"] = LEVERAGE
    params["lot_step"] = 0.01
    cfg_params = dict(cfg["single_strategy_settings"]["strategy_params"])
    cfg_params["leverage"] = LEVERAGE
    assert params == cfg_params, "params %r != config %r" % (params, cfg_params)
    print("[STAGE5] baseline params match config + leverage 10: %s" % params)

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
    mechanism = ledger["families"][family_id]["mechanism"]

    # Config check: the symbol must be in the config target_assets list.
    # Dates come only from the split manifest (the config carries none).
    config = validation.load_validation_config("configs/config_backtest.json")
    if SYMBOL not in config["target_assets"]:
        raise SystemExit(
            "[STAGE5] ABORT: symbol %r is not in the config target_assets "
            "list %s" % (SYMBOL, config["target_assets"]))
    trial_ledger.record_dataset_use(ledger, STRATEGY_ID,
                                    "%s:%s:validation" % (SYMBOL, TIMEFRAME))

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
            print("[STAGE5] opportunities (TP level reachable): %d"
                  % len(opps_cache["opps"]))
        return [dict(o) for o in opps_cache["opps"]]

    # --- Baseline backtest, direct (no validate(): no variations exist). ---
    # The broker settings are applied explicitly here — 0.5 bps/side,
    # leverage 10 — not left to any default. (Lesson from idea 4: a
    # backtest_fn closure defined but never passed to validate() silently
    # measured everything at 10 bps/side, leverage 1, and had to be
    # voided. Here there is no validate() call at all, so the settings
    # are in the one call that runs.)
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

    # Gate check for the record only — the baseline is the reference, it
    # is not gated. (A killed idea has no passing variation by design.)
    baseline_gate = validation.gate_result(
        baseline_metrics,
        baseline_recall=(baseline_recall or {}).get("recall"),
        recall=(baseline_recall or {}).get("recall"))

    from labeled_trade_log import write_labeled_trade_log
    write_labeled_trade_log(baseline_trades, "%s_baseline" % FILE_PREFIX,
                            logs_dir=LOGS_DIR)

    # --- Report, in validate()'s shape (variations empty, none passed). ---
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
        "gate": None,
        "gate_note": "baseline is the reference; it is not gated",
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
        "trial_count_before": trials_before,
        "trial_count": trials_before,
        "gate": {
            "expectancy_gt_zero": True,
            "profit_factor_gt_one": True,
            "recall_drop_limit": 0.20,
        },
    }

    # --- Stage 5 ledger entry (manual: validate() did not run). ---
    trial_ledger.add_stage_entry(
        ledger, STRATEGY_ID, 5,
        "Stage 5: validated baseline only (count 0) on %s; killed at Stage 4, "
        "so no variations were created and no trial was consumed; trial count "
        "%d -> %d; no variation passed the gate (none tested). Baseline: "
        "n=%d, expectancy %.2f, profit factor %s, recall %s."
        % (SYMBOL, trials_before, trials_before,
           baseline_metrics["n_trades"], baseline_metrics["expectancy"],
           baseline_metrics["profit_factor"],
           (baseline_recall or {}).get("recall")))
    trial_ledger.save_ledger(ledger, LEDGER_PATH)
    print("[STAGE5] ledger saved (trials %d -> %d)"
          % (trials_before, trials_before))

    # --- Verify the guardrails held. ---
    assert report["part"] == "validation", report["part"]
    assert report["params_unchanged"] is True
    print("[STAGE5] guardrails verified: part=%s, params unchanged, "
          "trials %d -> %d"
          % (report["part"], trials_before, trials_before))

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
        "Opportunities (TP level reachable, validation): %d"
        % len(opps_cache.get("opps", [])),
        "Baseline gate check (for the record only — the baseline is the "
        "reference, it is not gated): %s%s"
        % ("PASS" if baseline_gate["passed"] else "FAIL",
           ("; " + "; ".join(baseline_gate["reasons"]))
           if baseline_gate["reasons"] else ""),
        "No variation passed the gate (none tested — idea killed at Stage 4).",
        "Carried instrument USOIL.cash (Stage 4 baseline edge 5-bar net "
        "-1.000 R; spec instrument US100.cash -2.063 R). Trial count %d -> %d. "
        "Holdout still locked."
        % (trials_before, trials_before),
    ]
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text + "\n" + "\n".join(extra) + "\n")
    print(text)
    print("\n".join(extra))
    print("[STAGE5] wrote %s and %s" % (REPORT_JSON, REPORT_TXT))

    # Prove the trial count is as reported and the holdout is still locked.
    ledger_after = trial_ledger.load_ledger(LEDGER_PATH)
    trials_after = trial_ledger.get_trial_count(ledger_after, strategy_id=STRATEGY_ID)
    assert trials_after == trials_before, (
        "trial count mismatch: ledger %d vs report %d"
        % (trials_after, trials_before))
    import data_split
    manifest = data_split.read_manifest(MANIFEST_PATH)
    assert manifest["holdout_state"] == "locked", (
        "holdout is %s, not locked" % manifest["holdout_state"])
    print("[STAGE5] ledger trials %d; holdout still locked." % trials_after)
    return 0


if __name__ == "__main__":
    sys.exit(main())
