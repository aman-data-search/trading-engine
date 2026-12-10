"""Stage 5 validation driver — Intraday First Hour Momentum Continuation Short.

Runs the baseline once on the validation part (2020-03-26 to 2024-03-30),
then the 3 frozen variations in order, STOPPING AT THE FIRST PASS.
Gate: expectancy > 0 AND profit factor > 1.0 net of costs. Trial counting
starts on validation only; each variation tried counts exactly one trial;
baseline validation does NOT count.

The variations were frozen BEFORE this run, from the Stage 4 diagnostics
(see VARIATIONS below and the Stage 4 report). Carried instrument BTCUSD
(NOT the spec instrument US100.cash; Stage 4 baseline edge 6-bar net
+0.016 R, n=258 — US100.cash had the better edge (+0.040 R, n=205) but
BTCUSD is within 0.05 R, so the non-US100 instrument is preferred per the
close-diagnostics rule; XAUUSD -0.027 R and USOIL.cash -0.002 R did not):
  V1 tp_mult 1.0 -> 0.5: the 1.0R target was reached within 6 bars in only
     20/258 opportunities (7.8%); mean MFE 0.210R, and MFE exceeds 0.5R in
     29/258 entries — halving the target tests catching the smaller moves
     the last half-hour actually produces.
  V2 r1_threshold -0.001 -> -0.0005: the r1-magnitude split shows the edge
     lives in the SMALLEST drops (|r1| 0.10-0.20%, 6-bar net +0.341 R,
     n=18) while large drops (|r1| >= 0.20%, -0.008 R, n=240) drag the
     average down — Hypothesis 2 NOT supported. Loosening the threshold
     tests whether the edge extends to weaker drops.
  V3 sl_mult 1.0 -> 0.5: mean MAE 0.170R; the 1.0R stop was exceeded in
     only 8/258 entries while 23/258 exceed 0.5R — the stop is loose
     relative to typical adverse excursion; a 0.5R stop tests cutting the
     losers sooner.
No Stage 4 iterations were needed: the baseline passed on BTCUSD as
specified (6-bar net +0.016 R > 0).

What it does:
- Baseline backtest on the validation part only (never sandbox, never
  holdout — validation.py refuses any other part), through
  validation.validate() with a backtest_fn closure that binds the broker
  settings explicitly (0.5 bps/side, leverage 10).
- A sizing/friction spot check on a 12-month slice first, proving the
  broker settings (0.5 bps/side, leverage 10) are right before the full run.
- Recall re-check against the opportunity set (same definition as Stage 4).
- Holdout stays locked.

Run from the repo root with the venv:
    python scripts/run_stage5_validation.py
Outputs: runs/intraday-first-hour-momentum-continuation-short/stage5/validation_report_firsthour.json,
runs/intraday-first-hour-momentum-continuation-short/stage5/validation_report_firsthour.txt,
runs/intraday-first-hour-momentum-continuation-short/stage5/single_run_FIRSTHOUR_VALIDATION_*_labeled_trade_log.csv

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
================================================================================
IMPORTANT: this driver runs on the CARRIED instrument (BTCUSD), which is
NOT the spec instrument here (US100.cash). The class resolves bars_per_day
and point_val from the symbol at __init__ time (BARS_PER_DAY_BY_SYMBOL /
instruments registry), so the driver params are overridden to the carried
instrument's values (bars_per_day 276, point_val 1.0) after copying
BASE_PARAMS, and the config must match — see main().
- STRATEGY_CLASS_NAME: the strategy class in strategy.py.
- SYMBOL: the instrument, exactly as named in configs/instruments.json.
  Here BTCUSD — the carried instrument from Stage 4 (baseline edge
  6-bar net +0.016 R, n=258; US100.cash +0.040 R but BTCUSD within 0.05 R
  so the non-US100 instrument is preferred).
- TIMEFRAME: the bar timeframe the strategy is defined on ("5m").
- STARTING_BALANCE / FRICTION_BPS / LEVERAGE: the broker settings. They
  must match configs/config_backtest.json (checked at the start).
- STRATEGY_ID: the registered strategy id (Stage 1).
- REPORT_JSON / REPORT_TXT / LOGS_DIR / FILE_PREFIX: where the report
  and the labelled logs go, under runs/<strategy>/stage5.
- LEDGER_PATH: the Trial Ledger file, under runs/<strategy>/state/.
- MANIFEST_PATH: this run's split manifest (the holdout lock).
- TP_MULT / POINT_VAL: the strategy-specific constants for the sizing
  spot check. R = |TP - SL| / (1 + tp_mult): the stop sits 1 R above the
  entry and the target 1.0 R below it, so |TP - SL| = 2.0 R. POINT_VAL is
  the BTCUSD registry value (1.0); dollar expectancy/PnL are real dollars
  for BTCUSD.
- VARIATIONS: the frozen list of 3 parameter variations (see above).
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
import variations as variations_module

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import run_stage4_exploration as stage4  # setup scan + opportunity definition (this strategy)

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY (see the instructions in the docstring above)
# --------------------------------------------------------------------------
STRATEGY_CLASS_NAME = "Intraday_First_Hour_Momentum_Continuation_Short"   # class in strategy.py
SYMBOL = "BTCUSD"                    # carried instrument from Stage 4, as in instruments.json
TIMEFRAME = "5m"                          # bar timeframe the strategy uses
STARTING_BALANCE = 100000.0               # broker starting balance ($)
FRICTION_BPS = 0.5                        # friction, bps per side
LEVERAGE = 10.0                           # broker leverage (1:10)
STRATEGY_ID = "intraday-first-hour-momentum-continuation-short"
REPORT_JSON = "runs/intraday-first-hour-momentum-continuation-short/stage5/validation_report_firsthour.json"
REPORT_TXT = "runs/intraday-first-hour-momentum-continuation-short/stage5/validation_report_firsthour.txt"
LOGS_DIR = "runs/intraday-first-hour-momentum-continuation-short/stage5"
FILE_PREFIX = "single_run_FIRSTHOUR_VALIDATION"
LEDGER_PATH = "runs/intraday-first-hour-momentum-continuation-short/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-first-hour-momentum-continuation-short/state/split_manifest.json"

TP_MULT = 1.0             # take-profit distance, x R (baseline)
POINT_VAL = 1.0           # BTCUSD registry point value (contract_size 1.0). Dollar expectancy/PnL are real dollars for BTCUSD.
# --------------------------------------------------------------------------

STRATEGY_CLASS = getattr(strategy, STRATEGY_CLASS_NAME)

# Frozen variations (Stage 4 diagnostics -> one single parameter change each).
# Frozen here, before any validation run; validate() stops at the first pass.
VARIATION_FINDINGS = [
    {
        "kind": "parameter",
        "change": {"parameter": "tp_mult", "from": 1.0, "to": 0.5},
        "reason": "Stage 4: the 1.0R target was reached within 6 bars in only 20/258 opportunities (7.8%); mean MFE 0.210R, and MFE exceeds 0.5R in 29/258 entries — halving the target tests catching the smaller moves the last half-hour actually produces.",
        "diagnostic": "Stage 4 MFE/MAE BTCUSD: TP (1.0R) reached within 6 bars in 20/258 opportunities; mean MFE 0.210R; MFE > 0.5R in 29/258 entries.",
    },
    {
        "kind": "parameter",
        "change": {"parameter": "r1_threshold", "from": -0.001, "to": -0.0005},
        "reason": "Stage 4: the r1-magnitude split shows the edge lives in the smallest drops (|r1| 0.10-0.20%, 6-bar net +0.341 R, n=18) while large drops (|r1| >= 0.20%, -0.008 R, n=240) drag the average down — Hypothesis 2 NOT supported; loosening the threshold tests whether the edge extends to weaker drops.",
        "diagnostic": "Stage 4 r1-magnitude split BTCUSD: |r1| 0.10-0.20% n=18, +0.341 R; |r1| >= 0.20% n=240, -0.008 R (6-bar net).",
    },
    {
        "kind": "parameter",
        "change": {"parameter": "sl_mult", "from": 1.0, "to": 0.5},
        "reason": "Stage 4: mean MAE 0.170R; the 1.0R stop was exceeded in only 8/258 entries while 23/258 exceed 0.5R — the stop is loose relative to typical adverse excursion; a 0.5R stop tests cutting the losers sooner.",
        "diagnostic": "Stage 4 MFE/MAE BTCUSD: mean MAE 0.170R; MAE > 1.0R in 8/258 entries, MAE > 0.5R in 23/258 entries.",
    },
]


def _direction_sign_raw(direction):
    """A raw labelled-trade direction (string or int) to +1 / -1."""
    if isinstance(direction, (int, float)) and not isinstance(direction, bool):
        return 1 if int(direction) > 0 else -1
    text = str(direction).strip().upper()
    if text in ("LONG", "BUY", "L", "+1", "1"):
        return 1
    return -1


def build_opportunities_m1(bars, params):
    """Opportunity set (Section 3.7) on M1 bars, same definition as Stage 4.

    The opportunity definition lives on 5m bars (the strategy's
    timeframe): one opportunity per uncapped setup whose take-profit level
    was reached within 36 bars. So the M1 bars are resampled to 5m with
    the engine's own resampler, the Stage 4 scan builds the opportunity
    set in 5m index space, and the start/completion indices are mapped
    back to M1 indices by timestamp — a 5m bar's timestamp is the boundary
    M1 tick's timestamp, so the mapping is exact. Recall is then measured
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
    opps_5m = stage4.build_opportunities(bars5m, copy.deepcopy(params))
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


def sizing_friction_check(labelled, bars_df):
    """Spot-check the JIT baseline run used the right broker settings.

    Sizing: implied units = PnL / (Exit - Entry) must equal the spec size
    floor(1% * equity / (R * POINT_VAL)), capped at the leverage-10
    purchasing power, where R = |Take_Profit - Stop_Loss| / (1 + tp_mult):
    the stop sits 1 R above the entry and the target tp_mult R below it.
    The broker settles PnL at $1 per point per unit for every instrument,
    so PnL / move is the filled size in units; POINT_VAL enters only
    through the spec size (the strategy's dollar risk per unit), not
    through the settlement. Friction: the entry fill must sit ~0.5 bps
    against the M1 open at the fill timestamp (below it for a short sell).
    This strategy trades short only, so both checks are signed by the
    trade direction: implied units are compared in absolute value, and
    the friction is flipped for shorts. Returns a dict of check results.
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
        width = abs(float(t["Take_Profit"]) - float(t["Stop_Loss"])) / (1.0 + TP_MULT)
        dollar_risk = width * POINT_VAL
        spec = max(1.0, math.floor(0.01 * equity / dollar_risk)) if dollar_risk > 0 else 0.0
        # The engine caps the size off the SIGNAL close (the 5m candle
        # close, known at decision time), not the fill price — so the
        # expected cap uses the M1 close one minute before the fill (the
        # fill is the next M1 row's open after the signal bar).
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
            direction = _direction_sign_raw(t.get("direction", -1))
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

    # Baseline params: BASE_PARAMS deep-copied, leverage set to 10.0 and
    # lot_step 0.01 added. Must equal config strategy_params + leverage.
    # Carried instrument is BTCUSD, NOT the spec instrument (US100.cash):
    # the class resolves bars_per_day (276) and point_val (1.0) from the
    # symbol at __init__ time, so the driver params are overridden to the
    # same resolved values (config must match).
    params = copy.deepcopy(stage4.BASE_PARAMS)
    params["leverage"] = LEVERAGE
    params["lot_step"] = 0.01
    params["bars_per_day"] = 276
    params["point_val"] = 1.0
    cfg_params = dict(cfg["single_strategy_settings"]["strategy_params"])
    cfg_params["leverage"] = LEVERAGE
    assert cfg["single_strategy_settings"]["strategy_class"] == STRATEGY_CLASS_NAME, cfg
    assert cfg["single_strategy_settings"]["target_assets"] == [SYMBOL], cfg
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
    print("[STAGE5] ledger trials before: %d" % trials_before)
    mechanism = ledger["families"][family_id]["mechanism"]

    # --- Freeze the 3 variations BEFORE any validation run. ---
    frozen = variations_module.generate_variations(
        "intraday-first-hour-momentum-continuation-short_baseline.md", VARIATION_FINDINGS,
        mechanism, STRATEGY_ID, ledger=ledger)
    assert len(frozen) == 3, frozen
    variations_module.record_variation_list(ledger, STRATEGY_ID, frozen)
    trial_ledger.save_ledger(ledger, LEDGER_PATH)
    print("[STAGE5] frozen %d variations (recorded in the ledger; trials "
          "still %d)" % (len(frozen), trials_before))
    for j, v in enumerate(frozen, 1):
        print("[STAGE5]   V%d %s: %s" % (j, v["kind"], v["change"]))

    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=MANIFEST_PATH)
    bars_df = validation.load_validation_bars(loader, SYMBOL)
    print("[STAGE5] validation M1 rows: %d (%s to %s)"
          % (len(bars_df), bars_df["timestamp"].iloc[0],
             bars_df["timestamp"].iloc[-1]))
    bars = validation._normalize_bars(bars_df)
    params_before = copy.deepcopy(params)

    # --- Broker-settings spot check on the JIT baseline, 12-month slice. ---
    # BTCUSD has sandbox entries (258 in 27 months), so a 12-month
    # slice should hold trades; extend the slice (24 months, then the
    # full validation part) until it holds at least one trade. The slice
    # is validation data only, and the spot check never touches the
    # holdout.
    jit_trades = []
    slice_label = None
    for cut_label, cut in (("12-month", pd.Timestamp("2021-03-26", tz="UTC")),
                           ("24-month", pd.Timestamp("2022-03-26", tz="UTC")),
                           ("full-validation", None)):
        if cut is None:
            slice_df = bars_df.copy()
        else:
            slice_df = bars_df[pd.to_datetime(bars_df["timestamp"]) < cut].copy()
        print("[STAGE5] sizing slice (%s): %d M1 rows" % (cut_label, len(slice_df)))
        jit_trades = validation.run_engine_backtest(
            STRATEGY_CLASS, copy.deepcopy(params), SYMBOL, slice_df,
            timeframe=TIMEFRAME, starting_balance=STARTING_BALANCE,
            friction_bps=FRICTION_BPS, leverage=LEVERAGE)
        print("[STAGE5] sizing slice (%s): %d trades" % (cut_label, len(jit_trades)))
        slice_label = cut_label
        if len(jit_trades) >= 1:
            break
    print("[STAGE5] sizing slice used: %s (%d trades)"
          % (slice_label, len(jit_trades)))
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
            opps_cache["opps"] = build_opportunities_m1(bars_in, copy.deepcopy(params))
            print("[STAGE5] opportunities (TP level reachable): %d"
                  % len(opps_cache["opps"]))
        return [dict(o) for o in opps_cache["opps"]]

    # --- Broker settings, bound in the backtest closure (trap a). ---
    # validate() calls backtest_fn(strategy, params, symbol, bars_df,
    # timeframe); the closure binds starting balance, friction and
    # leverage explicitly, so nothing silently runs at leverage 1 / 10 bps.
    def backtest_fn(run_strategy, run_params, run_symbol, run_bars_df, run_timeframe):
        return validation.run_engine_backtest(
            run_strategy, run_params, run_symbol, run_bars_df,
            timeframe=run_timeframe, starting_balance=STARTING_BALANCE,
            friction_bps=FRICTION_BPS, leverage=LEVERAGE)

    # --- Baseline first, then variations in order, stopping at first pass. ---
    print("[STAGE5] running validation (baseline, then variations in order) ...")
    report = validation.validate(
        loader, SYMBOL, STRATEGY_CLASS, copy.deepcopy(params), frozen,
        backtest_fn=backtest_fn, opportunity_fn=opportunity_fn,
        ledger=ledger, strategy_id=STRATEGY_ID,
        config_path="configs/config_backtest.json",
        timeframe=TIMEFRAME, starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS, leverage=LEVERAGE,
        logs_dir=LOGS_DIR, file_prefix=FILE_PREFIX)
    trial_ledger.save_ledger(ledger, LEDGER_PATH)
    print("[STAGE5] ledger saved (trials %d -> %d)"
          % (trials_before, report["trial_count"]))

    # --- Verify the guardrails held. ---
    assert report["part"] == "validation", report["part"]
    assert report["params_unchanged"] is True
    print("[STAGE5] guardrails verified: part=%s, params unchanged, "
          "trials %d -> %d"
          % (report["part"], trials_before, report["trial_count"]))

    validation.write_report(report, REPORT_JSON)
    text = validation.report_to_text(report)
    baseline = report["baseline"]
    tested = [v for v in report["variations"] if v["tested"]]
    extra = [
        "",
        "Broker: starting balance $%.0f, friction %.1f bps/side "
        "(%.1f bps round trip), leverage 1:%d"
        % (STARTING_BALANCE, FRICTION_BPS, 2 * FRICTION_BPS, int(LEVERAGE)),
        "Sizing/friction spot check (%s slice): %d/%d trades matched spec "
        "sizes; median entry friction %.2f bps."
        % (slice_label, checks["sizing_matched"], checks["sizing_checked"], med_f),
        "Opportunities (TP level reachable, validation): %d"
        % len(opps_cache.get("opps", [])),
        "Baseline (reference, not gated): n=%d, expectancy %.2f (%.3f R), "
        "PF %s, total PnL %.2f, recall %s"
        % (baseline["n_trades"], baseline["expectancy"],
           baseline["expectancy_R"], baseline["profit_factor"],
           baseline["total_pnl"],
           (baseline["recall"] or {}).get("recall")),
    ]
    for v in tested:
        extra.append(
            "Variation %s (%s): n=%s, expectancy %s (%.3f R), PF %s, total "
            "PnL %s, recall %s, gate %s"
            % (v["run"], v["variation"]["change"], v["n_trades"],
               v["expectancy"], v["expectancy_R"] or 0.0,
               v["profit_factor"], v["total_pnl"],
               (v["recall"] or {}).get("recall"),
               "PASS" if (v["gate"] or {}).get("passed") else "FAIL"))
    if report["passed_variation"] is not None:
        extra.append("PASSED: variation %d." % report["passed_variation"])
    else:
        extra.append("No variation passed the gate.")
    extra.append("Carried instrument BTCUSD (Stage 4 baseline edge 6-bar "
                 "net +0.016 R, n=258; US100.cash +0.040 R but BTCUSD within "
                 "0.05 R so the non-US100 instrument is preferred; XAUUSD "
                 "-0.027 R and USOIL.cash -0.002 R did not; spec instrument "
                 "is US100.cash). "
                 "Trial count %d -> %d. Holdout still locked. Note: BTCUSD "
                 "point value is 1.0, so dollar expectancy/PnL are real "
                 "dollars; PF/R/recall unaffected." % (trials_before, report["trial_count"]))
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
