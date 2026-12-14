"""Stage 6 joint holdout driver — generic filename, standalone, single job.

Runs one frozen Stage 5-passing configuration exactly ONCE on the
locked holdout via holdout.run_holdout, jointly with Aman (his order
in chat). Before the holdout is touched, a sanity check reproduces
the Stage 5 passing validation result through the exact code path
the holdout will use; any mismatch aborts before unlock.

Broker settings replicate Stage 5 exactly: run_engine_backtest
direct, friction 0.5 bps/side (1 bp round trip), broker leverage 1
(params leverage=10 drives sizing), balance $100,000, asserted
against configs/config_backtest.json.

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
BROKER_LEVERAGE = 1.0       # as Stage 5 variation test actually ran
TIMEFRAME = "5m"
CONFIG_PATH = "configs/config_backtest.json"
JOB = {
    "strategy_id": "intraday-wick-absorption-effort-result-fade",
    "class_name": "Intraday_Wick_Absorption_Effort_Result_Fade",
    "symbol": "USOIL.cash",
    "config_desc": "variation V1 (tp_mult 1.0 -> 1.5, RR 1.5), chosen "
                   "after Aman ordered all three frozen variations "
                   "tested on validation 2026-12-14",
    "stage5_run_name": "VALIDATION_variation_1",
    "params": {"mechanism": 8, "atr_window": 14, "stretch_mult": 1.5,
               "sl_mult": 1.0, "tp_mult": 1.5, "time_exit_bars": 24,
               "entry_mode": 0, "risk_pct": 0.01, "bar_minutes": 5,
               "max_trades_daily": 2, "bars_per_day": 264,
               "point_val": 100.0, "lot_step": 0.01,
               "leverage": 10.0, "aux_mult": 1.0,
               "entry_start_utc": 420, "entry_end_utc": 1200},
    "run_dir": "runs/intraday-wick-absorption-effort-result-fade",
    "file_prefix": "WICK_HOLDOUT_variation_1",
}
# --------------------------------------------------------------------------


def backtest_fn(strategy_cls, p, symbol, bdf, timeframe):
    return validation.run_engine_backtest(
        strategy_cls, p, symbol, bdf, timeframe=timeframe,
        starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS, leverage=BROKER_LEVERAGE)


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


def main():
    job = JOB
    cfg = json.load(open(CONFIG_PATH))
    sim = cfg.get("simulation_settings", {})
    assert float(sim.get("starting_balance")) == STARTING_BALANCE, sim
    assert abs(float(sim.get("friction_per_trade_percentage")) * 100
               - FRICTION_BPS) < 1e-9, sim
    print("[STAGE6] broker settings verified vs config: balance %.0f, "
          "friction %.1f bps/side (1 bp round trip), broker leverage %.0f"
          % (STARTING_BALANCE, FRICTION_BPS, BROKER_LEVERAGE), flush=True)

    manifest_path = os.path.join(job["run_dir"], "state/split_manifest.json")
    ledger_path = os.path.join(job["run_dir"], "state/trial_ledger.json")
    val_path = os.path.join(job["run_dir"], "stage5/validation_report.json")

    val = json.load(open(val_path))
    assert val["idea"] == job["strategy_id"]
    assert val["chosen_symbol"] == job["symbol"]
    assert val["carried_entry_mode"] == job["params"]["entry_mode"]
    runs = [r for r in val["stage5"] if r["name"] == job["stage5_run_name"]]
    assert len(runs) == 1
    run = runs[0]
    assert run["passed"], "configuration did not pass Stage 5"
    # Slim stage5 params must match the full job params on every key.
    for k, v in run["params"].items():
        assert job["params"][k] == v, (k, job["params"][k], v)
    expected = dict(run["metrics"])
    adapted = {"passed_variation": 1,
               "variations": [dict(expected, run="variation_1",
                                   tested=True, recall=None)]}
    summary = holdout._summarize_validation_report(adapted)
    assert summary["n_trades"] == expected["n_trades"]
    print("[STAGE6] %s: %s; gate passed" % (job["strategy_id"],
                                            job["config_desc"]), flush=True)

    ledger = trial_ledger.load_ledger(ledger_path)
    family_id, found = trial_ledger.find_strategy(ledger, job["strategy_id"])
    assert found is not None, "not registered in ledger"
    assert not ledger["families"][family_id]["holdout_used"], "holdout already used"
    trials_before = trial_ledger.get_trial_count(
        ledger, strategy_id=job["strategy_id"])

    manifest = data_split.read_manifest(manifest_path)
    state = data_split.holdout_state(manifest)
    assert state != data_split.HOLDOUT_USED, "manifest holdout already used"
    assert manifest["parts"]["holdout"]["start"] == "2024-03-31"
    assert manifest["parts"]["holdout"]["end"] == "2026-12-03"
    print("[STAGE6] holdout state %s, window 2024-03-31..2026-12-03, "
          "trials %d" % (state, trials_before), flush=True)

    # Sanity: reproduce V1 validation exactly, before any unlock.
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=manifest_path)
    bars_df = validation.load_validation_bars(loader, job["symbol"])
    cls = getattr(strategy, job["class_name"])
    raw = backtest_fn(cls, copy.deepcopy(job["params"]), job["symbol"],
                      bars_df, TIMEFRAME)
    trades = validation._normalize_labelled_trades(raw)
    m = validation.compute_metrics(trades)
    print("[STAGE6-SANITY] validation V1: n=%d exp=%.6f exp_R=%.6f "
          "PF=%.6f total=%.4f labels=%s (stage5 n=%d exp=%.6f "
          "exp_R=%.6f PF=%.6f total=%.4f labels=%s)"
          % (m["n_trades"], m["expectancy"], m["expectancy_R"],
             m["profit_factor"], m["total_pnl"], m["label_counts"],
             expected["n_trades"], expected["expectancy"],
             expected["expectancy_R"], expected["profit_factor"],
             expected["total_pnl"], expected["label_counts"]), flush=True)
    assert m["n_trades"] == expected["n_trades"], "sanity n mismatch"
    assert abs(m["expectancy"] - expected["expectancy"]) < 0.001
    assert abs(m["expectancy_R"] - expected["expectancy_R"]) < 0.001
    assert abs(m["profit_factor"] - expected["profit_factor"]) < 0.0005
    assert m["label_counts"] == expected["label_counts"]
    print("[STAGE6-SANITY] PASS; unlocking holdout now.", flush=True)

    logs_dir = os.path.join(job["run_dir"], "stage6")
    os.makedirs(logs_dir, exist_ok=True)
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=manifest_path)
    report = holdout.run_holdout(
        loader, job["symbol"], cls, copy.deepcopy(job["params"]),
        validation_report=adapted,
        backtest_fn=backtest_fn,
        opportunity_fn=None,
        ledger=ledger,
        strategy_id=job["strategy_id"],
        config_path=None,
        manifest_path=manifest_path,
        timeframe=TIMEFRAME,
        starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS,
        leverage=BROKER_LEVERAGE,
        logs_dir=logs_dir,
        file_prefix=job["file_prefix"])
    assert report["params_unchanged"] is True
    report["config_desc"] = job["config_desc"]
    report["per_year"] = per_year_breakdown(report["result"]["labelled_trades"])
    report["broker"] = {"starting_balance": STARTING_BALANCE,
                        "friction_bps_per_side": FRICTION_BPS,
                        "leverage": BROKER_LEVERAGE}

    r = report["result"]
    trial_ledger.add_stage_entry(
        ledger, job["strategy_id"], 6,
        ("Stage 6 (%s, joint holdout ordered by Aman 2026-12-14 "
         "14:34 PKT): holdout run once on %s (%d bars %s to %s, %d "
         "closed trades, win rate %s, expectancy %s (%s R), profit "
         "factor %s, total PnL %s, max drawdown %s, labels %s); V1 "
         "validation was n=%d, expectancy %s (%s R), PF %s. "
         "Comparison: %s. Trial count unchanged (%d). Holdout is "
         "now used and can never be read again for this family. "
         "Aman decides pass / fail; nothing archived."
         % (job["config_desc"], job["symbol"], report["bars"],
            report["bars_start"], report["bars_end"], r["n_trades"],
            holdout._fmt(r["win_rate"]), holdout._fmt(r["expectancy"]),
            holdout._fmt(r["expectancy_R"]), holdout._fmt(r["profit_factor"]),
            holdout._fmt(r["total_pnl"]), holdout._fmt(r["max_drawdown"]),
            r["label_counts"], expected["n_trades"],
            holdout._fmt(expected["expectancy"]),
            holdout._fmt(expected["expectancy_R"]),
            holdout._fmt(expected["profit_factor"]),
            report["comparison"]["summary"], trials_before)))
    trial_ledger.save_ledger(ledger, ledger_path)

    report_json = os.path.join(logs_dir, "holdout_report.json")
    report_txt = os.path.join(logs_dir, "holdout_report.txt")
    holdout.write_report(report, report_json)
    extra = ["",
             "Configuration tested: %s" % job["config_desc"],
             "Broker: balance $%.0f, friction %.1f bps/side (1 bp round "
             "trip), broker leverage 1:%d (as Stage 5 actually ran; "
             "params leverage=10)"
             % (STARTING_BALANCE, FRICTION_BPS, int(BROKER_LEVERAGE)),
             "Per-year breakdown (holdout, by exit year):"]
    for year in sorted(report["per_year"]):
        y = report["per_year"][year]
        extra.append("  %s: n=%d, win rate %s, total PnL %s, PF %s"
                     % (year, y["n_trades"], holdout._fmt(y["win_rate"]),
                        holdout._fmt(y["total_pnl"]),
                        holdout._fmt(y["profit_factor"])))
    extra.append("Trial count unchanged (%d). Holdout spent." % trials_before)
    with open(report_txt, "w", encoding="utf-8") as f:
        f.write(holdout.report_to_text(report) + "\n" + "\n".join(extra) + "\n")

    ledger_after = trial_ledger.load_ledger(ledger_path)
    assert trial_ledger.get_trial_count(
        ledger_after, strategy_id=job["strategy_id"]) == trials_before
    assert ledger_after["families"][family_id]["holdout_used"] is True
    manifest_after = data_split.read_manifest(manifest_path)
    assert manifest_after["holdout_state"] == "used"
    # Result sanity: labels sum, expectancy x n = PnL.
    assert sum(r["label_counts"].values()) == r["n_trades"]
    assert abs(r["expectancy"] * r["n_trades"] - r["total_pnl"]) < 0.01
    print("[STAGE6] DONE: n=%d win=%.4f exp=%.4f (%.4fR) PF=%.4f "
          "pnl=%.2f dd=%.2f labels=%s per_year=%s comparison=%s"
          % (r["n_trades"], r["win_rate"], r["expectancy"],
             r["expectancy_R"], r["profit_factor"], r["total_pnl"],
             r["max_drawdown"], r["label_counts"], report["per_year"],
             report["comparison"]["summary"]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
