"""Stage 4 exploration driver — GENERIC, for continuous-window strategies.

This is the generic Stage 4 driver for strategies whose entry is evaluated
on every bar close inside a continuous intraday window (no 30-minute slots).
It is the counterpart of scripts/run_stage4_exploration.py, which is
slot-based and cannot serve a continuous-window strategy. Each run edits
only the EDIT FOR YOUR STRATEGY section and the blocks marked
STRATEGY-SPECIFIC below; everything else is shared machinery.

Current run: Intraday VWAP Pullback Short Momentum (strategy 13).

Stage 4 is where the entry and the instrument are found, on the sandbox
only. Nothing here is proof that the strategy works. Proof comes later,
on validation and holdout. This stage is for learning and searching.

What it does, in order (workflow v2.8, master plan Section 3.18):
1. Baseline entry, spec instrument. Run the baseline entry (entry
   isolation: no SL / TP / filters, fixed exit after a set number of
   bars) on the instrument named in the spec.
2. Baseline entry, same class. Run the same baseline entry on the other
   instruments in the strategy's class (momentum).
3. Decide the instrument. Carry forward ONE instrument — the one where
   the baseline entry shows an edge. If it has an edge on more than one,
   take the best. If it has no edge on any, carry forward the instrument
   where it performed best by the exploration diagnostics; the spec
   instrument is the tiebreak. When diagnostics are close, prefer a
   non-US100 instrument (Aman's preference for this run).
4. If the baseline entry has an edge on the chosen instrument, it is the
   entry. No iterations are needed. Variations (2-3, parameter/filter
   changes only) are frozen from the Stage 4 diagnostics.
5. If not, try up to 2 NEW entries (v2.8 cap): each drops ONE filter
   from the baseline, tested on the chosen instrument ONLY. If more
   than one shows an edge, select the best.
6. If still no edge, do NOT kill the idea. Carry the BASELINE forward to
   Stage 5 regardless. The idea is only killed if it fails the Stage 5
   gate. Fall back to the BASELINE and still create the 2–3 variations
   from it (v2.9).

What counts as an edge: the entry shows a positive average move net of
costs at the EDGE_HORIZON horizon (entry isolation). The bar is
expectancy > 0 and nothing else — any positive mean net move counts as
an edge (v2.10: the 0.05R strictness bar was removed). See EDGE_BAR_R
below. The edge horizon for this strategy is EDGE_HORIZON = 20 bars: the
hypothesis claims continuation over the next 20 bars (100 minutes).

TAKE PROFIT: this strategy HAS a take profit (TP = entry - 2.5 x ATR(14)
for a short; SL = entry + 4 x ATR(14)), so the entry callable returns a
real take_profit and the cross-check verifies SL and TP both against the
engine's sandbox labelled log. The callable is a trade-state-aware
mirror of the kernel: it simulates the active position, the exit
(SL/TP/time exit on the bar close only, holiday carry to the day
boundary), the consecutive-loss guard and the 4-trades-per-day cap on
5m bars, so its entry set is the tradeable set. Entries are cross-checked
1:1 against the engine's sandbox labelled log (Stage 3 run) — entry
time, entry price, stop loss and take profit must match.

Opportunity set (Section 3.7), defined from price alone: per ET day, the
first 5-minute bar inside the entry window from which price moved at
least R = 4 x ATR(14) DOWNWARD before the 15:55 bar. Completion is the
first bar whose close reached the level. At most 1 opportunity per day
(short only).

Outputs: an exploration report (JSON + text) in the run folder, with the
per-instrument entry-search summary, the chosen instrument, the
iteration results, and the outcome. A Stage 4 ledger entry records the
outcome with its numbers. Nothing is killed in Stage 4.

Run from the repo root with the venv:
    python scripts/run_stage4_continuous.py
"""
import bisect
import copy
import csv
import json
import math
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root (this script lives in scripts/)

from data_handler import SplitAwareDataLoader, StatefulStreamResampler
from strategy import DEFAULT_PARAMS, resolve_instrument_economics
import strategy
import exploration
from exploration import explore, extract_entries, entry_isolation
import trial_ledger

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY (see the instructions in the docstring above)
# --------------------------------------------------------------------------
STRATEGY_ID = "intraday-vwap-pullback-short-momentum"
RUN_FOLDER = "runs/intraday-vwap-pullback-short-momentum/stage4"
SPEC_SYMBOL = "US100.cash"                    # instrument named in the spec
STRATEGY_CLASS_NAME = "Intraday_VWAP_Pullback_Short_Momentum"  # baseline class in strategy.py
INSTRUMENT_CLASS = "momentum"                 # "momentum" or "mean-reverting"
CLASS_INSTRUMENTS = ["US100.cash", "BTCUSD", "XAUUSD", "USOIL.cash"]
TIMEFRAME = "5m"                              # bar timeframe the strategy uses
COST_BPS_ROUND_TRIP = 1.0                     # round-trip cost, basis points
EDGE_BAR_R = 0.0                              # edge bar, in R (20-bar net) — v2.10: expectancy > 0, nothing else
EDGE_HORIZON = 20                             # holding horizon, bars (100 minutes)
PREF_MARGIN_R = 0.02                          # non-US100 preference margin, in R (Aman: carry a non-US100 instrument forward when its diagnostics are within this of the best)
LEDGER_PATH = "runs/intraday-vwap-pullback-short-momentum/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-vwap-pullback-short-momentum/state/split_manifest.json"
SESSION_START_ET = 570                        # 09:30 ET, session start
ENTRY_START_ET = 630                          # 10:30 ET, entry window open
ENTRY_END_ET = 930                            # 15:30 ET, entry window close
TIME_EXIT_ET = 955                            # 15:55 ET, time exit cutoff
ANCHOR_SLOPE_BARS = 3                         # anchor falling over past 3 bars (15 min)
HOUR_MOMENTUM_BARS = 12                       # hour momentum over past 12 bars (60 min)
HOUR_THRESHOLD = 0.001                        # index down >= 0.1% over past hour
ATR_WINDOW = 14                               # ATR(14) for the stop/target
SL_MULT = 4.0                                 # stop distance, x ATR(14)
TP_MULT = 2.5                                 # take-profit distance, x ATR(14)
MAX_TRADES_DAILY = 4                          # max entries per day
SANDBOX_LABELLED_LOG = "runs/intraday-vwap-pullback-short-momentum/stage4/single_run_VWAPPS_SANDBOX_labeled_trade_log.csv"
REPORT_JSON = "runs/intraday-vwap-pullback-short-momentum/stage4/exploration_report_vwapps.json"
REPORT_TXT = "runs/intraday-vwap-pullback-short-momentum/stage4/exploration_report_vwapps.txt"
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


def et_frame(bars):
    """ET minute-of-day and ET day id per 5m bar (vectorized).

    Bar timestamps are naive UTC; the minute is the bar's closing minute
    (label = right edge), so the 09:30 session bar carries minute 570.
    """
    idx = pd.DatetimeIndex([b["timestamp"] for b in bars])
    idx_et = idx.tz_localize("UTC").tz_convert("America/New_York")
    minute_et = (idx_et.hour * 60 + idx_et.minute).to_numpy()
    day_id = (idx_et.year * 10000 + idx_et.month * 100 + idx_et.day).to_numpy()
    return minute_et, day_id


def day_indices(day_id):
    """{ET day id: [bar indices of that day]}."""
    days = {}
    for i in range(len(day_id)):
        days.setdefault(int(day_id[i]), []).append(i)
    return days


# --------------------------------------------------------------------------
# ENTRY LOGIC — Python mirror of the kernel (Intraday_VWAP_Pullback_Short_Momentum.evaluate_jit).
# The kernel returns take_profit 0.0 (no take profit); this mirror returns
# take_profit None, which exploration._entries_from_callable accepts.
# --------------------------------------------------------------------------
def _atr_at(bars, idx, window):
    """Mean true range over the ``window`` bars ending at index ``idx``.

    Same definition as the kernel's _noise_atr_jit: true range per bar is
    max(high-low, |high-prev_close|, |low-prev_close|), where prev_close
    for the first bar in the array is that bar's own close.
    """
    if idx < 0 or window <= 0:
        return 0.0
    start = max(0, idx - window + 1)
    total = 0.0
    n = 0
    prev = float(bars[start - 1]["close"]) if start > 0 else None
    for i in range(start, idx + 1):
        h = float(bars[i]["high"])
        l = float(bars[i]["low"])
        c = float(bars[i]["close"])
        tr = h - l
        if prev is not None:
            tr = max(tr, abs(h - prev), abs(l - prev))
        total += tr
        n += 1
        prev = c
    return total / n if n else 0.0


def _day_context(bars, minute_et, day_id):
    """Per-day lookup: {day: {minute: index}}, open index, prior 15:55 close.

    prior_close[day] is the close of the most recent 15:55 ET bar strictly
    before that day (the kernel's packed prior close; it persists across a
    day with no 15:55 bar, e.g. a half-day). None before any 15:55 bar has
    been recorded — the kernel then anchors on today's open.
    """
    days_map = day_indices(day_id)
    by_minute = {}
    open_idx = {}
    close_1555 = {}
    for day in sorted(days_map):
        by_minute[day] = {}
        for i in days_map[day]:
            by_minute[day].setdefault(int(minute_et[i]), i)
        if SESSION_START_ET in by_minute[day]:
            open_idx[day] = by_minute[day][SESSION_START_ET]
        if TIME_EXIT_ET in by_minute[day]:
            close_1555[day] = float(bars[by_minute[day][TIME_EXIT_ET]]["close"])
    prior_close = {}
    last = None
    for day in sorted(days_map):
        prior_close[day] = last
        if day in close_1555:
            last = close_1555[day]
    return {"by_minute": by_minute, "open_idx": open_idx,
            "prior_close": prior_close, "days_map": days_map}


def _bar_features(bars, i, ctx, minute_et, day_id, params):
    """The four entry conditions' ingredients at bar ``i`` (or None).

    Returns (direction, risk, tp_dist, features) where direction is -1
    (short) or 0, and features carries anchor_mean, anchor_prev,
    hour_ret, is_green, risk, tp_dist, bars_since_open for the
    distributions. Returns None when the bar cannot be evaluated (too
    early in the array, no open bar today, non-positive ATR).
    Mirrors the kernel bar for bar: same ATR definition, same anchor
    means, same hour-momentum window, same green-trigger reading.
    """
    anchor_slope_bars = int(params.get("anchor_slope_bars", ANCHOR_SLOPE_BARS))
    hour_momentum_bars = int(params.get("hour_momentum_bars", HOUR_MOMENTUM_BARS))
    hour_threshold = float(params.get("hour_threshold", HOUR_THRESHOLD))
    atr_window = int(params.get("atr_window", ATR_WINDOW))
    sl_mult = float(params.get("sl_mult", SL_MULT))
    tp_mult = float(params.get("tp_mult", TP_MULT))
    bar_minutes = int(params.get("bar_minutes", 5))
    minute = int(minute_et[i])
    day = int(day_id[i])
    if i < atr_window - 1:
        return None
    bars_since_open = (minute - SESSION_START_ET) // bar_minutes
    if bars_since_open < 0:
        return None
    # Today's open bar, POSITIONALLY: the bar bars_since_open positions
    # back — exactly what the kernel computes (open_idx = n_bars - 1 -
    # bars_since_open). The kernel cannot verify the bar's minute label,
    # so on a day whose 09:30 bar is missing from the data it uses the
    # bar sitting there instead; this mirror does the same, so the two
    # agree bar for bar.
    open_idx = i - bars_since_open
    if open_idx < 0:
        return None
    if bars_since_open < hour_momentum_bars:
        return None
    today_open = float(bars[open_idx]["open"])
    if today_open <= 0.0:
        return None
    closes = [float(bars[k]["close"]) for k in range(open_idx, i + 1)]
    anchor_mean = sum(closes) / len(closes)
    closes_prev = [float(bars[k]["close"])
                   for k in range(open_idx, i - anchor_slope_bars + 1)]
    anchor_prev = sum(closes_prev) / len(closes_prev)
    close = float(bars[i]["close"])
    open_price = float(bars[i]["open"])
    close_hour_ago = float(bars[i - hour_momentum_bars]["close"])
    if close_hour_ago <= 0.0 or close <= 0.0:
        return None
    hour_ret = (close - close_hour_ago) / close_hour_ago
    is_green = close > open_price
    atr = _atr_at(bars, i, atr_window)
    if atr <= 0.0:
        return None
    risk = sl_mult * atr
    tp_dist = tp_mult * atr
    direction = 0
    if (close < anchor_mean and anchor_mean < anchor_prev
            and hour_ret <= -hour_threshold and is_green):
        direction = -1
    features = {"anchor_mean": anchor_mean, "anchor_prev": anchor_prev,
                "hour_ret": hour_ret, "is_green": is_green, "risk": risk,
                "tp_dist": tp_dist, "bars_since_open": bars_since_open}
    return direction, risk, tp_dist, features


def baseline_entries(bars, minute_et, day_id, params, drop=None):
    """Baseline entries as specified, on 5m bars (entry-callable shape).

    Trade-state-aware mirror of the kernel: it simulates the position
    state the kernel carries, so the entry set is the TRADEABLE set,
    not every signal bar. On every bar, an active trade is checked for
    exit first — on the bar CLOSE only, exactly as the kernel does
    (time exit at the 15:55 bar or an overnight bar; TP if the close is
    at or below the TP; SL if the close is at or above the SL; a wick
    through a level that closes back does NOT exit). A trade still
    active at a day boundary is time-exited there with the streak reset.
    A losing exit (SL, or a losing time exit) increments the day's
    consecutive-loss streak; a winning exit resets it. A new entry
    fires only when flat, inside the window, trades_today <
    MAX_TRADES_DAILY and the streak is below max_consecutive_losses.
    ``drop`` selects an Iteration 1 alternative: 'hour' drops the
    hour-momentum filter, 'slope' drops the anchor-slope filter. Each
    entry carries stop_loss (entry + SL_MULT x ATR(14)) and take_profit
    (entry - TP_MULT x ATR(14)).
    """
    max_losses = int(params.get("max_consecutive_losses", 2))
    entries = []
    trades_today = {}
    loss_streak = {}
    active = None  # {"sl":, "tp":, "entry_price":, "day":}
    prev_day = None
    ctx = _day_context(bars, minute_et, day_id)
    for i in range(len(bars)):
        minute = int(minute_et[i])
        day = int(day_id[i])
        if prev_day is not None and day != prev_day:
            # New day: counters reset; a carried trade time-exits at the
            # day boundary (the kernel returns EXIT_TIME with the streak
            # reset to 0 — the carry's outcome does NOT count toward the
            # new day's streak).
            trades_today[day] = 0
            loss_streak[day] = 0
            active = None
        prev_day = day
        trades_today.setdefault(day, 0)
        loss_streak.setdefault(day, 0)
        # --- Exit check for an active trade (any bar). Mirrors the
        # kernel's active branch exactly: exits are checked on the bar
        # CLOSE only (never the high/low — a wick through a level that
        # closes back does NOT exit). Time exit first (minute >= 15:55
        # or an overnight bar before 09:30), then TP (close <= TP),
        # then SL (close >= SL). ---
        if active is not None:
            close = float(bars[i]["close"])
            exited = None
            pnl = 0.0
            if minute >= TIME_EXIT_ET or minute < SESSION_START_ET:
                exited = "TIME_EXIT"
                pnl = active["entry_price"] - close
            elif close <= active["tp"]:
                exited = "TP"
                pnl = active["entry_price"] - active["tp"]
            elif close >= active["sl"]:
                exited = "SL"
                pnl = active["entry_price"] - active["sl"]
            if exited is not None:
                loss_streak[day] = loss_streak.get(day, 0) + 1 if pnl < 0 else 0
                active = None
        # --- Entry check (window only, flat, guards). ---
        if active is None and ENTRY_START_ET <= minute <= ENTRY_END_ET:
            if (trades_today.get(day, 0) < MAX_TRADES_DAILY
                    and loss_streak.get(day, 0) < max_losses):
                got = _bar_features(bars, i, ctx, minute_et, day_id, params)
                if got is None:
                    continue
                direction, risk, tp_dist, feats = got
                if drop == "hour":
                    # Recompute direction without the hour-momentum condition.
                    close = float(bars[i]["close"])
                    if (close < feats["anchor_mean"]
                            and feats["anchor_mean"] < feats["anchor_prev"]
                            and feats["is_green"]):
                        direction = -1
                    else:
                        direction = 0
                elif drop == "slope":
                    close = float(bars[i]["close"])
                    if (close < feats["anchor_mean"]
                            and feats["hour_ret"] <= float(params.get("hour_threshold", HOUR_THRESHOLD))
                            and feats["is_green"]):
                        direction = -1
                    else:
                        direction = 0
                if direction == 0 or risk <= 0.0 or tp_dist <= 0.0:
                    continue
                close = float(bars[i]["close"])
                entries.append({"index": int(i),
                                "entry_price": close,
                                "direction": int(direction),
                                "stop_loss": float(close + risk),
                                "take_profit": float(close - tp_dist)})
                active = {"sl": float(close + risk),
                          "tp": float(close - tp_dist),
                          "entry_price": close, "day": day}
                trades_today[day] = trades_today.get(day, 0) + 1
    return entries


# --------------------------------------------------------------------------
# OPPORTUNITIES (Section 3.7) — defined from price alone.
# --------------------------------------------------------------------------
def build_opportunities(bars, minute_et, day_id, params):
    """Opportunity set, defined from price alone before looking at entries.

    SHORT ONLY. Per ET day, the first 5-minute bar inside the entry
    window from which price moved at least R = SL_MULT x ATR(14)
    DOWNWARD before the 15:55 bar. Completion is the first bar whose
    close reached the level. At most 1 opportunity per day. A day with
    no such move has no opportunity.
    """
    days_map = day_indices(day_id)
    sl_mult = float(params.get("sl_mult", SL_MULT))
    atr_window = int(params.get("atr_window", ATR_WINDOW))
    opportunities = []
    for day in sorted(days_map):
        idxs = days_map[day]
        window_idxs = [i for i in idxs
                       if ENTRY_START_ET <= int(minute_et[i]) <= ENTRY_END_ET]
        exit_idxs = [i for i in idxs if int(minute_et[i]) <= TIME_EXIT_ET]
        if not window_idxs or not exit_idxs:
            continue
        last_idx = max(exit_idxs)
        direction = -1
        for i in window_idxs:
            r = sl_mult * _atr_at(bars, i, atr_window)
            if r <= 0.0:
                continue
            ref = float(bars[i]["close"])
            level = ref + direction * r
            comp = None
            for j in idxs:
                if j <= i or j > last_idx:
                    continue
                c = float(bars[j]["close"])
                if c <= level:
                    comp = j
                    break
            if comp is None:
                continue
            opportunities.append({
                "start_index": int(i),
                "completion_index": int(comp),
                "direction": int(direction),
                "day": day,
                "minute": int(minute_et[i]),
                "r": r,
                "ref": ref,
                "level": level,
            })
            break  # first opportunity per day only
    return opportunities


def load_labelled_trades(path):
    """Labelled trades from the sandbox engine run (Stage 3 log schema)."""
    with open(path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def cross_check(entries, labelled):
    """Callable entries vs the engine's sandbox labelled log.

    The engine fills an entry at the next M1 row's open after the signal
    bar, so an engine Entry_Date should equal the callable entry
    timestamp + 1 minute, with (nearly) the same entry price. Stop loss
    and take profit must both match (this strategy HAS a take profit).
    The consecutive-loss guard is NOT mirrored (see the module
    docstring), so callable-only entries are expected on days where the
    engine hit 2 consecutive losses; they are reported, not hidden.
    """
    by_time = {}
    for e in entries:
        by_time[pd.Timestamp(e["timestamp"])] = e
    matched = []
    engine_only = []
    price_diffs = []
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
        dprice = abs(float(rec["Entry_Price"]) - float(e["entry_price"]))
        price_diffs.append(dprice)
        matched.append({
            "signal_time": str(signal),
            "fill_time": rec["Entry_Date"],
            "engine_price": float(rec["Entry_Price"]),
            "callable_price": float(e["entry_price"]),
            "price_diff": dprice,
            "sl_match": abs(float(rec["Stop_Loss"]) - float(e["stop_loss"])) < 0.01,
            "tp_match": abs(float(rec["Take_Profit"]) - float(e["take_profit"])) < 0.01,
            "label": rec["Label"],
        })
    fill_times = {pd.Timestamp(r["Entry_Date"]) - pd.Timedelta(minutes=1)
                  for r in labelled}
    callable_only = [
        {"timestamp": e["timestamp"], "entry_price": e["entry_price"]}
        for e in entries if pd.Timestamp(e["timestamp"]) not in fill_times
    ]
    return {
        "engine_trades": len(labelled),
        "callable_entries": len(entries),
        "matched": len(matched),
        "engine_only": engine_only,
        "callable_only": callable_only,
        "max_price_diff": max(price_diffs) if price_diffs else None,
        "sl_all_match": all(m["sl_match"] for m in matched),
        "tp_all_match": all(m["tp_match"] for m in matched),
        "matched_sample": matched[:3],
    }


def missed_analysis(opportunities, recall, entries, minute_et, day_id):
    """Why each missed opportunity was missed.

    wrong_direction: an entry fired in the window [start, completion) but
      in the opposite direction to the opportunity.
    no_entry: no entry fired in that window at all (filters did not align
      in time, or the day's one trade was already used by an earlier
      entry in the opposite direction).
    """
    entries_by_day = {}
    for e in entries:
        d = int(day_id[e["index"]])
        entries_by_day.setdefault(d, []).append(e)
    missed = recall["missed_opportunity_indices"]
    analysis = []
    for j in missed:
        opp = opportunities[j]
        day = opp["day"]
        window_entries = [e for e in entries_by_day.get(day, [])
                          if opp["start_index"] <= e["index"] < opp["completion_index"]]
        if window_entries and all(e["direction"] != opp["direction"]
                                  for e in window_entries):
            reason = "wrong_direction"
        else:
            reason = "no_entry"
        analysis.append({"day": day, "minute": opp["minute"],
                         "reason": reason, "r": opp["r"],
                         "direction": opp["direction"]})
    from collections import Counter
    return {"n_missed": len(analysis),
            "reasons": dict(Counter(a["reason"] for a in analysis)),
            "details": analysis}


# ==========================================================================
# ENTRY SEARCH (Section 3.18) — baseline entry across the instrument class
# ==========================================================================
def baseline_isolation_for(symbol, bars_cache):
    """Baseline entry isolation for one instrument (sandbox only).

    Loads the instrument's sandbox M1 bars, resamples to the strategy
    timeframe, extracts the baseline entries as specified (via the
    Python mirror callable), and runs entry isolation (mean move after
    entry at each horizon, gross and net of costs). The cost is the
    round-trip cost in basis points at this instrument's median entry
    price. Returns a summary dict; the resampled bars are cached in
    bars_cache for the diagnosis step.
    """
    m1 = load_sandbox_m1(symbol)
    bars = resample_5m(m1)
    bars_cache[symbol] = bars
    params = copy.deepcopy(DEFAULT_PARAMS)
    minute_et, day_id = et_frame(bars)
    raw = baseline_entries(bars, minute_et, day_id, copy.deepcopy(params))
    entries, _ = extract_entries(lambda b, p: raw, bars, copy.deepcopy(params))
    if not entries:
        return {"symbol": symbol, "entries": 0, "median_price": None,
                "cost_points": None, "isolation": {}, "net_r_edge": None,
                "best_net_r": None, "bars": len(bars)}
    prices = sorted(e["entry_price"] for e in entries)
    n = len(prices)
    median_price = (prices[n // 2] if n % 2 == 1
                    else (prices[n // 2 - 1] + prices[n // 2]) / 2.0)
    cost = (COST_BPS_ROUND_TRIP / 10000.0) * median_price
    iso = entry_isolation(bars, entries, horizons=(1, 5, EDGE_HORIZON),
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
      (highest EDGE_HORIZON-bar net R).
    - If it has no edge on any, carry forward the instrument where it
      performed best by the exploration diagnostics (highest
      EDGE_HORIZON-bar net mean R); the spec instrument is the tiebreak.
    - Aman's preference for this run: when diagnostics are close (the
      best non-US100 instrument within PREF_MARGIN_R of the best), carry
      forward the non-US100 instrument; use US100 only if it is clearly
      the best.
    Returns (chosen_symbol, reason, baseline_has_edge).
    """
    def key(r):
        return r["net_r_edge"] if r["net_r_edge"] is not None else float("-inf")
    ranked = sorted(results, key=key, reverse=True)
    with_edge = [r for r in ranked
                 if r["net_r_edge"] is not None and r["net_r_edge"] > EDGE_BAR_R]
    if with_edge:
        chosen = with_edge[0]
        reason = ("baseline entry has an edge on %s (%d-bar net %.3f R, "
                  "above the %.2f R bar)" % (chosen["symbol"], EDGE_HORIZON,
                                            chosen["net_r_edge"], EDGE_BAR_R))
        # Non-US100 preference when close.
        if chosen["symbol"] == SPEC_SYMBOL == "US100.cash":
            non_us = [r for r in with_edge if r["symbol"] != "US100.cash"]
            if non_us and (chosen["net_r_edge"] - non_us[0]["net_r_edge"]
                           <= PREF_MARGIN_R):
                alt = non_us[0]
                reason = ("baseline entry has an edge on US100 (%d-bar net %.3f R) "
                          "and on %s (%.3f R, within %.2f R); carrying forward "
                          "%s per Aman's non-US100 preference."
                          % (EDGE_HORIZON, chosen["net_r_edge"], alt["symbol"],
                             alt["net_r_edge"], PREF_MARGIN_R, alt["symbol"]))
                return alt["symbol"], reason, True
        return chosen["symbol"], reason, True
    best_r = ranked[0]["net_r_edge"]
    tied = [r for r in ranked if r["net_r_edge"] == best_r]
    if len(tied) > 1:
        spec = [r for r in tied if r["symbol"] == SPEC_SYMBOL]
        chosen = spec[0] if spec else tied[0]
    else:
        chosen = ranked[0]
    # Non-US100 preference when close (no edge anywhere).
    if chosen["symbol"] == "US100.cash":
        non_us = [r for r in ranked if r["symbol"] != "US100.cash"
                  and r["net_r_edge"] is not None]
        if non_us and (chosen["net_r_edge"] - non_us[0]["net_r_edge"]
                       <= PREF_MARGIN_R):
            alt = non_us[0]
            reason = ("no edge on any instrument; best performer %s (%.3f R) "
                      "and %s (%.3f R) are within %.2f R — carrying forward "
                      "%s per Aman's non-US100 preference."
                      % (chosen["symbol"], chosen["net_r_edge"], alt["symbol"],
                         alt["net_r_edge"], PREF_MARGIN_R, alt["symbol"]))
            return alt["symbol"], reason, False
    reason = ("no edge on any instrument; carrying forward the best "
              "performer by %d-bar net mean R (%s, %.3f R). Spec "
              "instrument is the tiebreak." % (EDGE_HORIZON, chosen["symbol"],
                                              chosen["net_r_edge"]))
    return chosen["symbol"], reason, False


# ==========================================================================
# ITERATION 1 ENTRIES — up to 2 NEW entries (v2.8 cap), each dropping ONE
# filter from the baseline, tested on the chosen instrument ONLY. Each is
# a (name, drop-flag) pair for baseline_entries.
# ==========================================================================
ITERATION_1 = [
    ("I1-A drop hour-momentum filter (level + anchor slope + green trigger)",
     "hour"),
    ("I1-B drop anchor-slope filter (level + hour momentum + green trigger)",
     "slope"),
]


def test_entry(name, drop, bars, minute_et, day_id, params, cost):
    """Test one entry idea on the chosen instrument's bars.

    Runs entry isolation (mean move after entry at each horizon, gross and
    net of costs). Returns a summary dict; has_edge is True only if the
    EDGE_HORIZON-bar net mean move is above EDGE_BAR_R (0.0).
    """
    raw = baseline_entries(bars, minute_et, day_id, copy.deepcopy(params),
                           drop=drop)
    entries, _ = extract_entries(lambda b, p: raw, bars, copy.deepcopy(params))
    if not entries:
        return {"name": name, "entries": 0, "isolation": {},
                "net_r_edge": None, "best_net_r": None, "has_edge": False}
    iso = entry_isolation(bars, entries, horizons=(1, 5, EDGE_HORIZON),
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

    # --- 3. Full diagnosis for the chosen instrument. ---
    bars = bars_cache[chosen_symbol]
    bars_df = pd.DataFrame(bars)
    minute_et, day_id = et_frame(bars)
    params = copy.deepcopy(DEFAULT_PARAMS)
    ctx = _day_context(bars, minute_et, day_id)
    opportunities = build_opportunities(bars, minute_et, day_id, params)
    print("[STAGE4] %s diagnosis: %d 5m bars, %d days, %d opportunities"
          % (chosen_symbol, len(bars), len(ctx["days_map"]),
             len(opportunities)))

    def opportunity_fn(bars_in):
        return [{"start_index": o["start_index"],
                 "completion_index": o["completion_index"],
                 "direction": o["direction"]} for o in opportunities]

    def distribution_fn(bars_in, entries_in):
        feats = []
        for e in entries_in:
            got = _bar_features(bars_in, e["index"], ctx, minute_et, day_id,
                                params)
            if got is not None:
                feats.append(got[3])
        return {"anchor_slope_points": {
                    "values": [f["anchor_mean"] - f["anchor_prev"] for f in feats],
                    "thresholds": [-50.0, -10.0, -1.0, 0.0]},
                "hour_momentum_pct": {
                    "values": [f["hour_ret"] * 100.0 for f in feats],
                    "thresholds": [-1.0, -0.5, -0.2, -0.1]},
                "entry_risk_points": {
                    "values": [f["risk"] for f in feats],
                    "thresholds": [10.0, 20.0, 40.0, 80.0]},
                "take_profit_distance_points": {
                    "values": [f["tp_dist"] for f in feats],
                    "thresholds": [10.0, 20.0, 40.0, 80.0]},
                "bars_since_open": {
                    "values": [f["bars_since_open"] for f in feats],
                    "thresholds": [12, 30, 60]}}

    labelled = None
    if chosen_symbol == SPEC_SYMBOL and os.path.exists(SANDBOX_LABELLED_LOG):
        labelled = load_labelled_trades(SANDBOX_LABELLED_LOG)
        print("[STAGE4] sandbox labelled trades loaded: %d" % len(labelled))

    baseline_callable = (
        lambda bars_in, params_in: baseline_entries(
            bars_in, minute_et, day_id, params_in))
    report = explore(ResampledLoader(bars_df, chosen_symbol), chosen_symbol,
                     baseline_callable, copy.deepcopy(params), cost_per_trade=cost,
                     opportunity_fn=opportunity_fn,
                     distribution_fn=distribution_fn,
                     labelled_trades=labelled,
                     holding_bars=EDGE_HORIZON,
                     horizons=(1, 5, EDGE_HORIZON),
                     allocated_equity=100000.0)
    assert report["part"] == "sandbox"
    assert report["params_unchanged"] is True
    assert report["entries_count"] == chosen_res["entries"], (
        "explore() entries %d != search entries %d"
        % (report["entries_count"], chosen_res["entries"]))

    report["cost_derivation"] = {
        "median_entry_price": chosen_res["median_price"],
        "round_trip_bps": COST_BPS_ROUND_TRIP,
        "cost_per_trade_points": cost,
        "note": "Round-trip %.1f bps (%.1f bps per side) at the median %s entry price."
                % (COST_BPS_ROUND_TRIP, COST_BPS_ROUND_TRIP / 2.0, chosen_symbol),
    }
    report["opportunities_detail"] = opportunities
    report["entry_search"] = search_results
    report["chosen_instrument"] = chosen_symbol
    report["decision_reason"] = decision_reason
    report["baseline_has_edge"] = baseline_has_edge
    if labelled is not None:
        report["cross_check"] = cross_check(report["entries"], labelled)
        cc = report["cross_check"]
        print("[STAGE4] cross-check callable vs engine: %d/%d matched, "
              "SL all match: %s, TP all match: %s, engine-only %d, callable-only %d"
              % (cc["matched"], cc["engine_trades"], cc["sl_all_match"],
                 cc["tp_all_match"],
                 len(cc["engine_only"]), len(cc["callable_only"])))
    report["missed_opportunity_analysis"] = missed_analysis(
        opportunities, report["recall"], report["entries"], minute_et, day_id)

    # --- 4. Entry search outcome: baseline, Iteration 1, carry forward. ---
    outcome = None
    passing_entry = None
    iteration_1_results = None
    if baseline_has_edge:
        outcome = "baseline_passes"
        passing_entry = {"name": "baseline", "instrument": chosen_symbol,
                         "net_r_edge": chosen_res["net_r_edge"],
                         "entries": chosen_res["entries"]}
        print("[STAGE4] baseline entry has an edge on %s; no iterations needed."
              % chosen_symbol)
    else:
        print("[STAGE4] baseline has no edge; testing Iteration 1 (%d new entries) on %s ..."
              % (len(ITERATION_1), chosen_symbol))
        iteration_1_results = []
        for name, drop in ITERATION_1:
            res = test_entry(name, drop, bars, minute_et, day_id,
                             copy.deepcopy(params), cost)
            iteration_1_results.append(res)
            print("[STAGE4]   %s: %d entries, %d-bar net %s R (best %s R), edge: %s"
                  % (name, res["entries"], EDGE_HORIZON,
                     _fmt_r(res["net_r_edge"]), _fmt_r(res["best_net_r"]),
                     res["has_edge"]))
        with_edge = [r for r in iteration_1_results if r["has_edge"]]
        if with_edge:
            best = max(with_edge, key=lambda r: r["net_r_edge"])
            outcome = "iteration_passes"
            passing_entry = {"name": best["name"], "instrument": chosen_symbol,
                             "net_r_edge": best["net_r_edge"],
                             "entries": best["entries"]}
            print("[STAGE4] passing entry: %s (%d-bar net %.3f R)"
                  % (best["name"], EDGE_HORIZON, best["net_r_edge"]))
        else:
            # v2.8: if NONE has any edge, use the BASELINE and move
            # forward to Stage 5. Nothing is killed here.
            outcome = "no_edge_carry_baseline"
            passing_entry = {"name": "baseline", "instrument": chosen_symbol,
                             "net_r_edge": chosen_res["net_r_edge"],
                             "entries": chosen_res["entries"]}
            print("[STAGE4] no entry has an edge; carrying the BASELINE forward "
                  "to Stage 5 per v2.8 (nothing killed in Stage 4).")
    report["outcome"] = outcome
    report["passing_entry"] = passing_entry
    report["iteration_1_results"] = iteration_1_results

    # --- 5. Report + ledger. ---
    exploration.write_report(report, REPORT_JSON)
    text = exploration.report_to_text(report)
    extra = [
        "",
        "Entry search (%s class, %d-bar net mean R, edge bar %.2f R):"
        % (INSTRUMENT_CLASS, EDGE_HORIZON, EDGE_BAR_R),
    ]
    for r in search_results:
        extra.append("  %s: %d entries, %d-bar net %s R (gross %s R)"
                     % (r["symbol"], r["entries"], EDGE_HORIZON,
                        _fmt_r(r["net_r_edge"]),
                        _fmt_r(r["isolation"].get(str(EDGE_HORIZON), {})
                               .get("mean_move_R_gross"))))
    extra.append("Chosen instrument: %s — %s" % (chosen_symbol, decision_reason))
    if iteration_1_results is not None:
        extra.append("Iteration 1 (chosen instrument only):")
        for r in iteration_1_results:
            extra.append("  %s: %d entries, %d-bar net %s R, edge: %s"
                         % (r["name"], r["entries"], EDGE_HORIZON,
                            _fmt_r(r["net_r_edge"]), r["has_edge"]))
    extra.append("Outcome: %s; entry carried to Stage 5: %s on %s"
                 % (outcome, passing_entry["name"], passing_entry["instrument"]))
    extra.append("Opportunities: %d; recall: %s"
                 % (len(opportunities),
                    (report["recall"] or {}).get("recall")))
    extra.append("Costs: %.1f bps round trip (%.1f bps/side) at the median "
                 "%s entry price." % (COST_BPS_ROUND_TRIP,
                                     COST_BPS_ROUND_TRIP / 2.0, chosen_symbol))
    extra.append("Nothing killed in Stage 4 (workflow v2.8). Trial count "
                 "unchanged (entry search does not count).")
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text + "\n" + "\n".join(extra) + "\n")
    print(text)
    print("\n".join(extra))
    print("[STAGE4] wrote %s and %s" % (REPORT_JSON, REPORT_TXT))

    ledger = trial_ledger.load_ledger(LEDGER_PATH)
    trial_ledger.add_stage_entry(
        ledger, STRATEGY_ID, 4,
        "Stage 4: baseline entry isolation on the momentum class (%s, %d-bar net R). "
        "Chosen instrument %s (%s). Outcome %s; entry carried to Stage 5: %s. "
        "Recall %s on %d opportunities. No kill (v2.8); trial count unchanged."
        % (", ".join("%s %s R" % (r["symbol"], _fmt_r(r["net_r_edge"]))
                     for r in search_results),
           EDGE_HORIZON, chosen_symbol, decision_reason, outcome,
           passing_entry["name"],
           (report["recall"] or {}).get("recall"), len(opportunities)))
    trial_ledger.save_ledger(ledger, LEDGER_PATH)
    print("[STAGE4] ledger saved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
