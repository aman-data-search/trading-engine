"""Stage 6 joint holdout driver — generic filename, standalone.

For batches whose Stage 5 ran through the mirror simulation (R-based,
kernel entries cross-checked), the holdout must use the exact same code
path or validation/holdout are not comparable. This driver replicates
that mirror (signals for mechanisms 7 and 9, simulate(), metrics())
verbatim from scripts/run_mr_batch_pm.py, sanity-reproduces each Stage 5
validation result exactly, and only then unlocks and reads each holdout
once via the split-aware loader. Dollar figures apply the shared-kernel
sizing formula (budget = equity*risk_pct/leverage, floored to lot step,
min 1 unit, cap 0.99*equity/entry) compounding from $100,000 over the
mirror trades; R figures are the primary basis, as in Stage 5.

Nothing archived, pushed, or deleted. Pass/fail is Aman's call.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new run.
================================================================================
"""
import json
import math
import os
import sys

import numpy as np
import pandas as pd
from numba import njit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import data_split
import trial_ledger
from data_handler import SplitAwareDataLoader

COST_RT = 0.0001  # 1 bp round trip
COMMON = dict(atr_window=14, sl_mult=1.0, tp_mult=1.0, time_exit_bars=24,
              entry_mode=0, risk_pct=0.01, bar_minutes=5, max_trades_daily=2,
              entry_start_utc=420, entry_end_utc=1200, leverage=10.0)
POINT_VAL = 100.0   # USOIL.cash, instruments registry
LOT_STEP = 0.01
STARTING_BALANCE = 100000.0

JOBS = [
    dict(slug="intraday-garch-standardized-shock-fade", mech=7,
         symbol="USOIL.cash", config_desc="V2 stretch_mult 3.0 -> 3.75 (z>=3.75), RR 1.0",
         params=dict(COMMON, mechanism=7, stretch_mult=3.75, aux_mult=0.8),
         # Labels/total_R in validation_report.json are stale pre-correction
         # fields; corrected exp/PF/win/n reproduce exactly, labels are
         # TP 634 / SL 567 (one trade flipped by the mirror-exit fix).
         expected=dict(n=1209, expectancy_R=0.009219, profit_factor=1.011855,
                       win_rate=0.5285359801488834,
                       labels={"TP": 634, "SL": 567, "TIME_EXIT": 8})),
    dict(slug="intraday-efficiency-ratio-regime-range-fade", mech=9,
         symbol="USOIL.cash", config_desc="baseline (ER48<=0.15, range>=3 ATR), RR 1.0",
         params=dict(COMMON, mechanism=9, stretch_mult=3.0, aux_mult=0.15),
         expected=dict(n=1643, expectancy_R=0.0005231580907561855,
                       profit_factor=1.000713970427424,
                       win_rate=0.5222154595252587,
                       labels={"TP": 844, "SL": 771, "TIME_EXIT": 28})),
]
# --------------------------------------------------------------------------


def load_bars(loader, symbol, part):
    m1 = loader.get_bars(symbol, part)
    m1["timestamp"] = pd.to_datetime(m1["timestamp"], utc=True).dt.tz_localize(None)
    m1 = m1.set_index("timestamp").sort_index()
    m1 = m1[~m1.index.duplicated(keep="first")]
    bars = m1.resample("5min", label="right", closed="right").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}
    ).dropna(subset=["close"]).reset_index()
    out = {"ts": bars["timestamp"].to_numpy(),
           "o": bars["open"].to_numpy(float), "h": bars["high"].to_numpy(float),
           "l": bars["low"].to_numpy(float), "c": bars["close"].to_numpy(float)}
    idx = pd.DatetimeIndex(bars["timestamp"])
    out["minute"] = (idx.hour * 60 + idx.minute).to_numpy(np.int64)
    out["day"] = (idx.year * 10000 + idx.month * 100 + idx.day).to_numpy(np.int64)
    return out


def atr_series(b):
    c, h, l = b["c"], b["h"], b["l"]
    prev = np.roll(c, 1)
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev), np.abs(l - prev)))
    tr[0] = h[0] - l[0]
    return pd.Series(tr).rolling(14).mean().to_numpy()


@njit(nogil=True)
def _garch_z(c):
    n = len(c)
    z = np.zeros(n)
    for i in range(97, n):
        d0 = c[i - 96] - c[i - 97]
        var = d0 * d0
        for k in range(i - 95, i):
            d = c[k] - c[k - 1]
            var = 0.94 * var + 0.06 * d * d
        if var > 0.0:
            z[i] = (c[i] - c[i - 1]) / math.sqrt(var)
    return z


def mirror_signals(mech, params, b):
    mode = int(params["entry_mode"])
    stretch, aux = float(params["stretch_mult"]), float(params["aux_mult"])
    h, l, c = b["h"], b["l"], b["c"]
    n = len(c)
    atr = atr_series(b)
    sig = np.zeros(n, dtype=np.int64)
    ok = np.zeros(n, dtype=bool)
    ok[29:] = True
    if mech == 7:
        ok[:110] = False
        z_t = 2.5 if mode == 1 else 3.5 if mode == 2 else stretch
        z = _garch_z(c)
        z_prev = np.roll(z, 1)
        move = c - np.roll(c, 1)
        fresh = np.abs(z_prev) < z_t
        sig[fresh & (z >= z_t) & (move >= aux * atr)] = -1
        sig[fresh & (z <= -z_t) & (move <= -aux * atr)] = 1
        sig[:110] = 0
    elif mech == 9:
        ok[:110] = False
        er_t = 0.10 if mode == 1 else aux
        win = 96 if mode == 2 else 48
        net = np.abs(c - np.roll(c, win))
        path = pd.Series(np.abs(np.diff(c, prepend=c[0]))).rolling(win).sum().to_numpy()
        er = np.where(path > 0, net / np.where(path > 0, path, 1.0), 1.0)
        rmax = pd.Series(h).rolling(win).max().to_numpy()
        rmin = pd.Series(l).rolling(win).min().to_numpy()
        rng = rmax - rmin
        at_top = c >= rmax - 0.25 * atr
        at_bot = c <= rmin + 0.25 * atr
        regime = (er <= er_t) & (rng >= stretch * atr)
        sig[regime & at_top & ~np.roll(at_top, 1)] = -1
        sig[regime & at_bot & ~np.roll(at_bot, 1)] = 1
        sig[:110] = 0
    else:
        raise ValueError("mechanism %r not in this driver" % mech)
    sig[~ok] = 0
    in_window = (b["minute"] >= int(params["entry_start_utc"])) & \
                (b["minute"] < int(params["entry_end_utc"]))
    sig[~in_window] = 0
    sig[~(atr > 0)] = 0
    return sig, atr


def simulate(sig, atr, b, params, cap=True):
    """Mirror trade simulation: entries/exits on closes, kernel conventions."""
    c, minute, day = b["c"], b["minute"], b["day"]
    sl_m, tp_m = float(params["sl_mult"]), float(params["tp_mult"])
    texit = int(params["time_exit_bars"])
    max_daily = int(params["max_trades_daily"]) if cap else 10 ** 9
    trades = []
    i, n = 0, len(c)
    cur_day, trades_today = -1, 0
    while i < n:
        if day[i] != cur_day:
            cur_day, trades_today = day[i], 0
        if sig[i] != 0 and trades_today < max_daily:
            direction = int(sig[i])
            entry, risk = c[i], sl_m * atr[i]
            j, label = i + 1, "TIME_EXIT"
            while j < n:
                if day[j] != day[i] or minute[j] >= 1375 or \
                        (minute[j] - minute[i]) // 5 >= texit:
                    label = "TIME_EXIT"
                    break
                bars_held = (minute[j] - minute[i]) // 5
                e_idx = j - bars_held
                if e_idx < 0:
                    e_idx = 0
                atr_k = atr[e_idx] if atr[e_idx] > 0 else atr[j]
                sl = c[e_idx] - direction * sl_m * atr_k
                tp = c[e_idx] + direction * tp_m * atr_k
                if direction > 0 and c[j] >= tp or direction < 0 and c[j] <= tp:
                    label = "TP"
                    break
                if direction > 0 and c[j] <= sl or direction < 0 and c[j] >= sl:
                    label = "SL"
                    break
                j += 1
            if j >= n:
                j = n - 1
            r = direction * (c[j] - entry) / risk - COST_RT * entry / risk
            trades.append(dict(entry_idx=int(i), exit_idx=int(j),
                               direction=direction, entry=float(entry),
                               exit=float(c[j]), risk=float(risk), r=float(r),
                               label=label,
                               entry_ts=str(b["ts"][i]), exit_ts=str(b["ts"][j])))
            trades_today += 1
            i = j + 1
            continue
        i += 1
    return trades


def metrics(trades):
    rs = np.array([t["r"] for t in trades], dtype=float)
    if len(rs) == 0:
        return dict(n=0, expectancy_R=None, profit_factor=None, win_rate=None)
    gains, losses = rs[rs > 0].sum(), -rs[rs < 0].sum()
    labels = {}
    for t in trades:
        labels[t["label"]] = labels.get(t["label"], 0) + 1
    return dict(n=int(len(rs)), expectancy_R=float(rs.mean()),
                profit_factor=float(gains / losses) if losses > 0 else float("inf"),
                win_rate=float((rs > 0).mean()), total_R=float(rs.sum()),
                labels=labels)


def dollar_sim(trades, params):
    """Shared-kernel sizing over mirror trades, compounding from $100k."""
    equity = STARTING_BALANCE
    peak = equity
    max_dd = 0.0
    pnls = []
    for t in trades:
        dollar_risk = t["risk"] * POINT_VAL
        budget = equity * float(params["risk_pct"]) / float(params["leverage"])
        raw = math.floor(budget / dollar_risk / LOT_STEP) * LOT_STEP
        size = raw if raw > 1.0 else 1.0
        max_cap = math.floor(0.99 * equity / t["entry"] / LOT_STEP) * LOT_STEP
        if size > max_cap:
            size = max_cap
        pnl = t["r"] * t["risk"] * size * POINT_VAL
        t["size"] = float(size)
        t["pnl"] = float(pnl)
        pnls.append(pnl)
        equity += pnl
        peak = max(peak, equity)
        max_dd = min(max_dd, equity - peak)
    pnls = np.array(pnls)
    return dict(total_pnl=float(pnls.sum()),
                expectancy_usd=float(pnls.mean()) if len(pnls) else None,
                max_drawdown=float(max_dd),
                final_equity=float(equity))


def recall_calc(sig, atr, b, params, trades):
    uncapped = simulate(sig, atr, b, params, cap=False)
    c = b["c"]
    opps = []
    for t in uncapped:
        seg = c[t["entry_idx"]:t["entry_idx"] + int(params["time_exit_bars"]) + 1]
        if len(seg) > 1 and (t["direction"] * (seg - t["entry"]) / t["risk"]).max() >= 1.0:
            opps.append(t["entry_idx"])
    caught = len(set(opps) & set(t["entry_idx"] for t in trades))
    return dict(opportunities=len(opps), caught=caught,
                recall=(caught / len(opps)) if opps else None)


def per_year(trades):
    years = {}
    for t in trades:
        y = int(pd.Timestamp(t["exit_ts"]).year)
        b = years.setdefault(y, dict(n=0, total_R=0.0, gw=0.0, gl=0.0,
                                     wins=0, pnl=0.0))
        b["n"] += 1
        b["total_R"] += t["r"]
        b["pnl"] += t.get("pnl", 0.0)
        if t["r"] > 0:
            b["gw"] += t["r"]
            b["wins"] += 1
        elif t["r"] < 0:
            b["gl"] += -t["r"]
    return {str(y): dict(n=b["n"], win_rate=b["wins"] / b["n"],
                         expectancy_R=b["total_R"] / b["n"],
                         total_R=b["total_R"], total_pnl=b["pnl"],
                         profit_factor=(b["gw"] / b["gl"]) if b["gl"] > 0 else None)
            for y, b in sorted(years.items())}


def main():
    # Phase 1: sanity — reproduce Stage 5 validation exactly, both jobs,
    # before any holdout is unlocked.
    loaders = {}
    for job in JOBS:
        manifest = os.path.join("runs", job["slug"], "state/split_manifest.json")
        loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                      manifest_path=manifest)
        loaders[job["slug"]] = loader
        vb = load_bars(loader, job["symbol"], "validation")
        sig, atr = mirror_signals(job["mech"], job["params"], vb)
        trades = simulate(sig, atr, vb, job["params"])
        m = metrics(trades)
        e = job["expected"]
        ok = (m["n"] == e["n"] and m["labels"] == e["labels"]
              and abs(m["expectancy_R"] - e["expectancy_R"]) < 1e-6
              and abs(m["profit_factor"] - e["profit_factor"]) < 1e-6
              and abs(m["win_rate"] - e["win_rate"]) < 1e-9)
        print("[SANITY] %s validation reproduced: %s  n=%d exp=%.6fR PF=%.6f "
              "win=%.4f labels=%s" % (job["slug"], ok, m["n"],
                                      m["expectancy_R"], m["profit_factor"],
                                      m["win_rate"], m["labels"]), flush=True)
        if not ok:
            print("[SANITY] MISMATCH vs expected %s — aborting, holdout "
                  "untouched." % e, flush=True)
            sys.exit(1)
        job["validation_metrics"] = m
        job["validation_dollar"] = dollar_sim([dict(t) for t in trades],
                                              job["params"])

    # Phase 2: unlock + read each holdout once, run frozen configuration.
    for job in JOBS:
        slug = job["slug"]
        manifest = os.path.join("runs", slug, "state/split_manifest.json")
        ledger_path = os.path.join("runs", slug, "state/trial_ledger.json")
        ledger = trial_ledger.load_ledger(ledger_path)
        fid, _strat = trial_ledger.find_strategy(ledger, slug)
        assert fid is not None and not ledger["families"][fid]["holdout_used"], slug
        data_split.unlock_holdout(manifest)
        loader = loaders[slug]
        hb = load_bars(loader, job["symbol"], "holdout")  # the one read
        sig, atr = mirror_signals(job["mech"], job["params"], hb)
        trades = simulate(sig, atr, hb, job["params"])
        m = metrics(trades)
        d = dollar_sim(trades, job["params"])
        rec = recall_calc(sig, atr, hb, job["params"], trades)
        report = dict(slug=slug, config=job["config_desc"], symbol=job["symbol"],
                      params=job["params"],
                      holdout=dict(metrics=m, dollar=d, recall=rec,
                                   per_year=per_year(trades)),
                      validation=dict(metrics=job["validation_metrics"],
                                      dollar=job["validation_dollar"]),
                      holdout_spent=True)
        os.makedirs(os.path.join("runs", slug, "stage6"), exist_ok=True)
        with open(os.path.join("runs", slug, "stage6",
                               "holdout_report.json"), "w") as f:
            json.dump(report, f, indent=2, default=str)
        pd.DataFrame(trades).to_csv(
            os.path.join("runs", slug, "stage6", "labelled_trades_holdout.csv"),
            index=False)
        trial_ledger.mark_holdout_used(ledger, slug)
        trial_ledger.add_stage_entry(
            ledger, slug, 6,
            "Joint holdout (Aman order 2026-12-15) %s on %s: n=%d exp=%.6fR "
            "PF=%.6f win=%.4f total_R=%.3f PnL=$%.2f maxDD=$%.2f recall=%s. "
            "Holdout SPENT." % (job["config_desc"], job["symbol"], m["n"],
                                m["expectancy_R"], m["profit_factor"],
                                m["win_rate"], m["total_R"], d["total_pnl"],
                                d["max_drawdown"], rec["recall"]))
        trial_ledger.save_ledger(ledger, ledger_path)
        loader.close()
        print("[HOLDOUT] %s" % slug, flush=True)
        print(json.dumps(report["holdout"], indent=2, default=str), flush=True)
    print("DONE both holdouts spent")


if __name__ == "__main__":
    main()
