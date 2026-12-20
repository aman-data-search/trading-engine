"""Stage 6 joint holdout driver — generic filename, standalone.

For MR batches whose Stage 5 ran validation.run_engine_backtest directly
on M1 bars (timeframe 5m, friction 0.5 bps/side, broker leverage 10)
with recall = mirror trigger entries on resampled 5m bars matched by
labelled entry signal bar (scripts/run_mr_batch.py, Fri 18 Dec 2026 AM
batch). Replicates that exact path, sanity-reproduces each Stage 5
passing validation result exactly (metrics + recall), and only then
unlocks and reads the holdout once via holdout.run_holdout with
logs_dir=None (labelled writer requires MAE/MFE keys engine trades
lack; trades saved as CSV, as Stage 5 did). Recall on holdout computed
with the same mirror/recall_of definition from captured holdout bars.

Concurrency guard: asserts strategy.py SHA-256 matches the AM-batch
state before importing and before each unlock; aborts before unlocking
if a concurrent batch has stacked into strategy.py.

Nothing archived, pushed, or deleted. Pass/fail is Aman's call.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new run.
================================================================================
"""
import copy
import hashlib
import json
import os
import sys

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

STRATEGY_SHA256 = "e3f4fae616e6b14627f6a4057c0a6d52b1aaca63100931fbdc5c47ef1d9d0670"
FOMC_DATES = {
    20180131,20180321,20180502,20180613,20180801,20180926,20181108,20181219,
    20190130,20190320,20190501,20190619,20190731,20190918,20191030,20191211,
    20200129,20200429,20200610,20200729,20200916,20201105,20201216,
    20210127,20210317,20210428,20210616,20210728,20210922,20211103,20211215,
    20220126,20220316,20220504,20220615,20220727,20220921,20221102,20221214,
    20230201,20230322,20230503,20230614,20230726,20230920,20231101,20231213,
    20240131,20240320,20240501,20240612,20240731,20240918,20241107,20241218,
    20250129,20250319,20250507,20250618,20250730,20250917,20251029,20251210,
    20260128,20260318,20260429,20260617,20260729,20260916,20261028,20261209,
}
JOBS = [
    dict(slug="intraday-tokyo-nakane-fix-fade",
         class_name="Intraday_Tokyo_Nakane_Fix_Fade",
         symbol="USOIL.cash", mechanism=1, entry_mode=1, stretch_mult=1.0,
         passed_run="variation_1",
         config_desc="V1 tp_mult 1.5 (RR 1.5), USOIL.cash entry_mode 1"),
    dict(slug="intraday-mcx-gold-close-squaring-fade",
         class_name="Intraday_Mcx_Gold_Close_Squaring_Fade",
         symbol="USOIL.cash", mechanism=9, entry_mode=0, stretch_mult=1.0,
         passed_run="baseline",
         config_desc="baseline RR 1.0, USOIL.cash entry_mode 0 (spec XAUUSD)"),
]
# --------------------------------------------------------------------------


def strategy_hash_ok():
    h = hashlib.sha256(open("strategy.py", "rb").read()).hexdigest()
    return h == STRATEGY_SHA256, h


ok, h = strategy_hash_ok()
assert ok, "strategy.py changed since Fri batches stacked (%s); aborting" % h

import data_split
import holdout
import strategy
import trial_ledger
from data_handler import SplitAwareDataLoader
from validation import compute_metrics, run_engine_backtest

_con = duckdb.connect("quant_vault.duckdb", read_only=True)
_captured = {}


def backtest_fn(strategy_cls, params, symbol, bars_df, timeframe):
    raw = run_engine_backtest(strategy_cls, params, symbol, bars_df,
                              timeframe=timeframe, friction_bps=0.5,
                              leverage=10.0)
    _captured["raw_trades"] = raw
    _captured["bars_df"] = bars_df
    return raw


# --- Mirror/recall copied from scripts/run_mr_batch.py (AM batch) ----------

def resample_5m(df):
    d = df.copy()
    d["timestamp"] = pd.to_datetime(d["timestamp"], utc=True)
    d = d.set_index("timestamp").sort_index()
    d = d[~d.index.duplicated(keep="first")]
    bars = d[["open", "high", "low", "close"]].resample(
        "5min", label="right", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    return bars.dropna(subset=["close"]).reset_index()


def atr_series(bars, window=14):
    h = bars["high"].to_numpy(float); l = bars["low"].to_numpy(float)
    c = bars["close"].to_numpy(float)
    prev = np.roll(c, 1); prev[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev), np.abs(l - prev)))
    out = np.zeros(len(bars))
    csum = np.concatenate([[0.0], np.cumsum(tr)])
    for i in range(len(bars)):
        lo = max(0, i - window + 1)
        out[i] = (csum[i + 1] - csum[lo]) / (i + 1 - lo)
    return out


def mirror_entries(bars, mechanism, entry_mode, stretch_mult):
    ts = pd.to_datetime(bars["timestamp"], utc=True)
    close = bars["close"].to_numpy(float)
    atr = atr_series(bars)
    minute_utc = (ts.dt.hour * 60 + ts.dt.minute).to_numpy()
    day_id = (ts.dt.year * 10000 + ts.dt.month * 100 + ts.dt.day).to_numpy()
    weekday = ts.dt.weekday.to_numpy()
    et = ts.dt.tz_convert("America/New_York")
    et_minute = (et.dt.hour * 60 + et.dt.minute).to_numpy()
    if mechanism == 1:
        clock, entry_minute, lookback, factor = minute_utc, 60, 12, 1.0
        if entry_mode == 1: entry_minute, lookback = 90, 18
        if entry_mode == 2: factor = 0.5
        day_ok = weekday < 5
    elif mechanism == 4:
        clock, entry_minute, lookback, factor = et_minute, 855, 4, 1.0
        if entry_mode == 1: entry_minute, lookback = 870, 7
        if entry_mode == 2: factor = 0.667
        day_ok = np.array([int(d) in FOMC_DATES for d in day_id])
    elif mechanism == 9:
        clock, entry_minute, lookback, factor = minute_utc, 1110, 12, 1.0
        if entry_mode == 1: entry_minute, lookback = 1140, 18
        if entry_mode == 2: factor = 0.5
        day_ok = weekday < 5
    else:
        raise ValueError("mirror branch %r not copied" % mechanism)
    entries = []
    for i in range(lookback, len(bars)):
        if not day_ok[i] or clock[i] != entry_minute or atr[i] <= 0:
            continue
        move = close[i] - close[i - lookback]
        thr = stretch_mult * factor * atr[i]
        if move >= thr:
            entries.append((i, ts.iloc[i], -1))
        elif move <= -thr:
            entries.append((i, ts.iloc[i], 1))
    return entries


def recall_of(trades, opportunities):
    if not opportunities:
        return None
    opp = {(pd.Timestamp(t), d) for t, d in opportunities}
    matched = 0
    seen = set()
    for t in trades:
        entry = pd.to_datetime(t["Entry_Date"], utc=True).floor("5min")
        direction = 1 if str(t["direction"]).lower().startswith("long") \
            or t["direction"] == 1 else -1
        key = (entry, direction)
        if key in opp and key not in seen:
            matched += 1
            seen.add(key)
    return matched / len(opp)


def per_year(trades):
    years = {}
    for t in trades:
        y = int(pd.to_datetime(t["Exit_Date"], utc=True).year)
        b = years.setdefault(y, dict(n=0, pnl=0.0, gw=0.0, gl=0.0, wins=0, r=0.0))
        pnl = float(t["Realized_PnL"])
        b["n"] += 1; b["pnl"] += pnl
        d = 1.0 if str(t["direction"]).lower().startswith("long") \
            or t["direction"] == 1 else -1.0
        risk = abs(float(t["Entry_Price"]) - float(t["Stop_Loss"]))
        if risk > 0:
            b["r"] += d * (float(t["Exit_Price"]) - float(t["Entry_Price"])) / risk
        if pnl > 0:
            b["gw"] += pnl; b["wins"] += 1
        elif pnl < 0:
            b["gl"] += -pnl
    return {str(y): dict(n=b["n"], win_rate=b["wins"] / b["n"],
                         total_pnl=round(b["pnl"], 4),
                         total_R=round(b["r"], 4),
                         expectancy_R=round(b["r"] / b["n"], 6),
                         profit_factor=round(b["gw"] / b["gl"], 4) if b["gl"] else None)
            for y, b in sorted(years.items())}


def run_job(job):
    slug = job["slug"]
    run_dir = os.path.join("runs", slug)
    manifest_path = os.path.join(run_dir, "state/split_manifest.json")
    ledger_path = os.path.join(run_dir, "state/trial_ledger.json")
    val = json.load(open(os.path.join(run_dir, "stage5/validation_report.json")))
    assert val["slug"] == slug and val["symbol"] == job["symbol"]
    assert val["passed_run"] == job["passed_run"]
    expected = [r for r in val["results"] if r["run"] == job["passed_run"]][0]
    assert expected["tested"] and expected["passed"]
    params = expected["params"]
    trials = val["trial_count"]
    ledger = trial_ledger.load_ledger(ledger_path)
    family_id, found = trial_ledger.find_strategy(ledger, slug)
    assert found is not None
    assert not ledger["families"][family_id]["holdout_used"]
    assert trial_ledger.get_trial_count(ledger, strategy_id=slug) == trials
    manifest = data_split.read_manifest(manifest_path)
    assert manifest["holdout_state"] == "locked", manifest["holdout_state"]
    assert manifest["parts"]["holdout"] == {"bars": None, "end": "2026-12-03",
                                            "start": "2024-03-31"}
    cls = getattr(strategy, job["class_name"])
    print("[STAGE6] %s: %s; trials %d" % (slug, job["config_desc"], trials),
          flush=True)

    # Sanity: exact Stage 5 path on validation, before unlock.
    loader = SplitAwareDataLoader(manifest_path=manifest_path, connection=_con)
    val_m1 = loader.get_bars(job["symbol"], "validation")
    trades = run_engine_backtest(cls, copy.deepcopy(params), job["symbol"],
                                 val_m1, timeframe="5m", friction_bps=0.5,
                                 leverage=10.0)
    m = compute_metrics(trades)
    opp = [(t, d) for _i, t, d in mirror_entries(
        resample_5m(val_m1), job["mechanism"], job["entry_mode"],
        job["stretch_mult"])]
    recall = recall_of(trades, opp)
    e = expected["metrics"]
    print("[SANITY] %s val n=%d win=%.6f exp=%.6f exp_R=%.6f PF=%.6f "
          "pnl=%.6f dd=%.6f labels=%s recall=%.6f opp=%d | stage5 n=%d "
          "win=%.6f exp=%.6f exp_R=%.6f PF=%.6f pnl=%.6f dd=%.6f "
          "labels=%s recall=%.6f opp=%d"
          % (slug, m["n_trades"], m["win_rate"], m["expectancy"],
             m["expectancy_R"], m["profit_factor"], m["total_pnl"],
             m["max_drawdown"], m["label_counts"], recall, len(opp),
             e["n_trades"], e["win_rate"], e["expectancy"], e["expectancy_R"],
             e["profit_factor"], e["total_pnl"], e["max_drawdown"],
             e["label_counts"], expected["recall"],
             val["opportunities_validation"]), flush=True)
    assert m["n_trades"] == e["n_trades"]
    assert abs(m["win_rate"] - e["win_rate"]) < 1e-9
    assert abs(m["expectancy"] - e["expectancy"]) < 1e-9
    assert abs(m["expectancy_R"] - e["expectancy_R"]) < 1e-9
    assert abs(m["profit_factor"] - e["profit_factor"]) < 1e-9
    assert abs(m["total_pnl"] - e["total_pnl"]) < 1e-9
    assert abs(m["max_drawdown"] - e["max_drawdown"]) < 1e-9
    assert m["label_counts"] == e["label_counts"]
    assert recall == expected["recall"]
    assert len(opp) == val["opportunities_validation"]
    ok, h = strategy_hash_ok()
    assert ok, "strategy.py changed before unlock (%s); aborting %s" % (h, slug)
    print("[SANITY] PASS %s; unlocking holdout." % slug, flush=True)

    logs_dir = os.path.join(run_dir, "stage6")
    os.makedirs(logs_dir, exist_ok=True)
    _captured.clear()
    report = holdout.run_holdout(
        loader, job["symbol"], cls, copy.deepcopy(params),
        validation_report=None, backtest_fn=backtest_fn,
        opportunity_fn=None, ledger=ledger, strategy_id=slug,
        config_path=None, manifest_path=manifest_path, timeframe="5m",
        starting_balance=100000.0, friction_bps=0.5, leverage=10.0,
        logs_dir=None, file_prefix=None)
    raw = _captured["raw_trades"]
    hold_m1 = _captured["bars_df"]
    if raw:
        pd.DataFrame(raw).to_csv(
            os.path.join(logs_dir, "%s_trades.csv" % job["passed_run"]),
            index=False)
    opp_h = [(t, d) for _i, t, d in mirror_entries(
        resample_5m(hold_m1), job["mechanism"], job["entry_mode"],
        job["stretch_mult"])]
    recall_h = recall_of(raw, opp_h)
    report["config_desc"] = job["config_desc"]
    report["recall_mirror"] = {"recall": recall_h,
                               "opportunities": len(opp_h),
                               "definition": "batch mirror entries matched "
                                             "by labelled entry signal bar"}
    report["per_year"] = per_year(raw)
    report["validation_stage5"] = {"metrics": e, "recall": expected["recall"],
                                   "opportunities": val["opportunities_validation"]}
    r = report["result"]
    trial_ledger.add_stage_entry(
        ledger, slug, 6,
        ("Stage 6 (%s, joint holdout ordered by Aman 2026-12-18 18:53 PKT): "
         "holdout run once on %s (%d closed trades, win rate %s, expectancy "
         "%s (%s R), profit factor %s, total PnL %s, max drawdown %s, "
         "labels %s, mirror recall %s of %d opportunities); validation was "
         "n=%d, expectancy %s (%s R), PF %s, recall %s. Trial count "
         "unchanged (%d). Holdout used, never readable again for this "
         "family. Aman decides pass/fail; nothing archived. Sanity "
         "reproduced Stage 5 validation exactly before unlock."
         % (job["config_desc"], job["symbol"], r["n_trades"], r["win_rate"],
            r["expectancy"], r["expectancy_R"], r["profit_factor"],
            r["total_pnl"], r["max_drawdown"], r["label_counts"], recall_h,
            len(opp_h), e["n_trades"], e["expectancy"], e["expectancy_R"],
            e["profit_factor"], expected["recall"], trials)))
    trial_ledger.save_ledger(ledger, ledger_path)
    holdout.write_report(report, os.path.join(logs_dir, "holdout_report.json"))
    with open(os.path.join(logs_dir, "holdout_report.txt"), "w",
              encoding="utf-8") as f:
        f.write(holdout.report_to_text(report))
        f.write("\nConfiguration: %s\nMirror recall: %s (%d opportunities)\n"
                "Per-year: %s\nTrial count unchanged (%d). Holdout spent.\n"
                % (job["config_desc"], recall_h, len(opp_h),
                   json.dumps(report["per_year"]), trials))
    manifest_after = data_split.read_manifest(manifest_path)
    assert manifest_after["holdout_state"] == "used"
    ledger_after = trial_ledger.load_ledger(ledger_path)
    assert ledger_after["families"][family_id]["holdout_used"] is True
    assert trial_ledger.get_trial_count(ledger_after, strategy_id=slug) == trials
    print("[STAGE6] DONE %s: n=%d win=%s exp=%s exp_R=%s PF=%s pnl=%s "
          "dd=%s labels=%s recall=%s opp=%d per_year=%s"
          % (slug, r["n_trades"], r["win_rate"], r["expectancy"],
             r["expectancy_R"], r["profit_factor"], r["total_pnl"],
             r["max_drawdown"], r["label_counts"], recall_h, len(opp_h),
             json.dumps(report["per_year"])), flush=True)
    return report


if __name__ == "__main__":
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for job in JOBS:
        if only and job["slug"] != only:
            continue
        run_job(job)
    print("STAGE6_DONE", flush=True)
