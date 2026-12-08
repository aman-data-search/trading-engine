"""Stage 4 exploration driver — Intraday Same Slot Periodicity Momentum.

Stage 4 is where the entry and the instrument are found, on the sandbox
only. Nothing here is proof that the strategy works. Proof comes later,
on validation and holdout. This stage is for learning and searching.

What it does, in order (workflow v2.6, master plan Section 3.18):
1. Baseline entry, spec instrument. Run the baseline entry (entry
   isolation: no SL / TP / filters, fixed exit after a set number of
   bars) on the instrument named in the spec.
2. Baseline entry, same class. Run the same baseline entry on the other
   instruments in the strategy's class (momentum or mean-reverting).
3. Decide the instrument. Carry forward ONE instrument — the one where
   the baseline entry shows an edge. If it has an edge on more than one,
   take the best. If it has no edge on any, carry forward the instrument
   where it performed best by the exploration diagnostics; the spec
   instrument is the tiebreak. (Confirmed by Aman 2026-12-08 as the
   best-performer rule.)
4. If the baseline entry has an edge on the chosen instrument, it is the
   entry. No iterations are needed.
5. If not, Iteration 1: 3–5 NEW entries, from the paper's observations
   and domain knowledge of the chosen instrument, tested on that
   instrument ONLY. If more than one shows an edge, select the best.
6. If still no edge, Iteration 2: 3–5 NEW entries (not repeats of
   Iteration 1), same instrument. If one shows an edge, select the best.
7. If still no edge, kill the idea. Record it in the Trial Ledger with
   its numbers and stop. No third iteration, no new variation,
   no re-tune.

What counts as an edge: the entry shows a positive average move net of
costs at a holding horizon (entry isolation). The bar is strict — a
barely-positive result is not an edge. See EDGE_BAR_R below. The edge
horizon for this strategy is EDGE_HORIZON = 5 bars: the holding period
is one 30-minute slot (6 five-minute candles from the pre-slot decision
bar to the slot's last candle), so 5 bars after the decision bar covers
the first 25 minutes of the slot — a conservative proxy for the full
slot move. The 0.05R strictness bar itself is unchanged.

This strategy's clock is ET (the US cash session 09:30-16:00, 13
half-hour slots). All minutes and day ids here are ET. A slot's return
is close(last candle of the slot) / open(first candle of the slot) - 1,
with slot k = candles labelled 570+30k .. 595+30k ET and the decision
bar labelled 565+30k ET (see the class header in strategy.py). The
baseline entry fires at the decision bar in the direction of YESTERDAY's
same-slot return; the kernel carries yesterday's slot signs in its
packed state, and this driver recomputes them in full precision from
the 5-minute bars. The kernel quantises R (the trailing 14-bar ATR) to
0.1-pt steps; this driver quantises identically, so borderline levels
agree — the cross-check reports any mismatch, it is not hidden.

Cross-instrument caveat: the risk distance R is the trailing 14-bar ATR
of 5-minute bars, so it scales with each instrument's own volatility;
the point value comes from the registry per instrument (US100.cash and
BTCUSD 1.0, XAUUSD and USOIL.cash 100.0). The broker settles PnL at
$1/pt/unit while the registry point value is 100 for XAUUSD/USOIL, so
dollar expectancy/PnL on those two are 1/100th of real-contract dollars
— profit factor, win rate and all gate verdicts are unaffected.

What it does not do: no formal optimisation, no parameter grid, no
picking the best setting, no walk-forward tuning, no backtest for profit
as a verdict, no testing on validation or holdout. No variation is tested
here — variations are only written down after an entry passes, and tested
later on validation. New entries ARE tested here (Iterations 1 and 2),
because the exploration set is the search ground.

Outputs: an exploration report (JSON + text) in the run folder, with the
per-instrument entry-search summary, the chosen instrument, the
iteration results, and the outcome (passing entry or kill record). If
the idea is killed, a Trial Ledger Stage 4 entry records the kill. If
an entry passes, a Stage 4 entry records the pass with its measured numbers.

Run from the repo root with the venv:
    python scripts/run_stage4_exploration.py

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
Everything below it reads these values, except the blocks marked
"STRATEGY-SPECIFIC", which are this strategy's own entry logic — a new
strategy replaces those blocks with its own entry logic.
================================================================================
- STRATEGY_ID: the registered strategy id (Stage 1). Used for the
  Trial Ledger kill record only.
- RUN_FOLDER: where the report and logs go, under runs/<strategy>/stage4.
- SPEC_SYMBOL: the instrument named in the spec.
- STRATEGY_CLASS_NAME: the baseline strategy class in strategy.py.
- INSTRUMENT_CLASS: "momentum" or "mean-reverting" (master plan 3.18).
- CLASS_INSTRUMENTS: the instruments in that class, spec instrument
  first. A momentum strategy is tested on the momentum instruments only;
  a mean-reverting strategy on the mean-reverting instruments only.
- TIMEFRAME: the bar timeframe the strategy is defined on ("5m").
- COST_BPS_ROUND_TRIP: the round-trip cost in basis points (1 = 0.5 bps
  per side). The cost in price points is this fraction of each
  instrument's median entry price.
- EDGE_BAR_R: the strict edge bar, in units of risk (R). An entry has an
  edge only if its mean net move at the EDGE_HORIZON horizon is above this.
  0.05R means clearly positive, not barely positive.
- EDGE_HORIZON: the holding horizon in bars at which the edge is judged
  (5 for this strategy: the 30-minute slot, decision bar + 5 bars).
- SESSION_START_ET: the session start minute, in ET minutes (09:30 = 570).
  Strategy-specific.
- SLOTS_PER_DAY: the number of half-hour slots per session (13).
  Strategy-specific.
- SLOT_MINUTES: the slot length in minutes (30). Strategy-specific.
- ATR_WINDOW: the trailing bars for the risk distance R (14).
  Strategy-specific.
- SL_MULT: the stop distance, x R (1.0 for this strategy). Strategy-specific.
- TP_MULT: the take-profit distance, x R (1.5 for this strategy).
  Strategy-specific.
- MAG_FILTER_PCT: the Iteration 1 magnitude-filter threshold, in return
  fraction (0.001 = 0.10%). Strategy-specific.
- SANDBOX_LABELLED_LOG: the labelled trades from the sandbox engine run
  (run_sandbox_engine.py), for the label cross-check. Only the spec
  instrument has one.
- REPORT_JSON / REPORT_TXT: the exploration report paths.
- ITERATION 1 / ITERATION 2: the entry functions, further down in this
  file, in the sections marked "ITERATION 1 ENTRIES" and
  "ITERATION 2 ENTRIES". Each is a plain function returning entry dicts.
  A new strategy writes its own 3–5 entries per iteration there.
================================================================================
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
STRATEGY_ID = "intraday-same-slot-periodicity-momentum"
RUN_FOLDER = "runs/intraday-same-slot-periodicity-momentum/stage4"
SPEC_SYMBOL = "US100.cash"                    # instrument named in the spec
STRATEGY_CLASS_NAME = "Intraday_Same_Slot_Periodicity"       # baseline class in strategy.py
INSTRUMENT_CLASS = "momentum"                 # "momentum" or "mean-reverting"
CLASS_INSTRUMENTS = ["US100.cash", "BTCUSD", "XAUUSD", "USOIL.cash"]
TIMEFRAME = "5m"                              # bar timeframe the strategy uses
COST_BPS_ROUND_TRIP = 1.0                     # round-trip cost, basis points
EDGE_BAR_R = 0.05                             # strict edge bar, in R (5-bar net)
EDGE_HORIZON = 5                              # holding horizon, bars (30-min slot)
LEDGER_PATH = "runs/intraday-same-slot-periodicity-momentum/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-same-slot-periodicity-momentum/state/split_manifest.json"
SESSION_START_ET = 570                        # 09:30 ET, session start
SLOTS_PER_DAY = 13                            # half-hour slots per session
SLOT_MINUTES = 30                             # minutes per slot
ATR_WINDOW = 14                               # trailing bars for R
SL_MULT = 1.0                                 # stop distance, x R
TP_MULT = 1.5                                 # take-profit distance, x R
MAG_FILTER_PCT = 0.001                        # magnitude filter, 0.10% return
SANDBOX_LABELLED_LOG = "runs/intraday-same-slot-periodicity-momentum/stage4/single_run_SSP_SANDBOX_labeled_trade_log.csv"
REPORT_JSON = "runs/intraday-same-slot-periodicity-momentum/stage4/exploration_report_ssp.json"
REPORT_TXT = "runs/intraday-same-slot-periodicity-momentum/stage4/exploration_report_ssp.txt"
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
    (label = right edge), so the 09:30 session bar carries minute 570 and
    the decision bar for slot 0 carries minute 565.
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
# STRATEGY-SPECIFIC — the same-slot return logic for this strategy.
# A new strategy replaces slot_days / build_opportunities with its own
# opportunity definition (Section 3.7) and its own distributions.
# --------------------------------------------------------------------------
def _atr14_at(bars, idx, window=ATR_WINDOW):
    """Mean true range over the ``window`` bars ending at index ``idx``.

    Same definition as the kernel's _atr14_jit: true range per bar is
    max(high-low, |high-prev_close|, |low-prev_close|), where prev_close
    for the first bar in the window is the close of the bar before the
    window (the kernel reads it from the window; here from ``bars``).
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


def _quant_r(r):
    """Quantize a risk distance to 0.1-pt steps, exactly as the kernel does.

    The kernel stores R as r_q = int(R / 0.1 + 0.5), capped at 1023, and
    uses R = r_q * 0.1 for its levels, so this driver quantises the same
    way for its opportunity levels and iteration entries.
    """
    q = int(r / 0.1 + 0.5)
    if q > 1023:
        q = 1023
    return q * 0.1 if q > 0 else 0.0


def slot_days(bars, minute_et, day_id):
    """Per-day slot returns, prior-day slots, and baseline decisions.

    For each ET day, slot k's return is close(last candle of the slot) /
    open(first candle of the slot) - 1, with slot k = candles labelled
    570+30k .. 595+30k ET. A slot is None when either candle is missing.
    ``count`` is the recorded prefix length (the kernel records slots in
    order and stops at the first missing one). The prior day is the
    previous trading day present in the data (Friday's slots rotate to
    Monday, as the kernel's day-boundary rotation does). The baseline
    decisions for a day are one per slot with a valid prior-day sign:
    entry at the decision bar (labelled 565+30k), direction from the
    prior-day same-slot sign, R from the trailing 14-bar ATR at the
    decision bar (quantized as the kernel does), SL/TP from the decision
    close +/- R multiples. Returns ({day: info}, incomplete_days) where
    info carries slots, count, prior_slots, prior_count and decisions,
    and incomplete_days lists days with count < 13.
    """
    days = day_indices(day_id)
    result = {}
    incomplete = []
    prev_slots = None
    prev_count = 0
    for day in sorted(days):
        idxs = days[day]
        by_minute = {}
        for i in idxs:
            by_minute.setdefault(int(minute_et[i]), i)
        slots = []
        for k in range(SLOTS_PER_DAY):
            first = by_minute.get(SESSION_START_ET + SLOT_MINUTES * k)
            last = by_minute.get(SESSION_START_ET + SLOT_MINUTES * k
                                 + (SLOT_MINUTES - 5))
            if first is None or last is None:
                slots.append(None)
            else:
                o = float(bars[first]["open"])
                c = float(bars[last]["close"])
                slots.append(c / o - 1.0 if o > 0.0 else None)
        count = 0
        for s in slots:
            if s is None:
                break
            count += 1
        if count < SLOTS_PER_DAY:
            incomplete.append(day)
        decisions = []
        if prev_slots is not None:
            for k in range(SLOTS_PER_DAY):
                if k >= prev_count:
                    break
                dec_idx = by_minute.get(SESSION_START_ET - 5 + SLOT_MINUTES * k)
                if dec_idx is None:
                    continue
                direction = 1 if prev_slots[k] > 0.0 else -1
                entry_price = float(bars[dec_idx]["close"])
                r = _quant_r(_atr14_at(bars, dec_idx))
                if r <= 0.0:
                    continue
                if direction > 0:
                    sl = entry_price - SL_MULT * r
                    tp = entry_price + TP_MULT * r
                else:
                    sl = entry_price + SL_MULT * r
                    tp = entry_price - TP_MULT * r
                decisions.append({
                    "idx": int(dec_idx), "minute": int(minute_et[dec_idx]),
                    "slot": k, "close": entry_price, "direction": direction,
                    "r": r, "sl": sl, "tp": tp,
                })
        result[day] = {"slots": slots, "count": count,
                       "prior_slots": prev_slots,
                       "prior_count": prev_count,
                       "decisions": decisions}
        prev_slots = slots
        prev_count = count
    return result, incomplete


def build_opportunities(bars, minute_et, day_id, slot_info):
    """Opportunity set (Section 3.7), defined from price alone.

    One opportunity per baseline decision (a slot with a valid prior-day
    sign) whose move reached the take-profit distance inside the slot:
    from the decision-bar close, price moved at least TP_MULT x R in the
    predicted direction (the prior-day same-slot sign) before the slot's
    last candle, where R is the quantized trailing 14-bar ATR at the
    decision bar. start_index is the decision bar; completion_index is
    the first 5m bar after it (same slot) whose close reached the TP
    level. Decisions whose TP level was never reached inside the slot
    are not opportunities. The returned list also carries the slot and
    the TP level.
    """
    days = day_indices(day_id)
    opportunities = []
    for day in sorted(slot_info):
        for dec in slot_info[day]["decisions"]:
            tp_level = dec["tp"]
            start_index = dec["idx"]
            slot_last_minute = (SESSION_START_ET + SLOT_MINUTES * dec["slot"]
                                + (SLOT_MINUTES - 5))
            comp = None
            for i in days.get(day, []):
                if i <= start_index:
                    continue
                if int(minute_et[i]) > slot_last_minute:
                    break
                c = float(bars[i]["close"])
                if dec["direction"] > 0 and c >= tp_level:
                    comp = (i, 1)
                    break
                if dec["direction"] < 0 and c <= tp_level:
                    comp = (i, -1)
                    break
            if comp is None:
                continue
            opportunities.append({
                "start_index": int(start_index),
                "completion_index": int(comp[0]),
                "direction": int(comp[1]),
                "day": day,
                "slot": dec["slot"],
                "minute": dec["minute"],
                "r": dec["r"],
                "ref": dec["close"],
                "tp_level": tp_level,
            })
    return opportunities


def load_labelled_trades(path):
    """Labelled trades from the sandbox engine run (Stage 3 log schema)."""
    with open(path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def cross_check(entries, labelled):
    """Explore() entries vs the engine's sandbox labelled log.

    The engine fills an entry at the next M1 row's open after the signal
    bar, so an engine Entry_Date should equal the explore entry timestamp
    + 1 minute, with (nearly) the same entry price. Reports matched,
    engine-only and explore-only entries, with the reason for any
    mismatch.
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
            "explore_price": float(e["entry_price"]),
            "price_diff": dprice,
            "sl_match": abs(float(rec["Stop_Loss"]) - float(e["stop_loss"])) < 0.01,
            "tp_match": abs(float(rec["Take_Profit"]) - float(e["take_profit"])) < 0.01,
            "label": rec["Label"],
        })
    fill_times = {pd.Timestamp(r["Entry_Date"]) - pd.Timedelta(minutes=1)
                  for r in labelled}
    explore_only = [
        {"timestamp": e["timestamp"], "entry_price": e["entry_price"]}
        for e in entries if pd.Timestamp(e["timestamp"]) not in fill_times
    ]
    return {
        "engine_trades": len(labelled),
        "explore_entries": len(entries),
        "matched": len(matched),
        "engine_only": engine_only,
        "explore_only": explore_only,
        "max_price_diff": max(price_diffs) if price_diffs else None,
        "sl_tp_all_match": all(m["sl_match"] and m["tp_match"] for m in matched),
        "matched_sample": matched[:3],
    }


def _entry_slot(minute):
    """Slot index of a baseline entry from its ET decision minute.

    Entries fire at the decision bar, labelled 565+30k ET. Returns None
    for a minute that is not a decision minute.
    """
    d = int(minute) - 565
    if d < 0 or d % 30 != 0:
        return None
    k = d // 30
    return k if 0 <= k < SLOTS_PER_DAY else None


def missed_analysis(opportunities, recall, entries, bars, minute_et, day_id, days_map):
    """Why each missed opportunity was missed.

    Reasons are judged per slot: the baseline entry fires at most once
    per slot, at the decision bar, so a miss has two causes:
    wrong_direction: an entry fired for the SAME slot in the window, but
      in the opposite direction to the opportunity (the kernel's packed
      prior-day sign and this driver's full-precision sign disagree —
      only on gappy days, where the kernel's catch-up reads a
      neighbouring candle).
    no_entry: no entry fired for that slot at all (no valid prior-day
      sign for the slot — first day, or an incomplete prior day — or the
      decision bar was missing from the data, or the risk distance
      quantized to zero). Entries for OTHER slots are not counted here:
      a later slot's entry is not a late entry for this slot.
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
        slot = opp["slot"]
        window_entries = [e for e in entries_by_day.get(day, [])
                          if opp["start_index"] <= e["index"] < opp["completion_index"]
                          and _entry_slot(minute_et[e["index"]]) == slot]
        if window_entries and all(e["direction"] != opp["direction"]
                                  for e in window_entries):
            reason = "wrong_direction"
        else:
            reason = "no_entry"
        analysis.append({"day": day, "slot": slot, "minute": opp["minute"],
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
    timeframe, extracts the baseline entries as specified, and runs entry
    isolation (mean move after entry at each horizon, gross and net of
    costs). The cost is the round-trip cost in basis points at this
    instrument's median entry price. Returns a summary dict; the resampled
    bars are cached in bars_cache for the diagnosis step.
    """
    m1 = load_sandbox_m1(symbol)
    bars = resample_5m(m1)
    bars_cache[symbol] = bars
    params = copy.deepcopy(DEFAULT_PARAMS)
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
    iso = entry_isolation(bars, entries, horizons=(1, 3, EDGE_HORIZON),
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
      (Confirmed by Aman 2026-12-08 as the best-performer rule — the
      driver comment calling it an assumption is stale and is corrected
      here.)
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
              "instrument is the tiebreak. [Confirmed by Aman 2026-12-08 "
              "as the best-performer rule.]" % (EDGE_HORIZON, chosen["symbol"],
                                               chosen["net_r_edge"]))
    return chosen["symbol"], reason, False


def _entry(index, bars, stop_loss, take_profit, direction=1):
    """One entry dict, in the shape exploration.extract_entries expects."""
    bar = bars[index]
    return {"index": int(index),
            "entry_price": float(bar["close"]),
            "direction": direction,
            "stop_loss": float(stop_loss),
            "take_profit": float(take_profit)}


def _by_minute_for(ctx, day):
    """{ET minute: bar index} for one day, from the ctx."""
    return ctx["by_minute"][day]


def _slot_entry(bars, ctx, day, slot, direction):
    """One same-slot entry at a slot's decision bar.

    Entry price is the decision bar's close (labelled 565+30k ET). R is
    the quantized trailing 14-bar ATR at the decision bar; stop loss is
    entry -/+ SL_MULT x R, take profit entry +/- TP_MULT x R. Returns
    None when the decision bar is missing or the risk is not positive.
    """
    by_minute = _by_minute_for(ctx, day)
    dec_idx = by_minute.get(SESSION_START_ET - 5 + SLOT_MINUTES * slot)
    if dec_idx is None:
        return None
    entry_price = float(bars[dec_idx]["close"])
    r = _quant_r(_atr14_at(bars, dec_idx))
    if r <= 0.0:
        return None
    if direction > 0:
        sl = entry_price - SL_MULT * r
        tp = entry_price + TP_MULT * r
    else:
        sl = entry_price + SL_MULT * r
        tp = entry_price - TP_MULT * r
    return _entry(dec_idx, bars, sl, tp, direction=direction)


def _past_slot_lists(ctx, day, n):
    """Slot-return lists of the ``n`` session days before ``day``.

    A session day is a day on which at least one slot was recorded
    (count > 0). Non-session days — Sundays and holidays, which carry
    only overnight bars — are skipped: "the past 5 trading days" means
    5 days on which the slot could have traded, not 5 calendar entries
    in the day list. The first implementation counted list-days and was
    poisoned by Sundays: every multi-day window contained a Sunday
    (all slots None), so the mean entries never fired (0 entries for
    I1-A, I1-D and I2-B in the first run). Fixed 2026-12-08; the first
    run's kill record was voided and Stage 4 re-run with this fix.
    """
    days = ctx["session_days"]
    pos = bisect.bisect_left(days, day)
    if pos < n:
        return None
    return [ctx["slot_info"][days[pos - 1 - j]]["slots"] for j in range(n)]


def _mean_slot_return(past_lists, slot):
    """Mean same-slot return over past days, or None if any is missing."""
    vals = []
    for lst in past_lists:
        v = lst[slot]
        if v is None:
            return None
        vals.append(v)
    return sum(vals) / len(vals)


# ==========================================================================
# ITERATION 1 ENTRIES — 3-5 NEW entries, from the paper's observations and
# domain knowledge of the chosen instrument, tested on that instrument
# ONLY. Each function takes (bars, params, ctx) and returns a list of
# entry dicts. ctx carries minute_et, day_id, days_map, slot_info,
# sorted_days, session_days and by_minute, built from the chosen instrument's bars in
# main(). A new strategy replaces these functions with its own
# Iteration 1 entries.
# ==========================================================================
def i1_five_day_mean(bars, params, ctx):
    """I1-A: 5-day mean same-slot return (long/short).

    The paper's periodicity persists for at least 40 trading days, so a
    single yesterday is a noisy read of the repeating pattern. Average
    the same-slot return over the past 5 trading days and trade the sign
    of the mean: a slot whose flow repeats in the same direction for a
    week is a stronger signal than one day's print. All 5 days must have
    the slot recorded; otherwise the slot is skipped. "Past 5 trading
    days" means 5 prior session days (see _past_slot_lists) — Sundays
    and holidays, which carry only overnight bars, do not count.
    """
    slot_info = ctx["slot_info"]
    entries = []
    for day in ctx["sorted_days"]:
        past = _past_slot_lists(ctx, day, 5)
        if past is None:
            continue
        for slot in range(SLOTS_PER_DAY):
            mean_ret = _mean_slot_return(past, slot)
            if mean_ret is None or mean_ret == 0.0:
                continue
            e = _slot_entry(bars, ctx, day, slot, 1 if mean_ret > 0.0 else -1)
            if e is not None:
                entries.append(e)
    return entries


def i1_magnitude_filter(bars, params, ctx):
    """I1-B: magnitude filter on yesterday's slot return (long/short).

    Trade only when |yesterday's same-slot return| exceeds 0.10% — a
    slot move large enough to be a real flow print rather than noise.
    The direction is still yesterday's sign. Small yesterday prints are
    dominated by bid-ask bounce and overnight noise, so they carry no
    usable periodicity signal; a material print is the flow the mechanism
    describes. Threshold is a round instrument-relative value (0.10% of
    price), not tuned.
    """
    slot_info = ctx["slot_info"]
    entries = []
    for day in ctx["sorted_days"]:
        info = slot_info[day]
        if info["prior_slots"] is None:
            continue
        for slot in range(SLOTS_PER_DAY):
            if slot >= info["prior_count"]:
                break
            if abs(info["prior_slots"][slot]) <= MAG_FILTER_PCT:
                continue
            direction = 1 if info["prior_slots"][slot] > 0.0 else -1
            e = _slot_entry(bars, ctx, day, slot, direction)
            if e is not None:
                entries.append(e)
    return entries


def i1_two_day_mean(bars, params, ctx):
    """I1-C: 2-day mean same-slot return (long/short).

    The paper's lags are 13, 26, 39, ... half-hours — yesterday AND the
    day before both predict today. Average the same-slot return over the
    past 2 trading days and trade the sign of the mean: two agreeing days
    are a cleaner read than one, while staying closer to the present than
    the 5-day mean. Both days must have the slot recorded. "Past 2
    trading days" means 2 prior session days (see _past_slot_lists).
    """
    slot_info = ctx["slot_info"]
    entries = []
    for day in ctx["sorted_days"]:
        past = _past_slot_lists(ctx, day, 2)
        if past is None:
            continue
        for slot in range(SLOTS_PER_DAY):
            mean_ret = _mean_slot_return(past, slot)
            if mean_ret is None or mean_ret == 0.0:
                continue
            e = _slot_entry(bars, ctx, day, slot, 1 if mean_ret > 0.0 else -1)
            if e is not None:
                entries.append(e)
    return entries


def i1_agreement_filter(bars, params, ctx):
    """I1-D: yesterday agrees with the 5-day mean (long/short).

    Trade yesterday's sign only when the 5-day mean same-slot return has
    the SAME sign: the daily print and the weekly pattern agree, so the
    slot's flow is persistent rather than a one-day spike. Days where
    yesterday contradicts the 5-day mean are skipped — the pattern is
    unresolved there. "Yesterday" here is the previous session day and
    the mean is over the past 5 session days (see _past_slot_lists), so
    the two agree on the same day count; all 5 past session days must
    have the slot recorded.
    """
    slot_info = ctx["slot_info"]
    entries = []
    for day in ctx["sorted_days"]:
        past = _past_slot_lists(ctx, day, 5)
        if past is None:
            continue
        for slot in range(SLOTS_PER_DAY):
            mean_ret = _mean_slot_return(past, slot)
            if mean_ret is None or mean_ret == 0.0:
                continue
            yest = past[0][slot]
            if yest is None or yest == 0.0:
                continue
            if (yest > 0.0) != (mean_ret > 0.0):
                continue
            e = _slot_entry(bars, ctx, day, slot, 1 if yest > 0.0 else -1)
            if e is not None:
                entries.append(e)
    return entries


ITERATION_1 = [
    ("I1-A 5-day mean same-slot return", i1_five_day_mean),
    ("I1-B magnitude filter (|yest| > 0.10%)", i1_magnitude_filter),
    ("I1-C 2-day mean same-slot return", i1_two_day_mean),
    ("I1-D yesterday agrees with 5-day mean", i1_agreement_filter),
]


# ==========================================================================
# ITERATION 2 ENTRIES — 3-5 NEW entries, NOT repeats of Iteration 1, same
# source (paper's observations + domain knowledge of the chosen instrument),
# same single instrument. A new strategy replaces these with its own
# Iteration 2 entries.
# ==========================================================================
def i2_contrarian_fade(bars, params, ctx):
    """I2-A: fade yesterday's same-slot return (long/short).

    The paper explicitly contrasts its daily-lag continuation with the
    short-term REVERSAL (negative autocorrelation at short lags, from
    temporary liquidity imbalances and bid-ask bounce). If the
    continuation is not the tradeable effect on this instrument, the
    reversal may be: enter at the decision bar in the OPPOSITE direction
    to yesterday's same-slot return. Note: this tests the paper's
    contrasting effect, not the periodicity mechanism itself — if it
    passed, the mechanism in the frozen spec would need revisiting.
    """
    slot_info = ctx["slot_info"]
    entries = []
    for day in ctx["sorted_days"]:
        info = slot_info[day]
        if info["prior_slots"] is None:
            continue
        for slot in range(SLOTS_PER_DAY):
            if slot >= info["prior_count"]:
                break
            direction = -1 if info["prior_slots"][slot] > 0.0 else 1
            e = _slot_entry(bars, ctx, day, slot, direction)
            if e is not None:
                entries.append(e)
    return entries


def i2_twenty_day_mean(bars, params, ctx):
    """I2-B: 20-day mean same-slot return (long/short).

    The paper finds the same-slot relation significant for at least 40
    trading days. A 20-day mean is the long-window version of I1-A: the
    repeating flow averaged over a month, so a single week of noise
    cannot flip it. Trade the sign of the 20-day mean same-slot return.
    All 20 days must have the slot recorded. "20 days" means 20 prior
    session days (see _past_slot_lists).
    """
    slot_info = ctx["slot_info"]
    entries = []
    for day in ctx["sorted_days"]:
        past = _past_slot_lists(ctx, day, 20)
        if past is None:
            continue
        for slot in range(SLOTS_PER_DAY):
            mean_ret = _mean_slot_return(past, slot)
            if mean_ret is None or mean_ret == 0.0:
                continue
            e = _slot_entry(bars, ctx, day, slot, 1 if mean_ret > 0.0 else -1)
            if e is not None:
                entries.append(e)
    return entries


def i2_open_close_slots_only(bars, params, ctx):
    """I2-C: open and close slots only (long/short).

    The causal story is demand for immediacy at fixed times of day:
    VWAP algorithms concentrate at the open and market-on-close orders
    at the close. Slots 0 (09:30-10:00) and 12 (15:30-16:00) are where
    that immediacy demand is strongest, so the periodicity should be
    cleanest there. Trade yesterday's sign on those two slots only;
    skip the eleven midday slots.
    """
    slot_info = ctx["slot_info"]
    entries = []
    for day in ctx["sorted_days"]:
        info = slot_info[day]
        if info["prior_slots"] is None:
            continue
        for slot in (0, SLOTS_PER_DAY - 1):
            if slot >= info["prior_count"]:
                continue
            direction = 1 if info["prior_slots"][slot] > 0.0 else -1
            e = _slot_entry(bars, ctx, day, slot, direction)
            if e is not None:
                entries.append(e)
    return entries


def i2_lag_two_only(bars, params, ctx):
    """I2-D: lag-26 only — the day before yesterday (long/short).

    Skip yesterday entirely and trade the sign of the slot return TWO
    trading days ago (lag 26 half-hours). If yesterday's print is
    dominated by one-day noise or by the short-lag reversal bleeding
    into the daily lag, the cleaner periodicity read sits one day
    further back, where the paper still finds significance. "Two
    trading days ago" means the session day 2 back (see
    _past_slot_lists); the slot must be recorded on that day.
    """
    slot_info = ctx["slot_info"]
    entries = []
    for day in ctx["sorted_days"]:
        past = _past_slot_lists(ctx, day, 2)
        if past is None:
            continue
        # past[0] is yesterday, past[1] is the day before yesterday.
        for slot in range(SLOTS_PER_DAY):
            v = past[1][slot]
            if v is None or v == 0.0:
                continue
            e = _slot_entry(bars, ctx, day, slot, 1 if v > 0.0 else -1)
            if e is not None:
                entries.append(e)
    return entries


ITERATION_2 = [
    ("I2-A contrarian fade (opposite of yesterday)", i2_contrarian_fade),
    ("I2-B 20-day mean same-slot return", i2_twenty_day_mean),
    ("I2-C open and close slots only (0 and 12)", i2_open_close_slots_only),
    ("I2-D lag-26 only (day before yesterday)", i2_lag_two_only),
]


def test_entry(name, entry_fn, bars, params, ctx, cost):
    """Test one entry idea on the chosen instrument's bars.

    Runs entry isolation (mean move after entry at each horizon, gross and
    net of costs). Returns a summary dict; has_edge is True only if the
    EDGE_HORIZON-bar net mean move is above the strict EDGE_BAR_R bar. Degenerate
    entries with no risk (entry price at or below the stop, for a long)
    are dropped before testing — a trade with no risk is not a valid
    trade — and the count dropped is reported.
    """
    raw = entry_fn(bars, copy.deepcopy(params), ctx)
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
    iso = entry_isolation(bars, entries, horizons=(1, 3, EDGE_HORIZON),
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
    days_map = day_indices(day_id)
    params = copy.deepcopy(DEFAULT_PARAMS)
    slot_info, incomplete_days = slot_days(bars, minute_et, day_id)
    sorted_days = sorted(slot_info)
    by_minute = {}
    for day in sorted_days:
        by_minute[day] = {}
        for i in days_map[day]:
            by_minute[day].setdefault(int(minute_et[i]), i)
    ctx = {"minute_et": minute_et, "day_id": day_id, "days_map": days_map,
           "slot_info": slot_info, "sorted_days": sorted_days,
           "session_days": [d for d in sorted_days
                            if slot_info[d]["count"] > 0],
           "by_minute": by_minute}
    # Cap-binding R: the risk distance below which the spec size at
    # leverage 10 implies more than 10x notional, at the median entry
    # price: implied leverage = 0.01 * price / (R * point_val); binds
    # when R < price / (100 * point_val). Point value from the registry
    # (US100.cash 1.0, so the broker's $1/pt settlement matches).
    point_val, _lot_step = resolve_instrument_economics(chosen_symbol)
    median_price = chosen_res["median_price"]
    cap_r = median_price / (100.0 * point_val)
    thresholds = sorted({round(cap_r, 1), 2.0, 5.0, 10.0, 20.0})
    opportunities = build_opportunities(bars, minute_et, day_id, slot_info)
    print("[STAGE4] %s diagnosis: %d 5m bars, %d days (%d complete-slot, "
          "%d incomplete), %d opportunities"
          % (chosen_symbol, len(bars), len(slot_info),
             len(slot_info) - len(incomplete_days), len(incomplete_days),
             len(opportunities)))

    def opportunity_fn(bars_in):
        return [{"start_index": o["start_index"],
                 "completion_index": o["completion_index"],
                 "direction": o["direction"]} for o in opportunities]

    def distribution_fn(bars_in, entries_in):
        slot_rets = [s for info in slot_info.values() for s in info["slots"]
                     if s is not None]
        prior_abs = [abs(info["prior_slots"][dec["slot"]])
                     for info in slot_info.values() for dec in info["decisions"]
                     if info["prior_slots"] is not None]
        risks = [e["risk"] for e in entries_in if e.get("risk")]
        return {"slot_return_frac": {"values": slot_rets,
                                     "thresholds": [0.001, 0.002, 0.005, 0.01]},
                "prior_slot_abs_return_frac": {"values": prior_abs,
                                               "thresholds": [0.001, 0.002, 0.005]},
                "entry_risk_points": {"values": risks,
                                      "thresholds": thresholds}}

    labelled = None
    if chosen_symbol == SPEC_SYMBOL and os.path.exists(SANDBOX_LABELLED_LOG):
        labelled = load_labelled_trades(SANDBOX_LABELLED_LOG)
        print("[STAGE4] sandbox labelled trades loaded: %d" % len(labelled))

    report = explore(ResampledLoader(bars_df, chosen_symbol), chosen_symbol,
                     STRATEGY_CLASS, copy.deepcopy(params), cost_per_trade=cost,
                     opportunity_fn=opportunity_fn,
                     distribution_fn=distribution_fn,
                     labelled_trades=labelled,
                     holding_bars=EDGE_HORIZON,
                     horizons=(1, 3, EDGE_HORIZON),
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
    report["slot_days"] = {"total": len(slot_info),
                           "complete": len(slot_info) - len(incomplete_days),
                           "incomplete": len(incomplete_days),
                           "incomplete_days": incomplete_days}
    report["opportunities_detail"] = opportunities
    if labelled is not None:
        report["cross_check"] = cross_check(report["entries"], labelled)
    report["missed_opportunity_analysis"] = missed_analysis(
        opportunities, report["recall"], report["entries"], bars,
        minute_et, day_id, days_map)

    # --- 4. Entry search outcome: baseline, Iteration 1, Iteration 2, kill. ---
    outcome = None
    passing_entry = None
    iteration_1_results = None
    iteration_2_results = None
    kill_record = None
    if baseline_has_edge:
        outcome = "baseline_passes"
        passing_entry = {"name": "baseline", "instrument": chosen_symbol,
                         "net_r_edge": chosen_res["net_r_edge"],
                         "entries": chosen_res["entries"]}
        print("[STAGE4] baseline entry HAS an edge on %s (%d-bar net %.3f R). "
              "No iterations needed." % (chosen_symbol, EDGE_HORIZON,
                                        chosen_res["net_r_edge"]))
    else:
        print("[STAGE4] baseline entry has NO edge on %s. Iteration 1 "
              "(%d new entries, %s only) ..." % (chosen_symbol, len(ITERATION_1), chosen_symbol))
        iteration_1_results = []
        for name, fn in ITERATION_1:
            res = test_entry(name, fn, bars, copy.deepcopy(params), ctx, cost)
            iteration_1_results.append(res)
            print("[STAGE4]   %s: %d entries, %d-bar net %s R, best net %s R, edge: %s"
                  % (name, res["entries"], EDGE_HORIZON,
                     _fmt_r(res["net_r_edge"]),
                     _fmt_r(res["best_net_r"]), res["has_edge"]))
        winners = [r for r in iteration_1_results if r["has_edge"]]
        if winners:
            best = max(winners, key=lambda r: r["net_r_edge"])
            outcome = "iteration_1_passes"
            passing_entry = {"name": best["name"], "instrument": chosen_symbol,
                             "net_r_edge": best["net_r_edge"],
                             "entries": best["entries"]}
            print("[STAGE4] Iteration 1 winner: %s (%d-bar net %.3f R)."
                  % (best["name"], EDGE_HORIZON, best["net_r_edge"]))
        else:
            print("[STAGE4] Iteration 2: no edge. Iteration 2 "
                  "(%d new entries, %s only) ..." % (len(ITERATION_2), chosen_symbol))
            iteration_2_results = []
            for name, fn in ITERATION_2:
                res = test_entry(name, fn, bars, copy.deepcopy(params), ctx, cost)
                iteration_2_results.append(res)
                print("[STAGE4]   %s: %d entries, %d-bar net %s R, best net %s R, edge: %s"
                      % (name, res["entries"], EDGE_HORIZON,
                         _fmt_r(res["net_r_edge"]),
                         _fmt_r(res["best_net_r"]), res["has_edge"]))
            winners2 = [r for r in iteration_2_results if r["has_edge"]]
            if winners2:
                best2 = max(winners2, key=lambda r: r["net_r_edge"])
                outcome = "iteration_2_passes"
                passing_entry = {"name": best2["name"], "instrument": chosen_symbol,
                                 "net_r_edge": best2["net_r_edge"],
                                 "entries": best2["entries"]}
                print("[STAGE4] Iteration 2 winner: %s (%d-bar net %.3f R)."
                      % (best2["name"], EDGE_HORIZON, best2["net_r_edge"]))
            else:
                outcome = "killed"
                best_i1 = max(iteration_1_results, key=lambda r: (
                    r["net_r_edge"] if r["net_r_edge"] is not None else float("-inf")))
                best_i2 = max(iteration_2_results, key=lambda r: (
                    r["net_r_edge"] if r["net_r_edge"] is not None else float("-inf")))
                kill_record = {
                    "reason": "no entry showed an edge after Iteration 2",
                    "chosen_instrument": chosen_symbol,
                    "baseline_net_r_edge": chosen_res["net_r_edge"],
                    "best_iteration_1": {"name": best_i1["name"],
                                         "net_r_edge": best_i1["net_r_edge"]},
                    "best_iteration_2": {"name": best_i2["name"],
                                         "net_r_edge": best_i2["net_r_edge"]},
                    "note": "No variations created. Trial count unchanged "
                            "(entry search does not count). Holdout unspent.",
                }
                print("[STAGE4] KILLED: no entry showed an edge after "
                      "Iteration 2. Recording the kill in the Trial Ledger.")
                ledger = trial_ledger.load_ledger(LEDGER_PATH)
                trial_ledger.add_stage_entry(
                    ledger, STRATEGY_ID, 4,
                    "KILLED at Stage 4 (entry search): baseline entry has no "
                    "edge on any %s instrument (best %d-bar net %.3f R on %s); "
                    "Iteration 1 (4 entries) best %s (%.3f R); Iteration 2 "
                    "(4 entries) best %s (%.3f R). No variations created. "
                    "Trial count unchanged. Holdout unspent."
                    % (INSTRUMENT_CLASS, EDGE_HORIZON,
                       chosen_res["best_net_r"], chosen_symbol,
                       best_i1["name"], best_i1["net_r_edge"],
                       best_i2["name"], best_i2["net_r_edge"]))
                trial_ledger.save_ledger(ledger, LEDGER_PATH)
                print("[STAGE4] kill recorded in the Trial Ledger.")

    # --- 4b. Passing entry: record the Stage 4 ledger entry, exactly
    # like the kill path does. The driver used to record only kills, so a
    # passing baseline left no Stage 4 entry at all. Fixed 2026-12-08: a
    # pass writes its entry with the measured numbers. ---
    if outcome != "killed":
        ledger = trial_ledger.load_ledger(LEDGER_PATH)
        trial_ledger.add_stage_entry(
            ledger, STRATEGY_ID, 4,
            "Stage 4 (entry search): %s passes on %s (%d-bar net %.3f R, "
            "%d entries); baseline %d-bar net %.3f R on %s. Trial count "
            "unchanged (entry search does not count). Holdout unspent."
            % (passing_entry["name"], passing_entry["instrument"],
               EDGE_HORIZON, passing_entry["net_r_edge"],
               passing_entry["entries"], EDGE_HORIZON,
               chosen_res["net_r_edge"], chosen_symbol))
        trial_ledger.save_ledger(ledger, LEDGER_PATH)
        print("[STAGE4] pass recorded in the Trial Ledger.")

    # --- 5. Write the report (JSON + text). ---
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
        "iteration_1": iteration_1_results,
        "iteration_2": iteration_2_results,
        "outcome": outcome,
        "passing_entry": passing_entry,
        "kill": kill_record,
    }
    exploration.write_report(full_report, REPORT_JSON)
    text = exploration.report_to_text(report)
    pct_over_cap = report["distributions"]["entry_risk_points"]["pct_over"].get(
        str(round(cap_r, 1)), 0.0)
    extra = [
        "",
        "Cost: round-trip %.1f bps at median entry price %.2f = %.4f points"
        % (COST_BPS_ROUND_TRIP, median_price, cost),
        "Slot return (fraction of price): n=%d, median %.5f, p90 %.5f, max %.5f"
        % (report["distributions"]["slot_return_frac"]["n"],
           report["distributions"]["slot_return_frac"]["median"],
           report["distributions"]["slot_return_frac"]["p90"],
           report["distributions"]["slot_return_frac"]["max"]),
        "Prior-day |slot return| at entry (fraction of price): n=%d, median %.5f, p90 %.5f, max %.5f"
        % (report["distributions"]["prior_slot_abs_return_frac"]["n"],
           report["distributions"]["prior_slot_abs_return_frac"]["median"],
           report["distributions"]["prior_slot_abs_return_frac"]["p90"],
           report["distributions"]["prior_slot_abs_return_frac"]["max"]),
        "Entry risk R (points): n=%d, median %.2f, p90 %.2f, max %.2f; "
        "share of entries with R below the leverage-10 cap move (%.1f pts): %.2f"
        % (report["distributions"]["entry_risk_points"]["n"],
           report["distributions"]["entry_risk_points"]["median"],
           report["distributions"]["entry_risk_points"]["p90"],
           report["distributions"]["entry_risk_points"]["max"],
           cap_r, 1.0 - pct_over_cap),
        "Missed opportunities: %s"
        % (report["missed_opportunity_analysis"]["reasons"],),
        "Sandbox engine run (diagnosis only, NOT a verdict): labelled "
        "trades %s; total realised PnL %.2f"
        % (report["label_summary"]["counts"],
           sum(float(r["Realized_PnL"]) for r in labelled))
        if labelled is not None else
        "Sandbox engine run: no labelled log for %s (cross-check only for %s)"
        % (chosen_symbol, SPEC_SYMBOL),
    ]
    if labelled is not None:
        extra.append(
            "Cross-check vs engine sandbox log: %d engine trades, %d explore "
            "entries, %d matched; engine-only %d, explore-only %d; max price "
            "diff %.4f; SL/TP all match: %s"
            % (report["cross_check"]["engine_trades"],
               report["cross_check"]["explore_entries"],
               report["cross_check"]["matched"],
               len(report["cross_check"]["engine_only"]),
               len(report["cross_check"]["explore_only"]),
               report["cross_check"]["max_price_diff"]
               if report["cross_check"]["max_price_diff"] is not None else -1,
               report["cross_check"]["sl_tp_all_match"]))
    text = text + "\n" + "\n".join(extra) + "\n"
    # Entry-search summary in plain language.
    search_lines = [
        "",
        "Entry search (Section 3.18) — baseline entry on the %s class:" % INSTRUMENT_CLASS,
    ]
    for r in search_results:
        search_lines.append(
            "  %s: %d entries, %d-bar net %s R (best net %s R)"
            % (r["symbol"], r["entries"], EDGE_HORIZON,
               _fmt_r(r["net_r_edge"]), _fmt_r(r["best_net_r"])))
    search_lines.append("  Chosen instrument: %s" % chosen_symbol)
    search_lines.append("  Decision: %s" % decision_reason)
    if iteration_1_results is not None:
        search_lines.append("  Iteration 1 (%s only):" % chosen_symbol)
        for r in iteration_1_results:
            search_lines.append(
                "    %s: %d entries, %d-bar net %s R, edge: %s"
                % (r["name"], r["entries"], EDGE_HORIZON,
                   _fmt_r(r["net_r_edge"]), r["has_edge"]))
    if iteration_2_results is not None:
        search_lines.append("  Iteration 2 (%s only):" % chosen_symbol)
        for r in iteration_2_results:
            search_lines.append(
                "    %s: %d entries, %d-bar net %s R, edge: %s"
                % (r["name"], r["entries"], EDGE_HORIZON,
                   _fmt_r(r["net_r_edge"]), r["has_edge"]))
    search_lines.append("  Outcome: %s" % outcome)
    if passing_entry is not None:
        search_lines.append(
            "  Passing entry: %s on %s (%d-bar net %.3f R)"
            % (passing_entry["name"], passing_entry["instrument"],
               EDGE_HORIZON, passing_entry["net_r_edge"]))
    if kill_record is not None:
        search_lines.append("  KILL: %s" % kill_record["reason"])
        search_lines.append("  (The idea is killed, but per the workflow it "
                            "is passed forward to Stages 5-7 baseline-only "
                            "for the archive record.)")
    text = text + "\n".join(search_lines) + "\n"
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print("[STAGE4] wrote %s and %s" % (REPORT_JSON, REPORT_TXT))
    print("[STAGE4] outcome: %s" % outcome)


if __name__ == "__main__":
    main()
