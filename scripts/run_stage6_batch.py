"""Stage 6 joint holdout driver — generic filename, standalone.

For MR batches whose Stage 5 ran validation.validate() with a
backtest_fn calling validation.run_engine_backtest directly on M1
bars (timeframe 5m, balance $100,000, friction 0.5 bps/side, broker
leverage 10) and an opportunity_fn built from the batch mirror
(uncapped setups reaching the baseline TP). This driver replicates
that exact path, sanity-reproduces the Stage 5 passing-variation
validation result exactly (metrics + recall), and only then unlocks
and reads the holdout once via holdout.run_holdout with logs_dir=None
(the labelled writer requires MAE/MFE keys the engine trades lack;
trades are saved as CSV, as Stage 5 did).

Mirror/opportunity code copied from scripts/run_mr_batch.py
(mechanism 1 branch; EDIT section names the mechanism).

Nothing archived, pushed, or deleted. Pass/fail is Aman's call.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new run.
================================================================================
"""
import copy
import json
import os
import sys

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

JOB = dict(
    slug="intraday-closing-auction-pressure-fade",
    class_name="Intraday_Closing_Auction_Pressure_Fade",
    symbol="XAUUSD",
    mechanism=1,
    carried_mode=0,
    config_desc="V1 tp_mult 1.5 (RR 1.5), XAUUSD entry_mode 0",
    # Baseline params as frozen in stage5/validation_report.json;
    # V1 applies tp_mult 1.0 -> 1.5. Opportunity set uses baseline
    # params, exactly as the batch opportunity_fn closure did.
    baseline_params=dict(atr_window=14, sl_mult=1.0, tp_mult=1.0,
                         time_exit_bars=24, entry_mode=0, risk_pct=0.01,
                         bar_minutes=5, max_trades_daily=1,
                         entry_start_utc=0, entry_end_utc=1439,
                         leverage=10.0, mechanism=1, stretch_mult=1.0,
                         aux_mult=0.0),
    variation_change=dict(parameter="tp_mult", **{"from": 1.0, "to": 1.5}),
)
# --------------------------------------------------------------------------

_captured = {}


def backtest_fn(strategy_cls, params, symbol, bars_df, timeframe):
    raw = validation.run_engine_backtest(
        strategy_cls, params, symbol, bars_df, timeframe=timeframe,
        starting_balance=STARTING_BALANCE, friction_bps=FRICTION_BPS,
        leverage=BROKER_LEVERAGE)
    _captured["raw_trades"] = raw
    return raw


# --- Batch mirror (copied from run_mr_batch.py) ---------------------------

def resample_5m(m1):
    df = m1.copy()
    df["label"] = df["timestamp"].dt.ceil("5min")
    g = df.groupby("label").agg(open=("open", "first"), high=("high", "max"),
                                low=("low", "min"), close=("close", "last"))
    g = g.reset_index().rename(columns={"label": "timestamp"})
    boundary = set(m1.loc[m1["timestamp"].dt.minute % 5 == 0, "timestamp"])
    g = g[g["timestamp"].isin(boundary)].reset_index(drop=True)
    return g


def bar_arrays(bars):
    ts = pd.DatetimeIndex(bars["timestamp"])
    et = ts.tz_localize("UTC").tz_convert("America/New_York")
    return {
        "ts": ts,
        "o": bars["open"].to_numpy(float), "h": bars["high"].to_numpy(float),
        "l": bars["low"].to_numpy(float), "c": bars["close"].to_numpy(float),
        "minute_utc": (ts.hour * 60 + ts.minute).to_numpy(int),
        "day_id": (ts.year * 10000 + ts.month * 100 + ts.day).to_numpy(int),
        "et_minute": (et.hour * 60 + et.minute).to_numpy(int),
    }


def atr_series(arr, window=14):
    h, l, c = arr["h"], arr["l"], arr["c"]
    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    atr = np.full(len(c), np.nan)
    cs = np.cumsum(np.insert(tr, 0, 0.0))
    for i in range(len(c)):
        start = max(0, i - window + 1)
        atr[i] = (cs[i + 1] - cs[start]) / (i + 1 - start)
    return atr


def mirror_signal(mechanism, mode, arr, i, atr_i, params):
    c = arr["c"]
    stretch = params["stretch_mult"]
    if mechanism == 1:
        et = arr["et_minute"][i]
        if mode == 2:
            if et != 990 or i < 12:
                return 0
            move = c[i - 6] - c[i - 12]
        elif mode == 1:
            if et != 960 or i < 12:
                return 0
            move = c[i] - c[i - 12]
        else:
            if et != 960 or i < 6:
                return 0
            move = c[i] - c[i - 6]
        if move >= stretch * atr_i:
            return -1
        if move <= -stretch * atr_i:
            return 1
        return 0
    raise ValueError("mirror branch for mechanism %r not copied" % mechanism)


def mirror_entries(mechanism, mode, bars, params, uncapped=False):
    arr = bar_arrays(bars)
    atr = atr_series(arr, params["atr_window"])
    entries = []
    state = 0
    held = 0
    entry_idx = -1
    entry_dir = 0
    trades_today = 0
    cur_day = None
    for i in range(len(arr["c"])):
        day = arr["day_id"][i]
        if day != cur_day:
            cur_day = day
            trades_today = 0
            if state in (1, 2):
                state = 0
            elif state == 4:
                state = 0
        if i < 25 or not (atr[i] > 0):
            continue
        if uncapped:
            if trades_today >= 1:
                continue
            d = mirror_signal(mechanism, mode, arr, i, atr[i], params)
            if d != 0:
                entries.append({"index": i, "direction": d,
                                "entry_price": float(arr["c"][i]),
                                "risk": float(params["sl_mult"] * atr[i]),
                                "atr": float(atr[i])})
                trades_today += 1
            continue
        if state in (1, 2):
            held += 1
            if arr["minute_utc"][i] >= 1375 or held > params["time_exit_bars"]:
                state = 4
                continue
            entry_close = arr["c"][entry_idx]
            atr_e = atr[entry_idx]
            sl = entry_close - entry_dir * params["sl_mult"] * atr_e
            tp = entry_close + entry_dir * params["tp_mult"] * atr_e
            if entry_dir > 0 and (arr["c"][i] >= tp or arr["c"][i] <= sl):
                state = 4
                continue
            if entry_dir < 0 and (arr["c"][i] <= tp or arr["c"][i] >= sl):
                state = 4
                continue
            continue
        if state == 0 and trades_today < params["max_trades_daily"] \
                and params["entry_start_utc"] <= arr["minute_utc"][i] <= params["entry_end_utc"]:
            d = mirror_signal(mechanism, mode, arr, i, atr[i], params)
            if d != 0:
                entries.append({"index": i, "direction": d,
                                "entry_price": float(arr["c"][i]),
                                "risk": float(params["sl_mult"] * atr[i]),
                                "atr": float(atr[i])})
                state = 1 if d > 0 else 2
                held = 1
                entry_idx = i
                entry_dir = d
                trades_today += 1
    return entries


def opportunities(mechanism, mode, bars, params):
    arr = bar_arrays(bars)
    setups = mirror_entries(mechanism, mode, bars, params, uncapped=True)
    opps = []
    for s in setups:
        i, d = s["index"], s["direction"]
        tp = s["entry_price"] + d * params["tp_mult"] * s["atr"]
        for j in range(i + 1, min(len(arr["c"]), i + params["time_exit_bars"] + 1)):
            if (d > 0 and arr["c"][j] >= tp) or (d < 0 and arr["c"][j] <= tp):
                opps.append({"start_index": i, "completion_index": j,
                             "direction": d})
                break
    return opps


def make_opportunity_fn(job):
    def opportunity_fn(bars_in):
        m1 = pd.DataFrame(bars_in)
        m1["timestamp"] = pd.to_datetime(m1["timestamp"])
        bars5 = resample_5m(m1)
        opps5 = opportunities(job["mechanism"], job["carried_mode"], bars5,
                              job["baseline_params"])
        index_by_time = {ts: i for i, ts in enumerate(m1["timestamp"])}
        out = []
        for o in opps5:
            st = bars5["timestamp"].iloc[o["start_index"]]
            ct = bars5["timestamp"].iloc[o["completion_index"]]
            if st in index_by_time and ct in index_by_time:
                out.append({"start_index": int(index_by_time[st]),
                            "completion_index": int(index_by_time[ct]),
                            "direction": int(o["direction"])})
        return out
    return opportunity_fn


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


def main():
    job = JOB
    run_dir = os.path.join("runs", job["slug"])
    manifest_path = os.path.join(run_dir, "state/split_manifest.json")
    ledger_path = os.path.join(run_dir, "state/trial_ledger.json")
    val = json.load(open(os.path.join(run_dir, "stage5/validation_report.json")))
    assert val["slug"] == job["slug"] and val["symbol"] == job["symbol"]
    assert val["carried_mode"] == job["carried_mode"]
    assert val["params"] == job["baseline_params"], (val["params"], job["baseline_params"])
    assert val["passed_variation"] == 1
    expected = [v for v in val["variations"] if v["run"] == "variation_1"][0]
    assert expected["tested"] and expected["gate"]["passed"]
    assert expected["variation"]["change"] == job["variation_change"]
    params = dict(job["baseline_params"])
    params[job["variation_change"]["parameter"]] = job["variation_change"]["to"]
    trials = val["trial_count"]
    ledger = trial_ledger.load_ledger(ledger_path)
    family_id, found = trial_ledger.find_strategy(ledger, job["slug"])
    assert found is not None
    assert not ledger["families"][family_id]["holdout_used"]
    assert trial_ledger.get_trial_count(ledger, strategy_id=job["slug"]) == trials
    manifest = data_split.read_manifest(manifest_path)
    assert manifest["holdout_state"] == "locked", manifest["holdout_state"]
    assert manifest["parts"]["holdout"]["start"] == "2024-03-31"
    assert manifest["parts"]["holdout"]["end"] == "2026-12-03"
    print("[STAGE6] %s: %s; trials %d" % (job["slug"], job["config_desc"], trials),
          flush=True)

    cls = getattr(strategy, job["class_name"])
    opportunity_fn = make_opportunity_fn(job)

    # As-run configuration: the AM batch raised the shared-kernel
    # lookback 1200 -> 1800 mid-batch (idea 3's 5-day extreme slice);
    # idea 1's Stage 5 ran at 1200. At 1800 the engine warmup
    # (candle_counts >= strat_window) starts later and drops the
    # first validation trade (2020-04-02), so sanity fails 475 vs
    # 476. Restore the as-run lookback for this driver only; the
    # mechanism itself reads only the last ~26 bars.
    _orig_pack = cls.pack_params.__func__

    def _pack_as_run(c, params=None):
        _lookback, vector = _orig_pack(c, params)
        return 1200, vector

    cls.pack_params = classmethod(_pack_as_run)

    # --- Sanity: exact Stage 5 path on validation, before unlock. ---
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=manifest_path)
    val_bars_df = validation.load_validation_bars(loader, job["symbol"])
    loader.close()
    raw = backtest_fn(cls, copy.deepcopy(params), job["symbol"],
                      val_bars_df, TIMEFRAME)
    trades = validation._normalize_labelled_trades(raw)
    m = validation.compute_metrics(trades)
    bars = validation._normalize_bars(val_bars_df)
    recall = validation.recall_for_run(trades, bars, opportunity_fn)
    e = expected
    print("[STAGE6-SANITY] validation: n=%d win=%.6f exp=%.4f exp_R=%.6f "
          "PF=%.6f total=%.2f dd=%.2f labels=%s recall=%s | stage5 n=%d "
          "win=%.6f exp=%.4f exp_R=%.6f PF=%.6f total=%.2f dd=%.2f "
          "labels=%s recall=%s"
          % (m["n_trades"], m["win_rate"], m["expectancy"], m["expectancy_R"],
             m["profit_factor"], m["total_pnl"], m["max_drawdown"],
             m["label_counts"], recall, e["n_trades"], e["win_rate"],
             e["expectancy"], e["expectancy_R"], e["profit_factor"],
             e["total_pnl"], e["max_drawdown"], e["label_counts"],
             e["recall"]), flush=True)
    assert m["n_trades"] == e["n_trades"]
    assert abs(m["win_rate"] - e["win_rate"]) < 1e-9
    assert abs(m["expectancy"] - e["expectancy"]) < 0.001
    assert abs(m["expectancy_R"] - e["expectancy_R"]) < 1e-6
    assert abs(m["profit_factor"] - e["profit_factor"]) < 1e-6
    assert abs(m["total_pnl"] - e["total_pnl"]) < 0.01
    assert abs(m["max_drawdown"] - e["max_drawdown"]) < 0.01
    assert m["label_counts"] == e["label_counts"]
    assert recall == e["recall"], (recall, e["recall"])
    print("[STAGE6-SANITY] PASS; unlocking holdout now.", flush=True)

    # --- Holdout: unlock/read once. ---
    logs_dir = os.path.join(run_dir, "stage6")
    os.makedirs(logs_dir, exist_ok=True)
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=manifest_path)
    report = holdout.run_holdout(
        loader, job["symbol"], cls, copy.deepcopy(params),
        validation_report=val, backtest_fn=backtest_fn,
        opportunity_fn=opportunity_fn, ledger=ledger,
        strategy_id=job["slug"], config_path=None,
        manifest_path=manifest_path, timeframe=TIMEFRAME,
        starting_balance=STARTING_BALANCE, friction_bps=FRICTION_BPS,
        leverage=BROKER_LEVERAGE, logs_dir=None, file_prefix=None)
    loader.close()
    # Engine trades lack MAE/MFE; save CSV as Stage 5 did.
    if _captured["raw_trades"]:
        pd.DataFrame(_captured["raw_trades"]).to_csv(
            os.path.join(logs_dir, "variation_1_trades.csv"), index=False)
    assert report["params_unchanged"] is True
    report["config_desc"] = job["config_desc"]
    report["per_year"] = per_year_breakdown(report["result"]["labelled_trades"])
    report["broker"] = {"starting_balance": STARTING_BALANCE,
                        "friction_bps_per_side": FRICTION_BPS,
                        "leverage": BROKER_LEVERAGE}
    r = report["result"]
    trial_ledger.add_stage_entry(
        ledger, job["slug"], 6,
        ("Stage 6 (%s, joint holdout ordered by Aman 2026-12-17 16:10 "
         "PKT): holdout run once on %s (%d M1 bars %s to %s, %d closed "
         "trades, win rate %s, expectancy %s (%s R), profit factor %s, "
         "total PnL %s, max drawdown %s, labels %s, recall %s); V1 "
         "validation was n=%d, expectancy %s (%s R), PF %s, recall %s. "
         "Comparison: %s. Trial count unchanged (%d). Holdout is now "
         "used and can never be read again for this family. Aman "
         "decides pass / fail; nothing archived. Sanity reproduced "
         "V1 validation exactly after restoring the as-run shared-"
         "kernel lookback 1200 (batch raised it to 1800 mid-batch "
         "after idea 1 Stage 5; at 1800 engine warmup drops the "
         "first validation trade)."
         % (job["config_desc"], job["symbol"], report["bars"],
            report["bars_start"], report["bars_end"], r["n_trades"],
            holdout._fmt(r["win_rate"]), holdout._fmt(r["expectancy"]),
            holdout._fmt(r["expectancy_R"]),
            holdout._fmt(r["profit_factor"]),
            holdout._fmt(r["total_pnl"]), holdout._fmt(r["max_drawdown"]),
            r["label_counts"], (r["recall"] or {}).get("recall"),
            e["n_trades"], holdout._fmt(e["expectancy"]),
            holdout._fmt(e["expectancy_R"]),
            holdout._fmt(e["profit_factor"]), e["recall"]["recall"],
            report["comparison"]["summary"], trials)))
    trial_ledger.save_ledger(ledger, ledger_path)
    holdout.write_report(report, os.path.join(logs_dir, "holdout_report.json"))
    extra = ["", "Configuration tested: %s" % job["config_desc"],
             "Broker: balance $%.0f, friction %.1f bps/side (1 bp round "
             "trip), broker leverage 1:%d (as Stage 5 actually ran)"
             % (STARTING_BALANCE, FRICTION_BPS, int(BROKER_LEVERAGE)),
             "Per-year breakdown (holdout, by exit year):"]
    for year in sorted(report["per_year"]):
        y = report["per_year"][year]
        extra.append("  %s: n=%d, win rate %s, total PnL %s, total_R "
                     "%s, expectancy_R %s, PF %s"
                     % (year, y["n_trades"], holdout._fmt(y["win_rate"]),
                        holdout._fmt(y["total_pnl"]), y["total_R"],
                        y["expectancy_R"],
                        holdout._fmt(y["profit_factor"])))
    extra.append("Trial count unchanged (%d). Holdout spent." % trials)
    with open(os.path.join(logs_dir, "holdout_report.txt"), "w",
              encoding="utf-8") as f:
        f.write(holdout.report_to_text(report) + "\n"
                + "\n".join(extra) + "\n")
    ledger_after = trial_ledger.load_ledger(ledger_path)
    assert trial_ledger.get_trial_count(
        ledger_after, strategy_id=job["slug"]) == trials
    assert ledger_after["families"][family_id]["holdout_used"] is True
    manifest_after = data_split.read_manifest(manifest_path)
    assert manifest_after["holdout_state"] == "used"
    assert sum(r["label_counts"].values()) == r["n_trades"]
    if r["n_trades"]:
        assert abs(r["expectancy"] * r["n_trades"] - r["total_pnl"]) < 0.01
    print("[STAGE6] DONE %s: n=%d win=%s exp=%s (exp_R=%s) PF=%s pnl=%s "
          "dd=%s labels=%s recall=%s per_year=%s comparison=%s"
          % (job["slug"], r["n_trades"], r["win_rate"], r["expectancy"],
             r["expectancy_R"], r["profit_factor"], r["total_pnl"],
             r["max_drawdown"], r["label_counts"], r["recall"],
             report["per_year"], report["comparison"]["summary"]),
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
