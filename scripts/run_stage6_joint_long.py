"""Stage 6 joint holdout driver — generic filename, standalone.

For long-only momentum batches whose Stage 5 ran the engine directly
(validation.run_engine_backtest on validation M1 bars, timeframe 5m,
broker leverage 10, friction 0.5 bps/side, balance $100,000). Sanity-
reproduces each Stage 5 validation exactly, hash-guards strategy.py
before start and before each unlock (PM batch concurrency), then
unlocks/reads each holdout once via holdout.run_holdout with
logs_dir=None (MAE/MFE normalizer crash avoidance); labelled log
written from raw trades. Holdout recall via batch mirror copied
verbatim below, same definition as validation recall.
Nothing archived, pushed, deleted, or cleaned up. Aman decides.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new run.
================================================================================
"""
import copy, hashlib, json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import data_split, holdout, strategy, trial_ledger, validation
from data_handler import SplitAwareDataLoader
from labeled_trade_log import write_labeled_trade_log

STRATEGY_SHA256 = "a3272b4f4e58f159ffe30b08c792e6d5a737bc80e049197c0acdb6369a0a2c84"
ORDER_NOTE = "joint holdout ordered by Aman 2026-12-21 15:37 PKT"
JOBS = [
 dict(slug="intraday-btc-short-squeeze-covering-long", class_name="Intraday_BTC_Short_Squeeze_Covering_Long", symbol="USOIL.cash", config_desc="baseline USOIL.cash mechanism 2 RR 1.5 (spec BTCUSD, transfer); dollars ~100x understated point_val"),
 dict(slug="intraday-ny-lunch-range-breakout-long", class_name="Intraday_NY_Lunch_Range_Breakout_Long", symbol="BTCUSD", config_desc="baseline BTCUSD mechanism 3 RR 1.5 (spec US100.cash, transfer)"),
]
# --------------------------------------------------------------------------
_captured = {}
def guard():
    h = hashlib.sha256(open("strategy.py","rb").read()).hexdigest()
    if h != STRATEGY_SHA256:
        raise SystemExit("ABORT pre-unlock: strategy.py hash changed %s" % h)
def resample_5m(m1):
    # Engine convention (trading_engine JIT kernel): a candle is flushed
    # only at a boundary M1 row (minute % 5 == 0) and aggregates every row
    # since the previous flush, merging across a missing boundary tick.
    df = m1[["timestamp", "open", "high", "low", "close"]].copy()
    is_boundary = (df["timestamp"].dt.minute % 5 == 0).to_numpy()
    group = np.zeros(len(df), dtype=int)
    group[1:] = np.cumsum(is_boundary[:-1])
    df["group"] = group
    bars = df.groupby("group").agg(
        timestamp=("timestamp", "max"), open=("open", "first"),
        high=("high", "max"), low=("low", "min"), close=("close", "last"),
        boundary=("timestamp", lambda s: s.iloc[-1].minute % 5 == 0))
    bars = bars[bars["boundary"]].drop(columns=["boundary"]).reset_index(drop=True)
    return bars


class Mirror:
    def __init__(self, bars):
        self.ts = pd.DatetimeIndex(bars["timestamp"])
        et = self.ts.tz_localize("UTC").tz_convert("America/New_York")
        self.minute = (et.hour * 60 + et.minute).to_numpy()
        self.day_id = (et.year * 10000 + et.month * 100 + et.day).to_numpy()
        self.o = bars["open"].to_numpy(float); self.h = bars["high"].to_numpy(float)
        self.l = bars["low"].to_numpy(float); self.c = bars["close"].to_numpy(float)
        prev = np.roll(self.c, 1); prev[0] = self.c[0]
        tr = np.maximum(self.h - self.l, np.maximum(np.abs(self.h - prev), np.abs(self.l - prev)))
        self.atr = pd.Series(tr).rolling(14, min_periods=1).mean().to_numpy()

    def signal(self, p):
        n = len(self.c); mech = int(p["mechanism"]); mode = int(p["entry_mode"])
        minute, c, atr = self.minute, self.c, self.atr
        sig = np.zeros(n, dtype=bool)
        if mech == 1:
            target = 660 if mode == 1 else (480 if mode == 2 else int(p["entry_start_et"]))
            sig = (minute == target) & np.isin(self.day_id, list(FOMC_DAYS))
        elif mech == 2:
            bpd = int(p["bars_per_day"]); back = 3 * bpd
            thr = 0.015 if mode == 1 else float(p["stretch_mult"])
            imp = 0.025 if mode == 2 else float(p["aux_mult"])
            prior_high = pd.Series(self.h).rolling(24).max().shift(1).to_numpy()
            sig = ((minute >= p["entry_start_et"]) & (minute <= p["entry_end_et"])
                   & (c / np.roll(c, back) - 1.0 < -thr)
                   & (c / np.roll(c, 6) - 1.0 > imp) & (c > prior_high))
            sig[:back + 26] = False
        elif mech == 3:
            # lunch high/low per ET day from bars evaluated 11:35..13:30
            df = pd.DataFrame({"day": self.day_id, "minute": minute, "h": self.h, "l": self.l})
            lunch = df[(df.minute > 690) & (df.minute <= 810)].groupby("day").agg(lh=("h", "max"), ll=("l", "min"))
            lh = df["day"].map(lunch["lh"]).to_numpy(); ll = df["day"].map(lunch["ll"]).to_numpy()
            buf = float(p["aux_mult"]) * atr if mode == 2 else 0.0
            sig = (minute >= p["entry_start_et"]) & (minute <= p["entry_end_et"]) & (c > lh + buf)
            if mode != 1:
                sig &= (lh - ll) <= float(p["stretch_mult"]) * atr
            sig = np.nan_to_num(sig, nan=False)
        elif mech == 4:
            target = 630 if mode == 2 else int(p["entry_start_et"])
            sig = (self.day_id % 100 <= 3) & (minute == target)
            if mode == 1:
                bpd = int(p["bars_per_day"])
                sig &= c > np.roll(c, bpd); sig[:bpd + 1] = False
        elif mech == 5:
            target = 900 if mode == 1 else int(p["entry_start_et"])
            df = pd.DataFrame({"day": self.day_id, "minute": minute, "o": self.o, "h": self.h})
            sess = df[df.minute >= 570]
            first_open = sess.groupby("day")["o"].first()
            # day high up to current bar: cumulative max within day from 09:30
            df["dh"] = df.where(df.minute >= 570).groupby("day")["h"].cummax()
            do = df["day"].map(first_open).to_numpy(); dh = df["dh"].to_numpy()
            thr = 1.5 if mode == 2 else float(p["stretch_mult"])
            sig = (minute == target) & (c - do >= thr * atr) & (dh - c <= float(p["aux_mult"]) * atr)
            sig = np.nan_to_num(sig, nan=False)
        sig[:30] = False
        return sig

    def run(self, p):
        sig = self.signal(p); entries = []; trades = []
        state = 0; trades_today = 0; cur_day = None
        entry_idx = None; sl = tp = risk = None
        for i in range(len(self.c)):
            day = int(self.day_id[i])
            if cur_day is None or day != cur_day:
                if state == 1:
                    trades.append(self._trade(entry_idx, i, "TIME_EXIT", risk))
                    state = 0
                cur_day = day; trades_today = 0
                if state == 2: state = 0
            if i < 30: continue
            if state == 1:
                held = i - entry_idx + 1; label = None
                if self.minute[i] >= int(p["time_exit_et"]) or held > int(p["time_exit_bars"]):
                    label = "TIME_EXIT"
                elif self.c[i] >= tp: label = "TP"
                elif self.c[i] <= sl: label = "SL"
                if label:
                    trades.append(self._trade(entry_idx, i, label, risk))
                    state = 2 if trades_today >= int(p["max_trades_daily"]) else 0
                continue
            if state == 0 and trades_today < int(p["max_trades_daily"]) and sig[i]:
                risk = float(p["sl_mult"]) * self.atr[i]
                if risk <= 0: continue
                entry_idx = i; sl = self.c[i] - risk
                tp = self.c[i] + float(p["tp_mult"]) * self.atr[i]
                trades_today += 1; state = 1
                entries.append(i)
        return entries, trades, sig

    def _trade(self, ei, xi, label, risk):
        r = (self.c[xi] - self.c[ei]) / risk - 0.0001 * self.c[ei] / risk
        return dict(entry_index=int(ei), exit_index=int(xi), label=label, r_net=float(r))

def mirror_stats(mirror, p):
    entries, trades, sig = mirror.run(p)
    rs = [t["r_net"] for t in trades]
    wins = sum(r for r in rs if r > 0); losses = -sum(r for r in rs if r < 0)
    return dict(n=len(trades), exp_R=float(np.mean(rs)) if rs else None,
                pf_R=float(wins / losses) if losses > 0 else None,
                entries=len(entries)), entries, trades

def recall_stats(mirror, p, entries):
    sig = mirror.signal(p); horizon = int(p["time_exit_bars"])
    entry_set = set(entries); total = caught = 0
    for i in np.where(sig)[0]:
        tp = mirror.c[i] + float(p["tp_mult"]) * mirror.atr[i]
        end = min(len(mirror.c), i + 1 + horizon)
        if end > i + 1 and np.max(mirror.c[i + 1:end]) >= tp:
            total += 1
            if int(i) in entry_set: caught += 1
    return dict(total_opportunities=total, caught=caught,
                recall=(caught / total) if total else None)


def per_year(trades):
    out = {}
    for t in trades:
        y = str(t["Exit_Date"])[:4]
        out.setdefault(y, []).append(t)
    return {y: validation.compute_metrics(ts) for y, ts in sorted(out.items())}

def main():
    guard()
    prepared = []
    for job in JOBS:
        run_dir = os.path.join("runs", job["slug"])
        summary = json.load(open(os.path.join(run_dir, "summary.json")))
        job = dict(job, run_dir=run_dir, summary=summary,
                   params=summary["passing_params"],
                   manifest_path=os.path.join(run_dir,"state","split_manifest.json"),
                   ledger_path=os.path.join(run_dir,"state","trial_ledger.json"))
        assert summary["chosen"] == job["symbol"] and summary["passed"] == "baseline"
        man = data_split.read_manifest(job["manifest_path"])
        assert man["holdout_state"] == "locked", (job["slug"], man["holdout_state"])
        prepared.append(job)
    # Sanity: exact Stage 5 path, validation M1 only.
    for job in prepared:
        guard()
        loader = SplitAwareDataLoader(db_path="quant_vault.duckdb", manifest_path=job["manifest_path"])
        val = loader.get_bars(job["symbol"], "validation"); loader.close()
        val["timestamp"] = pd.to_datetime(val["timestamp"], utc=True).dt.tz_localize(None)
        val = val.sort_values("timestamp").drop_duplicates("timestamp")
        cls = getattr(strategy, job["class_name"])
        trades = validation.run_engine_backtest(cls, copy.deepcopy(job["params"]), job["symbol"], val, timeframe="5m", starting_balance=100000.0, friction_bps=0.5, leverage=10.0)
        m = validation.compute_metrics(trades)
        e = job["summary"]["baseline_metrics"]
        ok = (m["n_trades"]==e["n_trades"] and m["label_counts"]==e["label_counts"]
              and abs(m["win_rate"]-e["win_rate"])<1e-12
              and abs(m["expectancy"]-e["expectancy"])<1e-6
              and abs(m["expectancy_R"]-e["expectancy_R"])<1e-9
              and abs(m["profit_factor"]-e["profit_factor"])<1e-9
              and abs(m["total_pnl"]-e["total_pnl"])<1e-4)
        print("[SANITY]", job["slug"], ok, json.dumps(m), flush=True)
        if not ok:
            raise SystemExit("ABORT pre-unlock: sanity mismatch %s expected %s" % (job["slug"], e))
    print("[STAGE6] sanity PASS all; unlocking", flush=True)
    for job in prepared:
        guard()
        cls = getattr(strategy, job["class_name"])
        ledger = trial_ledger.load_ledger(job["ledger_path"])
        trials = trial_ledger.get_trial_count(ledger, strategy_id=job["slug"])
        adapted = {"baseline": dict(job["summary"]["baseline_metrics"],
                   recall=job["summary"].get("validation_recall",{}).get("recall"))}
        def backtest_fn(strategy_cls, params, symbol, bars_df, timeframe):
            _captured["m1"] = bars_df.copy()
            raw = validation.run_engine_backtest(strategy_cls, params, symbol, bars_df, timeframe=timeframe, starting_balance=100000.0, friction_bps=0.5, leverage=10.0)
            _captured["raw"] = raw
            return raw
        loader = SplitAwareDataLoader(db_path="quant_vault.duckdb", manifest_path=job["manifest_path"])
        report = holdout.run_holdout(loader, job["symbol"], cls, copy.deepcopy(job["params"]),
            validation_report=adapted, backtest_fn=backtest_fn, opportunity_fn=None,
            ledger=ledger, strategy_id=job["slug"], config_path=None,
            manifest_path=job["manifest_path"], timeframe="5m",
            starting_balance=100000.0, friction_bps=0.5, leverage=10.0,
            logs_dir=None, file_prefix=None)
        loader.close()
        logs_dir = os.path.join(job["run_dir"], "stage6"); os.makedirs(logs_dir, exist_ok=True)
        write_labeled_trade_log(_captured["raw"], "HOLDOUT_baseline", logs_dir=logs_dir)
        # Holdout recall: mirror on resampled holdout M1, same definition.
        m1 = _captured["m1"].copy()
        m1["timestamp"] = pd.to_datetime(m1["timestamp"], utc=True).dt.tz_localize(None)
        bars5 = resample_5m(m1.sort_values("timestamp").drop_duplicates("timestamp"))
        mir = Mirror(bars5); entries, _, _ = mir.run(job["params"])
        rec = recall_stats(mir, job["params"], entries)
        report["config_desc"] = job["config_desc"]; report["order"] = ORDER_NOTE
        report["sandbox_metrics"] = job["summary"]["sandbox_metrics"]
        report["validation_metrics"] = job["summary"]["baseline_metrics"]
        report["validation_recall"] = job["summary"].get("validation_recall")
        report["holdout_recall"] = rec; report["holdout_mirror_entries"] = len(entries)
        report["per_year"] = per_year(report["result"]["labelled_trades"])
        holdout.write_report(report, os.path.join(logs_dir, "holdout_report.json"))
        r = report["result"]; e = job["summary"]["baseline_metrics"]; s = job["summary"]["sandbox_metrics"]
        trial_ledger.add_stage_entry(ledger, job["slug"], 6,
            "Stage 6 (%s, %s): holdout n=%d win=%.4f exp_R=%.4f PF=%.4f pnl=%.2f dd=%.2f labels=%s recall=%s; validation n=%d exp_R=%.4f PF=%.4f; sandbox n=%d exp_R=%.4f PF=%.4f. Trials unchanged (%d). Holdout SPENT. Aman decides; nothing archived."
            % (job["config_desc"], ORDER_NOTE, r["n_trades"], r["win_rate"] or 0, r["expectancy_R"] or 0, r["profit_factor"] or 0, r["total_pnl"], r["max_drawdown"], r["label_counts"], rec["recall"], e["n_trades"], e["expectancy_R"], e["profit_factor"], s["n_trades"], s["expectancy_R"], s["profit_factor"], trials))
        trial_ledger.save_ledger(ledger, job["ledger_path"])
        man = data_split.read_manifest(job["manifest_path"]); assert man["holdout_state"]=="used"
        print("[STAGE6] DONE", job["slug"], json.dumps({k:r[k] for k in ("n_trades","win_rate","expectancy","expectancy_R","profit_factor","total_pnl","max_drawdown","label_counts")}), "recall", json.dumps(rec), "per_year", json.dumps(report["per_year"]), flush=True)
    return 0
if __name__ == "__main__":
    sys.exit(main())
