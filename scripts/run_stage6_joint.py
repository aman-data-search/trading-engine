"""Stage 6 joint holdout driver — generic filename, standalone.

Runs the frozen Stage 5-passing configuration of each listed strategy
exactly ONCE on the locked holdout (2024-03-31 to 2026-12-03) via
holdout.run_holdout, jointly with Aman (his order in chat,
2026-12-13 18:06 PKT: "Run holdout on both"). Before either holdout
is touched, a sanity check reproduces each strategy's Stage 5 passing
validation result through the exact code path the holdout will use;
any mismatch aborts before unlock.

Broker settings replicate Stage 5 exactly, per job:
- POC fade V1 ran through validation.validate(), which does not
  forward its leverage kwarg to run_engine_backtest, so broker
  leverage was the default 1 (params leverage=10 drives sizing).
- Kalman baseline ran run_engine_backtest directly with leverage=10.
Friction 0.5 bps/side (1 bp round trip) and balance $100,000 for
both, asserted against configs/config_backtest.json.

Params are reconstructed from the frozen spec + carried entry_mode +
frozen variation record (slim Stage 5 reports carry no params_used),
exactly as scripts/run_batch_stages.py params_for built them.

Nothing is archived, pushed, or deleted. Pass/fail is Aman's call.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new run.
================================================================================
"""
import copy
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import strategy
from data_handler import SplitAwareDataLoader
import trial_ledger
import data_split
import holdout
import validation

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY
# --------------------------------------------------------------------------
STARTING_BALANCE = 100000.0
FRICTION_BPS = 0.5          # per side; 1 bp round trip
TIMEFRAME = "5m"
CONFIG_PATH = "configs/config_backtest.json"
JOBS = [
    {
        "strategy_id": "intraday-prior-day-value-area-poc-fade",
        "class_name": "Intraday_Prior_Day_Value_Area_Poc_Fade",
        "symbol": "USOIL.cash",
        "config_desc": "variation V1 (tp_mult 1.0 -> 1.5, RR 1.5)",
        "passed_key": "variation_1",
        "broker_leverage": 1.0,   # as Stage 5 actually ran (validate quirk)
        "params": {"mechanism": 21, "atr_window": 14, "stretch_mult": 0.5,
                   "sl_mult": 1.0, "tp_mult": 1.5, "time_exit_bars": 24,
                   "entry_mode": 1, "risk_pct": 0.01, "bar_minutes": 5,
                   "max_trades_daily": 2, "bars_per_day": 264,
                   "point_val": 100.0, "lot_step": 0.01,
                   "leverage": 10.0, "aux_mult": 1.0},
        "run_dir": "runs/intraday-prior-day-value-area-poc-fade",
        "file_prefix": "POC_HOLDOUT_variation_1",
    },
    {
        "strategy_id": "intraday-kalman-fair-value-deviation-fade",
        "class_name": "Intraday_Kalman_Fair_Value_Deviation_Fade",
        "symbol": "USOIL.cash",
        "config_desc": "baseline (RR 1.0)",
        "passed_key": "baseline",
        "broker_leverage": 10.0,  # baseline ran run_engine_backtest directly
        "params": {"mechanism": 22, "atr_window": 14, "stretch_mult": 1.5,
                   "sl_mult": 1.0, "tp_mult": 1.0, "time_exit_bars": 24,
                   "entry_mode": 1, "risk_pct": 0.01, "bar_minutes": 5,
                   "max_trades_daily": 2, "bars_per_day": 264,
                   "point_val": 100.0, "lot_step": 0.01,
                   "leverage": 10.0, "aux_mult": 1.0},
        "run_dir": "runs/intraday-kalman-fair-value-deviation-fade",
        "file_prefix": "KALMAN_HOLDOUT_baseline",
    },
]
# --------------------------------------------------------------------------


def make_backtest_fn(leverage):
    def backtest_fn(strategy_cls, p, symbol, bdf, timeframe):
        return validation.run_engine_backtest(
            strategy_cls, p, symbol, bdf, timeframe=timeframe,
            starting_balance=STARTING_BALANCE,
            friction_bps=FRICTION_BPS, leverage=leverage)
    return backtest_fn


def per_year_breakdown(labelled_trades):
    years = {}
    for t in labelled_trades:
        year = int(pd.Timestamp(t["Exit_Date"]).year)
        b = years.setdefault(year, {"n": 0, "pnl": 0.0, "gw": 0.0,
                                    "gl": 0.0, "wins": 0})
        pnl = float(t["Realized_PnL"])
        b["n"] += 1
        b["pnl"] += pnl
        if pnl > 0:
            b["gw"] += pnl
            b["wins"] += 1
        elif pnl < 0:
            b["gl"] += -pnl
    out = {}
    for year in sorted(years):
        b = years[year]
        out[str(year)] = {
            "n_trades": b["n"],
            "win_rate": b["wins"] / b["n"] if b["n"] else None,
            "total_pnl": round(b["pnl"], 2),
            "profit_factor": round(b["gw"] / b["gl"], 4) if b["gl"] > 0 else None,
        }
    return out


def prepare(job):
    """Pre-checks + sanity reproduction. Touches no holdout data."""
    manifest_path = os.path.join(job["run_dir"], "state/split_manifest.json")
    ledger_path = os.path.join(job["run_dir"], "state/trial_ledger.json")
    val_path = os.path.join(job["run_dir"], "stage5/validation_report.json")
    job["manifest_path"] = manifest_path
    job["ledger_path"] = ledger_path

    val = json.load(open(val_path))
    assert val["strategy_id"] == job["strategy_id"]
    assert val["carried_symbol"] == job["symbol"]
    assert val["carried_entry_mode"] == job["params"]["entry_mode"]
    assert val["passed"] == job["passed_key"], val["passed"]
    if job["passed_key"] == "baseline":
        assert val["baseline_gate"]["passed"]
        expected = dict(val["baseline_metrics"])
        expected["recall"] = val["baseline_recall"]["recall"]
        adapted = {"passed_variation": None,
                   "baseline": dict(expected, run="baseline", tested=True,
                                    recall={"recall": expected["recall"]})}
    else:
        n = int(job["passed_key"].split("_")[1])
        frozen = json.load(open(os.path.join(
            job["run_dir"], "stage4/frozen_variations.json")))
        change = frozen[n - 1]["change"]
        assert job["params"][change["parameter"]] == change["to"], change
        results = [v for v in val["variation_results"]
                   if v["run"] == job["passed_key"] and v["tested"]]
        assert len(results) == 1
        expected = dict(results[0])
        assert expected["gate"]["passed"], "variation did not pass Stage 5"
        adapted = {"passed_variation": n,
                   "variations": [dict(expected,
                                       recall={"recall": expected["recall"]})]}
    job["expected_validation"] = expected
    job["adapted_validation_report"] = adapted
    # Prove the adapted report summarises cleanly BEFORE any unlock
    # (run_holdout only summarises after the one holdout read).
    summary = holdout._summarize_validation_report(adapted)
    assert summary["n_trades"] == expected["n_trades"]
    print("[STAGE6] %s: %s params from spec+carried mode+frozen record; "
          "gate passed" % (job["strategy_id"], job["config_desc"]), flush=True)

    ledger = trial_ledger.load_ledger(ledger_path)
    family_id, found = trial_ledger.find_strategy(ledger, job["strategy_id"])
    assert found is not None, "not registered in ledger"
    assert not ledger["families"][family_id]["holdout_used"], "holdout already used"
    job["ledger"] = ledger
    job["family_id"] = family_id
    job["trials_before"] = trial_ledger.get_trial_count(
        ledger, strategy_id=job["strategy_id"])

    manifest = data_split.read_manifest(manifest_path)
    state = data_split.holdout_state(manifest)
    assert state != data_split.HOLDOUT_USED, "manifest holdout already used"
    assert manifest["parts"]["holdout"]["start"] == "2024-03-31", manifest["parts"]
    assert manifest["parts"]["holdout"]["end"] == "2026-12-03", manifest["parts"]
    print("[STAGE6] %s: holdout state %s, window 2024-03-31..2026-12-03, "
          "trials %d" % (job["strategy_id"], state, job["trials_before"]),
          flush=True)

    # Sanity: reproduce passing validation exactly, before any unlock.
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=manifest_path)
    bars_df = validation.load_validation_bars(loader, job["symbol"])
    cls = getattr(strategy, job["class_name"])
    backtest_fn = make_backtest_fn(job["broker_leverage"])
    raw = backtest_fn(cls, copy.deepcopy(job["params"]), job["symbol"],
                      bars_df, TIMEFRAME)
    trades = validation._normalize_labelled_trades(raw)
    m = validation.compute_metrics(trades)
    print("[STAGE6-SANITY] %s validation %s (broker lev %.0f): n=%d "
          "exp=%.6f exp_R=%.6f PF=%.6f total=%.4f labels=%s "
          "(stage5 n=%d exp=%.6f exp_R=%.6f PF=%.6f total=%.4f labels=%s)"
          % (job["strategy_id"], job["passed_key"], job["broker_leverage"],
             m["n_trades"], m["expectancy"], m["expectancy_R"],
             m["profit_factor"], m["total_pnl"], m["label_counts"],
             expected["n_trades"], expected["expectancy"],
             expected["expectancy_R"], expected["profit_factor"],
             expected["total_pnl"], expected["label_counts"]), flush=True)
    assert m["n_trades"] == expected["n_trades"], "sanity n mismatch"
    assert abs(m["expectancy"] - expected["expectancy"]) < 0.001, "sanity exp mismatch"
    assert abs(m["profit_factor"] - expected["profit_factor"]) < 0.0005, "sanity PF mismatch"
    assert m["label_counts"] == expected["label_counts"], "sanity labels mismatch"
    print("[STAGE6-SANITY] %s PASS" % job["strategy_id"], flush=True)


def run_job(job):
    cls = getattr(strategy, job["class_name"])
    logs_dir = os.path.join(job["run_dir"], "stage6")
    os.makedirs(logs_dir, exist_ok=True)
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=job["manifest_path"])
    print("[STAGE6] %s: running %s once on holdout ..."
          % (job["strategy_id"], job["config_desc"]), flush=True)
    report = holdout.run_holdout(
        loader, job["symbol"], cls, copy.deepcopy(job["params"]),
        validation_report=job["adapted_validation_report"],
        backtest_fn=make_backtest_fn(job["broker_leverage"]),
        opportunity_fn=None,
        ledger=job["ledger"],
        strategy_id=job["strategy_id"],
        config_path=None,
        manifest_path=job["manifest_path"],
        timeframe=TIMEFRAME,
        starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS,
        leverage=job["broker_leverage"],
        logs_dir=logs_dir,
        file_prefix=job["file_prefix"])
    assert report["params_unchanged"] is True
    report["config_desc"] = job["config_desc"]
    report["per_year"] = per_year_breakdown(report["result"]["labelled_trades"])
    report["labelled_trades_file"] = os.path.join(
        logs_dir, "single_run_%s_labeled_trade_log.csv" % job["file_prefix"])
    report["broker"] = {"starting_balance": STARTING_BALANCE,
                        "friction_bps_per_side": FRICTION_BPS,
                        "leverage": job["broker_leverage"]}

    r = report["result"]
    v = job["expected_validation"]
    trial_ledger.add_stage_entry(
        job["ledger"], job["strategy_id"], 6,
        ("Stage 6 (%s, joint holdout ordered by Aman 2026-12-13): holdout "
         "run once on %s (%d bars %s to %s, %d closed trades, win rate %s, "
         "expectancy %s (%s R), profit factor %s, total PnL %s, max "
         "drawdown %s, labels %s); validation was n=%d, expectancy %s "
         "(%s R), PF %s. Comparison: %s. Trial count unchanged (%d). "
         "Holdout is now used and can never be read again for this "
         "family. Aman decides pass / fail; nothing archived."
         % (job["config_desc"], job["symbol"], report["bars"],
            report["bars_start"], report["bars_end"], r["n_trades"],
            holdout._fmt(r["win_rate"]), holdout._fmt(r["expectancy"]),
            holdout._fmt(r["expectancy_R"]), holdout._fmt(r["profit_factor"]),
            holdout._fmt(r["total_pnl"]), holdout._fmt(r["max_drawdown"]),
            r["label_counts"], v["n_trades"], holdout._fmt(v["expectancy"]),
            holdout._fmt(v["expectancy_R"]), holdout._fmt(v["profit_factor"]),
            report["comparison"]["summary"], job["trials_before"])))
    trial_ledger.save_ledger(job["ledger"], job["ledger_path"])

    report_json = os.path.join(logs_dir, "holdout_report.json")
    report_txt = os.path.join(logs_dir, "holdout_report.txt")
    holdout.write_report(report, report_json)
    extra = ["",
             "Configuration tested: %s" % job["config_desc"],
             "Broker: balance $%.0f, friction %.1f bps/side (1 bp round "
             "trip), broker leverage 1:%d (as Stage 5 actually ran; "
             "params leverage=10)"
             % (STARTING_BALANCE, FRICTION_BPS, int(job["broker_leverage"])),
             "Per-year breakdown (holdout, by exit year):"]
    for year in sorted(report["per_year"]):
        y = report["per_year"][year]
        extra.append("  %s: n=%d, win rate %s, total PnL %s, PF %s"
                     % (year, y["n_trades"], holdout._fmt(y["win_rate"]),
                        holdout._fmt(y["total_pnl"]),
                        holdout._fmt(y["profit_factor"])))
    extra.append("Trial count unchanged (%d). Holdout spent."
                 % job["trials_before"])
    with open(report_txt, "w", encoding="utf-8") as f:
        f.write(holdout.report_to_text(report) + "\n" + "\n".join(extra) + "\n")

    ledger_after = trial_ledger.load_ledger(job["ledger_path"])
    assert trial_ledger.get_trial_count(
        ledger_after, strategy_id=job["strategy_id"]) == job["trials_before"]
    assert ledger_after["families"][job["family_id"]]["holdout_used"] is True
    manifest_after = data_split.read_manifest(job["manifest_path"])
    assert manifest_after["holdout_state"] == "used"
    print("[STAGE6] %s DONE: n=%d win=%.4f exp=%.4f (%.4fR) PF=%.4f "
          "pnl=%.2f dd=%.2f labels=%s per_year=%s comparison=%s"
          % (job["strategy_id"], r["n_trades"], r["win_rate"], r["expectancy"],
             r["expectancy_R"], r["profit_factor"], r["total_pnl"],
             r["max_drawdown"], r["label_counts"], report["per_year"],
             report["comparison"]["summary"]), flush=True)
    return report


def main():
    cfg = json.load(open(CONFIG_PATH))
    sim = cfg.get("simulation_settings", {})
    assert float(sim.get("starting_balance")) == STARTING_BALANCE, sim
    assert abs(float(sim.get("friction_per_trade_percentage")) * 100
               - FRICTION_BPS) < 1e-9, sim
    print("[STAGE6] broker settings verified vs config: balance %.0f, "
          "friction %.1f bps/side (1 bp round trip); per-job broker "
          "leverage replicates Stage 5" % (STARTING_BALANCE, FRICTION_BPS),
          flush=True)

    for job in JOBS:
        prepare(job)
    print("[STAGE6] sanity checks passed; unlocking holdouts now.",
          flush=True)
    for job in JOBS:
        run_job(job)
    print("[STAGE6] ALL DONE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
