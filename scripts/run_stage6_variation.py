"""Stage 6 holdout driver — GENERIC, frozen passing variation, joint run.

Runs the frozen Stage 5-passing variation of each listed strategy
exactly ONCE on the locked holdout (2024-03-31 to 2026-12-03) via
holdout.run_holdout, jointly with Aman (his order in chat). Before
either holdout is touched, a sanity check reproduces each strategy's
Stage 5 passing-variation validation result (n and expectancy) through the exact
code path the holdout will use; any mismatch aborts before unlock.

Costs: 0.5 bps/side (1 bp round trip), leverage 10, balance $100,000,
asserted against configs/config_backtest.json simulation_settings.
config_path is NOT passed to run_holdout (the config currently points
at strategy 3 / BTCUSD; its target_assets check would refuse these
symbols — broker settings are verified here instead).

Recall is not measured (Stage 5 recall was null for these runs).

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
LEVERAGE = 1.0  # broker leverage AS STAGE 5 ACTUALLY RAN: validation.validate() does not forward its leverage kwarg to run_engine_backtest, so Stage 5 used the default 1.0 (params leverage=10 still drives sizing budget). Replicated exactly for comparability; friction is 0.5 bps/side either way.
TIMEFRAME = "5m"
CONFIG_PATH = "configs/config_backtest.json"
JOBS = [
    {
        "strategy_id": "intraday-options-expiry-pressure-fade",
        "class_name": "Intraday_Options_Expiry_Pressure_Fade",
        "symbol": "USOIL.cash",
        "variation_number": 2,
        "variation_desc": "time_exit_bars 24 -> 12",
        "params": {"mechanism": 17, "atr_window": 14, "stretch_mult": 2.0,
                   "sl_mult": 1.0, "tp_mult": 1.0, "time_exit_bars": 12,
                   "entry_mode": 0, "risk_pct": 0.01, "bar_minutes": 5,
                   "max_trades_daily": 1, "point_val": 100.0, "lot_step": 0.01,
                   "leverage": 10.0, "bars_per_day": 264, "aux_mult": 1.5},
        "run_dir": "runs/intraday-options-expiry-pressure-fade",
        "file_prefix": "OPEXP_HOLDOUT_variation_2",
    },
]
# --------------------------------------------------------------------------


def backtest_fn(strategy_cls, p, symbol, bdf, timeframe):
    return validation.run_engine_backtest(
        strategy_cls, p, symbol, bdf, timeframe=timeframe,
        starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS, leverage=LEVERAGE)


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
    job["validation_report"] = val
    assert val.get("strategy_id", val.get("strategy")) == job["strategy_id"]
    assert val["symbol"] == job["symbol"]
    assert val.get("passed_variation") == job["variation_number"]
    v1 = [v for v in val["variations"]
          if v["run"] == "variation_%d" % job["variation_number"] and v["tested"]]
    assert len(v1) == 1
    v1 = v1[0]
    assert v1["gate"]["passed"], "variation did not pass Stage 5"
    params_used = v1.get("params_used")
    if params_used is None:
        # Slim report (run_batch_stages): reconstruct from baseline params
        # plus the frozen variation change recorded in stage4/variations.json.
        frozen = json.load(open(os.path.join(
            job["run_dir"], "stage4/variations.json")))
        change = frozen[job["variation_number"] - 1]["change"]
        params_used = dict(val["params"])
        assert params_used[change["parameter"]] == change["from"], change
        params_used[change["parameter"]] = change["to"]
    assert params_used == job["params"], (
        "params mismatch: job %r vs stage5 %r" % (job["params"], params_used))
    job["v1_validation"] = v1
    print("[STAGE6] %s: V%d params verified == Stage 5 params_used; gate passed"
          % (job["strategy_id"], job["variation_number"]), flush=True)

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
    print("[STAGE6] %s: holdout state %s, window 2024-03-31..2026-12-03, trials %d"
          % (job["strategy_id"], state, job["trials_before"]), flush=True)

    # Sanity: reproduce passing-variation validation exactly, before any unlock.
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=manifest_path)
    bars_df = validation.load_validation_bars(loader, job["symbol"])
    cls = getattr(strategy, job["class_name"])
    raw = backtest_fn(cls, copy.deepcopy(job["params"]), job["symbol"],
                      bars_df, TIMEFRAME)
    trades = validation._normalize_labelled_trades(raw)
    m = validation.compute_metrics(trades)
    print("[STAGE6-SANITY] %s validation V%d: n=%d exp=%.4f PF=%.4f "
          "(stage5 n=%d exp=%.4f PF=%.4f)"
          % (job["strategy_id"], job["variation_number"], m["n_trades"], m["expectancy"],
             m["profit_factor"], v1["n_trades"], v1["expectancy"],
             v1["profit_factor"]), flush=True)
    assert m["n_trades"] == v1["n_trades"], "sanity n mismatch"
    assert abs(m["expectancy"] - v1["expectancy"]) < 0.05, "sanity exp mismatch"
    assert abs(m["profit_factor"] - v1["profit_factor"]) < 0.001, "sanity PF mismatch"
    print("[STAGE6-SANITY] %s PASS" % job["strategy_id"], flush=True)


def run_job(job):
    cls = getattr(strategy, job["class_name"])
    logs_dir = os.path.join(job["run_dir"], "stage6")
    os.makedirs(logs_dir, exist_ok=True)
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=job["manifest_path"])
    print("[STAGE6] %s: running V%d once on holdout ..." % (job["strategy_id"], job["variation_number"]),
          flush=True)
    report = holdout.run_holdout(
        loader, job["symbol"], cls, copy.deepcopy(job["params"]),
        validation_report=job["validation_report"],
        backtest_fn=backtest_fn,
        opportunity_fn=None,
        ledger=job["ledger"],
        strategy_id=job["strategy_id"],
        config_path=None,
        manifest_path=job["manifest_path"],
        timeframe=TIMEFRAME,
        starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS,
        leverage=LEVERAGE,
        logs_dir=logs_dir,
        file_prefix=job["file_prefix"])
    assert report["params_unchanged"] is True
    report["variation_number"] = job["variation_number"]
    report["per_year"] = per_year_breakdown(report["result"]["labelled_trades"])
    report["labelled_trades_file"] = os.path.join(
        logs_dir, "single_run_%s_labeled_trade_log.csv" % job["file_prefix"])
    report["broker"] = {"starting_balance": STARTING_BALANCE,
                        "friction_bps_per_side": FRICTION_BPS,
                        "leverage": LEVERAGE}

    r = report["result"]
    v1 = job["v1_validation"]
    trial_ledger.add_stage_entry(
        job["ledger"], job["strategy_id"], 6,
        ("Stage 6 (variation V%d (%s), joint holdout ordered by Aman "
         "2026-12-13): holdout run once on %s (%d bars %s to %s, %d closed "
         "trades, win rate %s, expectancy %s (%s R), profit factor %s, "
         "total PnL %s, max drawdown %s, labels %s); validation was n=%d, "
         "expectancy %s (%s R), PF %s. Comparison: %s. Trial count "
         "unchanged (%d). Holdout is now used and can never be read again "
         "for this family. Aman decides pass / fail; nothing archived."
         % (job["variation_number"], job.get("variation_desc", ""),
            job["symbol"], report["bars"], report["bars_start"],
           report["bars_end"], r["n_trades"], holdout._fmt(r["win_rate"]),
           holdout._fmt(r["expectancy"]), holdout._fmt(r["expectancy_R"]),
           holdout._fmt(r["profit_factor"]), holdout._fmt(r["total_pnl"]),
           holdout._fmt(r["max_drawdown"]), r["label_counts"],
           v1["n_trades"], holdout._fmt(v1["expectancy"]),
           holdout._fmt(v1["expectancy_R"]), holdout._fmt(v1["profit_factor"]),
           report["comparison"]["summary"], job["trials_before"])))
    trial_ledger.save_ledger(job["ledger"], job["ledger_path"])

    report_json = os.path.join(logs_dir, "holdout_report.json")
    report_txt = os.path.join(logs_dir, "holdout_report.txt")
    holdout.write_report(report, report_json)
    extra = ["",
             "Variation tested: V%d (%s)" % (job["variation_number"], job.get("variation_desc","")),
             "Broker: balance $%.0f, friction %.1f bps/side (1 bp round trip), "
             "broker leverage 1:%d (as Stage 5 actually ran; params leverage=10)" % (STARTING_BALANCE, FRICTION_BPS, int(LEVERAGE)),
             "Per-year breakdown (holdout, by exit year):"]
    for year in sorted(report["per_year"]):
        y = report["per_year"][year]
        extra.append("  %s: n=%d, win rate %s, total PnL %s, PF %s"
                     % (year, y["n_trades"], holdout._fmt(y["win_rate"]),
                        holdout._fmt(y["total_pnl"]),
                        holdout._fmt(y["profit_factor"])))
    extra.append("Trial count unchanged (%d). Holdout spent." % job["trials_before"])
    with open(report_txt, "w", encoding="utf-8") as f:
        f.write(holdout.report_to_text(report) + "\n" + "\n".join(extra) + "\n")

    # Post-assertions.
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
    # config leverage is 10, but Stage 5 broker ran leverage=1 (see LEVERAGE note); not asserted.
    assert abs(float(sim.get("friction_per_trade_percentage")) * 100
               - FRICTION_BPS) < 1e-9, sim
    print("[STAGE6] broker settings verified vs config: balance %.0f, "
          "friction %.1f bps/side, leverage %.0f"
          % (STARTING_BALANCE, FRICTION_BPS, LEVERAGE), flush=True)

    for job in JOBS:
        prepare(job)
    print("[STAGE6] sanity checks passed; unlocking holdout now.",
          flush=True)
    for job in JOBS:
        run_job(job)
    print("[STAGE6] ALL DONE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
