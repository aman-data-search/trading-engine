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

STRATEGY_SHA256 = "471a1ee332951f1ac71005d4f48e625e9ea5faf25dbe8a7d4ddf2dd32f3a5dc9"
ORDER_NOTE = "joint holdout ordered by Aman 2026-12-24 02:11 PKT"
JOBS = [
 dict(slug="intraday-cushing-deliverable-squeeze-long", class_name="Intraday_Cushing_Deliverable_Squeeze_Long", symbol="BTCUSD", config_desc="baseline BTCUSD mechanism 23 RR 1.5 (spec USOIL.cash, off-home)"),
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


def _weekday(y, m, d):
    if m < 3: m += 12; y -= 1
    k, j = y % 100, y // 100
    return (d + (13 * (m + 1)) // 5 + k + k // 4 + j // 4 + 5 * j) % 7

def _is_holiday(y, m, d):
    wd = _weekday(y, m, d)
    if (m, d) in [(1,1),(7,4),(12,25)]: return True
    if m == 1 and wd == 2 and 15 <= d <= 21: return True
    if m == 2 and wd == 2 and 15 <= d <= 21: return True
    if m == 5 and wd == 2 and d >= 25: return True
    if m == 6 and d == 19 and y >= 2022: return True
    if m == 9 and wd == 2 and d <= 7: return True
    if m == 11 and wd == 5 and 22 <= d <= 28: return True
    a=y%19; b=y//100; c=y%100; dd=b//4; e=b%4; f=(b+8)//25; g=(b-f+1)//3
    h=(19*a+b-dd-g+15)%30; i=c//4; kk=c%4; l=(32+2*e+2*i-h-kk)%7
    mm=(a+11*h+22*l)//451; em=(h+l-7*mm+114)//31; ed=((h+l-7*mm+114)%31)+1
    gm, gd = em, ed-2
    if gd <= 0: gm, gd = 3, 31+gd
    return (m, d) == (gm, gd)

def _is_pre_holiday(y, m, d):
    import datetime as dt
    t = dt.date(y, m, d) + dt.timedelta(days=1)
    return _is_holiday(t.year, t.month, t.day)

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
        bpd = int(p["bars_per_day"]); c = self.c; minute = self.minute
        sig = np.zeros(n, dtype=bool)
        if mech == 1:
            thr = 0.005 if mode == 1 else float(p["stretch_mult"])
            ret = np.full(n, np.nan); ret[bpd:] = c[bpd:] / c[:-bpd] - 1.0
            above = np.zeros(n, dtype=bool); above[6:] = c[6:] > c[:-6]
            if mode == 2:
                sig = (minute == int(p["entry_start_et"])) & (ret >= thr) & above
            else:
                sig = (minute >= p["entry_start_et"]) & (minute <= p["entry_end_et"]) & (ret >= thr) & above
        elif mech == 2:
            target = 780 if mode == 2 else int(p["entry_start_et"])
            pre = np.array([_is_pre_holiday(int(d)//10000, (int(d)//100)%100, int(d)%100)
                            for d in self.day_id])
            sig = (minute == target) & pre
            if mode == 1:
                above = np.zeros(n, dtype=bool); above[bpd:] = c[bpd:] > c[:-bpd]
                sig &= above
        elif mech == 3:
            target = 900 if mode == 2 else int(p["entry_start_et"])
            reb = np.array([(int(d)//100)%100 in (3,6,9,12) and 15 <= int(d)%100 <= 21
                            and _weekday(int(d)//10000,(int(d)//100)%100,int(d)%100) == 6
                            for d in self.day_id])
            sig = (minute == target) & reb
            if mode != 1:
                back = (target - 570) // 5
                above = np.zeros(n, dtype=bool); above[back:] = c[back:] > c[:-back]
                sig &= above
        elif mech == 4:
            target = 780 if mode == 2 else int(p["entry_start_et"])
            thr = 0.0025 if mode == 1 else float(p["stretch_mult"])
            back = bpd - (955 - target) // 5
            pc = np.full(n, np.nan); pc[back:] = c[:-back] if back else c
            pp = np.full(n, np.nan); pp[back+bpd:] = c[:-(back+bpd)]
            sig = (minute == target) & (pc / pp - 1.0 <= -thr) & (c > pc)
        elif mech == 5:
            target = 510 if mode == 2 else int(p["entry_start_et"])
            thr = 0.0015 if mode == 1 else float(p["stretch_mult"])
            ret = np.full(n, np.nan); ret[bpd:] = c[bpd:] / c[:-bpd] - 1.0
            hr = np.full(n, np.nan); hr[12:] = c[12:] / c[:-12] - 1.0
            sig = (minute == target) & (ret <= -thr) & (hr >= float(p["aux_mult"]))
        elif mech == 6:
            target = 780 if mode == 2 else int(p["entry_start_et"])
            mo = (self.day_id // 100) % 100; dom = self.day_id % 100
            season = ((mo == 2) & (dom >= 15)) | (mo == 3) | (mo == 4) | ((mo == 5) & (dom <= 15))
            sig = (minute == target) & season
            if mode != 1:
                back = (target - 570) // 5
                up = np.zeros(n, dtype=bool); up[back:] = c[back:] / c[:-back] - 1.0 >= float(p["stretch_mult"])
                sig &= up
        elif mech == 7:
            target = 510 if mode == 2 else int(p["entry_start_et"])
            mo = (self.day_id // 100) % 100
            sig = (minute == target) & ((mo == 10) | (mo == 11))
            if mode != 1:
                up = np.zeros(n, dtype=bool); up[12:] = c[12:] / c[:-12] - 1.0 >= float(p["stretch_mult"])
                sig &= up
        elif mech == 8:
            mo = (self.day_id // 100) % 100; dom = self.day_id % 100
            last_dom = 15 if mode == 2 else 8
            sig = (minute == int(p["entry_start_et"])) & (mo == 1) & (dom >= 2) & (dom <= last_dom)
            if mode != 1:
                back = (int(p["entry_start_et"]) - 570) // 5
                up = np.zeros(n, dtype=bool); up[back:] = c[back:] / c[:-back] - 1.0 >= float(p["stretch_mult"])
                sig &= up
        elif mech == 9:
            target = 780 if mode == 2 else int(p["entry_start_et"])
            thr = 0.0015 if mode == 1 else float(p["stretch_mult"])
            back = (target - 570) // 5
            up = np.zeros(n, dtype=bool); up[back:] = c[back:] / c[:-back] - 1.0 >= thr
            sig = (minute == target) & up
        elif mech == 10:
            target = 600 if mode == 2 else int(p["entry_start_et"])
            thr = 0.004 if mode == 1 else float(p["stretch_mult"])
            up = np.zeros(n, dtype=bool); up[48:] = c[48:] / c[:-48] - 1.0 >= thr
            sig = (minute == target) & up
        elif mech == 11:
            target = 660 if mode == 2 else int(p["entry_start_et"])
            dom = self.day_id % 100
            thr = 0.0 if mode == 1 else float(p["stretch_mult"])
            back = (target - 570) // 5
            up = np.zeros(n, dtype=bool); up[back:] = c[back:] / c[:-back] - 1.0 >= thr
            sig = (minute == target) & (((dom >= 8) & (dom <= 10)) | ((dom >= 22) & (dom <= 24))) & up
        elif mech == 12:
            target = 660 if mode == 2 else int(p["entry_start_et"])
            dom = self.day_id % 100
            thr = 0.001 if mode == 1 else float(p["stretch_mult"])
            back = (target - 570) // 5
            up = np.zeros(n, dtype=bool); up[back:] = c[back:] / c[:-back] - 1.0 >= thr
            sig = (minute == target) & (dom >= 14) & (dom <= 16) & up
        elif mech == 13:
            target = 780 if mode == 2 else int(p["entry_start_et"])
            mo = (self.day_id // 100) % 100
            thr = 0.005 if mode == 1 else float(p["stretch_mult"])
            back = bpd - (955 - target) // 5
            pc = np.full(n, np.nan); pc[back:] = c[:-back]
            pp = np.full(n, np.nan); pp[back+bpd:] = c[:-(back+bpd)]
            sig = (minute == target) & (mo >= 8) & (mo <= 10) & (pc / pp - 1.0 >= thr) & (c > pc)
        elif mech == 14:
            target = 660 if mode == 2 else int(p["entry_start_et"])
            thr = 0.005 if mode == 1 else float(p["stretch_mult"])
            back = bpd - (955 - target) // 5
            pc = np.full(n, np.nan); pc[back:] = c[:-back]
            pp = np.full(n, np.nan); pp[back+bpd:] = c[:-(back+bpd)]
            sig = (minute == target) & (pc / pp - 1.0 >= thr) & (c > pc)
        elif mech == 15:
            target = 780 if mode == 2 else int(p["entry_start_et"])
            mo = (self.day_id // 100) % 100
            thr = 0.0015 if mode == 1 else float(p["stretch_mult"])
            back = (target - 570) // 5
            up = np.zeros(n, dtype=bool); up[back:] = c[back:] / c[:-back] - 1.0 >= thr
            sig = (minute == target) & ((mo == 12) | (mo <= 2)) & up
        sig[:2 * bpd + 30] = False
        return np.nan_to_num(sig, nan=False)

    def run(self, p):
        sig = self.signal(p); entries = []; trades = []
        state = 0; trades_today = 0; cur_day = None
        entry_idx = None; sl = tp = risk = None
        for i in range(len(self.c)):
            day = int(self.day_id[i])
            if cur_day is None or day != cur_day:
                if state == 1:
                    trades.append(self._trade(entry_idx, i, "TIME_EXIT", risk))
                cur_day = day; trades_today = 0
                if state == 2: state = 0
                if state == 1: state = 0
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
                trades_today += 1; state = 1; entries.append(i)
        return entries, trades, sig

    def _trade(self, ei, xi, label, risk):
        r = (self.c[xi] - self.c[ei]) / risk - 0.0001 * self.c[ei] / risk
        return dict(entry_index=int(ei), exit_index=int(xi), label=label, r_net=float(r))

def diagnostics(mirror, p):
    """Entry isolation edge + MFE/MAE on capped signal entries."""
    sig = mirror.signal(p); horizon = int(p["time_exit_bars"])
    seen = set(); idx = []
    for i in np.where(sig)[0]:
        d = int(mirror.day_id[i])
        if d in seen: continue
        seen.add(d); idx.append(int(i))
    rs, mfes, maes = [], [], []
    for i in idx:
        risk = float(p["sl_mult"]) * mirror.atr[i]
        if risk <= 0 or i + horizon >= len(mirror.c): continue
        end = i + horizon
        rs.append((mirror.c[end] - mirror.c[i]) / risk - 0.0001 * mirror.c[i] / risk)
        seg = mirror.c[i + 1:end + 1]
        mfes.append((seg.max() - mirror.c[i]) / risk)
        maes.append((mirror.c[i] - seg.min()) / risk)
    if not rs:
        return dict(n=0, edge_R=None, mean_mfe_R=None, mean_mae_R=None,
                    frac_mfe_tp=None, entries=len(idx))
    tp_r = float(p["tp_mult"]) / float(p["sl_mult"])
    return dict(n=len(rs), edge_R=float(np.mean(rs)),
                mean_mfe_R=float(np.mean(mfes)), mean_mae_R=float(np.mean(maes)),
                frac_mfe_tp=float(np.mean([x >= tp_r for x in mfes])),
                entries=len(idx))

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
        assert summary["chosen"] == job["symbol"] and summary["passed"] in ("baseline","V1")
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
        e = job["summary"]["validation_results"][job["summary"]["passed"]]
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
        adapted = {"baseline": dict(job["summary"]["validation_results"][job["summary"]["passed"]],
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
        write_labeled_trade_log(_captured["raw"], "HOLDOUT_" + job["summary"]["passed"], logs_dir=logs_dir)
        # Holdout recall: mirror on resampled holdout M1, same definition.
        m1 = _captured["m1"].copy()
        m1["timestamp"] = pd.to_datetime(m1["timestamp"], utc=True).dt.tz_localize(None)
        bars5 = resample_5m(m1.sort_values("timestamp").drop_duplicates("timestamp"))
        mir = Mirror(bars5); entries, _, _ = mir.run(job["params"])
        rec = recall_stats(mir, job["params"], entries)
        report["config_desc"] = job["config_desc"]; report["order"] = ORDER_NOTE
        report["sandbox_metrics"] = job["summary"].get("sandbox_passing_metrics") or job["summary"]["sandbox_metrics"]
        report["validation_metrics"] = job["summary"]["validation_results"][job["summary"]["passed"]]
        report["validation_recall"] = job["summary"].get("validation_recall")
        report["holdout_recall"] = rec; report["holdout_mirror_entries"] = len(entries)
        report["per_year"] = per_year(report["result"]["labelled_trades"])
        holdout.write_report(report, os.path.join(logs_dir, "holdout_report.json"))
        r = report["result"]; e = job["summary"]["validation_results"][job["summary"]["passed"]]; s = job["summary"].get("sandbox_passing_metrics") or job["summary"]["sandbox_metrics"]
        trial_ledger.add_stage_entry(ledger, job["slug"], 6,
            "Stage 6 (%s, %s): holdout n=%d win=%.4f exp_R=%.4f PF=%.4f pnl=%.2f dd=%.2f labels=%s recall=%s; validation n=%d exp_R=%.4f PF=%.4f; sandbox n=%d exp_R=%.4f PF=%.4f. Trials unchanged (%d). Holdout SPENT. Aman decides; nothing archived."
            % (job["config_desc"], ORDER_NOTE, r["n_trades"], r["win_rate"] or 0, r["expectancy_R"] or 0, r["profit_factor"] if r["profit_factor"] is not None else float("nan"), r["total_pnl"], r["max_drawdown"], r["label_counts"], rec["recall"], e["n_trades"], e["expectancy_R"], e["profit_factor"], s["n_trades"], s["expectancy_R"], s["profit_factor"] if s["profit_factor"] is not None else float("nan"), trials))
        trial_ledger.save_ledger(ledger, job["ledger_path"])
        man = data_split.read_manifest(job["manifest_path"]); assert man["holdout_state"]=="used"
        print("[STAGE6] DONE", job["slug"], json.dumps({k:r[k] for k in ("n_trades","win_rate","expectancy","expectancy_R","profit_factor","total_pnl","max_drawdown","label_counts")}), "recall", json.dumps(rec), "per_year", json.dumps(report["per_year"]), flush=True)
    return 0
if __name__ == "__main__":
    sys.exit(main())
