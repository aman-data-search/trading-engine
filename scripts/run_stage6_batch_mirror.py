"""Stage 6 joint holdout driver — generic filename, standalone.

For MR batches whose Stage 5 ran the mirror simulation in
scripts/run_mr_batch.py (continuous 5m bars from 2018, entry-day sliced
windows, R-based metrics, 1bp round trip). Mirror functions below are
verbatim from that driver (mechanisms in EDIT). Sanity-reproduces each
Stage 5 validation result exactly on sandbox+validation bars, and only
then unlocks and reads the holdout once per strategy (sandbox+validation
+holdout bars, entries 2024-04-01..2026-12-03; 2024-03-31 is the 1-day
embargo after validation end 2024-03-30, mirroring validation entries
starting 2020-03-27). Dollar figures apply shared-kernel sizing
(budget = equity*risk_pct/leverage, floored to lot step, min 1 unit,
cap 0.99*equity/entry) compounding from $100,000; R is primary.
Concurrency guard: strategy.py SHA-256 asserted before start/each unlock.
Nothing archived, pushed, deleted, or cleaned up. Aman decides.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new run.
================================================================================
"""
import hashlib, json, math, os, sys
from datetime import date
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import strategy, trial_ledger
from data_handler import SplitAwareDataLoader, StatefulStreamResampler
from numba import njit as _njit

STRATEGY_SHA256 = "a10b89f6fa4e727e26b44b782fd9616f6fe94c4f9c87fe5e211bb270fa949131"
ORDER_NOTE = "joint holdout ordered by Aman 2026-12-20 17:54 PKT"
COST_BPS_ROUND_TRIP = 1.0
VALIDATION = (20200327, 20240330)
HOLDOUT = (20240401, 20261203)
JOBS = [
 dict(slug="intraday-cpi-release-overshoot-fade", symbol="USOIL.cash",
      config_desc="baseline RR 1.0, USOIL.cash entry_mode 0 (spec XAUUSD)",
      params={"mechanism":1,"atr_window":14,"stretch_mult":1.5,"aux_mult":0.0,"sl_mult":1.0,"tp_mult":1.0,"time_exit_bars":24,"entry_mode":0,"risk_pct":0.01,"bar_minutes":5,"max_trades_daily":1,"entry_start_utc":0,"entry_end_utc":1439,"leverage":10.0}),
 dict(slug="intraday-inside-bar-false-breakout-fade", symbol="USOIL.cash",
      config_desc="baseline RR 1.0, USOIL.cash entry_mode 2 (spec EURUSD)",
      params={"mechanism":3,"atr_window":14,"stretch_mult":1.0,"aux_mult":0.6,"sl_mult":1.0,"tp_mult":1.0,"time_exit_bars":24,"entry_mode":2,"risk_pct":0.01,"bar_minutes":5,"max_trades_daily":2,"entry_start_utc":420,"entry_end_utc":1140,"leverage":10.0}),
 dict(slug="intraday-boj-decision-overshoot-fade", symbol="XAUUSD",
      config_desc="baseline RR 1.0, XAUUSD entry_mode 0 (spec USDJPY)",
      params={"mechanism":4,"atr_window":14,"stretch_mult":3.0,"aux_mult":0.0,"sl_mult":1.0,"tp_mult":1.0,"time_exit_bars":24,"entry_mode":0,"risk_pct":0.01,"bar_minutes":5,"max_trades_daily":1,"entry_start_utc":0,"entry_end_utc":1439,"leverage":10.0}),
 dict(slug="intraday-ecb-decision-presser-overshoot-fade", symbol="XAUUSD",
      config_desc="baseline RR 1.0, XAUUSD entry_mode 0 (spec EURUSD)",
      params={"mechanism":6,"atr_window":14,"stretch_mult":2.5,"aux_mult":0.0,"sl_mult":1.0,"tp_mult":1.0,"time_exit_bars":24,"entry_mode":0,"risk_pct":0.01,"bar_minutes":5,"max_trades_daily":1,"entry_start_utc":0,"entry_end_utc":1439,"leverage":10.0}),
]
# --------------------------------------------------------------------------
CPI_DATES = set(int(x) for x in strategy._MR_CPI_DATES)
BOJ_DATES_ARR = np.array(strategy._MR_BOJ_DATES, dtype=np.int64)
ECB_DATES_ARR = np.array(strategy._MR_ECB_DATES, dtype=np.int64)

def et_offset(day_id):
    y, m, d = day_id // 10000, (day_id // 100) % 100, day_id % 100
    if 3 < m < 11:
        return 4
    if m == 3:
        wd1 = (date(y, 3, 1).weekday() + 1) % 7  # 0=Sunday
        second_sunday = 1 + ((7 - wd1) % 7) + 7
        return 4 if d >= second_sunday else 5
    if m == 11:
        wd1 = (date(y, 11, 1).weekday() + 1) % 7
        first_sunday = 1 + ((7 - wd1) % 7)
        return 4 if d < first_sunday else 5
    return 5



class Bars:
    """5m bars (engine resampler) for the given manifest parts."""
    def __init__(self, symbol, manifest_path, parts):
        loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                      manifest_path=manifest_path)
        frames = [loader.get_bars(symbol, part) for part in parts]
        loader.close()
        m1 = pd.concat(frames, ignore_index=True)
        resampler = StatefulStreamResampler(target_timeframe="5m")
        rows = []
        ts_col = pd.to_datetime(m1["timestamp"], utc=True).dt.tz_localize(None)
        for ts, o, h, l, c in zip(ts_col, m1["open"], m1["high"],
                                  m1["low"], m1["close"]):
            out = resampler.process_minute_tick(
                ts, float(o), float(h), float(l), float(c), 0.0)
            if out["is_complete"]:
                rows.append((pd.Timestamp(out["timestamp"]).value,
                             float(out["open"]), float(out["high"]),
                             float(out["low"]), float(out["close"])))
        arr = np.array(rows, dtype=np.float64)
        self.ts = arr[:, 0].astype(np.int64)
        self.ohlc = arr[:, 1:5]
        dt = pd.to_datetime(self.ts)
        self.minute = (dt.hour * 60 + dt.minute).to_numpy()
        self.day_id = (dt.year * 10000 + dt.month * 100 + dt.day).to_numpy()
        self.symbol = symbol
        self.bars_per_day = strategy.BARS_PER_DAY_BY_SYMBOL[symbol]
        o, h, l, c = (self.ohlc[:, k] for k in range(4))
        prev_c = np.roll(c, 1); prev_c[0] = c[0]
        tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
        self.atr = pd.Series(tr).rolling(14).mean().to_numpy()
        for i in range(min(13, len(tr))):
            self.atr[i] = tr[:i + 1].mean()

def signal_mirror(bars, i, p):
    """Pure-Python mirror of _mr_entry_signal_jit. Returns +1/-1/0."""
    mech = int(p["mechanism"])
    mode = int(p["entry_mode"])
    atr = bars.atr[i]
    close = bars.ohlc[i, 3]
    minute = int(bars.minute[i])
    day_id = int(bars.day_id[i])
    if mech == 1:  # CPI release overshoot fade
        if day_id not in CPI_DATES:
            return 0
        et_minute = minute - et_offset(day_id) * 60
        if mode == 1:
            if et_minute != 540:
                return 0
            back, thr_mult = 7, p["stretch_mult"]
        else:
            if et_minute != 525:
                return 0
            back = 4
            thr_mult = 1.0 if mode == 2 else p["stretch_mult"]
        if i < back:
            return 0
        move = close - bars.ohlc[i - back, 3]
        if move >= thr_mult * atr:
            return -1
        if move <= -thr_mult * atr:
            return 1
        return 0
    if mech == 2:  # excess-tail auction rejection fade
        bars_today = minute // int(p["bar_minutes"]) + 1
        end_prior = i - bars_today
        start_prior = end_prior - bars.bars_per_day + 1
        if start_prior < 0:
            return 0
        tail_mult = p["aux_mult"] * 2.0 if mode == 2 else p["aux_mult"]
        tol = 0.0 if mode == 1 else p["stretch_mult"] * atr
        sl = bars.ohlc[start_prior:end_prior + 1]
        hi, lo = float(sl[:, 1].max()), float(sl[:, 2].min())
        hi_idx = [k for k in range(len(sl)) if sl[k, 1] >= hi - 0.1 * atr]
        if len(hi_idx) == 1 and start_prior + hi_idx[0] <= end_prior - 12:
            k = hi_idx[0]
            if hi - max(sl[k, 0], sl[k, 3]) >= tail_mult * atr:
                if bars.ohlc[i, 1] >= hi - tol and close < hi:
                    return -1
        lo_idx = [k for k in range(len(sl)) if sl[k, 2] <= lo + 0.1 * atr]
        if len(lo_idx) == 1 and start_prior + lo_idx[0] <= end_prior - 12:
            k = lo_idx[0]
            if min(sl[k, 0], sl[k, 3]) - lo >= tail_mult * atr:
                if bars.ohlc[i, 2] <= lo + tol and close > lo:
                    return 1
        return 0
    return 0



from numba import njit as _njit



@_njit(cache=False)
def _cet_offset_numba(day_id):
    """Frankfurt offset from UTC (2 CEST / 1 CET), EU DST rule."""
    y = day_id // 10000
    m = (day_id // 100) % 100
    d = day_id % 100
    if 3 < m < 10:
        return 2
    # Sakamoto weekday, 0=Sunday
    t = np.array([0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4], dtype=np.int64)
    if m == 3:
        yy = y - 1
        wd31 = (yy + yy // 4 - yy // 100 + yy // 400 + t[2] + 31) % 7
        return 2 if d >= 31 - wd31 else 1
    if m == 10:
        wd31 = (y + y // 4 - y // 100 + y // 400 + t[9] + 31) % 7
        return 2 if d < 31 - wd31 else 1
    return 1

@_njit(cache=False)
def _signal_scan_numba(ohlc, minute, day_id, atr, bars_per_day, mech, mode,
                       stretch, aux):
    """Compiled mirror scan: signal direction per bar (+1/-1/0).

    Independently coded from the kernel branches in strategy.py (array
    indices here, window-relative there); the Stage 4 cross-check compares
    taken entries from this mirror against the JIT kernel.
    """
    n = ohlc.shape[0]
    out = np.zeros(n, dtype=np.int64)
    for i in range(n):
        a = atr[i]
        if a <= 0.0 or np.isnan(a):
            continue
        close = ohlc[i, 3]
        if mech == 2:
            bars_today = minute[i] // 5 + 1
            end_prior = i - bars_today
            start_prior = end_prior - bars_per_day + 1
            if start_prior < 0:
                continue
            tail_mult = aux * 2.0 if mode == 2 else aux
            tol = 0.0 if mode == 1 else stretch * a
            hi = ohlc[start_prior, 1]
            lo = ohlc[start_prior, 2]
            for k in range(start_prior + 1, end_prior + 1):
                if ohlc[k, 1] > hi:
                    hi = ohlc[k, 1]
                if ohlc[k, 2] < lo:
                    lo = ohlc[k, 2]
            count_hi = 0
            idx_hi = -1
            for k in range(start_prior, end_prior + 1):
                if ohlc[k, 1] >= hi - 0.1 * a:
                    count_hi += 1
                    idx_hi = k
            if count_hi == 1 and idx_hi <= end_prior - 12:
                body_top = ohlc[idx_hi, 0]
                if ohlc[idx_hi, 3] > body_top:
                    body_top = ohlc[idx_hi, 3]
                if hi - body_top >= tail_mult * a:
                    if ohlc[i, 1] >= hi - tol and close < hi:
                        out[i] = -1
                        continue
            count_lo = 0
            idx_lo = -1
            for k in range(start_prior, end_prior + 1):
                if ohlc[k, 2] <= lo + 0.1 * a:
                    count_lo += 1
                    idx_lo = k
            if count_lo == 1 and idx_lo <= end_prior - 12:
                body_bot = ohlc[idx_lo, 0]
                if ohlc[idx_lo, 3] < body_bot:
                    body_bot = ohlc[idx_lo, 3]
                if body_bot - lo >= tail_mult * a:
                    if ohlc[i, 2] <= lo + tol and close > lo:
                        out[i] = 1
                        continue
        if mech == 3:
            if i < 3:
                continue
            mother_mult = stretch * 1.5 if mode == 2 else stretch
            m = i - 3
            mother_range = ohlc[m, 1] - ohlc[m, 2]
            if mother_range < mother_mult * a:
                continue
            in_hi = ohlc[m + 1, 1]
            in_lo = ohlc[m + 1, 2]
            if in_hi >= ohlc[m, 1] or in_lo <= ohlc[m, 2]:
                continue
            if in_hi - in_lo > aux * mother_range:
                continue
            break_hi = ohlc[m + 2, 1]
            break_lo = ohlc[m + 2, 2]
            if mode == 1:
                if break_hi > in_hi and in_lo <= close < in_hi:
                    out[i] = -1
                elif break_lo < in_lo and in_lo < close <= in_hi:
                    out[i] = 1
                continue
            if break_hi > in_hi and close < in_lo:
                out[i] = -1
            elif break_lo < in_lo and close > in_hi:
                out[i] = 1
            continue
        if mech == 4:
            is_day = False
            for k in range(BOJ_DATES_ARR.shape[0]):
                if BOJ_DATES_ARR[k] == day_id[i]:
                    is_day = True
                    break
            if not is_day:
                continue
            if mode == 1:
                if minute[i] != 405:
                    continue
                back, thr_mult = 57, stretch
            else:
                if minute[i] != 300:
                    continue
                back = 36
                thr_mult = 2.0 if mode == 2 else stretch
            if i < back:
                continue
            move = close - ohlc[i - back, 3]
            if move >= thr_mult * a:
                out[i] = -1
            elif move <= -thr_mult * a:
                out[i] = 1
            continue
        if mech == 5:
            if i < 9:
                continue
            ab_mult = stretch * 1.5 if mode == 2 else stretch
            tol = aux * a
            p_type = np.zeros(3, dtype=np.int64)
            p_price = np.zeros(3, dtype=np.float64)
            p_idx = np.zeros(3, dtype=np.int64)
            found = 0
            lo_k = i - 240
            if lo_k < 2:
                lo_k = 2
            k = i - 2
            while k >= lo_k and found < 3:
                is_hi = (ohlc[k, 1] > ohlc[k - 1, 1] and ohlc[k, 1] > ohlc[k - 2, 1]
                         and ohlc[k, 1] > ohlc[k + 1, 1] and ohlc[k, 1] > ohlc[k + 2, 1])
                is_lo = (ohlc[k, 2] < ohlc[k - 1, 2] and ohlc[k, 2] < ohlc[k - 2, 2]
                         and ohlc[k, 2] < ohlc[k + 1, 2] and ohlc[k, 2] < ohlc[k + 2, 2])
                if is_hi or is_lo:
                    t = 1 if is_hi else -1
                    price = ohlc[k, 1] if is_hi else ohlc[k, 2]
                    if found > 0 and p_type[found - 1] == t:
                        if (t == 1 and price > p_price[found - 1]) or \
                           (t == -1 and price < p_price[found - 1]):
                            p_price[found - 1] = price
                            p_idx[found - 1] = k
                    else:
                        p_type[found] = t
                        p_price[found] = price
                        p_idx[found] = k
                        found += 1
                k -= 1
            if found < 3 or p_idx[0] > i - 3:
                continue
            c_price, b_price, a_price = p_price[0], p_price[1], p_price[2]
            prev_close = ohlc[i - 1, 3]
            if p_type[0] == -1 and p_type[1] == 1 and p_type[2] == -1:
                ab = b_price - a_price
                if ab < ab_mult * a:
                    continue
                bc = b_price - c_price
                if bc < 0.382 * ab or bc > 0.886 * ab:
                    continue
                d_price = c_price + ab
                if prev_close >= d_price - tol:
                    continue
                if ohlc[i, 1] < d_price - tol:
                    continue
                if mode == 1:
                    if close <= d_price + tol:
                        out[i] = -1
                elif close <= d_price:
                    out[i] = -1
                continue
            if p_type[0] == 1 and p_type[1] == -1 and p_type[2] == 1:
                ab = a_price - b_price
                if ab < ab_mult * a:
                    continue
                bc = c_price - b_price
                if bc < 0.382 * ab or bc > 0.886 * ab:
                    continue
                d_price = c_price - ab
                if prev_close <= d_price + tol:
                    continue
                if ohlc[i, 2] > d_price + tol:
                    continue
                if mode == 1:
                    if close >= d_price - tol:
                        out[i] = 1
                elif close >= d_price:
                    out[i] = 1
                continue
            continue
        if mech == 6:
            is_day = False
            for k in range(ECB_DATES_ARR.shape[0]):
                if ECB_DATES_ARR[k] == day_id[i]:
                    is_day = True
                    break
            if not is_day:
                continue
            cet_minute = minute[i] + _cet_offset_numba(day_id[i]) * 60
            if day_id[i] < 20220721:
                decision_cet, presser_cet = 825, 870
            else:
                decision_cet, presser_cet = 855, 885
            entry_cet = presser_cet + (15 if mode == 1 else 30)
            if cet_minute != entry_cet:
                continue
            back = (entry_cet - (decision_cet - 5)) // 5
            thr_mult = 1.5 if mode == 2 else stretch
            if i < back:
                continue
            move = close - ohlc[i - back, 3]
            if move >= thr_mult * a:
                out[i] = -1
            elif move <= -thr_mult * a:
                out[i] = 1
            continue
        if mech == 7:
            back = 12 if mode == 2 else 36
            thr_mult = stretch * 0.6 if mode == 2 else stretch
            if i < back:
                continue
            move = close - ohlc[i - back, 3]
            if move >= thr_mult * a:
                direction = -1
            elif move <= -thr_mult * a:
                direction = 1
            else:
                continue
            if mode == 1:
                out[i] = direction
                continue
            bars_today = minute[i] // 5 + 1
            end_prior = i - bars_today
            start_prior = end_prior - bars_per_day + 1
            if start_prior < 0:
                continue
            hi = ohlc[start_prior, 1]
            lo = ohlc[start_prior, 2]
            for k in range(start_prior + 1, end_prior + 1):
                if ohlc[k, 1] > hi:
                    hi = ohlc[k, 1]
                if ohlc[k, 2] < lo:
                    lo = ohlc[k, 2]
            if direction == -1 and close > hi:
                out[i] = -1
            elif direction == 1 and close < lo:
                out[i] = 1
            continue
        if mech == 8:
            win = 24 if mode == 2 else 48
            ratio_thr = stretch * 0.8 if mode == 1 else stretch
            if i < win:
                continue
            park_sum = 0.0
            cc_sum = 0.0
            mean_close = 0.0
            bad = False
            for k in range(i - win + 1, i + 1):
                hi_k = ohlc[k, 1]
                lo_k = ohlc[k, 2]
                if hi_k <= 0.0 or lo_k <= 0.0:
                    bad = True
                    break
                lr = np.log(hi_k / lo_k)
                park_sum += lr * lr / (4.0 * 0.6931471805599453)
                mean_close += ohlc[k, 3]
                if k > i - win + 1:
                    rc = np.log(ohlc[k, 3] / ohlc[k - 1, 3])
                    cc_sum += rc * rc
            if bad:
                continue
            park_var = park_sum / win
            cc_var = cc_sum / (win - 1)
            if cc_var <= 0.0:
                continue
            ratio = np.sqrt(park_var / cc_var)
            if ratio < ratio_thr:
                continue
            mean_close /= win
            if close - mean_close >= aux * a:
                out[i] = -1
            elif mean_close - close >= aux * a:
                out[i] = 1
            continue
        if mech == 9:
            y = day_id[i] // 10000
            m = (day_id[i] // 100) % 100
            dd = day_id[i] % 100
            t = np.array([0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4], dtype=np.int64)
            yy = y - 1 if m < 3 else y
            wd = (yy + yy // 4 - yy // 100 + yy // 400 + t[m - 1] + dd) % 7
            if wd != 5:
                continue
            entry_minute = 1020 if mode == 1 else 1140
            if minute[i] != entry_minute:
                continue
            back = 2 * bars_per_day
            thr_mult = 8.0 if mode == 2 else stretch
            if i < back:
                continue
            move = close - ohlc[i - back, 3]
            if move >= thr_mult * a:
                out[i] = -1
            elif move <= -thr_mult * a:
                out[i] = 1
            continue
        if mech == 10:
            y = day_id[i] // 10000
            m = (day_id[i] // 100) % 100
            dd = day_id[i] % 100
            if m == 2:
                leap = (y % 4 == 0 and y % 100 != 0) or y % 400 == 0
                last_day = 29 if leap else 28
            elif m == 4 or m == 6 or m == 9 or m == 11:
                last_day = 30
            else:
                last_day = 31
            if dd != last_day:
                continue
            entry_minute = 210 if mode == 1 else 150
            if minute[i] != entry_minute:
                continue
            back = (entry_minute - 85) // 5
            thr_mult = 1.2 if mode == 2 else stretch
            if i < back:
                continue
            move = close - ohlc[i - back, 3]
            if move >= thr_mult * a:
                out[i] = -1
            elif move <= -thr_mult * a:
                out[i] = 1
            continue
    return out


def signal_array(bars, p):
    key = (int(p["mechanism"]), int(p["entry_mode"]),
           float(p["stretch_mult"]), float(p["aux_mult"]))
    cache = getattr(bars, "_sig_cache", None)
    if cache is None:
        cache = bars._sig_cache = {}
    if key not in cache:
        if key[0] == 1:
            arr = np.zeros(len(bars.ohlc), dtype=np.int64)
            for i in range(len(bars.ohlc)):
                if int(bars.day_id[i]) in CPI_DATES:
                    arr[i] = signal_mirror(bars, i, p)
            cache[key] = arr
        else:
            cache[key] = _signal_scan_numba(
                bars.ohlc, bars.minute.astype(np.int64),
                bars.day_id.astype(np.int64), bars.atr, bars.bars_per_day,
                key[0], key[1], key[2], key[3])
    return cache[key]


def simulate(bars, p, day_lo, day_hi):
    """Mirror trade simulation. Entries only with day_lo<=day_id<=day_hi."""
    trades, signals = [], []
    sig = signal_array(bars, p)
    state = 0  # 0 flat, +1 long, -1 short
    entry_i = entry_dir = 0
    entry_price = atr_e = 0.0
    trades_today = 0
    cur_day = -1
    n = len(bars.ohlc)
    for i in range(n):
        day_id = int(bars.day_id[i])
        minute = int(bars.minute[i])
        close = float(bars.ohlc[i, 3])
        if day_id != cur_day:
            if state != 0:
                # flatten at prior bar close on day change
                exit_price = float(bars.ohlc[i - 1, 3])
                trades.append(_trade(bars, p, entry_i, i - 1, entry_dir,
                                     entry_price, exit_price, atr_e, "TIME_EXIT"))
                state = 0
            cur_day = day_id
            trades_today = 0
        if state != 0:
            held = i - entry_i + 1
            sl = entry_price - entry_dir * p["sl_mult"] * atr_e
            tp = entry_price + entry_dir * p["tp_mult"] * atr_e
            label = None
            if minute >= 1375 or held > int(p["time_exit_bars"]):
                label = "TIME_EXIT"
            elif entry_dir == 1 and close >= tp:
                label = "TP"
            elif entry_dir == 1 and close <= sl:
                label = "SL"
            elif entry_dir == -1 and close <= tp:
                label = "TP"
            elif entry_dir == -1 and close >= sl:
                label = "SL"
            if label:
                trades.append(_trade(bars, p, entry_i, i, entry_dir,
                                     entry_price, close, atr_e, label))
                state = 0
            continue
        if not (day_lo <= day_id <= day_hi):
            continue
        if minute < int(p["entry_start_utc"]) or minute >= int(p["entry_end_utc"]):
            continue
        if bars.atr[i] <= 0 or math.isnan(bars.atr[i]):
            continue
        d = int(sig[i])
        if d == 0:
            continue
        signals.append((i, d))
        if trades_today >= int(p["max_trades_daily"]):
            continue
        state, entry_i, entry_dir = d, i, d
        entry_price, atr_e = close, float(bars.atr[i])
        trades_today += 1
    if state != 0:
        trades.append(_trade(bars, p, entry_i, n - 1, entry_dir, entry_price,
                             float(bars.ohlc[n - 1, 3]), atr_e, "TIME_EXIT"))
    # uncapped signals for recall: from the signal array, ignoring
    # position occupancy and the daily cap
    uncapped = [(i, int(sig[i])) for i in range(n)
                if sig[i] != 0 and day_lo <= int(bars.day_id[i]) <= day_hi
                and int(p["entry_start_utc"]) <= int(bars.minute[i])
                < int(p["entry_end_utc"])]
    return trades, uncapped


def _trade(bars, p, entry_i, exit_i, direction, entry_price, exit_price, atr_e, label):
    risk = p["sl_mult"] * atr_e
    cost_r = (COST_BPS_ROUND_TRIP / 10000.0) * entry_price / risk
    r = direction * (exit_price - entry_price) / risk - cost_r
    horizon = int(p["time_exit_bars"])
    j = entry_i + horizon
    r_horizon = None
    if j < len(bars.ohlc) and int(bars.day_id[j]) == int(bars.day_id[entry_i]):
        r_horizon = (direction * (float(bars.ohlc[j, 3]) - entry_price) / risk
                     - cost_r)
    # MFE/MAE in R over the holding window (close-based)
    seg = bars.ohlc[entry_i:exit_i + 1, 3]
    exc = direction * (seg - entry_price) / risk
    return {"entry_index": int(entry_i), "exit_index": int(exit_i),
            "entry_day": int(bars.day_id[entry_i]),
            "entry_minute_utc": int(bars.minute[entry_i]),
            "direction": int(direction), "entry_price": entry_price,
            "exit_price": exit_price, "atr_entry": atr_e, "label": label,
            "r_net": r, "r_horizon": r_horizon,
            "mfe_r": float(exc.max()) if len(exc) else 0.0,
            "mae_r": float(exc.min()) if len(exc) else 0.0}


def stats(trades, uncapped, bars, p):
    rs = np.array([t["r_net"] for t in trades], dtype=float)
    rh = np.array([t["r_horizon"] for t in trades
                   if t["r_horizon"] is not None], dtype=float)
    if len(rs) == 0:
        return {"n": 0, "win_rate": None, "exp_r": None, "pf": None,
                "total_r": 0.0, "mean_r_horizon": None, "n_horizon": 0,
                "recall": None, "opportunities": 0}
    gross_win = rs[rs > 0].sum()
    gross_loss = -rs[rs < 0].sum()
    pf = float(gross_win / gross_loss) if gross_loss > 0 else float("inf")
    # recall: uncapped signals whose TP is reached within the hold, same day
    taken = {t["entry_index"] for t in trades}
    horizon = int(p["time_exit_bars"])
    opps = caught = 0
    for i, d in uncapped:
        entry = float(bars.ohlc[i, 3])
        tp_dist = p["tp_mult"] * float(bars.atr[i])
        hit = False
        for j in range(i + 1, min(i + horizon + 1, len(bars.ohlc))):
            if int(bars.day_id[j]) != int(bars.day_id[i]):
                break
            if d * (float(bars.ohlc[j, 3]) - entry) >= tp_dist:
                hit = True
                break
        if hit:
            opps += 1
            if i in taken:
                caught += 1
    return {"n": int(len(rs)),
            "win_rate": float((rs > 0).mean()),
            "exp_r": float(rs.mean()), "pf": pf,
            "total_r": float(rs.sum()),
            "mean_r_horizon": float(rh.mean()) if len(rh) else None,
            "n_horizon": int(len(rh)),
            "mean_mfe_r": float(np.mean([t["mfe_r"] for t in trades])),
            "mean_mae_r": float(np.mean([t["mae_r"] for t in trades])),
            "recall": (caught / opps) if opps else None,
            "opportunities": int(opps),
            "labels": {k: int(sum(1 for t in trades if t["label"] == k))
                       for k in ("SL", "TP", "TIME_EXIT")},
            "longs": int(sum(1 for t in trades if t["direction"] == 1)),
            "shorts": int(sum(1 for t in trades if t["direction"] == -1))}



def dollar_sim(trades, symbol):
    point_val, lot_step = strategy.resolve_instrument_economics(symbol)
    equity = peak = 100000.0; max_dd = 0.0; pnls = []
    for t in trades:
        risk = t["atr_entry"]  # sl_mult 1.0
        budget = equity * 0.01 / 10.0
        raw = math.floor(budget / (risk * point_val) / lot_step) * lot_step
        size = raw if raw > 1.0 else 1.0
        cap = math.floor(0.99 * equity / t["entry_price"] / lot_step) * lot_step
        if size > cap: size = cap
        pnl = t["r_net"] * risk * size * point_val
        t["size"] = float(size); t["pnl_usd"] = float(pnl); pnls.append(pnl)
        equity += pnl; peak = max(peak, equity); max_dd = min(max_dd, equity - peak)
    pnls = np.array(pnls)
    return dict(total_pnl=float(pnls.sum()),
                expectancy_usd=float(pnls.mean()) if len(pnls) else None,
                max_drawdown=float(max_dd), final_equity=float(equity),
                point_val=float(point_val), lot_step=float(lot_step))

def per_year(trades):
    years = {}
    for t in trades:
        y = t["entry_day"] // 10000
        b = years.setdefault(y, dict(n=0, total_r=0.0, gw=0.0, gl=0.0, wins=0, pnl=0.0))
        b["n"] += 1; b["total_r"] += t["r_net"]; b["pnl"] += t.get("pnl_usd", 0.0)
        if t["r_net"] > 0: b["gw"] += t["r_net"]; b["wins"] += 1
        elif t["r_net"] < 0: b["gl"] += -t["r_net"]
    return {str(y): dict(n=b["n"], win_rate=b["wins"]/b["n"],
            exp_r=b["total_r"]/b["n"], total_r=b["total_r"],
            total_pnl=b["pnl"], pf=(b["gw"]/b["gl"]) if b["gl"] > 0 else None)
            for y, b in sorted(years.items())}

def hash_ok():
    h = hashlib.sha256(open("strategy.py","rb").read()).hexdigest()
    return h == STRATEGY_SHA256, h

def main():
    ok, h = hash_ok(); assert ok, "strategy.py changed (%s); abort" % h
    prepared = []; bars_cache = {}
    for job in JOBS:
        slug = job["slug"]; run_dir = os.path.join("runs", slug)
        manifest_path = os.path.join(run_dir, "state/split_manifest.json")
        ledger_path = os.path.join(run_dir, "state/trial_ledger.json")
        manifest = json.load(open(manifest_path))
        assert manifest["holdout_state"] == "locked", manifest["holdout_state"]
        assert manifest["parts"]["holdout"] == {"bars": None, "end": "2026-12-03", "start": "2024-03-31"}
        val = json.load(open(os.path.join(run_dir, "stage5/validation_report.json")))
        assert val["strategy_id"] == slug and val["chosen_symbol"] == job["symbol"]
        assert val["carried_entry_mode"] == job["params"]["entry_mode"]
        assert val["passed_config"] == "baseline"
        expected = val["runs"][0]["stats"]
        ledger = trial_ledger.load_ledger(ledger_path)
        fid, found = trial_ledger.find_strategy(ledger, slug)
        assert found is not None and not ledger["families"][fid]["holdout_used"]
        trials = trial_ledger.get_trial_count(ledger, strategy_id=slug)
        assert trials == val["trials_used"] == 0
        if job["symbol"] not in bars_cache:
            bars_cache[job["symbol"]] = Bars(job["symbol"], manifest_path,
                                             ("sandbox", "validation"))
        bars = bars_cache[job["symbol"]]
        trades, uncapped = simulate(bars, job["params"], *VALIDATION)
        st = stats(trades, uncapped, bars, job["params"])
        print("[SANITY] %s n=%d win=%.6f expR=%.6f PF=%.6f totalR=%.6f recall=%s opp=%d | stage5 n=%d expR=%.6f PF=%.6f recall=%s opp=%d"
              % (slug, st["n"], st["win_rate"], st["exp_r"], st["pf"], st["total_r"],
                 st["recall"], st["opportunities"], expected["n"],
                 expected["exp_r"], expected["pf"], expected["recall"],
                 expected["opportunities"]), flush=True)
        assert st["n"] == expected["n"] and st["labels"] == expected["labels"]
        assert abs(st["win_rate"]-expected["win_rate"]) < 1e-12
        assert abs(st["exp_r"]-expected["exp_r"]) < 1e-12
        assert abs(st["pf"]-expected["pf"]) < 1e-12
        assert abs(st["total_r"]-expected["total_r"]) < 1e-9
        assert st["opportunities"] == expected["opportunities"]
        assert abs(st["recall"]-expected["recall"]) < 1e-12
        print("[SANITY] PASS", slug, flush=True)
        prepared.append(dict(job=job, run_dir=run_dir, manifest_path=manifest_path,
                             ledger_path=ledger_path, expected=expected,
                             validation_stats=st, trials=trials,
                             validation_dollar=dollar_sim([dict(t) for t in trades], job["symbol"])))
    for p in prepared:
        job = p["job"]; slug = job["slug"]
        ok, h = hash_ok(); assert ok, "strategy.py changed before unlock (%s); abort %s" % (h, slug)
        manifest = json.load(open(p["manifest_path"]))
        assert manifest["holdout_state"] == "locked"
        manifest["holdout_state"] = "unlocked"
        json.dump(manifest, open(p["manifest_path"], "w"), indent=2)
        bars = Bars(job["symbol"], p["manifest_path"],
                    ("sandbox", "validation", "holdout"))  # the one holdout read
        vtrades, vunc = simulate(bars, job["params"], *VALIDATION)
        vst = stats(vtrades, vunc, bars, job["params"])
        assert vst["n"] == p["expected"]["n"] and abs(vst["exp_r"]-p["expected"]["exp_r"]) < 1e-12
        trades, uncapped = simulate(bars, job["params"], *HOLDOUT)
        st = stats(trades, uncapped, bars, job["params"])
        d = dollar_sim(trades, job["symbol"])
        report = dict(slug=slug, config=job["config_desc"], symbol=job["symbol"],
                      order=ORDER_NOTE, trials=p["trials"], holdout_window=list(HOLDOUT),
                      holdout=dict(stats=st, dollar=d, per_year=per_year(trades)),
                      validation=dict(stats=p["validation_stats"],
                                      dollar=p["validation_dollar"]),
                      holdout_spent=True)
        os.makedirs(os.path.join(p["run_dir"], "stage6"), exist_ok=True)
        json.dump(report, open(os.path.join(p["run_dir"], "stage6/holdout_report.json"), "w"),
                  indent=2, default=str)
        pd.DataFrame(trades).to_csv(os.path.join(
            p["run_dir"], "stage6/baseline_labeled_trade_log.csv"), index=False)
        manifest["holdout_state"] = "used"
        json.dump(manifest, open(p["manifest_path"], "w"), indent=2)
        ledger = trial_ledger.load_ledger(p["ledger_path"])
        trial_ledger.mark_holdout_used(ledger, slug)
        trial_ledger.add_stage_entry(ledger, slug, 6,
            "Stage 6 (%s, %s): holdout n=%s win=%s exp=%sR PF=%s total_R=%s "
            "PnL=$%.2f maxDD=$%.2f labels=%s recall=%s of %s opportunities; "
            "validation n=%d exp=%.6fR PF=%.6f recall=%s. Trials unchanged "
            "(%d). Holdout SPENT. Sanity reproduced Stage 5 validation "
            "exactly before unlock. Aman decides pass/fail; nothing archived."
            % (job["config_desc"], ORDER_NOTE, st["n"], st["win_rate"],
               st["exp_r"], st["pf"], st["total_r"], d["total_pnl"],
               d["max_drawdown"], st.get("labels"), st["recall"],
               st["opportunities"], p["expected"]["n"], p["expected"]["exp_r"],
               p["expected"]["pf"], p["expected"]["recall"], p["trials"]))
        trial_ledger.save_ledger(ledger, p["ledger_path"])
        print("[HOLDOUT]", slug, flush=True)
        print(json.dumps(report["holdout"], indent=2, default=str), flush=True)
    print("STAGE6_DONE all holdouts spent", flush=True)

if __name__ == "__main__":
    main()
