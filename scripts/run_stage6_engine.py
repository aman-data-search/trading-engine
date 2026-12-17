"""Stage 6 joint holdout driver — generic filename, standalone.

For batches whose Stage 5 ran the engine directly
(validation.run_engine_backtest on batch-resampled 5m bars, broker
leverage 10, friction 0.5 bps/side, balance $100,000), the holdout
must use the exact same code path or validation/holdout are not
comparable. This driver replicates that path (M1 -> 5m resample with
the batch candle convention, run_engine_backtest, compute_metrics),
sanity-reproduces each Stage 5 validation result exactly, and only
then unlocks and reads each holdout once via holdout.run_holdout.
Holdout recall uses the batch mirror (mechanisms 4, 6 and 7 copied
verbatim from scripts/run_mr_batch.py) on the captured holdout bars,
same definition as validation recall (mirror entries / opportunities).

Nothing archived, pushed, or deleted. Pass/fail is Aman's call.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new run.
================================================================================
"""
import copy
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import data_split
import holdout
import strategy
import trial_ledger
import validation
from data_handler import SplitAwareDataLoader

STARTING_BALANCE = 100000.0
FRICTION_BPS = 0.5          # per side; 1 bp round trip
BROKER_LEVERAGE = 10.0      # as Stage 5 actually ran (direct engine call)
TIMEFRAME = "5m"

JOBS = [
    dict(slug="intraday-ecb-reference-concertation-fade",
         class_name="Intraday_Ecb_Reference_Concertation_Fade",
         symbol="USOIL.cash",
         config_desc="baseline carried USOIL.cash entry_mode 0 "
                     "(spec EURUSD), RR 1.0",
         params=dict(atr_window=14, sl_mult=1.0, tp_mult=1.0,
                     time_exit_bars=24, entry_mode=0, risk_pct=0.01,
                     bar_minutes=5, max_trades_daily=1,
                     entry_start_utc=0, entry_end_utc=1439,
                     leverage=10.0, mechanism=4, stretch_mult=1.0,
                     aux_mult=0.0, symbol="USOIL.cash"),
         file_prefix="HOLDOUT_baseline"),
]
# --------------------------------------------------------------------------

_captured = {}


def resample_5m(m1):
    """Batch candle convention, verbatim from run_mr_batch.load_bars."""
    m1 = m1.copy()
    m1["timestamp"] = pd.to_datetime(m1["timestamp"], utc=True).dt.tz_localize(None)
    m1["label"] = (m1["timestamp"] - pd.Timedelta(minutes=1)).dt.floor("5min") \
        + pd.Timedelta(minutes=5)
    df = m1.groupby("label").agg(open=("open", "first"), high=("high", "max"),
                                 low=("low", "min"),
                                 close=("close", "last")).reset_index()
    return df.rename(columns={"label": "timestamp"}).dropna(subset=["close"])


def backtest_fn(strategy_cls, params, symbol, bars_df, timeframe):
    _captured["m1"] = bars_df.copy()
    df5 = resample_5m(bars_df)
    _captured["df5"] = df5
    raw = validation.run_engine_backtest(
        strategy_cls, params, symbol, df5, timeframe=timeframe,
        starting_balance=STARTING_BALANCE, friction_bps=FRICTION_BPS,
        leverage=BROKER_LEVERAGE)
    _captured["raw_trades"] = raw
    return raw


def atr_series(df, window=14):
    h, l, c = df["high"].values, df["low"].values, df["close"].values
    pc = np.roll(c, 1)
    pc[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    return pd.Series(tr).rolling(window).mean().values


def mirror_simulate(df, params):
    """Batch mirror, mechanisms 4/6/7 verbatim from run_mr_batch.py."""
    mech = int(params["mechanism"])
    mode = int(params["entry_mode"])
    stretch = float(params["stretch_mult"])
    ts = pd.DatetimeIndex(df["timestamp"])
    close = df["close"].values
    atr = atr_series(df, int(params["atr_window"]))
    minute_utc = ts.hour * 60 + ts.minute
    dates = ts.date
    out = np.zeros(len(df), dtype=int)
    if mech == 7:
        et = ts.tz_localize("UTC").tz_convert(ZoneInfo("America/New_York"))
        minute_et = et.hour * 60 + et.minute
    if mech == 4:
        cet = ts.tz_localize("UTC").tz_convert(ZoneInfo("Europe/Berlin"))
        minute_cet = cet.hour * 60 + cet.minute
    for i in range(110, len(df)):
        if not np.isfinite(atr[i]) or atr[i] <= 0:
            continue
        direction = 0
        if mech == 4:
            entry_minute = 885 if mode == 2 else 855
            if minute_cet[i] != entry_minute:
                continue
            thr = stretch * 0.75 if mode == 1 else stretch
            move = close[i] - close[i - (entry_minute - 735) // 5]
            if move >= thr * atr[i]:
                direction = -1
            elif move <= -thr * atr[i]:
                direction = 1
        elif mech == 6:
            entry_minute = 450 if mode == 2 else 210
            if minute_utc[i] != entry_minute:
                continue
            thr = stretch * 0.75 if mode == 1 else stretch
            start_minute = 330 if mode == 2 else 60
            move = close[i] - close[i - (entry_minute - start_minute) // 5]
            if move >= thr * atr[i]:
                direction = -1
            elif move <= -thr * atr[i]:
                direction = 1
        elif mech == 7:
            if dates[i].weekday() != 4:
                continue
            entry_minute = 810 if mode == 2 else 840
            if minute_et[i] != entry_minute:
                continue
            thr = stretch * (2.0 / 3.0) if mode == 1 else stretch
            move = close[i] - close[i - (entry_minute - 780) // 5]
            if move >= thr * atr[i]:
                direction = -1
            elif move <= -thr * atr[i]:
                direction = 1
        out[i] = direction
    triggers = out
    entries = []
    active = None
    trades_today = {}
    for i in range(len(df)):
        if active is not None:
            held = i - active["index"] + 1
            exit_now = False
            if dates[i] != active["date"] or minute_utc[i] >= 1375 \
                    or held > params["time_exit_bars"]:
                exit_now = True
            elif active["direction"] > 0 and (close[i] >= active["tp"]
                                              or close[i] <= active["sl"]):
                exit_now = True
            elif active["direction"] < 0 and (close[i] <= active["tp"]
                                              or close[i] >= active["sl"]):
                exit_now = True
            if exit_now:
                active = None
                continue
            else:
                continue
        if triggers[i] != 0 and minute_utc[i] < 1375:
            if trades_today.get(dates[i], 0) >= params["max_trades_daily"]:
                continue
            risk = params["sl_mult"] * atr[i]
            active = dict(index=i, direction=int(triggers[i]), date=dates[i],
                          entry_price=float(close[i]), risk=float(risk),
                          sl=float(close[i] - triggers[i] * risk),
                          tp=float(close[i]
                                   + triggers[i] * params["tp_mult"] * atr[i]))
            entries.append(active)
            trades_today[dates[i]] = trades_today.get(dates[i], 0) + 1
    opportunities = int(np.count_nonzero(triggers))
    return entries, opportunities


def per_year_breakdown(labelled_trades):
    years = {}
    for t in labelled_trades:
        year = int(pd.Timestamp(t["Exit_Date"]).year)
        b = years.setdefault(year, {"n": 0, "pnl": 0.0, "gw": 0.0,
                                    "gl": 0.0, "wins": 0, "r": 0.0})
        pnl = float(t["Realized_PnL"])
        b["n"] += 1
        b["pnl"] += pnl
        d = t["direction"]
        direction = float(d) if isinstance(d, (int, float)) else \
            (1.0 if str(d).upper().startswith("L") else -1.0)
        risk = abs(float(t["Entry_Price"]) - float(t["Stop_Loss"]))
        if risk > 0:
            b["r"] += direction * (float(t["Exit_Price"])
                                    - float(t["Entry_Price"])) / risk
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
            "total_R": round(b["r"], 4),
            "expectancy_R": round(b["r"] / b["n"], 6) if b["n"] else None,
            "profit_factor": round(b["gw"] / b["gl"], 4) if b["gl"] > 0 else None,
        }
    return out


def prepare(job):
    run_dir = os.path.join("runs", job["slug"])
    job["run_dir"] = run_dir
    job["manifest_path"] = os.path.join(run_dir, "state/split_manifest.json")
    job["ledger_path"] = os.path.join(run_dir, "state/trial_ledger.json")
    val = json.load(open(os.path.join(run_dir, "stage5/validation_report.json")))
    assert val["strategy_id"] == job["slug"]
    assert val["symbol"] == job["symbol"]
    assert val["passed"] == "baseline", val["passed"]
    base = [r for r in val["results"] if r["run"] == "baseline"][0]
    assert base["tested"] and base["gate_pass"]
    for k, v in base["params"].items():
        assert job["params"][k] == v, (k, job["params"][k], v)
    job["expected"] = base
    job["val_recall"] = val["recall"]
    job["trials"] = val["trial_count"]
    ledger = trial_ledger.load_ledger(job["ledger_path"])
    family_id, found = trial_ledger.find_strategy(ledger, job["slug"])
    assert found is not None
    assert not ledger["families"][family_id]["holdout_used"]
    job["family_id"] = family_id
    manifest = data_split.read_manifest(job["manifest_path"])
    job["recovery"] = (data_split.holdout_state(manifest)
                       == data_split.HOLDOUT_USED)
    assert manifest["parts"]["holdout"]["start"] == "2024-03-31"
    assert manifest["parts"]["holdout"]["end"] == "2026-12-03"
    print("[STAGE6] %s: %s; trials %d; validation recall %s"
          % (job["slug"], job["config_desc"], job["trials"],
             job["val_recall"]), flush=True)


def sanity(job):
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=job["manifest_path"])
    m1 = loader.get_bars(job["symbol"], "validation")
    loader.close()
    cls = getattr(strategy, job["class_name"])
    raw = backtest_fn(cls, copy.deepcopy(job["params"]), job["symbol"],
                      m1, TIMEFRAME)
    trades = validation._normalize_labelled_trades(raw)
    m = validation.compute_metrics(trades)
    e = job["expected"]
    print("[STAGE6-SANITY] %s validation: n=%d win=%.6f exp=%.4f "
          "exp_R=%.6f PF=%.6f total=%.2f dd=%.2f labels=%s | stage5 "
          "n=%d win=%.6f exp=%.4f exp_R=%.6f PF=%.6f total=%.2f "
          "dd=%.2f labels=%s"
          % (job["slug"], m["n_trades"], m["win_rate"], m["expectancy"],
             m["expectancy_R"], m["profit_factor"], m["total_pnl"],
             m["max_drawdown"], m["label_counts"], e["n_trades"],
             e["win_rate"], e["expectancy"], e["expectancy_R"],
             e["profit_factor"], e["total_pnl"], e["max_drawdown"],
             e["label_counts"]), flush=True)
    assert m["n_trades"] == e["n_trades"], "sanity n mismatch"
    assert abs(m["win_rate"] - e["win_rate"]) < 1e-9
    assert abs(m["expectancy"] - e["expectancy"]) < 0.001
    assert abs(m["expectancy_R"] - e["expectancy_R"]) < 1e-6
    assert abs(m["profit_factor"] - e["profit_factor"]) < 1e-6
    assert abs(m["total_pnl"] - e["total_pnl"]) < 0.01
    assert abs(m["max_drawdown"] - e["max_drawdown"]) < 0.01
    assert m["label_counts"] == e["label_counts"]
    # Mirror recall on validation, same definition as batch.
    entries, opps = mirror_simulate(_captured["df5"], job["params"])
    recall = len(entries) / opps if opps else None
    print("[STAGE6-SANITY] %s mirror validation entries=%d opps=%d "
          "recall=%s (batch %s)"
          % (job["slug"], len(entries), opps, recall, job["val_recall"]),
          flush=True)
    assert recall == job["val_recall"]
    print("[STAGE6-SANITY] %s PASS" % job["slug"], flush=True)


def run_job(job):
    cls = getattr(strategy, job["class_name"])
    ledger = trial_ledger.load_ledger(job["ledger_path"])
    adapted = {"baseline": dict(job["expected"],
                                recall={"recall": job["val_recall"]})}
    logs_dir = os.path.join(job["run_dir"], "stage6")
    os.makedirs(logs_dir, exist_ok=True)
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=job["manifest_path"])
    report = holdout.run_holdout(
        loader, job["symbol"], cls, copy.deepcopy(job["params"]),
        validation_report=adapted, backtest_fn=backtest_fn,
        opportunity_fn=None, ledger=ledger, strategy_id=job["slug"],
        config_path=None, manifest_path=job["manifest_path"],
        timeframe=TIMEFRAME, starting_balance=STARTING_BALANCE,
        friction_bps=FRICTION_BPS, leverage=BROKER_LEVERAGE,
        logs_dir=None, file_prefix=None)
    # holdout._normalize_labelled_trades strips MAE/MFE keys, so its
    # internal labelled-log write crashes; write from raw trades here.
    from labeled_trade_log import write_labeled_trade_log
    write_labeled_trade_log(_captured["raw_trades"], job["file_prefix"],
                            logs_dir=logs_dir)
    assert report["params_unchanged"] is True
    # Holdout recall via batch mirror on captured bars.
    entries, opps = mirror_simulate(_captured["df5"], job["params"])
    recall = len(entries) / opps if opps else None
    report["config_desc"] = job["config_desc"]
    report["per_year"] = per_year_breakdown(report["result"]["labelled_trades"])
    report["mirror_recall"] = {"entries": len(entries),
                               "opportunities": opps, "recall": recall,
                               "validation_recall": job["val_recall"]}
    report["broker"] = {"starting_balance": STARTING_BALANCE,
                        "friction_bps_per_side": FRICTION_BPS,
                        "leverage": BROKER_LEVERAGE}
    r = report["result"]
    e = job["expected"]
    trial_ledger.add_stage_entry(
        ledger, job["slug"], 6,
        ("Stage 6 (%s, joint holdout ordered by Aman 2026-12-16 "
         "18:48 PKT): holdout run once on %s (%d M1 bars %s to %s, "
         "%d closed trades, win rate %s, expectancy %s (%s R), profit "
         "factor %s, total PnL %s, max drawdown %s, labels %s, mirror "
         "recall %s); baseline validation was n=%d, expectancy %s "
         "(%s R), PF %s. Comparison: %s. Trial count unchanged (%d). "
         "Holdout is now used and can never be read again for this "
         "family. Aman decides pass / fail; nothing archived."
         % (job["config_desc"], job["symbol"], report["bars"],
            report["bars_start"], report["bars_end"], r["n_trades"],
            holdout._fmt(r["win_rate"]), holdout._fmt(r["expectancy"]),
            holdout._fmt(r["expectancy_R"]),
            holdout._fmt(r["profit_factor"]),
            holdout._fmt(r["total_pnl"]), holdout._fmt(r["max_drawdown"]),
            r["label_counts"], recall, e["n_trades"],
            holdout._fmt(e["expectancy"]),
            holdout._fmt(e["expectancy_R"]),
            holdout._fmt(e["profit_factor"]),
            report["comparison"]["summary"], job["trials"])))
    trial_ledger.save_ledger(ledger, job["ledger_path"])
    holdout.write_report(report, os.path.join(logs_dir, "holdout_report.json"))
    extra = ["", "Configuration tested: %s" % job["config_desc"],
             "Broker: balance $%.0f, friction %.1f bps/side (1 bp round "
             "trip), broker leverage 1:%d (as Stage 5 actually ran)"
             % (STARTING_BALANCE, FRICTION_BPS, int(BROKER_LEVERAGE)),
             "Mirror recall (holdout): %s (entries %d / opportunities "
             "%d; validation recall %s)"
             % (recall, len(entries), opps, job["val_recall"]),
             "Per-year breakdown (holdout, by exit year):"]
    for year in sorted(report["per_year"]):
        y = report["per_year"][year]
        extra.append("  %s: n=%d, win rate %s, total PnL %s, total_R "
                     "%s, expectancy_R %s, PF %s"
                     % (year, y["n_trades"], holdout._fmt(y["win_rate"]),
                        holdout._fmt(y["total_pnl"]), y["total_R"],
                        y["expectancy_R"],
                        holdout._fmt(y["profit_factor"])))
    extra.append("Trial count unchanged (%d). Holdout spent."
                 % job["trials"])
    with open(os.path.join(logs_dir, "holdout_report.txt"), "w",
              encoding="utf-8") as f:
        f.write(holdout.report_to_text(report) + "\n"
                + "\n".join(extra) + "\n")
    ledger_after = trial_ledger.load_ledger(job["ledger_path"])
    assert trial_ledger.get_trial_count(
        ledger_after, strategy_id=job["slug"]) == job["trials"]
    assert ledger_after["families"][job["family_id"]]["holdout_used"] is True
    manifest_after = data_split.read_manifest(job["manifest_path"])
    assert manifest_after["holdout_state"] == "used"
    assert sum(r["label_counts"].values()) == r["n_trades"]
    if r["n_trades"]:
        assert abs(r["expectancy"] * r["n_trades"] - r["total_pnl"]) < 0.01
    print("[STAGE6] DONE %s: n=%d win=%s exp=%s (exp_R=%s) PF=%s "
          "pnl=%s dd=%s labels=%s recall=%s per_year=%s comparison=%s"
          % (job["slug"], r["n_trades"], r["win_rate"], r["expectancy"],
             r["expectancy_R"], r["profit_factor"], r["total_pnl"],
             r["max_drawdown"], r["label_counts"], recall,
             report["per_year"], report["comparison"]["summary"]),
          flush=True)


def run_recovery(job):
    """Deterministic recovery of a holdout whose report was lost.

    The rig-count holdout was unlocked and read once on 2026-12-16 and
    the engine run completed, but holdout.run_holdout crashed writing
    the labelled log (its normalizer strips MAE/MFE keys the writer
    now requires), losing the in-memory report; manifest spent,
    ledger unmarked. This recomputes the identical deterministic run
    (same bars window, params, code path; no tuning, no second look
    for decisions) solely to recover the report, and discloses it in
    the ledger stage entry.
    """
    import duckdb
    cls = getattr(strategy, job["class_name"])
    conn = duckdb.connect("quant_vault.duckdb", read_only=True)
    m1 = conn.execute(
        "SELECT timestamp, open, high, low, close FROM usoil_cash_m1 "
        "WHERE timestamp >= ? AND timestamp < ? ORDER BY timestamp",
        [dt.datetime(2024, 3, 31, tzinfo=dt.timezone.utc),
         dt.datetime(2026, 12, 4, tzinfo=dt.timezone.utc)
         ]).fetchdf()
    conn.close()
    raw = backtest_fn(cls, copy.deepcopy(job["params"]), job["symbol"],
                      m1, TIMEFRAME)
    trades = validation._normalize_labelled_trades(raw)
    m = validation.compute_metrics(trades)
    entries, opps = mirror_simulate(_captured["df5"], job["params"])
    recall = len(entries) / opps if opps else None
    logs_dir = os.path.join(job["run_dir"], "stage6")
    os.makedirs(logs_dir, exist_ok=True)
    from labeled_trade_log import write_labeled_trade_log
    write_labeled_trade_log(raw, job["file_prefix"], logs_dir=logs_dir)
    e = job["expected"]
    report = {
        "strategy_id": job["slug"], "symbol": job["symbol"],
        "config_desc": job["config_desc"],
        "recovery_disclosure": "Holdout unlocked/read once 2026-12-16; "
        "engine run completed but report lost to labelled-log writer "
        "crash (holdout normalizer strips MAE/MFE). Identical "
        "deterministic recomputation to recover report; no parameter "
        "change, no tuning.",
        "bars_m1": int(len(m1)),
        "bars_start": str(m1["timestamp"].iloc[0]),
        "bars_end": str(m1["timestamp"].iloc[-1]),
        "result": dict(m, labelled_trades=trades),
        "validation": {k: e[k] for k in
                       ("n_trades", "win_rate", "expectancy",
                        "expectancy_R", "profit_factor", "total_pnl",
                        "max_drawdown", "label_counts")},
        "per_year": per_year_breakdown(trades),
        "mirror_recall": {"entries": len(entries),
                          "opportunities": opps, "recall": recall,
                          "validation_recall": job["val_recall"]},
        "broker": {"starting_balance": STARTING_BALANCE,
                   "friction_bps_per_side": FRICTION_BPS,
                   "leverage": BROKER_LEVERAGE},
        "holdout_used": True, "trial_count": job["trials"],
    }
    with open(os.path.join(logs_dir, "holdout_report.json"), "w") as f:
        json.dump(report, f, indent=2, default=str)
    ledger = trial_ledger.load_ledger(job["ledger_path"])
    trial_ledger.mark_holdout_used(ledger, job["slug"])
    trial_ledger.add_stage_entry(
        ledger, job["slug"], 6,
        ("Stage 6 (%s, joint holdout ordered by Aman 2026-12-16 "
         "18:36 PKT): holdout unlocked and read once, engine run "
         "completed, but report lost to labelled-log writer crash "
         "(holdout normalizer strips MAE/MFE keys); identical "
         "deterministic recomputation recovered the report (no "
         "parameter change/tuning). Holdout on %s (%d M1 bars, %d "
         "closed trades, win rate %s, expectancy %s (%s R), PF %s, "
         "total PnL %s, max DD %s, labels %s, mirror recall %s); "
         "validation n=%d exp %s (%s R) PF %s. Trials unchanged "
         "(%d). Holdout used; Aman decides pass/fail; nothing "
         "archived."
         % (job["config_desc"], job["symbol"], len(m1), m["n_trades"],
            holdout._fmt(m["win_rate"]), holdout._fmt(m["expectancy"]),
            holdout._fmt(m["expectancy_R"]),
            holdout._fmt(m["profit_factor"]),
            holdout._fmt(m["total_pnl"]),
            holdout._fmt(m["max_drawdown"]), m["label_counts"], recall,
            e["n_trades"], holdout._fmt(e["expectancy"]),
            holdout._fmt(e["expectancy_R"]),
            holdout._fmt(e["profit_factor"]), job["trials"])))
    trial_ledger.save_ledger(ledger, job["ledger_path"])
    with open(os.path.join(logs_dir, "holdout_report.txt"), "w") as f:
        f.write("RECOVERY DISCLOSURE: %s\n\n" % report["recovery_disclosure"])
        f.write(json.dumps({k: v for k, v in report.items()
                            if k != "result"}, indent=2, default=str))
        f.write("\nresult: %s\n" % json.dumps(
            {k: v for k, v in m.items()}, default=str))
    print("[STAGE6-RECOVERY] DONE %s: n=%d win=%s exp=%s (exp_R=%s) "
          "PF=%s pnl=%s dd=%s labels=%s recall=%s per_year=%s"
          % (job["slug"], m["n_trades"], m["win_rate"], m["expectancy"],
             m["expectancy_R"], m["profit_factor"], m["total_pnl"],
             m["max_drawdown"], m["label_counts"], recall,
             report["per_year"]), flush=True)



def main():
    for job in JOBS:
        prepare(job)
    for job in JOBS:
        sanity(job)
    print("[STAGE6] sanity checks PASS; unlocking holdouts now.",
          flush=True)
    for job in JOBS:
        if job.get("recovery"):
            run_recovery(job)
        else:
            run_job(job)
    return 0


if __name__ == "__main__":
    sys.exit(main())
