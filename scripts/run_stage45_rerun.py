"""Generic Stage 4/5 re-run driver (standalone, v2.16 no-wrapper rule).

Re-runs one frozen spec on a specified carried instrument through Stage 4
exploration diagnostics (mirror + kernel cross-check) and Stage 5 validation
(baseline first, then frozen variations, stop at first valid >=1.0 RR pass;
expectancy > 0 and PF > 1.0 net of 1bp round-trip costs). Stage 6 holdout
is NEVER run here.

EDIT FOR YOUR RE-RUN: the CONFIG block below.
Run from repo root:  python scripts/run_stage45_rerun.py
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
import strategy
import trial_ledger
from data_handler import SplitAwareDataLoader
from labeled_trade_log import write_labeled_trade_log
from validation import compute_metrics, run_engine_backtest

# --------------------------------------------------------------------------
# EDIT FOR YOUR RE-RUN
# --------------------------------------------------------------------------
SLUG = "intraday-cls-settlement-window-fade"
CLS_NAME = "Intraday_Cls_Settlement_Window_Fade"
SPEC_SYMBOL = "EURUSD"
CARRIED_SYMBOL = "USDJPY"   # corrected carried instrument; selection not re-opened
HISTORY_START = "2018-01-01"
HISTORY_END = "2026-12-03"
BASE_PARAMS = dict(atr_window=14, sl_mult=1.0, tp_mult=1.0, time_exit_bars=24,
                   entry_mode=0, risk_pct=0.01, bar_minutes=5, max_trades_daily=1,
                   entry_start_utc=0, entry_end_utc=1439, leverage=10.0,
                   mechanism=8, stretch_mult=1.5, aux_mult=0.0)
# Frozen variations recorded in the original run (stage4/variations.json).
VARIATIONS = [
    dict(kind="parameter", change={"tp_mult": [1.0, 1.5]},
         reason="Stage 4 MFE/MAE horizon diagnostics: test 1.5R target (RR 1.5) vs 1.0R baseline"),
    dict(kind="parameter", change={"stretch_mult": [1.5, 1.875]},
         reason="Stage 4 carried entry produced 399 sandbox entries; raise stretch threshold to test stronger setups only"),
    dict(kind="parameter", change={"time_exit_bars": [24, 36]},
         reason="Stage 4 horizon diagnostics: test longer 36-bar holding window for slower unwind"),
]
# --------------------------------------------------------------------------

RUN_DIR = os.path.join("runs", SLUG)
CACHE_DIR = "/tmp/stage45_rerun_cache"
os.makedirs(CACHE_DIR, exist_ok=True)
_bars_cache = {}


def load_bars(manifest_path, symbol, part):
    key = (symbol, part)
    if key in _bars_cache:
        return _bars_cache[key]
    cache_file = os.path.join(CACHE_DIR, "%s_%s.pkl" % (symbol.replace(".", "_"), part))
    if os.path.exists(cache_file):
        df = pd.read_pickle(cache_file)
        _bars_cache[key] = df
        return df
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=manifest_path)
    m1 = loader.get_bars(symbol, part)
    loader.close()
    m1["timestamp"] = pd.to_datetime(m1["timestamp"], utc=True).dt.tz_localize(None)
    # Engine candle convention: candle labelled at boundary minute %5==0,
    # aggregating the M1 rows ending at that boundary.
    m1["label"] = (m1["timestamp"] - pd.Timedelta(minutes=1)).dt.floor("5min") + pd.Timedelta(minutes=5)
    df = m1.groupby("label").agg(open=("open", "first"), high=("high", "max"),
                                 low=("low", "min"), close=("close", "last")).reset_index()
    df = df.rename(columns={"label": "timestamp"}).dropna(subset=["close"])
    df.to_pickle(cache_file)
    _bars_cache[key] = df
    return df


def atr_series(df, window=14):
    h, l, c = df["high"].values, df["low"].values, df["close"].values
    pc = np.roll(c, 1)
    pc[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    return pd.Series(tr).rolling(window).mean().values


def mirror_directions(df, params):
    """Independent python mirror of the CLS mechanism branch (mechanism 8).

    Spec: 5m bars, CET clock (EU DST). At 12:00 CET bar close (09:00 CET in
    entry_mode 2): move = close - 07:00 CET close; fade |move| >= thr*ATR(14).
    entry_mode 1: threshold x0.75.
    """
    mode = int(params["entry_mode"])
    stretch = float(params["stretch_mult"])
    ts = pd.DatetimeIndex(df["timestamp"])
    close = df["close"].values
    atr = atr_series(df, int(params["atr_window"]))
    cet = ts.tz_localize("UTC").tz_convert(ZoneInfo("Europe/Berlin"))
    minute_cet = cet.hour * 60 + cet.minute
    entry_minute = 540 if mode == 2 else 720
    thr = stretch * 0.75 if mode == 1 else stretch
    back = (entry_minute - 420) // 5
    out = np.zeros(len(df), dtype=int)
    idx = np.where(minute_cet == entry_minute)[0]
    idx = idx[(idx >= 110) & (idx - back >= 0)]
    move = close[idx] - close[idx - back]
    a = atr[idx]
    ok = np.isfinite(a) & (a > 0)
    idx, move, a = idx[ok], move[ok], a[ok]
    out[idx[move >= thr * a]] = -1
    out[idx[move <= -thr * a]] = 1
    return out, atr


def mirror_simulate(df, params):
    """Close-based trade simulation mirroring kernel entry/exit rules."""
    triggers, atr = mirror_directions(df, params)
    ts = pd.DatetimeIndex(df["timestamp"])
    close = df["close"].values
    minute_utc = ts.hour * 60 + ts.minute
    dates = ts.date
    entries = []
    active = None
    trades_today = {}
    for i in range(len(df)):
        if active is not None:
            held = i - active["index"] + 1
            exit_now = False
            if dates[i] != active["date"] or minute_utc[i] >= 1375 or held > params["time_exit_bars"]:
                exit_now = True
            elif active["direction"] > 0 and (close[i] >= active["tp"] or close[i] <= active["sl"]):
                exit_now = True
            elif active["direction"] < 0 and (close[i] <= active["tp"] or close[i] >= active["sl"]):
                exit_now = True
            if exit_now:
                active = None
                continue
            continue
        if triggers[i] != 0 and minute_utc[i] < 1375:
            if trades_today.get(dates[i], 0) >= params["max_trades_daily"]:
                continue
            risk = params["sl_mult"] * atr[i]
            active = dict(index=i, direction=int(triggers[i]), date=dates[i],
                          entry_price=float(close[i]), risk=float(risk),
                          sl=float(close[i] - triggers[i] * risk),
                          tp=float(close[i] + triggers[i] * params["tp_mult"] * atr[i]))
            entries.append(active)
            trades_today[dates[i]] = trades_today.get(dates[i], 0) + 1
    opportunities = int(np.count_nonzero(triggers))
    return entries, opportunities, triggers, atr


def diagnostics(df, entries, horizon=24):
    close = df["close"].values
    rs = []
    for e in entries:
        j = e["index"] + horizon
        if j >= len(close):
            continue
        rs.append(e["direction"] * (close[j] - e["entry_price"]) / e["risk"]
                  - 0.0001 * e["entry_price"] / e["risk"])
    if not rs:
        return dict(n=0, mean_net_R=None, win_rate=None)
    return dict(n=len(rs), mean_net_R=float(np.mean(rs)),
                win_rate=float(np.mean([r > 0 for r in rs])))


def kernel_entries(cls, df, params, symbol):
    inst = cls(**dict(params, symbol=symbol))
    entries = []
    prev_units = 0.0
    for i, bar in enumerate(df.to_dict("records")):
        payload = inst.generate_signal(bar, 1000000.0)
        units = float(payload.get("target_units") or 0.0)
        if prev_units == 0.0 and abs(units) > 1e-8:
            entries.append((i, 1 if units > 0 else -1))
        prev_units = units
    return entries


def main():
    cls = getattr(strategy, CLS_NAME)
    for sub in ("specs", "state", "stage3", "stage4", "stage5"):
        os.makedirs(os.path.join(RUN_DIR, sub), exist_ok=True)
    manifest_path = os.path.join(RUN_DIR, "state", "split_manifest.json")
    ledger_path = os.path.join(RUN_DIR, "state", "trial_ledger.json")
    if not os.path.exists(manifest_path):
        split = data_split.compute_split(HISTORY_START, HISTORY_END)
        data_split.write_manifest(split, path=manifest_path)
    reg = strategy.register_baseline(cls, CARRIED_SYMBOL, BASE_PARAMS)
    print("registered", reg, flush=True)

    # Stage 4 on carried instrument: baseline + entry iterations diagnostics.
    df = load_bars(manifest_path, CARRIED_SYMBOL, "sandbox")
    stage4 = {}
    for mode in (0, 1, 2):
        p = dict(BASE_PARAMS, entry_mode=mode)
        entries, opps, _, _ = mirror_simulate(df, p)
        stage4[mode] = dict(n_entries=len(entries), opportunities=opps,
                            recall=(len(entries) / opps if opps else None),
                            diag24=diagnostics(df, entries, 24),
                            diag12=diagnostics(df, entries, 12), bars=len(df))
        print("stage4 %s mode%d n=%d opps=%d mean_net_R24=%s win24=%s"
              % (CARRIED_SYMBOL, mode, len(entries), opps,
                 stage4[mode]["diag24"]["mean_net_R"],
                 stage4[mode]["diag24"]["win_rate"]), flush=True)
    # Carry baseline entry unless it has no edge and an iteration beats it
    # (workflow entry-search rule; instrument selection not re-opened).
    carried_mode = 0
    base_score = stage4[0]["diag24"]["mean_net_R"]
    if base_score is None or base_score <= 0:
        cand = [(stage4[m]["diag24"]["mean_net_R"], m) for m in (1, 2)
                if stage4[m]["diag24"]["mean_net_R"] is not None
                and stage4[m]["n_entries"] >= 5]
        if cand and max(cand)[0] > (base_score if base_score is not None else -9.9):
            carried_mode = max(cand)[1]
    carried_params = dict(BASE_PARAMS, entry_mode=carried_mode)
    print("carried %s entry_mode=%d" % (CARRIED_SYMBOL, carried_mode), flush=True)

    # Kernel vs mirror cross-check on carried config (sandbox).
    mirror_entries, opps, _, _ = mirror_simulate(df, carried_params)
    k_entries = kernel_entries(cls, df, carried_params, CARRIED_SYMBOL)
    m_entries = [(e["index"], e["direction"]) for e in mirror_entries]
    mirror_match = (k_entries == m_entries)
    print("kernel-vs-mirror kernel=%d mirror=%d match=%s"
          % (len(k_entries), len(m_entries), mirror_match), flush=True)
    if not mirror_match:
        ks, ms = set(k_entries), set(m_entries)
        print("only-kernel=%s" % sorted(ks - ms)[:20], flush=True)
        print("only-mirror=%s" % sorted(ms - ks)[:20], flush=True)
        for i, d in sorted(ks - ms)[:5]:
            print("  kernel-only bar", i, df["timestamp"].iloc[i], "dir", d, flush=True)
        for i, d in sorted(ms - ks)[:5]:
            print("  mirror-only bar", i, df["timestamp"].iloc[i], "dir", d, flush=True)

    # Stage 3 smoke: engine on one sandbox month, carried config.
    warm_df = df[(df["timestamp"] >= "2019-04-01")
                 & (df["timestamp"] < "2019-07-01")].reset_index(drop=True)
    smoke_trades = run_engine_backtest(
        cls, dict(carried_params, symbol=CARRIED_SYMBOL), CARRIED_SYMBOL,
        warm_df, timeframe="5m", friction_bps=0.5, leverage=10.0)
    write_labeled_trade_log(smoke_trades, "SMOKE",
                            logs_dir=os.path.join(RUN_DIR, "stage3"))
    print("smoke engine trades=%d" % len(smoke_trades), flush=True)

    exploration = dict(strategy_id=SLUG, spec_symbol=SPEC_SYMBOL,
                       carried_symbol=CARRIED_SYMBOL,
                       carried_entry_mode=carried_mode,
                       note="Re-run 2026-12-16 on corrected carried instrument "
                            "USDJPY; original USOIL.cash result compromised by "
                            "mirror bug. Instrument selection not re-opened.",
                       stage4_by_entry_mode={str(k): v for k, v in stage4.items()},
                       kernel_mirror_match=mirror_match,
                       kernel_entries=len(k_entries),
                       mirror_entries=len(m_entries),
                       smoke_engine_trades=len(smoke_trades),
                       variations=VARIATIONS)
    with open(os.path.join(RUN_DIR, "stage4", "exploration_report.json"), "w") as f:
        json.dump(exploration, f, indent=2, default=str)
    with open(os.path.join(RUN_DIR, "stage4", "variations.json"), "w") as f:
        json.dump(VARIATIONS, f, indent=2)

    # Trial ledger: fresh for this re-run folder, noting original USOIL trials.
    if not os.path.exists(ledger_path):
        ledger = trial_ledger.new_ledger()
        trial_ledger.register_strategy(
            ledger, SLUG,
            "mean reversion, settlement-funding flow exhaustion fade (CLS)",
            spec_file="%s_baseline.md" % SLUG)
        trial_ledger.add_stage_entry(
            ledger, SLUG, 4,
            "Re-run 2026-12-16: Stage 4 on corrected carried USDJPY "
            "entry_mode %d; kernel-mirror match %s; original USOIL.cash "
            "run compromised by mirror bug (3 trials there, run folder "
            "trashed in cleanup, recoverable)." % (carried_mode, mirror_match))
        trial_ledger.save_ledger(ledger, ledger_path)

    # Stage 5 validation: baseline first, then variations, stop at first pass.
    val_df = load_bars(manifest_path, CARRIED_SYMBOL, "validation")
    val_entries, val_opps, _, _ = mirror_simulate(val_df, carried_params)
    recall = (len(val_entries) / val_opps) if val_opps else None
    configs = [("baseline", carried_params)]
    for j, var in enumerate(VARIATIONS, 1):
        p = copy.deepcopy(carried_params)
        for key, (_frm, to) in var["change"].items():
            p[key] = to
        configs.append(("variation_%d" % j, p))
    results = []
    passed = None
    ledger = trial_ledger.load_ledger(ledger_path)
    trial_ledger.record_dataset_use(ledger, SLUG, "%s:5m:validation" % CARRIED_SYMBOL)
    for name, p in configs:
        if passed is not None:
            results.append(dict(run=name, tested=False,
                                not_tested_reason="earlier configuration passed; testing stopped"))
            continue
        if name != "baseline":
            var = VARIATIONS[int(name.split("_")[1]) - 1]
            trial_ledger.add_trial(ledger, SLUG,
                                   "%s: %s" % (var["kind"], json.dumps(var["change"], sort_keys=True)),
                                   var["kind"], reason=var["reason"])
        trades = run_engine_backtest(cls, dict(p, symbol=CARRIED_SYMBOL),
                                     CARRIED_SYMBOL, val_df, timeframe="5m",
                                     friction_bps=0.5, leverage=10.0)
        metrics = compute_metrics(trades)
        rr = p["tp_mult"] / p["sl_mult"]
        gate_pass = bool(metrics["n_trades"] > 0 and metrics["expectancy"] is not None
                         and metrics["expectancy"] > 0
                         and ((metrics["profit_factor"] or 0) > 1.0 or metrics["profit_factor_unbounded"])
                         and rr >= 1.0)
        write_labeled_trade_log(trades, name.upper(),
                                logs_dir=os.path.join(RUN_DIR, "stage5"))
        results.append(dict(run=name, tested=True, params=p, rr=rr,
                            n_trades=metrics["n_trades"], win_rate=metrics["win_rate"],
                            expectancy=metrics["expectancy"],
                            expectancy_R=metrics["expectancy_R"],
                            profit_factor=metrics["profit_factor"],
                            total_pnl=metrics["total_pnl"],
                            max_drawdown=metrics["max_drawdown"],
                            label_counts=metrics["label_counts"],
                            gate_pass=gate_pass))
        print("stage5 %s n=%d win=%s exp_R=%s exp_$=%s PF=%s pass=%s"
              % (name, metrics["n_trades"], metrics["win_rate"],
                 metrics["expectancy_R"], metrics["expectancy"],
                 metrics["profit_factor"], gate_pass), flush=True)
        if gate_pass:
            passed = name
    trials = trial_ledger.get_trial_count(ledger, strategy_id=SLUG)
    trial_ledger.add_stage_entry(
        ledger, SLUG, 5,
        "Re-run Stage 5 on USDJPY: trial count %d; %s."
        % (trials, ("%s passed the gate" % passed) if passed
           else "no configuration passed the gate"))
    trial_ledger.save_ledger(ledger, ledger_path)
    report = dict(strategy_id=SLUG, symbol=CARRIED_SYMBOL,
                   carried_entry_mode=carried_mode, recall=recall,
                   validation_bars=len(val_df), results=results,
                   passed=passed, trial_count=trials, holdout_used=False)
    with open(os.path.join(RUN_DIR, "stage5", "validation_report.json"), "w") as f:
        json.dump(report, f, indent=2, default=str)
    print(json.dumps(dict(passed=passed, trials=trials, recall=recall,
                          mirror_match=mirror_match), indent=2), flush=True)


if __name__ == "__main__":
    main()
