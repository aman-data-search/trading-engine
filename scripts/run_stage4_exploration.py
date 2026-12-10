"""Stage 4 exploration driver — Intraday First Hour Momentum Continuation Short.

Stage 4 is where the entry and the instrument are found, on the sandbox
only. Nothing here is proof that the strategy works. Proof comes later,
on validation and holdout. This stage is for learning and searching.

What it does, in order (workflow v2.9-v2.13, master plan Section 3.18):
1. Baseline entry, spec instrument. Run the baseline entry (entry
   isolation: no SL / TP / filters, fixed exit after a set number of
   bars) on the instrument named in the spec.
2. Baseline entry, same class. Run the same baseline entry on the other
   instruments in the strategy's class (momentum).
3. Decide the instrument. Carry forward ONE instrument — the one where
   the baseline entry shows an edge. If it has an edge on more than one,
   take the best. If it has no edge on any, carry forward the instrument
   where it performed best by the exploration diagnostics; the spec
   instrument is the tiebreak. When diagnostics are close (within 0.05 R
   at the edge horizon), prefer a non-US100 instrument; US100 only if
   clearly the best. (Confirmed by Aman 2026-12-08 as the best-performer
   rule; the non-US100 preference is this run's documented tiebreak.)
4. If the baseline entry has an edge on the chosen instrument, it is the
   entry. No iterations are needed.
5. If not, up to 2 NEW entries, from the paper's observations and domain
   knowledge of the chosen instrument, tested on that instrument ONLY.
   At most 3 entries total, baseline included.
6. NOTHING is killed in Stage 4 (v2.9): the best entry is carried forward
   to Stage 5 regardless of whether it showed an edge. If no entry showed
   an edge, fall back to the baseline (best entry) and still create the
   2-3 variations from it.

What counts as an edge: the entry shows a positive average move net of
costs at the holding horizon (entry isolation). The bar is expectancy > 0
and nothing else — any positive mean net move counts as an edge (v2.10:
the 0.05R strictness bar was removed). See EDGE_BAR_R below. The edge
horizon for this strategy is EDGE_HORIZON = 6 bars: the hypothesis is
further downside over the last half-hour (15:30-16:00 ET, six 5-minute
bars after the 15:30 entry bar).

Cross-checks (this strategy has two independent implementations of the
same state machine, and they must agree):
- Python scan vs class: the driver's pure-Python first-hour state machine
  (ET clock, 10:00 ET bar records r1, 15:30 ET entry, SL/TP/time exits
  simulated on 5-minute closes) must produce exactly the same entries
  as extract_entries() driving the strategy class through
  generate_signal. Any mismatch is a bug, not a judgement call.
- JIT engine vs Python scan: the Stage 3 smoke labelled log (engine JIT
  path, one month) must match the Python scan on the same window: same
  signal timestamps, same direction, same SL/TP levels.

Opportunity set (Section 3.7), defined from price alone first: one
opportunity per uncapped setup (a signal day — first-half-hour return
below -0.10% — ignoring the 1/day cap, which never binds here since
there is only one 15:30 bar per day) whose take-profit level (entry -
1.0R) was reached within 6 bars after the entry bar. Recall is the
fraction of those opportunities the (capped) baseline entry caught. A
missed opportunity is "blocked_by_daily_cap" when 1 entry already fired
that ET day (which should not happen: at most one signal per day), else
"no_entry" (which should not happen either: the class fires on every
signal day unless the 10:00 bar is missing).

What it does not do: no formal optimisation, no parameter grid, no
picking the best setting, no walk-forward tuning, no backtest for profit
as a verdict, no testing on validation or holdout. No variation is tested
here — variations are only written down after an entry passes, and tested
later on validation. New entries ARE tested here, because the exploration
set is the search ground.

Outputs: an exploration report (JSON + text) in the run folder, with the
per-instrument entry-search summary, the chosen instrument, the
iteration results, and the carried-forward entry. A Stage 4 ledger entry
records the outcome with its measured numbers.

Run from the repo root with the venv:
    python scripts/run_stage4_exploration.py

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
================================================================================
"""
import copy
import csv
import json
import math
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root (this script lives in scripts/)

from data_handler import SplitAwareDataLoader, StatefulStreamResampler
from strategy import (resolve_instrument_economics,
                      BARS_PER_DAY_BY_SYMBOL)
import strategy
import exploration
from exploration import explore, extract_entries, entry_isolation
import trial_ledger

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY (see the instructions in the docstring above)
# --------------------------------------------------------------------------
STRATEGY_ID = "intraday-first-hour-momentum-continuation-short"
RUN_FOLDER = "runs/intraday-first-hour-momentum-continuation-short/stage4"
SPEC_SYMBOL = "US100.cash"                # instrument named in the spec
STRATEGY_CLASS_NAME = "Intraday_First_Hour_Momentum_Continuation_Short"   # baseline class in strategy.py
INSTRUMENT_CLASS = "momentum"             # "momentum" or "mean-reverting"
CLASS_INSTRUMENTS = ["US100.cash", "BTCUSD", "XAUUSD", "USOIL.cash"]
TIMEFRAME = "5m"                          # bar timeframe the strategy uses
COST_BPS_ROUND_TRIP = 1.0                 # round-trip cost, basis points
EDGE_BAR_R = 0.0                          # edge bar, in R (6-bar net) — v2.10: expectancy > 0, nothing else
EDGE_HORIZON = 6                          # holding horizon, bars (30 minutes: 15:30-16:00 ET)
CLOSE_PREFERENCE_R = 0.05                 # "close" diagnostics: prefer non-US100 within this R
LEDGER_PATH = "runs/intraday-first-hour-momentum-continuation-short/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-first-hour-momentum-continuation-short/state/split_manifest.json"
SMOKE_LABELLED_LOG = "runs/intraday-first-hour-momentum-continuation-short/stage3/single_run_FIRSTHOUR_SMOKE_labeled_trade_log.csv"
REPORT_JSON = "runs/intraday-first-hour-momentum-continuation-short/stage4/exploration_report_firsthour.json"
REPORT_TXT = "runs/intraday-first-hour-momentum-continuation-short/stage4/exploration_report_firsthour.txt"
# Baseline parameters (the frozen spec's values). The class resolves
# bars_per_day / point_val from the symbol at __init__ time; the scan
# uses the same resolved values (see main(): params are overridden to
# the chosen symbol's resolved values before the cross-check).
BASE_PARAMS = {
    'first_half_hour_end_et': 600,
    'entry_minute_et': 930,
    'time_exit_et': 960,
    'r1_threshold': -0.001,
    'sl_mult': 1.0,
    'tp_mult': 1.0,
    'time_exit_bars': 6,
    'risk_pct': 0.01,
    'bar_minutes': 5,
    'max_trades_daily': 1,
    'bars_per_day': 255,
    'point_val': 1.0,
    'lot_step': 0.01,
    'leverage': 1.0,
}
# Entry-risk bucket edges (points) per instrument, for the report only.
RISK_THRESHOLDS = {
    "US100.cash": [10.0, 25.0, 50.0, 100.0],
    "BTCUSD": [100.0, 500.0, 1000.0, 2000.0],
    "XAUUSD": [1.0, 5.0, 10.0, 20.0],
    "USOIL.cash": [0.1, 0.5, 1.0, 2.0],
}
# --------------------------------------------------------------------------

STRATEGY_CLASS = getattr(strategy, STRATEGY_CLASS_NAME)
# Derived from TIMEFRAME: the resampler wants "5m".
RESAMPLE_TARGET = TIMEFRAME


class ResampledLoader:
    """Adapter: serves pre-resampled 5m bars through the loader interface.

    exploration.explore() fetches bars via loader.get_bars(symbol, "sandbox");
    this adapter returns the 5-minute bars resampled from the sandbox M1
    bars with the engine's own resampler. It never touches any other part.
    """

    def __init__(self, bars_df, symbol):
        self._bars_df = bars_df
        self._symbol = symbol

    def get_bars(self, symbol, part):
        if part != "sandbox":
            raise ValueError("ResampledLoader serves the sandbox only, not %r" % part)
        if symbol != self._symbol:
            raise ValueError("ResampledLoader serves %s only, not %r" % (self._symbol, symbol))
        return self._bars_df


def load_sandbox_m1(symbol):
    """Sandbox M1 bars for one instrument, timestamps as naive UTC.

    The manifest path is this run's own manifest — the loader default
    points at runs/orb30, whose holdout is already used.
    """
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=MANIFEST_PATH)
    m1 = loader.get_bars(symbol, "sandbox")
    # DuckDB returns timestamps in the session timezone (PKT in this shell);
    # normalize to UTC clock readings, as the engine's matrix does.
    m1["timestamp"] = pd.to_datetime(m1["timestamp"], utc=True).dt.tz_localize(None)
    return m1


def resample_5m(m1):
    """M1 -> 5m with the engine's StatefulStreamResampler.

    A candle completes on the M1 tick whose minute is divisible by 5 and
    aggregates the M1 rows since the previous boundary, including the
    boundary tick — the engine's convention. Timestamp is the boundary
    tick's (naive UTC) timestamp.
    """
    resampler = StatefulStreamResampler(target_timeframe=RESAMPLE_TARGET)
    bars = []
    for ts, o, h, l, c in zip(m1["timestamp"], m1["open"], m1["high"],
                             m1["low"], m1["close"]):
        out = resampler.process_minute_tick(ts, float(o), float(h),
                                            float(l), float(c), 0.0)
        if out["is_complete"]:
            bars.append({
                "timestamp": pd.Timestamp(out["timestamp"]).to_pydatetime(),
                "open": float(out["open"]),
                "high": float(out["high"]),
                "low": float(out["low"]),
                "close": float(out["close"]),
            })
    return bars


def _et_clock(bars):
    """ET minute-of-day and ET date per bar (naive UTC timestamps).

    The kernel runs on the ET clock: naive timestamps are UTC clock
    readings, converted to America/New_York (DST handled by the tz
    database) — the same conversion generate_signal and the engine use.
    """
    minutes = []
    days = []
    for b in bars:
        dt_et = pd.Timestamp(b["timestamp"]).tz_localize("UTC").tz_convert("America/New_York")
        minutes.append(int(dt_et.hour) * 60 + int(dt_et.minute))
        days.append(dt_et.date())
    return minutes, days


# ==========================================================================
# PURE-PYTHON SETUP SCAN — a mirror of the first-hour state machine in
# strategy.py (Intraday_First_Hour_Momentum_Continuation_Short.evaluate_jit).
# Per ET day: the close of the last bar of the prior ET day is the
# previous day's close; at the 10:00 ET bar r1 = close(10:00) / prev_close
# - 1 is recorded; at the 15:30 ET bar, if r1 < r1_threshold, enter short
# at the close with SL = entry + |r1| x entry and TP = entry - 1.0 x R.
# Same exits (SL / TP / 16:00 ET cutoff / 6-bar time exit / ET
# day-boundary flatten) simulated on 5-minute closes. The cross-check in
# main() proves the two agree on real data. Bars before index 9 are
# skipped, mirroring generate_signal's len(bar_buffer) < 10 guard.
# ==========================================================================
def _size_for_entry(params, allocated_equity, risk, close_price):
    """Spec sizing (same formula as the kernel): 1% equity risk, capped at
    the purchasing power. Returns the signed target units (negative = short)
    or 0.0 when the size is below the lot step."""
    point_val = float(params.get("point_val", 1.0))
    lot_step = float(params.get("lot_step", 0.01))
    risk_pct = float(params.get("risk_pct", 0.01))
    leverage = float(params.get("leverage", 1.0))
    if allocated_equity <= 0.0 or risk <= 0.0:
        return 0.0
    dollar_risk_per_unit = risk * point_val
    cash_risk_budget = allocated_equity * risk_pct / leverage
    raw_units = math.floor(cash_risk_budget / dollar_risk_per_unit) if dollar_risk_per_unit > 0.0 else 0.0
    spec_size = raw_units if raw_units > 1.0 else 1.0
    max_cap_units = math.floor(((allocated_equity * 0.99) / close_price) / lot_step) * lot_step
    target_u = spec_size if spec_size <= max_cap_units else max_cap_units
    return -target_u if target_u >= lot_step else 0.0


def _run_state_machine(bars, et_min, et_day, params, cap_daily=True,
                       allocated_equity=100000.0):
    """First-hour state machine, mirroring evaluate_jit.

    States: flat (per-day r1 tracking) and active (a short open, with its
    entry-anchored SL/TP). Day change resets the machine to flat (an open
    position is flattened as a time exit on the first bar of the new ET
    day, exactly as the kernel's day-boundary reset). Bars before index 9
    are skipped, mirroring generate_signal's len(bar_buffer) < 10 guard.
    With cap_daily=False the machine ignores the 1/day cap (uncapped
    setups for the opportunity set) but still tracks active positions so
    a setup completing while a position is open is not double-counted as
    an entry.
    Returns (entries, diag, exits) with diag keyed by entry index:
    r1, r1_pct, close_1000, prev_close, first-half-hour range %, entry ET
    minute, and risk.
    """
    first_half_hour_end_et = int(params.get("first_half_hour_end_et", 600))
    entry_minute_et = int(params.get("entry_minute_et", 930))
    time_exit_et = int(params.get("time_exit_et", 960))
    r1_threshold = float(params.get("r1_threshold", -0.001))
    sl_mult = float(params.get("sl_mult", 1.0))
    tp_mult = float(params.get("tp_mult", 1.0))
    time_exit_bars = int(params.get("time_exit_bars", 6))
    max_trades_daily = int(params.get("max_trades_daily", 1))

    n = len(bars)
    entries = []
    diag = {}
    exits = []
    trades_today = 0
    active = None  # (entry_index, stop_loss, take_profit)
    cur_day = None
    prev_close = None  # close of the last bar of the prior ET day
    seen_1000 = False
    close_1000 = None
    fh_range_pct = None  # first-half-hour range, % of prev_close
    for i in range(n):
        day = et_day[i]
        skip_entry = False
        if day != cur_day:
            cur_day = day
            if i > 0:
                prev_close = float(bars[i - 1]["close"])
            if active is not None:
                # ET day-boundary flatten (kernel returns TIME_EXIT on
                # the first bar of the new day, without evaluating an
                # entry on that bar).
                exits.append({"index": i, "label": "TIME_EXIT",
                              "reason": "day_boundary"})
                active = None
                skip_entry = True
            trades_today = 0
            seen_1000 = False
            close_1000 = None
            fh_range_pct = None
        if i < 9:
            # Mirror generate_signal's len(bar_buffer) < 10 guard.
            continue
        close = float(bars[i]["close"])
        if active is not None:
            entry_index, sl, tp = active
            held_now = i - entry_index + 1
            label = None
            if et_min[i] >= time_exit_et:
                label = "TIME_EXIT"
            elif held_now > time_exit_bars:
                label = "TIME_EXIT"
            elif close <= tp:
                label = "TP"
            elif close >= sl:
                label = "SL"
            if label is not None:
                exits.append({"index": i, "label": label,
                              "entry_index": entry_index})
                active = None
            # No entry evaluation on the exit bar (the kernel returns
            # from the active branch without evaluating an entry).
            continue
        # Flat: entry evaluation (skipped on a day-boundary flatten bar,
        # where the kernel returns without evaluating an entry).
        if skip_entry:
            continue
        # Record the first-half-hour close bar (10:00 ET): r1's numerator
        # and the first-half-hour range (high-low over the six 09:30-10:00
        # bars, as % of the prior day's close).
        if et_min[i] == first_half_hour_end_et:
            seen_1000 = True
            close_1000 = close
            if prev_close is not None and prev_close > 0.0 and i >= 5:
                window = bars[i - 5:i + 1]
                fh_range_pct = ((max(float(b["high"]) for b in window)
                                 - min(float(b["low"]) for b in window))
                                / prev_close * 100.0)
        if cap_daily and trades_today >= max_trades_daily:
            continue
        if et_min[i] != entry_minute_et:
            continue
        if not seen_1000 or prev_close is None or prev_close <= 0.0:
            continue
        r1 = close_1000 / prev_close - 1.0
        if r1 >= r1_threshold:
            continue
        risk = sl_mult * (-r1) * close
        if risk > 0.0:
            sl = close + risk
            tp = close - tp_mult * risk
            target_u = _size_for_entry(params, allocated_equity, risk, close)
            if target_u != 0.0:
                entries.append({
                    "index": i,
                    "timestamp": bars[i]["timestamp"].isoformat(),
                    "entry_price": close,
                    "direction": -1,
                    "stop_loss": float(sl),
                    "take_profit": float(tp),
                    "risk": float(risk),
                })
                diag[i] = {
                    "r1": float(r1),
                    "r1_pct": float(r1 * 100.0),
                    "close_1000": float(close_1000),
                    "prev_close": float(prev_close),
                    "fh_range_pct": float(fh_range_pct) if fh_range_pct is not None else None,
                    "entry_minute_et": et_min[i],
                    "risk": float(risk),
                }
                trades_today += 1
                active = (i, sl, tp)
                continue
    return entries, diag, exits


def scan_entries(bars, params, cap_daily=True):
    """First-hour entries from the pure-Python scan, in extract_entries shape."""
    et_min, et_day = _et_clock(bars)
    entries, _diag, _exits = _run_state_machine(
        bars, et_min, et_day, params, cap_daily=cap_daily)
    return entries


def scan_entries_full(bars, params, cap_daily=True):
    """(entries, diag, exits) from the pure-Python scan."""
    et_min, et_day = _et_clock(bars)
    return _run_state_machine(bars, et_min, et_day, params,
                              cap_daily=cap_daily)


def compute_daily_r1(bars, params):
    """Per-day first-half-hour returns (diagnostic helper, Hypothesis 3).

    One record per ET day where the first-half-hour close bar (10:00 ET)
    and a 15:30 ET bar both exist and a prior ET day close is known:
    (date, r1, entry_index of the 15:30 bar, entry_price). Days are
    included whether or not r1 passes the entry threshold — the sign
    control needs the positive-r1 days too.
    """
    et_min, et_day = _et_clock(bars)
    first_half_hour_end_et = int(params.get("first_half_hour_end_et", 600))
    entry_minute_et = int(params.get("entry_minute_et", 930))
    days = {}
    order = []
    for i in range(len(bars)):
        d = et_day[i]
        if d not in days:
            days[d] = {"prev_close": float(bars[i - 1]["close"]) if i > 0 else None}
            order.append(d)
        if et_min[i] == first_half_hour_end_et:
            days[d]["close_1000"] = float(bars[i]["close"])
        if et_min[i] == entry_minute_et:
            days[d]["entry_index"] = i
            days[d]["entry_price"] = float(bars[i]["close"])
    out = []
    for d in order:
        rec = days[d]
        if (rec.get("prev_close") and rec.get("close_1000") is not None
                and rec.get("entry_index") is not None):
            r1 = rec["close_1000"] / rec["prev_close"] - 1.0
            out.append({"date": d, "r1": r1,
                        "entry_index": rec["entry_index"],
                        "entry_price": rec["entry_price"]})
    return out

# ==========================================================================
# ENTRY SEARCH (Section 3.18) — baseline entry across the instrument class
# ==========================================================================
def baseline_isolation_for(symbol, bars_cache):
    """Baseline entry isolation for one instrument (sandbox only).

    Loads the instrument's sandbox M1 bars, resamples to the strategy
    timeframe, extracts the baseline entries through the class (the
    generate_signal path), and runs entry isolation (mean move after entry
    at each horizon, gross and net of costs). The cost is the round-trip
    cost in basis points at this instrument's median entry price. Returns
    a summary dict; the resampled bars are cached in bars_cache for the
    diagnosis step.
    """
    m1 = load_sandbox_m1(symbol)
    bars = resample_5m(m1)
    bars_cache[symbol] = bars
    params = copy.deepcopy(BASE_PARAMS)
    entries, _ = extract_entries(STRATEGY_CLASS, bars, copy.deepcopy(params),
                                 symbol=symbol, allocated_equity=100000.0)
    if not entries:
        return {"symbol": symbol, "entries": 0, "median_price": None,
                "cost_points": None, "isolation": {}, "net_r_edge": None,
                "best_net_r": None, "bars": len(bars)}
    prices = sorted(e["entry_price"] for e in entries)
    n = len(prices)
    median_price = (prices[n // 2] if n % 2 == 1
                    else (prices[n // 2 - 1] + prices[n // 2]) / 2.0)
    cost = (COST_BPS_ROUND_TRIP / 10000.0) * median_price
    iso = entry_isolation(bars, entries, horizons=(1, 3, EDGE_HORIZON, 12),
                          cost_per_trade=cost)
    net_r_edge = iso[EDGE_HORIZON]["mean_move_R_net"]
    best_net_r = max(
        (iso[h]["mean_move_R_net"] for h in iso
         if iso[h]["mean_move_R_net"] is not None),
        default=None)
    return {"symbol": symbol, "entries": len(entries),
            "median_price": median_price, "cost_points": cost,
            "isolation": {str(h): v for h, v in iso.items()},
            "net_r_edge": net_r_edge, "best_net_r": best_net_r,
            "bars": len(bars)}


def decide_instrument(results):
    """Pick ONE instrument to carry forward (Section 3.18).

    - If the baseline entry has an edge on one or more instruments
      (EDGE_HORIZON-bar net mean R above EDGE_BAR_R), take the best
      (highest EDGE_HORIZON-bar net R). When the best is US100.cash but a
      non-US100 instrument is close (within CLOSE_PREFERENCE_R), prefer
      the non-US100 instrument; US100 only if clearly the best.
    - If it has no edge on any, carry forward the instrument where it
      performed best by the exploration diagnostics (highest
      EDGE_HORIZON-bar net mean R); the spec instrument is the tiebreak.
      (Confirmed by Aman 2026-12-08 as the best-performer rule.)
      The same non-US100 preference within CLOSE_PREFERENCE_R applies.
    Returns (chosen_symbol, reason, baseline_has_edge).
    """
    def key(r):
        return r["net_r_edge"] if r["net_r_edge"] is not None else float("-inf")
    ranked = sorted(results, key=key, reverse=True)
    with_edge = [r for r in ranked
                 if r["net_r_edge"] is not None and r["net_r_edge"] > EDGE_BAR_R]
    if with_edge:
        best = with_edge[0]
        if best["symbol"] == "US100.cash":
            non_us = [r for r in with_edge if r["symbol"] != "US100.cash"]
            if non_us and (best["net_r_edge"] - non_us[0]["net_r_edge"]) <= CLOSE_PREFERENCE_R:
                chosen = non_us[0]
                reason = ("baseline entry has an edge on %s (%d-bar net %.3f R) "
                          "and on US100.cash (%.3f R); diagnostics are close "
                          "(within %.2f R), so the non-US100 instrument is "
                          "preferred" % (chosen["symbol"], EDGE_HORIZON,
                                        chosen["net_r_edge"], best["net_r_edge"],
                                        CLOSE_PREFERENCE_R))
                return chosen["symbol"], reason, True
        reason = ("baseline entry has an edge on %s (%d-bar net %.3f R, "
                  "above the %.2f R bar)" % (best["symbol"], EDGE_HORIZON,
                                            best["net_r_edge"], EDGE_BAR_R))
        return best["symbol"], reason, True
    best_r = ranked[0]["net_r_edge"]
    tied = [r for r in ranked if r["net_r_edge"] == best_r]
    if len(tied) > 1:
        spec = [r for r in tied if r["symbol"] == SPEC_SYMBOL]
        chosen = spec[0] if spec else tied[0]
    else:
        chosen = ranked[0]
    if chosen["symbol"] == "US100.cash":
        non_us = [r for r in ranked if r["symbol"] != "US100.cash"]
        if non_us and (chosen["net_r_edge"] - non_us[0]["net_r_edge"]) <= CLOSE_PREFERENCE_R:
            picked = non_us[0]
            reason = ("no edge on any instrument; best performer is US100.cash "
                      "(%d-bar net %.3f R) but %s is close (%.3f R, within "
                      "%.2f R), so the non-US100 instrument is preferred"
                      % (EDGE_HORIZON, chosen["net_r_edge"], picked["symbol"],
                         picked["net_r_edge"], CLOSE_PREFERENCE_R))
            return picked["symbol"], reason, False
    reason = ("no edge on any instrument; carrying forward the best "
              "performer by %d-bar net mean R (%s, %.3f R). Spec "
              "instrument is the tiebreak. [Confirmed by Aman 2026-12-08 "
              "as the best-performer rule.]" % (EDGE_HORIZON, chosen["symbol"],
                                               chosen["net_r_edge"]))
    return chosen["symbol"], reason, False


def cross_check_class_vs_scan(class_entries, scan_entries_list):
    """Class entries (generate_signal path) vs the pure-Python scan.

    Same count, same bar indices, same entry prices and SL/TP levels.
    Returns a dict; mismatches are listed, not hidden.
    """
    by_index = {e["index"]: e for e in scan_entries_list}
    matched = 0
    mismatches = []
    for e in class_entries:
        s = by_index.get(e["index"])
        if s is None:
            mismatches.append({"index": e["index"], "reason": "class-only"})
            continue
        diffs = {
            "price": abs(float(e["entry_price"]) - float(s["entry_price"])),
            "sl": abs(float(e["stop_loss"]) - float(s["stop_loss"])),
            "tp": abs(float(e["take_profit"]) - float(s["take_profit"])),
        }
        if (diffs["price"] > 1e-9 or diffs["sl"] > 1e-6 or diffs["tp"] > 1e-6
                or e["direction"] != s["direction"]):
            mismatches.append({"index": e["index"], "reason": "level_diff",
                               "diffs": diffs})
        else:
            matched += 1
    scan_only = [e["index"] for e in scan_entries_list
                 if e["index"] not in {c["index"] for c in class_entries}]
    return {
        "class_entries": len(class_entries),
        "scan_entries": len(scan_entries_list),
        "matched": matched,
        "mismatches": mismatches,
        "scan_only": scan_only,
        "agree": (matched == len(class_entries) == len(scan_entries_list)
                  and not mismatches and not scan_only),
    }


def load_labelled_trades(path):
    """Labelled trades from a Stage 3 log (Stage 3 log schema)."""
    with open(path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _direction_sign_raw(direction):
    """A raw labelled-trade direction (string or int) to +1 / -1."""
    if isinstance(direction, (int, float)) and not isinstance(direction, bool):
        return 1 if int(direction) > 0 else -1
    text = str(direction).strip().upper()
    if text in ("LONG", "BUY", "L", "+1", "1"):
        return 1
    return -1


def cross_check_smoke_jit_vs_scan(bars, labelled, params,
                                  window_start="2019-05-27",
                                  window_end="2019-06-27"):
    """JIT engine path (smoke labelled log) vs the pure-Python scan.

    The engine fills an entry at the next M1 row's open after the signal
    bar, so an engine Entry_Date should equal the scan entry timestamp +
    1 minute, with the same direction and (nearly) the same SL/TP levels
    (the fill price differs from the signal close by the 1-minute move).
    ``bars`` are the 5m bars covering the smoke window (with warmup).
    Only scan entries inside [window_start, window_end] count as
    scan-only mismatches: the smoke log filters trades to Date >= START,
    so warmup entries before START are expected, not disagreements.
    Returns a dict; mismatches are listed, not hidden.
    """
    scan = scan_entries(bars, params, cap_daily=True)
    by_time = {}
    for e in scan:
        by_time[pd.Timestamp(e["timestamp"])] = e
    matched = []
    engine_only = []
    for rec in labelled:
        fill = pd.Timestamp(rec["Entry_Date"])
        signal = fill - pd.Timedelta(minutes=1)
        e = by_time.get(signal)
        if e is None:
            engine_only.append({
                "entry_date": rec["Entry_Date"],
                "entry_price": float(rec["Entry_Price"]),
                "label": rec["Label"],
            })
            continue
        matched.append({
            "signal_time": str(signal),
            "fill_time": rec["Entry_Date"],
            "engine_price": float(rec["Entry_Price"]),
            "scan_price": float(e["entry_price"]),
            "price_diff": abs(float(rec["Entry_Price"]) - float(e["entry_price"])),
            "sl_diff": abs(float(rec["Stop_Loss"]) - float(e["stop_loss"])),
            "tp_diff": abs(float(rec["Take_Profit"]) - float(e["take_profit"])),
            "direction_match": (_direction_sign_raw(rec["direction"]) == int(e["direction"])),
            "label": rec["Label"],
        })
    fill_times = {pd.Timestamp(r["Entry_Date"]) - pd.Timedelta(minutes=1)
                  for r in labelled}
    w_start = pd.Timestamp(window_start)
    w_end = pd.Timestamp(window_end) + pd.Timedelta(days=1)
    scan_only = [
        {"timestamp": e["timestamp"], "entry_price": e["entry_price"]}
        for e in scan
        if pd.Timestamp(e["timestamp"]) not in fill_times
        and w_start <= pd.Timestamp(e["timestamp"]) < w_end
    ]
    max_sl = max((m["sl_diff"] for m in matched), default=None)
    max_tp = max((m["tp_diff"] for m in matched), default=None)
    return {
        "engine_trades": len(labelled),
        "scan_entries_in_window": len(scan),
        "matched": len(matched),
        "engine_only": engine_only,
        "scan_only": scan_only,
        "max_price_diff": max((m["price_diff"] for m in matched), default=None),
        "max_sl_diff": max_sl,
        "max_tp_diff": max_tp,
        "all_directions_match": all(m["direction_match"] for m in matched),
        "matched_sample": matched[:3],
    }


def build_opportunities(bars, params):
    """Opportunity set (Section 3.7), defined from price alone.

    One opportunity per UNCAPPED setup (a signal day — first-half-hour
    return below the threshold — ignoring the 1/day cap, which never
    binds here since there is only one 15:30 bar per day) whose
    take-profit level (entry - 1.0R) was reached within 6 bars.
    start_index is the entry bar; completion_index is the first 5m bar
    after it whose close reached the TP level. Setups whose TP level was
    never reached within 6 bars are not opportunities.
    """
    uncapped = scan_entries(bars, params, cap_daily=False)
    opportunities = []
    for e in uncapped:
        tp_level = e["take_profit"]
        start_index = e["index"]
        comp = None
        for j in range(start_index + 1, min(len(bars), start_index + 7)):
            if float(bars[j]["close"]) <= tp_level:
                comp = j
                break
        if comp is None:
            continue
        opportunities.append({
            "start_index": int(start_index),
            "completion_index": int(comp),
            "direction": -1,
            "tp_level": tp_level,
            "r": e["risk"],
        })
    return opportunities


def missed_analysis(opportunities, recall, entries, bars, params):
    """Why each missed opportunity was missed.

    blocked_by_daily_cap: 1 entry already fired that ET day, so the
    cap blocked this setup (should not happen: at most one signal per
    day). no_entry: no entry fired for the setup at all (should not
    happen either — the class fires on every signal day unless the 10:00
    bar is missing — and would point at a class/scan disagreement).
    """
    _entries, _diag, exits = scan_entries_full(bars, params, cap_daily=True)
    et_min, et_day = _et_clock(bars)
    entries_by_day = {}
    for e in entries:
        d = et_day[e["index"]]
        entries_by_day.setdefault(d, []).append(e)
    missed = recall["missed_opportunity_indices"]
    analysis = []
    for j in missed:
        opp = opportunities[j]
        day = et_day[opp["start_index"]]
        same_day = [e for e in entries_by_day.get(day, [])
                    if e["index"] < opp["start_index"]]
        if len(same_day) >= int(params.get("max_trades_daily", 1)):
            reason = "blocked_by_daily_cap"
        else:
            reason = "no_entry"
        analysis.append({"day": str(day), "start_index": opp["start_index"],
                         "reason": reason, "r": opp["r"]})
    from collections import Counter
    return {"n_missed": len(analysis),
            "reasons": dict(Counter(a["reason"] for a in analysis)),
            "details": analysis}


# ==========================================================================
# ITERATION ENTRIES — up to 2 NEW entries, from the paper's observations
# and domain knowledge of the chosen instrument, tested on that instrument
# ONLY. Each function takes (bars, params) and returns a list of entry
# dicts in extract_entries shape. A new entry changes the setup definition
# only; exits (SL/TP/time) and the 1/day cap are unchanged.
# ==========================================================================
def i1_looser_threshold(bars, params):
    """I1-A: looser first-half-hour threshold (r1_threshold -0.10% -> -0.05%).

    The baseline requires a -0.10% first-half-hour drop. The paper's
    effect is a sign effect (any negative first half-hour predicts a
    negative last half-hour), so the edge may live in weaker drops too
    and the -0.10% cutoff may be discarding half the signal days. This
    tests whether the edge survives — and the trade count grows — at a
    looser threshold.
    """
    p = copy.deepcopy(params)
    p["r1_threshold"] = -0.0005
    return scan_entries(bars, p, cap_daily=True)


def i1_first_hour_r1(bars, params):
    """I1-B: first-HOUR return instead of first-half-hour (10:00 -> 10:30 ET).

    The baseline measures r1 at the 10:00 ET close. The opening impulse
    may take the full first hour to form (the paper's mechanism is about
    incomplete discovery in the opening period, not specifically the
    30-minute mark). This tests whether the signal lives in the first
    60 minutes rather than the first 30.
    """
    p = copy.deepcopy(params)
    p["first_half_hour_end_et"] = 630
    return scan_entries(bars, p, cap_daily=True)


ITERATION_1 = [
    ("I1-A looser threshold (r1_threshold -0.10% -> -0.05%)", i1_looser_threshold),
    ("I1-B first-hour r1 (first_half_hour_end_et 600 -> 630)", i1_first_hour_r1),
]


def test_entry(name, entry_fn, bars, params, cost):
    """Test one entry idea on the chosen instrument's bars.

    Runs entry isolation (mean move after entry at each horizon, gross and
    net of costs). Returns a summary dict; has_edge is True only if the
    EDGE_HORIZON-bar net mean move is above EDGE_BAR_R (0.0).
    """
    raw = entry_fn(bars, copy.deepcopy(params))
    kept = []
    dropped = 0
    for e in raw:
        sl = e.get("stop_loss")
        risk = abs(float(e["entry_price"]) - float(sl)) if sl is not None else None
        if risk is not None and risk <= 0:
            dropped += 1
            continue
        kept.append(e)
    if dropped:
        print("[STAGE4]   %s: dropped %d degenerate zero-risk entries"
              % (name, dropped))
    entries, _ = extract_entries(lambda b, p: kept, bars, copy.deepcopy(params))
    if not entries:
        return {"name": name, "entries": 0, "isolation": {},
                "net_r_edge": None, "best_net_r": None, "has_edge": False}
    iso = entry_isolation(bars, entries, horizons=(1, 3, EDGE_HORIZON, 12),
                          cost_per_trade=cost)
    net_r_edge = iso[EDGE_HORIZON]["mean_move_R_net"]
    best_net_r = max(
        (iso[h]["mean_move_R_net"] for h in iso
         if iso[h]["mean_move_R_net"] is not None),
        default=None)
    return {"name": name, "entries": len(entries),
            "isolation": {str(h): v for h, v in iso.items()},
            "net_r_edge": net_r_edge, "best_net_r": best_net_r,
            "has_edge": bool(net_r_edge is not None and net_r_edge > EDGE_BAR_R)}


def _fmt_r(value):
    """A net mean R to 3 decimals, or 'n/a' for None."""
    return ("%.3f" % value) if value is not None else "n/a"

def main():
    # --- 1. Baseline entry, spec instrument, then the rest of the class. ---
    print("[STAGE4] entry search: baseline entry on the %s class: %s"
          % (INSTRUMENT_CLASS, ", ".join(CLASS_INSTRUMENTS)))
    bars_cache = {}
    search_results = []
    for symbol in CLASS_INSTRUMENTS:
        print("[STAGE4] %s: loading sandbox M1, resampling, extracting baseline entries ..."
              % symbol)
        res = baseline_isolation_for(symbol, bars_cache)
        search_results.append(res)
        print("[STAGE4] %s: %d bars, %d entries, median entry price %s, "
              "round-trip cost %.2f bps = %s points"
              % (symbol, res["bars"], res["entries"],
                 ("%.2f" % res["median_price"]) if res["median_price"] is not None else "n/a",
                 COST_BPS_ROUND_TRIP,
                 ("%.4f" % res["cost_points"]) if res["cost_points"] is not None else "n/a"))
        for h in sorted(res["isolation"], key=int):
            s = res["isolation"][h]
            print("[STAGE4]   %s bars: n=%d, net %s R (gross %s R), win rate %s"
                  % (h, s["n"], _fmt_r(s["mean_move_R_net"]),
                     _fmt_r(s["mean_move_R_gross"]),
                     ("%.2f" % s["win_rate"]) if s["win_rate"] is not None else "n/a"))

    # --- 2. Decide the ONE instrument to carry forward. ---
    chosen_symbol, decision_reason, baseline_has_edge = decide_instrument(search_results)
    print("[STAGE4] chosen instrument: %s" % chosen_symbol)
    print("[STAGE4] decision: %s" % decision_reason)
    chosen_res = [r for r in search_results if r["symbol"] == chosen_symbol][0]
    cost = chosen_res["cost_points"]

    # --- 3. Cross-checks on the chosen instrument: class vs Python scan. ---
    bars = bars_cache[chosen_symbol]
    bars_df = pd.DataFrame(bars)
    params = copy.deepcopy(BASE_PARAMS)
    # The class resolves bars_per_day and point_val from the symbol at
    # __init__ time (BARS_PER_DAY_BY_SYMBOL / instruments registry); the
    # scan uses the same resolved values, so the params record is aligned
    # to the symbol for consistency.
    params["bars_per_day"] = BARS_PER_DAY_BY_SYMBOL[chosen_symbol]
    point_val, _lot_step = resolve_instrument_economics(chosen_symbol)
    params["point_val"] = point_val
    class_entries, _ = extract_entries(STRATEGY_CLASS, bars, copy.deepcopy(params),
                                       symbol=chosen_symbol, allocated_equity=100000.0)
    scan_list = scan_entries(bars, copy.deepcopy(params), cap_daily=True)
    xc = cross_check_class_vs_scan(class_entries, scan_list)
    print("[STAGE4] class-vs-scan cross-check: %d class entries, %d scan "
          "entries, %d matched, agree=%s"
          % (xc["class_entries"], xc["scan_entries"], xc["matched"], xc["agree"]))
    if not xc["agree"]:
        print("[STAGE4] MISMATCHES: %s" % (xc["mismatches"][:5],))
        print("[STAGE4] SCAN-ONLY: %s" % (xc["scan_only"][:5],))
        raise SystemExit("[STAGE4] ABORT: class and Python scan disagree; "
                         "fix the implementation before proceeding.")

    # --- 3b. JIT engine vs Python scan (smoke window), spec instrument only. ---
    smoke_xc = None
    if chosen_symbol == SPEC_SYMBOL and os.path.exists(SMOKE_LABELLED_LOG):
        labelled = load_labelled_trades(SMOKE_LABELLED_LOG)
        import duckdb
        con = duckdb.connect("quant_vault.duckdb", read_only=True)
        table = {"BTCUSD": "btcusd_m1", "US100.cash": "us100_cash_m1",
                 "XAUUSD": "xauusd_m1", "USOIL.cash": "usoil_cash_m1"}[SPEC_SYMBOL]
        m1w = con.execute(
            'SELECT timestamp, open, high, low, close FROM "%s" '
            "WHERE timestamp >= '2019-04-27' AND timestamp < '2019-06-28' "
            "ORDER BY timestamp ASC" % table).df()
        con.close()
        m1w["timestamp"] = pd.to_datetime(m1w["timestamp"], utc=True).dt.tz_localize(None)
        smoke_bars = resample_5m(m1w)
        smoke_xc = cross_check_smoke_jit_vs_scan(smoke_bars, labelled, copy.deepcopy(params))
        print("[STAGE4] smoke JIT-vs-scan: %d engine trades, %d scan entries, "
              "%d matched, max SL diff %s, max TP diff %s, directions match: %s"
              % (smoke_xc["engine_trades"], smoke_xc["scan_entries_in_window"],
                 smoke_xc["matched"],
                 smoke_xc["max_sl_diff"], smoke_xc["max_tp_diff"],
                 smoke_xc["all_directions_match"]))
        if smoke_xc["engine_only"] or smoke_xc["scan_only"]:
            print("[STAGE4] engine-only: %s" % (smoke_xc["engine_only"][:3],))
            print("[STAGE4] scan-only: %s" % (smoke_xc["scan_only"][:3],))
            raise SystemExit("[STAGE4] ABORT: JIT engine and Python scan "
                             "disagree on the smoke window.")

    # --- 4. Full diagnosis for the chosen instrument. ---
    median_price = chosen_res["median_price"]
    opportunities = build_opportunities(bars, copy.deepcopy(params))
    print("[STAGE4] %s diagnosis: %d 5m bars, %d opportunities (TP reached "
          "within 6 bars)" % (chosen_symbol, len(bars), len(opportunities)))

    def opportunity_fn(bars_in):
        return [{"start_index": o["start_index"],
                 "completion_index": o["completion_index"],
                 "direction": o["direction"]} for o in opportunities]

    def distribution_fn(bars_in, entries_in):
        # Per-entry diagnostics from the Python state machine, looked up by
        # entry index (the machine is deterministic, so the class entries
        # replay identically).
        _entries, _diag, _exits = scan_entries_full(
            bars_in, copy.deepcopy(params), cap_daily=True)
        r1s = []
        risks = []
        fh_ranges = []
        for e in entries_in:
            d = _diag.get(e["index"])
            if d is None:
                continue
            r1s.append(d["r1_pct"])
            risks.append(e["risk"] if e.get("risk") else 0.0)
            if d["fh_range_pct"] is not None:
                fh_ranges.append(d["fh_range_pct"])
        return {"r1_pct": {"values": r1s,
                           "thresholds": [-1.0, -0.5, -0.2, -0.1]},
                "entry_risk_points": {"values": risks,
                                      "thresholds": RISK_THRESHOLDS[chosen_symbol]},
                "first_half_hour_range_pct": {"values": fh_ranges,
                                              "thresholds": [0.1, 0.2, 0.5, 1.0]}}

    report = explore(ResampledLoader(bars_df, chosen_symbol), chosen_symbol,
                     STRATEGY_CLASS, copy.deepcopy(params), cost_per_trade=cost,
                     opportunity_fn=opportunity_fn,
                     distribution_fn=distribution_fn,
                     labelled_trades=None,
                     holding_bars=EDGE_HORIZON,
                     horizons=(1, 3, EDGE_HORIZON, 12),
                     allocated_equity=100000.0)
    assert report["part"] == "sandbox"
    assert report["params_unchanged"] is True
    assert report["entries_count"] == chosen_res["entries"], (
        "explore() entries %d != search entries %d"
        % (report["entries_count"], chosen_res["entries"]))

    report["cost_derivation"] = {
        "median_entry_price": median_price,
        "round_trip_bps": COST_BPS_ROUND_TRIP,
        "cost_per_trade_points": cost,
        "note": "Round-trip %.1f bps (%.1f bps per side) at the median %s entry price."
                % (COST_BPS_ROUND_TRIP, COST_BPS_ROUND_TRIP / 2.0, chosen_symbol),
    }
    report["opportunities_detail"] = opportunities
    report["class_vs_scan_cross_check"] = xc
    if smoke_xc is not None:
        report["smoke_jit_vs_scan_cross_check"] = smoke_xc
    report["missed_opportunity_analysis"] = missed_analysis(
        opportunities, report["recall"], report["entries"], bars,
        copy.deepcopy(params))

    # r1-magnitude split (Hypothesis 2): entries whose first-half-hour
    # drop is 0.10-0.20% vs >= 0.20%, at 6 bars. The hypothesis says a
    # larger opening drop continues harder into the close. (Diagnostic
    # only; never blocks the run.)
    magnitude_split = None
    try:
        from exploration import entry_isolation as _iso_fn
        _entries2, _diag2, _exits2 = scan_entries_full(
            bars, copy.deepcopy(params), cap_daily=True)
        mag_lo = [e for e in report["entries"]
                  if _diag2.get(e["index"]) is not None
                  and 0.001 <= abs(_diag2[e["index"]]["r1"]) < 0.002]
        mag_hi = [e for e in report["entries"]
                  if _diag2.get(e["index"]) is not None
                  and abs(_diag2[e["index"]]["r1"]) >= 0.002]
        iso_lo = _iso_fn(bars, mag_lo, horizons=(EDGE_HORIZON,),
                         cost_per_trade=cost) if mag_lo else None
        iso_hi = _iso_fn(bars, mag_hi, horizons=(EDGE_HORIZON,),
                         cost_per_trade=cost) if mag_hi else None
        magnitude_split = {
            "r1_0p10_0p20_entries": {"n": len(mag_lo),
                "net_r_6": iso_lo[EDGE_HORIZON]["mean_move_R_net"] if iso_lo else None},
            "r1_gt_0p20_entries": {"n": len(mag_hi),
                "net_r_6": iso_hi[EDGE_HORIZON]["mean_move_R_net"] if iso_hi else None},
        }
        print("[STAGE4] r1-magnitude split (6-bar net R): |r1| 0.10-0.20%% "
              "entries: n=%d, %s R; |r1| >= 0.20%% entries: n=%d, %s R"
              % (len(mag_lo),
                 _fmt_r(magnitude_split["r1_0p10_0p20_entries"]["net_r_6"]),
                 len(mag_hi),
                 _fmt_r(magnitude_split["r1_gt_0p20_entries"]["net_r_6"])))
    except Exception as exc:  # diagnostic only; never blocks the run
        print("[STAGE4] r1-magnitude split failed (diagnostic only): %r" % (exc,))
    report["r1_magnitude_split"] = magnitude_split

    # Sign-control split (Hypothesis 3): days with a POSITIVE first
    # half-hour (r1 >= +0.10%) — a hypothetical short at 15:30 on those
    # days, sized on |r1| exactly like the real entry. If the effect is
    # directional continuation, those hypothetical shorts should lose
    # (6-bar net R <= 0); if they win too, the last half-hour just drifts
    # down regardless of the morning. (Diagnostic only; never blocks.)
    sign_split = None
    try:
        daily = compute_daily_r1(bars, copy.deepcopy(params))
        control = []
        for d in daily:
            if d["r1"] >= 0.001:
                risk = abs(d["r1"]) * d["entry_price"]
                if risk <= 0.0:
                    continue
                control.append({
                    "index": d["entry_index"],
                    "timestamp": bars[d["entry_index"]]["timestamp"].isoformat(),
                    "entry_price": d["entry_price"],
                    "direction": -1,
                    "stop_loss": d["entry_price"] + risk,
                    "take_profit": d["entry_price"] - risk,
                    "risk": risk,
                })
        iso_ctrl = _iso_fn(bars, control, horizons=(EDGE_HORIZON,),
                           cost_per_trade=cost) if control else None
        sign_split = {
            "positive_r1_days": len([d for d in daily if d["r1"] >= 0.001]),
            "control_short_entries": {"n": len(control),
                "net_r_6": iso_ctrl[EDGE_HORIZON]["mean_move_R_net"] if iso_ctrl else None},
            "signal_days": len([d for d in daily if d["r1"] < -0.001]),
            "all_days_with_r1": len(daily),
        }
        print("[STAGE4] sign-control split (6-bar net R): positive-r1 days "
              "(r1 >= +0.10%%): n=%d, hypothetical-short net %s R; signal "
              "days (r1 < -0.10%%): n=%d; all days with r1: n=%d"
              % (sign_split["positive_r1_days"],
                 _fmt_r(sign_split["control_short_entries"]["net_r_6"]),
                 sign_split["signal_days"], sign_split["all_days_with_r1"]))
    except Exception as exc:  # diagnostic only; never blocks the run
        print("[STAGE4] sign-control split failed (diagnostic only): %r" % (exc,))
    report["sign_control_split"] = sign_split

    # --- 5. Entry search outcome: baseline, Iteration 1, carry forward. ---
    # v2.9: NOTHING is killed in Stage 4 — the best entry is carried
    # forward to Stage 5 regardless of whether it showed an edge.
    outcome = None
    passing_entry = None
    iteration_results = None
    if baseline_has_edge:
        outcome = "baseline_passes"
        passing_entry = {"name": "baseline", "instrument": chosen_symbol,
                         "net_r_edge": chosen_res["net_r_edge"],
                         "entries": chosen_res["entries"],
                         "params_change": None}
        print("[STAGE4] baseline entry HAS an edge on %s (%d-bar net %.3f R). "
              "No iterations needed." % (chosen_symbol, EDGE_HORIZON,
                                        chosen_res["net_r_edge"]))
    else:
        print("[STAGE4] baseline entry has NO edge on %s. Trying up to 2 new "
              "entries (%s only) ..." % (chosen_symbol, chosen_symbol))
        iteration_results = []
        winner = None
        for name, fn in ITERATION_1:
            res = test_entry(name, fn, bars, copy.deepcopy(params), cost)
            iteration_results.append(res)
            print("[STAGE4]   %s: %d entries, %d-bar net %s R, best net %s R, edge: %s"
                  % (name, res["entries"], EDGE_HORIZON,
                     _fmt_r(res["net_r_edge"]),
                     _fmt_r(res["best_net_r"]), res["has_edge"]))
            if res["has_edge"]:
                winner = res
                break
        if winner is not None:
            outcome = "iteration_passes"
            change = ({"r1_threshold": -0.0005} if "looser threshold" in winner["name"]
                      else {"first_half_hour_end_et": 630})
            passing_entry = {"name": winner["name"], "instrument": chosen_symbol,
                             "net_r_edge": winner["net_r_edge"],
                             "entries": winner["entries"],
                             "params_change": change}
            print("[STAGE4] Iteration winner: %s (%d-bar net %.3f R)."
                  % (winner["name"], EDGE_HORIZON, winner["net_r_edge"]))
        else:
            # No edge anywhere: carry the best entry forward anyway (v2.9).
            candidates = [{
                "name": "baseline", "instrument": chosen_symbol,
                "net_r_edge": chosen_res["net_r_edge"],
                "entries": chosen_res["entries"], "params_change": None,
            }]
            for r in iteration_results:
                change = ({"r1_threshold": -0.0005} if "looser threshold" in r["name"]
                          else {"first_half_hour_end_et": 630})
                candidates.append({
                    "name": r["name"], "instrument": chosen_symbol,
                    "net_r_edge": r["net_r_edge"], "entries": r["entries"],
                    "params_change": change})
            best = max(candidates, key=lambda c: (
                c["net_r_edge"] if c["net_r_edge"] is not None else float("-inf")))
            outcome = "carried_forward_no_edge"
            passing_entry = best
            print("[STAGE4] No entry showed an edge. Carrying the best entry "
                  "forward anyway (v2.9): %s (%d-bar net %s R)."
                  % (best["name"], EDGE_HORIZON, _fmt_r(best["net_r_edge"])))

    # --- 6. Record the Stage 4 ledger entry. ---
    ledger = trial_ledger.load_ledger(LEDGER_PATH)
    trial_ledger.add_stage_entry(
        ledger, STRATEGY_ID, 4,
        "Stage 4 (entry search): %s carried forward on %s (%d-bar net %.3f R, "
        "%d entries); baseline %d-bar net %.3f R on %s. Cross-checks: class "
        "vs Python scan agree=%s; smoke JIT vs scan matched %s/%s. Trial "
        "count unchanged (entry search does not count). Holdout unspent."
        % (passing_entry["name"], passing_entry["instrument"],
           EDGE_HORIZON, passing_entry["net_r_edge"] or 0.0,
           passing_entry["entries"], EDGE_HORIZON,
           chosen_res["net_r_edge"] or 0.0, chosen_symbol,
           xc["agree"],
           (smoke_xc["matched"] if smoke_xc else -1),
           (smoke_xc["engine_trades"] if smoke_xc else -1)))
    trial_ledger.save_ledger(ledger, LEDGER_PATH)
    print("[STAGE4] Stage 4 entry recorded in the Trial Ledger.")

    # --- 7. Write the report (JSON + text). ---
    full_report = {
        "strategy": STRATEGY_ID,
        "stage": 4,
        "part": "sandbox",
        "entry_search": {
            "instrument_class": INSTRUMENT_CLASS,
            "instruments": search_results,
            "chosen_instrument": chosen_symbol,
            "decision_reason": decision_reason,
            "baseline_has_edge": baseline_has_edge,
            "edge_bar_R": EDGE_BAR_R,
            "edge_horizon_bars": EDGE_HORIZON,
            "cost_bps_round_trip": COST_BPS_ROUND_TRIP,
        },
        "diagnosis": report,
        "iterations": iteration_results,
        "outcome": outcome,
        "passing_entry": passing_entry,
    }
    exploration.write_report(full_report, REPORT_JSON)
    text = exploration.report_to_text(report)
    extra = [
        "",
        "Cost: round-trip %.1f bps at median entry price %.2f = %.4f points"
        % (COST_BPS_ROUND_TRIP, median_price, cost),
        "r1 (%%): n=%d, median %.3f, p90 %.3f, max %.3f"
        % (report["distributions"]["r1_pct"]["n"],
           report["distributions"]["r1_pct"]["median"],
           report["distributions"]["r1_pct"]["p90"],
           report["distributions"]["r1_pct"]["max"]),
        "Entry risk R (points): n=%d, median %.2f, p90 %.2f, max %.2f"
        % (report["distributions"]["entry_risk_points"]["n"],
           report["distributions"]["entry_risk_points"]["median"],
           report["distributions"]["entry_risk_points"]["p90"],
           report["distributions"]["entry_risk_points"]["max"]),
        "First-half-hour range (%% of prev close): n=%d, median %.3f, p90 %.3f, max %.3f"
        % (report["distributions"]["first_half_hour_range_pct"]["n"],
           report["distributions"]["first_half_hour_range_pct"]["median"],
           report["distributions"]["first_half_hour_range_pct"]["p90"],
           report["distributions"]["first_half_hour_range_pct"]["max"]),
        "Opportunities (TP reached within 6 bars): %d; recall %s; missed: %s"
        % (len(opportunities), (report["recall"] or {}).get("recall"),
           report["missed_opportunity_analysis"]["reasons"]),
        "Class-vs-scan cross-check: agree=%s (%d/%d matched)"
        % (xc["agree"], xc["matched"], xc["class_entries"]),
    ]
    if smoke_xc is not None:
        extra.append(
            "Smoke JIT-vs-scan cross-check: %d engine trades, %d matched; "
            "max SL diff %s, max TP diff %s; directions match: %s"
            % (smoke_xc["engine_trades"], smoke_xc["matched"],
               smoke_xc["max_sl_diff"], smoke_xc["max_tp_diff"],
               smoke_xc["all_directions_match"]))
    if magnitude_split is not None:
        extra.append(
            "r1-magnitude split (6-bar net R): |r1| 0.10-0.20%% entries n=%d, %s R; "
            "|r1| >= 0.20%% entries n=%d, %s R"
            % (magnitude_split["r1_0p10_0p20_entries"]["n"],
               _fmt_r(magnitude_split["r1_0p10_0p20_entries"]["net_r_6"]),
               magnitude_split["r1_gt_0p20_entries"]["n"],
               _fmt_r(magnitude_split["r1_gt_0p20_entries"]["net_r_6"])))
    if sign_split is not None:
        extra.append(
            "Sign-control split (6-bar net R): positive-r1 days (r1 >= +0.10%%) "
            "n=%d, hypothetical-short net %s R; signal days n=%d; all days "
            "with r1 n=%d"
            % (sign_split["positive_r1_days"],
               _fmt_r(sign_split["control_short_entries"]["net_r_6"]),
               sign_split["signal_days"], sign_split["all_days_with_r1"]))
    extra.append("Carried forward: %s on %s (%d-bar net %s R, n=%d). "
                 "Outcome: %s. Holdout unspent."
                 % (passing_entry["name"], passing_entry["instrument"],
                    EDGE_HORIZON, _fmt_r(passing_entry["net_r_edge"]),
                    passing_entry["entries"], outcome))
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text + "\n" + "\n".join(extra) + "\n")
    print(text)
    print("\n".join(extra))
    print("[STAGE4] wrote %s and %s" % (REPORT_JSON, REPORT_TXT))
    return 0


def _diag_minute_et(bars, entry):
    """ET minute of an entry (from its bar's timestamp)."""
    dt_et = pd.Timestamp(bars[entry["index"]]["timestamp"]).tz_localize("UTC").tz_convert("America/New_York")
    return int(dt_et.hour) * 60 + int(dt_et.minute)


if __name__ == "__main__":
    sys.exit(main())
