"""Stage 4 exploration driver — Intraday Noise Band Trend Momentum.

Stage 4 is where the entry and the instrument are found, on the sandbox
only. Nothing here is proof that the strategy works. Proof comes later,
on validation and holdout. This stage is for learning and searching.

What it does, in order (workflow v2.8, master plan Section 3.18, plus
Aman's fallback rules for THIS run, which govern over the v2.8 caps
where they differ):
1. Baseline entry, spec instrument. Run the baseline entry (entry
   isolation: no SL / TP / filters, fixed exit after a set number of
   bars) on the instrument named in the spec.
2. Baseline entry, same class. Run the same baseline entry on the other
   instruments in the strategy's class (momentum).
3. Decide the instrument. Carry forward ONE instrument — the one where
   the baseline entry shows an edge. If it has an edge on more than one,
   take the best. If it has no edge on any, carry forward the instrument
   where it performed best by the exploration diagnostics; the spec
   instrument is the tiebreak.
4. If the baseline entry has an edge on the chosen instrument, it is the
   entry. No iterations are needed.
5. If not, try up to 3 NEW entries (Aman's fallback for this run):
   each drops ONE filter from the baseline (I1-A drops the efficiency
   ratio, I1-B drops the SMA trend filter, I1-C drops the 8-bar
   breakout), tested on the chosen instrument ONLY. If more than one
   shows an edge, select the best.
6. If still no edge, do NOT kill the idea. Carry the BASELINE forward to
   Stage 5 regardless (Aman's fallback for this run), and record the
   no-edge result in the Trial Ledger. The idea is only killed if it
   fails the Stage 5 gate. No variation is created to rescue it.

What counts as an edge: the entry shows a positive average move net of
costs at the EDGE_HORIZON horizon (entry isolation). The bar is strict —
a barely-positive result is not an edge. See EDGE_BAR_R below. The edge
horizon for this strategy is EDGE_HORIZON = 20 bars: the hypothesis
claims continuation over the next 20 bars (100 minutes).

DUMB EXIT — NO TAKE PROFIT: this strategy has no take-profit level, so
the engine plumbing that requires a real TP level
(exploration._entries_from_class, register_baseline) cannot drive the
class directly. Stage 4 therefore drives the entry through the
documented entry-callable interface of exploration.extract_entries: the
callable below (baseline_entries) is a line-for-line Python mirror of
the kernel's five entry conditions, and its entries are cross-checked
1:1 against the engine's sandbox labelled log (Stage 3 run) — entry
time, entry price and stop loss must match. No fake TP level is ever
written: the callable returns take_profit None and the labelled log
carries Take_Profit 0.0 (= no take profit).

Opportunity set (Section 3.7), defined from price alone: per ET day and
per direction, the first 5-minute bar inside the entry window from
which price moved at least R = 2 x ATR(14) in that direction before the
15:55 bar. Completion is the first bar whose close reached the level.
At most 2 opportunities per day (one long, one short).

Outputs: an exploration report (JSON + text) in the run folder, with the
per-instrument entry-search summary, the chosen instrument, the
iteration results, and the outcome. A Stage 4 ledger entry records the
outcome with its numbers. Nothing is killed in Stage 4.

Run from the repo root with the venv:
    python scripts/run_stage4_noise_band.py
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
STRATEGY_ID = "intraday-noise-band-trend-momentum"
RUN_FOLDER = "runs/intraday-noise-band-trend-momentum/stage4"
SPEC_SYMBOL = "US100.cash"                    # instrument named in the spec
STRATEGY_CLASS_NAME = "Intraday_Noise_Band_Trend_Momentum"  # baseline class in strategy.py
INSTRUMENT_CLASS = "momentum"                 # "momentum" or "mean-reverting"
CLASS_INSTRUMENTS = ["US100.cash", "BTCUSD", "XAUUSD", "USOIL.cash"]
TIMEFRAME = "5m"                              # bar timeframe the strategy uses
COST_BPS_ROUND_TRIP = 1.0                     # round-trip cost, basis points
EDGE_BAR_R = 0.05                             # strict edge bar, in R (20-bar net)
EDGE_HORIZON = 20                             # holding horizon, bars (100 minutes)
LEDGER_PATH = "runs/intraday-noise-band-trend-momentum/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-noise-band-trend-momentum/state/split_manifest.json"
SESSION_START_ET = 570                        # 09:30 ET, session start
ENTRY_START_ET = 580                          # 09:40 ET, entry window open
ENTRY_END_ET = 900                            # 15:00 ET, entry window close
TIME_EXIT_ET = 955                            # 15:55 ET, time exit cutoff
MA_PERIOD = 16                                # SMA period
BREAKOUT_LEN = 8                              # prior bars for high/low breakout
ER_WINDOW = 20                                # efficiency-ratio window, candles
ER_THRESHOLD = 0.4                            # efficiency-ratio threshold
BAND_MULT = 1.0                               # noise-band half-width multiplier
ATR_WINDOW = 78                               # trailing bars, noise-band mean TR
ATR_STOP_WINDOW = 14                          # ATR(14) for the stop
SL_MULT = 2.0                                 # stop distance, x ATR(14)
SANDBOX_LABELLED_LOG = "runs/intraday-noise-band-trend-momentum/stage4/single_run_NBTM_SANDBOX_labeled_trade_log.csv"
REPORT_JSON = "runs/intraday-noise-band-trend-momentum/stage4/exploration_report_nbtm.json"
REPORT_TXT = "runs/intraday-noise-band-trend-momentum/stage4/exploration_report_nbtm.txt"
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
# ENTRY LOGIC — Python mirror of the kernel (Intraday_Noise_Band_Trend_Momentum.evaluate_jit).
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
    """The five entry conditions' ingredients at bar ``i`` (or None).

    Returns (direction, risk, features) where direction is +1 / -1 / 0
    and features carries w, er, sma, sma_prev, hh, ll, atr_stop for the
    distributions. Returns None when the bar cannot be evaluated (too
    early in the array, no open bar today, non-positive ATR).
    Mirrors the kernel bar for bar: same ATR definition, same SMA/ER/
    breakout windows, same anchor and band.
    """
    ma_period = int(params.get("ma_period", MA_PERIOD))
    breakout_len = int(params.get("breakout_len", BREAKOUT_LEN))
    er_window = int(params.get("er_window", ER_WINDOW))
    er_threshold = float(params.get("er_threshold", ER_THRESHOLD))
    band_mult = float(params.get("band_mult", BAND_MULT))
    atr_window = int(params.get("atr_window", ATR_WINDOW))
    atr_stop_window = int(params.get("atr_stop_window", ATR_STOP_WINDOW))
    sl_mult = float(params.get("sl_mult", SL_MULT))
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
    # so on a day whose 09:30 bar is missing from the data (e.g.
    # 2018-02-14) it uses the bar sitting there instead; this mirror does
    # the same, so the two agree bar for bar.
    open_idx = i - bars_since_open
    if open_idx < 0:
        return None
    today_open = float(bars[open_idx]["open"])
    if today_open <= 0.0:
        return None
    prev_close = ctx["prior_close"].get(day)
    if prev_close is not None and prev_close > 0:
        anchor_high = max(today_open, prev_close)
        anchor_low = min(today_open, prev_close)
    else:
        anchor_high = today_open
        anchor_low = today_open
    atr = _atr_at(bars, i, atr_window)
    close = float(bars[i]["close"])
    if atr <= 0.0 or close <= 0.0:
        return None
    w = band_mult * (atr / close) * math.sqrt(float(bars_since_open))
    upper_band = anchor_high * (1.0 + w)
    lower_band = anchor_low * (1.0 - w)
    closes = [float(bars[k]["close"]) for k in range(i - ma_period + 1, i + 1)]
    sma = sum(closes) / ma_period
    closes_prev = [float(bars[k]["close"]) for k in range(i - ma_period, i)]
    sma_prev = sum(closes_prev) / ma_period
    hh = max(float(bars[k]["high"]) for k in range(i - breakout_len, i))
    ll = min(float(bars[k]["low"]) for k in range(i - breakout_len, i))
    er_num = abs(close - float(bars[i - er_window]["close"]))
    er_den = 0.0
    for k in range(i - er_window + 1, i + 1):
        er_den += abs(float(bars[k]["close"]) - float(bars[k - 1]["close"]))
    er = er_num / er_den if er_den > 0.0 else 0.0
    direction = 0
    if (close > sma and sma > sma_prev and close > hh
            and er > er_threshold and close > upper_band):
        direction = 1
    elif (close < sma and sma < sma_prev and close < ll
            and er > er_threshold and close < lower_band):
        direction = -1
    atr_stop = _atr_at(bars, i, atr_stop_window)
    risk = sl_mult * atr_stop
    features = {"w": w, "er": er, "sma": sma, "sma_prev": sma_prev,
                "hh": hh, "ll": ll, "risk": risk,
                "bars_since_open": bars_since_open,
                "upper_band": upper_band, "lower_band": lower_band}
    return direction, risk, features


def baseline_entries(bars, minute_et, day_id, params, drop=None):
    """Baseline entries as specified, on 5m bars (entry-callable shape).

    Evaluated on every 5m bar close in the entry window, max 1 trade per
    day, no re-entry. ``drop`` selects an Iteration 1 alternative: 'er'
    drops the efficiency-ratio filter, 'sma' drops the SMA trend filter,
    'breakout' drops the 8-bar breakout filter. Each entry carries
    stop_loss (entry -/+ 2 x ATR(14)) and take_profit None (no TP).
    """
    ctx = _day_context(bars, minute_et, day_id)
    entries = []
    traded_days = set()
    for i in range(len(bars)):
        minute = int(minute_et[i])
        day = int(day_id[i])
        if minute < ENTRY_START_ET or minute > ENTRY_END_ET:
            continue
        if day in traded_days:
            continue
        got = _bar_features(bars, i, ctx, minute_et, day_id, params)
        if got is None:
            continue
        direction, risk, feats = got
        if drop == "er":
            # Recompute direction without the ER condition.
            close = float(bars[i]["close"])
            if (close > feats["sma"] and feats["sma"] > feats["sma_prev"]
                    and close > feats["hh"] and close > feats["upper_band"]):
                direction = 1
            elif (close < feats["sma"] and feats["sma"] < feats["sma_prev"]
                    and close < feats["ll"] and close < feats["lower_band"]):
                direction = -1
            else:
                direction = 0
        elif drop == "sma":
            close = float(bars[i]["close"])
            if (close > feats["hh"] and feats["er"] > float(params.get("er_threshold", ER_THRESHOLD))
                    and close > feats["upper_band"]):
                direction = 1
            elif (close < feats["ll"] and feats["er"] > float(params.get("er_threshold", ER_THRESHOLD))
                    and close < feats["lower_band"]):
                direction = -1
            else:
                direction = 0
        elif drop == "breakout":
            close = float(bars[i]["close"])
            if (close > feats["sma"] and feats["sma"] > feats["sma_prev"]
                    and feats["er"] > float(params.get("er_threshold", ER_THRESHOLD))
                    and close > feats["upper_band"]):
                direction = 1
            elif (close < feats["sma"] and feats["sma"] < feats["sma_prev"]
                    and feats["er"] > float(params.get("er_threshold", ER_THRESHOLD))
                    and close < feats["lower_band"]):
                direction = -1
            else:
                direction = 0
        if direction == 0 or risk <= 0.0:
            continue
        close = float(bars[i]["close"])
        sl = close - risk if direction > 0 else close + risk
        entries.append({"index": int(i),
                        "entry_price": close,
                        "direction": int(direction),
                        "stop_loss": float(sl),
                        "take_profit": None})
        traded_days.add(day)
    return entries


# --------------------------------------------------------------------------
# OPPORTUNITIES (Section 3.7) — defined from price alone.
# --------------------------------------------------------------------------
def build_opportunities(bars, minute_et, day_id, params):
    """Opportunity set, defined from price alone before looking at entries.

    Per ET day and per direction, the first 5-minute bar inside the entry
    window from which price moved at least R = SL_MULT x ATR(14) in that
    direction before the 15:55 bar. Completion is the first bar whose
    close reached the level. At most 2 opportunities per day (one long,
    one short). A day with no such move has no opportunity.
    """
    days_map = day_indices(day_id)
    sl_mult = float(params.get("sl_mult", SL_MULT))
    atr_stop_window = int(params.get("atr_stop_window", ATR_STOP_WINDOW))
    opportunities = []
    for day in sorted(days_map):
        idxs = days_map[day]
        window_idxs = [i for i in idxs
                       if ENTRY_START_ET <= int(minute_et[i]) <= ENTRY_END_ET]
        exit_idxs = [i for i in idxs if int(minute_et[i]) <= TIME_EXIT_ET]
        if not window_idxs or not exit_idxs:
            continue
        last_idx = max(exit_idxs)
        for direction in (1, -1):
            for i in window_idxs:
                r = sl_mult * _atr_at(bars, i, atr_stop_window)
                if r <= 0.0:
                    continue
                ref = float(bars[i]["close"])
                level = ref + direction * r
                comp = None
                for j in idxs:
                    if j <= i or j > last_idx:
                        continue
                    c = float(bars[j]["close"])
                    if direction > 0 and c >= level:
                        comp = j
                        break
                    if direction < 0 and c <= level:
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
                break  # first opportunity per direction per day only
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
    must match. Take profit is NOT checked: the strategy has no take
    profit (labelled log Take_Profit 0.0, callable take_profit None).
    Reports matched, engine-only and callable-only entries.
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
        "take_profit": "not checked — no take profit (log 0.0, callable None)",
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
        return chosen["symbol"], reason, True
    best_r = ranked[0]["net_r_edge"]
    tied = [r for r in ranked if r["net_r_edge"] == best_r]
    if len(tied) > 1:
        spec = [r for r in tied if r["symbol"] == SPEC_SYMBOL]
        chosen = spec[0] if spec else tied[0]
    else:
        chosen = ranked[0]
    reason = ("no edge on any instrument; carrying forward the best "
              "performer by %d-bar net mean R (%s, %.3f R). Spec "
              "instrument is the tiebreak." % (EDGE_HORIZON, chosen["symbol"],
                                              chosen["net_r_edge"]))
    return chosen["symbol"], reason, False


# ==========================================================================
# ITERATION 1 ENTRIES — up to 3 NEW entries (Aman's fallback for this run),
# each dropping ONE filter from the baseline, tested on the chosen
# instrument ONLY. Each is a (name, drop-flag) pair for baseline_entries.
# ==========================================================================
ITERATION_1 = [
    ("I1-A drop efficiency-ratio filter (SMA + breakout + band)",
     "er"),
    ("I1-B drop SMA trend filter (breakout + ER + band)",
     "sma"),
    ("I1-C drop 8-bar breakout filter (SMA + ER + band)",
     "breakout"),
]


def test_entry(name, drop, bars, minute_et, day_id, params, cost):
    """Test one entry idea on the chosen instrument's bars.

    Runs entry isolation (mean move after entry at each horizon, gross and
    net of costs). Returns a summary dict; has_edge is True only if the
    EDGE_HORIZON-bar net mean move is above the strict EDGE_BAR_R bar.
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
                feats.append(got[2])
        return {"noise_band_half_width_frac": {
                    "values": [f["w"] for f in feats],
                    "thresholds": [0.001, 0.002, 0.005, 0.01]},
                "efficiency_ratio": {
                    "values": [f["er"] for f in feats],
                    "thresholds": [0.4, 0.5, 0.6, 0.8]},
                "entry_risk_points": {
                    "values": [f["risk"] for f in feats],
                    "thresholds": [10.0, 20.0, 40.0, 80.0]},
                "sma_slope_points": {
                    "values": [f["sma"] - f["sma_prev"] for f in feats],
                    "thresholds": [0.0, 1.0, 5.0]},
                "bars_since_open": {
                    "values": [f["bars_since_open"] for f in feats],
                    "thresholds": [10, 30, 60]}}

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
              "SL all match: %s, engine-only %d, callable-only %d"
              % (cc["matched"], cc["engine_trades"], cc["sl_all_match"],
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
            # Aman's fallback for this run: if NONE has any edge, use the
            # BASELINE and move forward to Stage 5. Nothing is killed here.
            outcome = "no_edge_carry_baseline"
            passing_entry = {"name": "baseline", "instrument": chosen_symbol,
                             "net_r_edge": chosen_res["net_r_edge"],
                             "entries": chosen_res["entries"]}
            print("[STAGE4] no entry has an edge; carrying the BASELINE forward "
                  "to Stage 5 per Aman's fallback (nothing killed in Stage 4).")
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
