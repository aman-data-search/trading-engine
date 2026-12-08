"""Stage 6 stress tests — BASELINE ONLY. A template, NOT part of the engine.

Two tests, both on the baseline from Stage 5 (Intraday_Same_Slot_Periodicity,
USOIL.cash) and its validation trades from Stage 5. This idea was KILLED at
Stage 4 (no entry showed an edge after Iteration 2), so per the workflow it
is passed forward through Stages 5-7 baseline-only for the archive record.
No variation passed Stage 5 (none was tested), so there is no passing
variation to stress-test; the baseline is stress-tested instead, for the
record. A stress-test failure does NOT increase the trial count (stays 0).

Test 1 — Sensitivity: vary each meaningful baseline parameter by a small
amount around its selected value (up a little, down a little) and re-run
the validation backtest at each nearby setting. It does NOT search for a
better setting. A stable edge keeps expectancy positive and profit factor
above 1.0 across the nearby settings. A single peak fails. This strategy
has no edge (negative expectancy), so the honest verdict here is that
there is no edge to be stable — reported plainly, not forced to pass.

Test 2 — Monte Carlo, all three modules from monte_carlo.py, reimplemented
here in the driver (Aman's instruction — do NOT import or call
monte_carlo.py itself, and do NOT import sensitivity.py either):
  Module 1 — Return Reshuffling (without replacement): reorder the
  baseline's actual validation trades 500 times, building an alternative
  equity history from each shuffle. Reshuffling order preserves the total
  PnL exactly (the same trades, the same sum), so the terminal equity is
  the same in every reshuffled history; what varies is the path
  (drawdown). Reports the drawdown distribution and where the actual
  result sits.
  Module 2 — Return Resampling (with replacement): bootstrap the trades
  500 times (sampling with replacement), building an alternative equity
  history from each sample. Reports the terminal-equity distribution,
  the 5th-percentile floor, and the ruin probability (how often a
  resampled history hits zero equity).
  Module 3 — Market Data Permutation (Timothy Masters method): permute
  the market returns themselves 500 times, re-run the strategy on each
  permuted market, and compute the Sharpe for each permuted run. The
  p-value is how often a permuted run beats the baseline Sharpe.
  Pass only if p < 0.05. This module re-runs the strategy through the
  engine's own JIT kernel (_fast_single_strategy_kernel) on the
  permuted data, so it is the real strategy on synthetic markets, not
  a reshuffle of old trades. (The kernel call is verified first: on the
  unpermuted validation data it reproduces the Stage 5 baseline exactly —
  n trades, expectancy and profit factor from the Stage 5 report; the
  expected values are set in the M3 check below from the Stage 5 report
  numbers. If it does not reproduce them, the driver aborts.)

Why this driver does NOT use sensitivity.py or monte_carlo.py: both of
those modules import main.py, which imports MetaTrader5 at module level
(Windows-only), so neither can even be imported on Linux. Both tests are
implemented here from validation.py's building blocks
(run_engine_backtest, compute_metrics) and the engine's JIT kernel,
using the same 500-simulation count monte_carlo.py uses
(NUM_SIMULATIONS). No engine module is changed to make this work.

What it does:
- Sensitivity: one validation backtest per nearby setting, via
  validation.run_engine_backtest, reporting expectancy and profit factor
  at each setting. It varies this strategy's ACTUAL parameters
  (sl_mult, tp_mult, atr_window), each around the baseline values
  (1.0, 1.5, 14). It does NOT vary session_start_et / session_end_et /
  slots_per_day / slot_minutes / risk_pct / bar_minutes /
  max_trades_daily / point_val / leverage — those are structural, not
  tuned here.
- Monte Carlo: all three modules above, on the baseline's validation
  trades and the validation market data.
- A Stage 6 entry in the Trial Ledger with all test results and the
  overall verdict. Trial count stays 0 (a stress-test failure does NOT
  increase the trial count). Holdout stays locked (Stage 6 never reads
  holdout data).

What it does not do: no tuning, no searching for a better setting, no
new variations, no re-running validation to find a better value, no
holdout test.

Run from the repo root with the venv:
    python scripts/run_stage6_stress.py
Outputs: runs/intraday-same-slot-periodicity-momentum/stage6/stress_report_ssp.json,
runs/intraday-same-slot-periodicity-momentum/stage6/stress_report_ssp.txt

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
Everything below it reads these values; nothing strategy-specific is
hardcoded in the body. (The values below are this strategy's own; the
ORB-30 defaults they replace are kept in git history.)
================================================================================
- STRATEGY_CLASS_NAME: the strategy class in strategy.py (e.g.
  "Intraday_ORB_30"). The class must follow the blueprint in strategy.py.
- SYMBOL: the instrument, exactly as named in configs/instruments.json.
- TIMEFRAME: the bar timeframe the strategy is defined on ("5m" for
  this strategy).
- STARTING_BALANCE / FRICTION_BPS / LEVERAGE: the broker settings. They
  must match configs/config_backtest.json (checked at the start).
- STRATEGY_ID: the registered strategy id (Stage 1). The ledger entry
  is recorded under this id.
- STAGE5_REPORT / STAGE5_LOG: the Stage 5 validation report and the
  baseline labelled trade log. The Monte Carlo test reads the trades
  from the log; the sensitivity test re-runs the backtest on the
  validation bars (loaded from the split-aware loader, never from a
  hardcoded date range).
- REPORT_JSON / REPORT_TXT: where the stress test report goes, under
  runs/<strategy>/stage6.
- LEDGER_PATH: the Trial Ledger file, under runs/<strategy>/state/.
- NUM_SIMULATIONS: Monte Carlo simulations per module (500, the same
  count monte_carlo.py uses).
- RANDOM_SEED: fixed seed so the reshuffles are reproducible.
- PERMUTATION_P_GATE: Module 3 pass threshold (p < 0.05, the same gate
  monte_carlo.py uses).
- RISK_FREE_RATE: annual risk-free rate for the Sharpe (0.04, the same
  rate monte_carlo.py uses).
- SENSITIVITY_GRID: the meaningful baseline parameters to vary, each
  with the baseline value in the middle and one small step below and
  one above it. These are this strategy's parameters.
- DEFAULT_PARAMS: the baseline parameter dict, defined in strategy.py.
  A new strategy defines its own there.
================================================================================
"""
import copy
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root (this script lives in scripts/)

import strategy
from strategy import DEFAULT_PARAMS
from data_handler import SplitAwareDataLoader
import trial_ledger
import validation

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY (see the instructions in the docstring above)
# --------------------------------------------------------------------------
STRATEGY_CLASS_NAME = "Intraday_Same_Slot_Periodicity"   # class in strategy.py
SYMBOL = "USOIL.cash"                     # carried instrument from Stage 4, as in instruments.json
TIMEFRAME = "5m"                          # bar timeframe the strategy uses
STARTING_BALANCE = 100000.0               # broker starting balance ($)
FRICTION_BPS = 0.5                        # friction, bps per side
LEVERAGE = 10.0                           # broker leverage (1:10)
STRATEGY_ID = "intraday-same-slot-periodicity-momentum"
STAGE5_REPORT = "runs/intraday-same-slot-periodicity-momentum/stage5/validation_report_ssp.json"
STAGE5_LOG = ("runs/intraday-same-slot-periodicity-momentum/stage5/"
              "single_run_single_run_SSP_VALIDATION_baseline_labeled_trade_log.csv")
REPORT_JSON = "runs/intraday-same-slot-periodicity-momentum/stage6/stress_report_ssp.json"
REPORT_TXT = "runs/intraday-same-slot-periodicity-momentum/stage6/stress_report_ssp.txt"
LEDGER_PATH = "runs/intraday-same-slot-periodicity-momentum/state/trial_ledger.json"
MANIFEST_PATH = "runs/intraday-same-slot-periodicity-momentum/state/split_manifest.json"

NUM_SIMULATIONS = 500   # Monte Carlo simulations per module (same count monte_carlo.py uses)
RANDOM_SEED = 42        # fixed seed: the reshuffles are reproducible
PERMUTATION_P_GATE = 0.05  # Module 3 pass threshold (p < 0.05)
RISK_FREE_RATE = 0.04   # annual risk-free rate for the Sharpe

# Meaningful parameters, each with the BASELINE value in the middle and
# one small step below and above it. (sl_mult / tp_mult / atr_window are
# the only parameters varied; session_start_et / session_end_et /
# slots_per_day / slot_minutes / risk_pct / bar_minutes /
# max_trades_daily / point_val / leverage are NOT varied: structural,
# not tuned here.)
SENSITIVITY_GRID = {
    "sl_mult": [0.5, 1.0, 1.5],
    "tp_mult": [1.0, 1.5, 2.0],
    "atr_window": [10, 14, 20],
}

# Module 3 kernel check: the unpermuted run must reproduce the Stage 5
# BASELINE exactly. Filled in from the Stage 5 report once it exists
# (see the M3 check below); the driver reads these from the Stage 5
# report at runtime and compares, so no numbers are hardcoded here.
# (Lesson from ideas 1-4: the M3 check carried the previous idea's Stage 5
# numbers hardcoded — update them to YOUR Stage 5 numbers. Here they are
# read from the report file, not hardcoded at all.)
# --------------------------------------------------------------------------

STRATEGY_CLASS = getattr(strategy, STRATEGY_CLASS_NAME)

# Periods per year for the Sharpe (same annualisation monte_carlo.py uses).
_PERIODS_PER_YEAR = {
    "1m": 525600.0, "5m": 105120.0, "15m": 35040.0,
    "30m": 17520.0, "1h": 8760.0, "4h": 2190.0, "1d": 365.25,
}


def max_drawdown_from_pnls(pnls):
    """Largest peak-to-trough decline of the cumulative PnL curve.

    Returns a negative number (or 0.0 if the curve never declines).
    Same definition as validation.compute_metrics.
    """
    peak = 0.0
    running = 0.0
    worst = 0.0
    for pnl in pnls:
        running += float(pnl)
        peak = max(peak, running)
        worst = min(worst, running - peak)
    return worst


def run_sensitivity(loader_bars_df, baseline_params):
    """Test 1 — Sensitivity.

    Runs the validation backtest once at the baseline and once at each
    nearby setting (one parameter changed at a time, the rest at
    baseline). Returns the per-parameter results and the verdict.
    """
    results = []
    print("[STAGE6] sensitivity: baseline + %d nearby settings"
          % sum(len(v) - 1 for v in SENSITIVITY_GRID.values()))

    def backtest_once(params, label):
        raw = validation.run_engine_backtest(
            STRATEGY_CLASS, copy.deepcopy(params), SYMBOL, loader_bars_df,
            timeframe=TIMEFRAME, starting_balance=STARTING_BALANCE,
            friction_bps=FRICTION_BPS, leverage=LEVERAGE)
        trades = validation._normalize_labelled_trades(raw)
        metrics = validation.compute_metrics(trades)
        return {
            "label": label,
            "n_trades": metrics["n_trades"],
            "expectancy": metrics["expectancy"],
            "expectancy_R": metrics["expectancy_R"],
            "profit_factor": metrics["profit_factor"],
            "total_pnl": metrics["total_pnl"],
            "max_drawdown": metrics["max_drawdown"],
        }

    baseline = backtest_once(baseline_params, "baseline")
    print("[STAGE6]   baseline: n=%d expectancy %.2f PF %s total %.2f"
          % (baseline["n_trades"], baseline["expectancy"],
             baseline["profit_factor"], baseline["total_pnl"]))

    for param, values in SENSITIVITY_GRID.items():
        baseline_value = baseline_params[param]
        if baseline_value not in values:
            raise SystemExit(
                "[STAGE6] ABORT: baseline value %r for %s is not in the "
                "grid %s; the baseline must be the middle value."
                % (baseline_value, param, values))
        settings = []
        for value in values:
            if value == baseline_value:
                settings.append(dict(baseline, value=value, is_baseline=True))
                continue
            params = copy.deepcopy(baseline_params)
            params[param] = value
            row = backtest_once(params, "%s=%s" % (param, value))
            row["value"] = value
            row["is_baseline"] = False
            settings.append(row)
            print("[STAGE6]   %s=%s: n=%d expectancy %.2f PF %s total %.2f"
                  % (param, value, row["n_trades"], row["expectancy"],
                     row["profit_factor"], row["total_pnl"]))
        results.append({"param": param, "baseline": baseline_value,
                        "settings": settings})

    # Verdict: a stable edge keeps expectancy positive AND profit factor
    # above 1.0 at the baseline and at every nearby setting. A single
    # peak fails. The reason names the failing settings honestly — the
    # baseline's own expectancy is negative, so a blanket "baseline not
    # positive" would be wrong only if the numbers said otherwise; here
    # they do not.
    all_rows = [s for r in results for s in r["settings"]]
    all_positive = all(
        (r["expectancy"] is not None and r["expectancy"] > 0)
        and (r["profit_factor"] is not None and r["profit_factor"] > 1.0)
        for r in all_rows)
    if all_positive:
        verdict = "PASS"
        reason = ("expectancy stays positive and profit factor stays above "
                  "1.0 at the baseline and at every nearby setting.")
    else:
        verdict = "FAIL"
        failing = ["%s=%s (expectancy %.2f, PF %s)"
                   % (r["param"], s["value"], s["expectancy"], s["profit_factor"])
                   for r in results for s in r["settings"]
                   if not ((s["expectancy"] is not None and s["expectancy"] > 0)
                           and (s["profit_factor"] is not None and s["profit_factor"] > 1.0))]
        reason = ("no stable edge: the baseline itself is "
                  "expectancy %.2f, profit factor %s, and %d of %d settings "
                  "fail the expectancy > 0 and profit factor > 1.0 test: %s."
                  % (baseline["expectancy"], baseline["profit_factor"],
                     len(failing), len(all_rows), "; ".join(failing)))
    return {"parameters": results, "verdict": verdict, "reason": reason}


def run_monte_carlo_module1(pnls):
    """Module 1 — Return Reshuffling (without replacement).

    Reorders the baseline's actual validation trades NUM_SIMULATIONS
    times, building an alternative equity history from each shuffle.
    Reshuffling order preserves the total PnL exactly (the same trades,
    the same sum), so the terminal equity is the same in every
    reshuffled history; what varies is the path (drawdown).
    """
    n = len(pnls)
    actual_total = float(np.sum(pnls))
    actual_terminal = STARTING_BALANCE + actual_total
    actual_dd = max_drawdown_from_pnls(pnls)
    rng = np.random.default_rng(RANDOM_SEED)
    terminal_equities = np.empty(NUM_SIMULATIONS, dtype=float)
    max_drawdowns = np.empty(NUM_SIMULATIONS, dtype=float)
    for s in range(NUM_SIMULATIONS):
        shuffled = rng.permutation(pnls)
        terminal_equities[s] = STARTING_BALANCE + float(np.sum(shuffled))
        max_drawdowns[s] = max_drawdown_from_pnls(shuffled)
    beat_actual = int(np.sum(terminal_equities > actual_terminal))
    # Percentile of the actual drawdown: fraction of reshuffled histories
    # whose max drawdown was as bad as, or worse than, the actual one.
    dd_percentile = float(np.mean(max_drawdowns <= actual_dd) * 100.0)

    # Concentration: is the result carried by a handful of trades?
    # Remove the 5 largest wins and the 5 largest losses and see whether
    # the result flips sign.
    ordered = np.sort(pnls)
    top5_wins = float(np.sum(ordered[-5:]))
    top5_losses = float(np.sum(ordered[:5]))
    total_excl_top5_wins = actual_total - top5_wins
    total_excl_top5_losses = actual_total - top5_losses
    carried = (total_excl_top5_wins > 0) != (actual_total > 0) or \
              (total_excl_top5_losses > 0) != (actual_total > 0)
    print("[STAGE6]   M1 terminal equity across %d sims: mean %.2f, "
          "std %.2f, min %.2f, max %.2f"
          % (NUM_SIMULATIONS, float(np.mean(terminal_equities)),
             float(np.std(terminal_equities)),
             float(np.min(terminal_equities)),
             float(np.max(terminal_equities))))
    print("[STAGE6]   M1 max drawdown: worst %.2f, median %.2f, best "
          "%.2f, 95th pct %.2f; actual %.2f (percentile %.1f)"
          % (float(np.min(max_drawdowns)), float(np.median(max_drawdowns)),
             float(np.max(max_drawdowns)),
             float(np.percentile(max_drawdowns, 95)),
             actual_dd, dd_percentile))
    print("[STAGE6]   M1 reshuffled histories beating the actual "
          "terminal equity: %d of %d" % (beat_actual, NUM_SIMULATIONS))
    print("[STAGE6]   M1 top 5 wins %.2f, top 5 losses %.2f; total excl "
          "top 5 wins %.2f, excl top 5 losses %.2f; carried by a "
          "handful: %s"
          % (top5_wins, top5_losses, total_excl_top5_wins,
             total_excl_top5_losses, carried))

    # Verdict: the test asks whether a POSITIVE result survives
    # reshuffling. Reshuffling order preserves the total PnL exactly,
    # so no reshuffled history can beat the actual terminal equity
    # (beat_actual is 0 by construction); the test therefore turns on
    # whether the positive result is carried by a handful of trades.
    # The reason states the actual sign honestly — the baseline's total
    # here is a loss, not a profit, so there is no positive result to
    # survive.
    if actual_total > 0 and beat_actual / NUM_SIMULATIONS < 0.05 and not carried:
        verdict = "PASS"
        reason = ("the positive result survives reshuffling: only %d of "
                  "%d reshuffled histories beat it, and it is not "
                  "carried by a handful of trades."
                  % (beat_actual, NUM_SIMULATIONS))
    else:
        verdict = "FAIL"
        if actual_total <= 0:
            reason = ("no positive result to survive: the actual result is "
                      "a loss (total PnL %.2f, terminal equity %.2f), and "
                      "every one of the %d reshuffled histories ends at the "
                      "same terminal equity, because reshuffling order "
                      "preserves the total. The loss is not carried by a "
                      "handful of trades (removing the 5 largest wins "
                      "leaves %.2f, removing the 5 largest losses leaves "
                      "%.2f), but that does not create an edge."
                      % (actual_total, actual_terminal, NUM_SIMULATIONS,
                         total_excl_top5_wins, total_excl_top5_losses))
        else:
            reason = ("the positive result does not survive reshuffling: "
                      "the actual total is only %.2f (terminal equity "
                      "%.2f), and it is carried by a handful of trades — "
                      "removing the 5 largest wins leaves %.2f (sign "
                      "flips), removing the 5 largest losses leaves %.2f. "
                      "Reshuffled histories beat the actual terminal "
                      "equity %d of %d times."
                      % (actual_total, actual_terminal,
                         total_excl_top5_wins, total_excl_top5_losses,
                         beat_actual, NUM_SIMULATIONS))
    return {
        "num_simulations": NUM_SIMULATIONS,
        "random_seed": RANDOM_SEED,
        "n_trades": n,
        "actual_total_pnl": actual_total,
        "actual_terminal_equity": actual_terminal,
        "actual_max_drawdown": actual_dd,
        "terminal_equity": {
            "mean": float(np.mean(terminal_equities)),
            "std": float(np.std(terminal_equities)),
            "min": float(np.min(terminal_equities)),
            "max": float(np.max(terminal_equities)),
        },
        "max_drawdown": {
            "worst": float(np.min(max_drawdowns)),
            "median": float(np.median(max_drawdowns)),
            "best": float(np.max(max_drawdowns)),
            "p95": float(np.percentile(max_drawdowns, 95)),
        },
        "actual_drawdown_percentile": dd_percentile,
        "reshuffled_beat_actual": beat_actual,
        "concentration": {
            "top5_wins": top5_wins,
            "top5_losses": top5_losses,
            "total_excl_top5_wins": total_excl_top5_wins,
            "total_excl_top5_losses": total_excl_top5_losses,
            "carried_by_handful": bool(carried),
        },
        "verdict": verdict,
        "reason": reason,
    }


def run_monte_carlo_module2(pnls):
    """Module 2 — Return Resampling (with replacement).

    Bootstraps the baseline's actual validation trades NUM_SIMULATIONS
    times (sampling with replacement), building an alternative equity
    history from each sample. Reports the terminal-equity distribution,
    the 5th-percentile floor, and the ruin probability (how often a
    resampled history hits zero equity).
    """
    n = len(pnls)
    actual_total = float(np.sum(pnls))
    actual_terminal = STARTING_BALANCE + actual_total
    rng = np.random.default_rng(RANDOM_SEED + 1)
    terminal_equities = np.empty(NUM_SIMULATIONS, dtype=float)
    ruined = 0
    for s in range(NUM_SIMULATIONS):
        sampled = rng.choice(pnls, size=n, replace=True)
        running = STARTING_BALANCE
        peak = STARTING_BALANCE
        hit_zero = False
        for pnl in sampled:
            running += float(pnl)
            if running <= 0.0:
                hit_zero = True
                break
        if hit_zero:
            ruined += 1
        terminal_equities[s] = STARTING_BALANCE + float(np.sum(sampled))
    ruin_probability = float(ruined / NUM_SIMULATIONS * 100.0)
    print("[STAGE6]   M2 terminal equity: mean %.2f, median %.2f, worst "
          "%.2f, best %.2f, 5th pct %.2f; ruin probability %.2f%%"
          % (float(np.mean(terminal_equities)),
             float(np.median(terminal_equities)),
             float(np.min(terminal_equities)),
             float(np.max(terminal_equities)),
             float(np.percentile(terminal_equities, 5)),
             ruin_probability))

    # Verdict: the resampled histories should stay profitable (median
    # terminal equity above the starting balance) with no ruin, for the
    # result to be more than luck. The reason states the actual median
    # and ruin honestly — the baseline's median may sit just above or
    # just below the starting balance, and the text must match the number.
    median_terminal = float(np.median(terminal_equities))
    if median_terminal > STARTING_BALANCE and ruin_probability == 0.0:
        verdict = "PASS"
        reason = ("the resampled histories stay profitable (median "
                  "terminal equity %.2f, above the starting balance "
                  "%.2f) with zero ruin."
                  % (median_terminal, STARTING_BALANCE))
    else:
        verdict = "FAIL"
        if median_terminal > STARTING_BALANCE:
            reason = ("the resampled histories stay profitable on the "
                      "median (terminal equity %.2f, above the starting "
                      "balance %.2f, 5th-percentile floor %.2f), but the "
                      "ruin probability is %.2f%%, not zero — some "
                      "resampled histories hit zero equity."
                      % (median_terminal, STARTING_BALANCE,
                         float(np.percentile(terminal_equities, 5)),
                         ruin_probability))
        else:
            reason = ("the resampled histories do not stay profitable: "
                      "median terminal equity %.2f (below the starting "
                      "balance %.2f), 5th-percentile floor %.2f, ruin "
                      "probability %.2f%%. Resampling the same trades "
                      "cannot manufacture an edge."
                      % (median_terminal, STARTING_BALANCE,
                         float(np.percentile(terminal_equities, 5)),
                         ruin_probability))
    return {
        "num_simulations": NUM_SIMULATIONS,
        "random_seed": RANDOM_SEED + 1,
        "n_trades": n,
        "actual_terminal_equity": actual_terminal,
        "terminal_equity": {
            "mean": float(np.mean(terminal_equities)),
            "median": median_terminal,
            "worst": float(np.min(terminal_equities)),
            "best": float(np.max(terminal_equities)),
            "p5": float(np.percentile(terminal_equities, 5)),
        },
        "ruin_probability_pct": ruin_probability,
        "verdict": verdict,
        "reason": reason,
    }


def _sharpe_from_equity(equity_values, timestamps):
    """Sharpe ratio of an equity curve, as monte_carlo.py computes it.

    Resamples the equity curve to the strategy timeframe, takes the
    percentage returns, and annualises by the timeframe's periods per
    year, with the same 4% risk-free rate. Returns 0.0 when the returns
    have no variance or there are too few of them.
    """
    ppy = _PERIODS_PER_YEAR.get(TIMEFRAME, 525600.0)
    series = pd.Series(np.asarray(equity_values, dtype=float),
                       index=pd.DatetimeIndex(timestamps))
    series = series.sort_index()
    resampled = series.resample("5min" if TIMEFRAME == "5m" else TIMEFRAME).last().dropna()
    extended = pd.concat([pd.Series([STARTING_BALANCE]), resampled])
    rets = extended.pct_change().dropna().to_numpy(dtype=float)
    if len(rets) < 2:
        return 0.0
    std = float(np.std(rets))
    if std <= 0:
        return 0.0
    return float(((float(np.mean(rets)) - RISK_FREE_RATE / ppy) / std)
                 * math.sqrt(ppy))


def run_monte_carlo_module3(bars_df, baseline_params, stage5_baseline):
    """Module 3 — Market Data Permutation (Timothy Masters method).

    Permutes the market returns themselves NUM_SIMULATIONS times and
    re-runs the strategy on each permuted market through the engine's
    own JIT kernel, computing the Sharpe for each permuted run. The
    p-value is how often a permuted run beats the baseline Sharpe.
    Pass only if p < PERMUTATION_P_GATE.

    The kernel call is verified first: on the unpermuted validation
    data it must reproduce the Stage 5 baseline exactly (n trades,
    expectancy and profit factor as recorded in the Stage 5 report,
    passed in as ``stage5_baseline`` — read from the report file, never
    hardcoded). If it does not, the driver aborts — a permuted run built
    on a wrong wiring would be meaningless.
    """
    import trading_engine as te
    from trading_engine import _fast_single_strategy_kernel
    from execution_handler import BaseBroker

    # Build the engine matrix exactly as validation.run_engine_backtest
    # does, then create the engine once so it builds the clocks, the
    # asset column indices, the boundary mask and the mandate parameters.
    # The engine is used for setup only — the kernel is called directly
    # below, once per permuted market.
    bars = validation._normalize_bars(bars_df)
    index = pd.DatetimeIndex([b["timestamp"] for b in bars])
    if index.tz is None:
        index = index.tz_localize("UTC")
    atr = validation._atr_series(bars)
    matrix = pd.DataFrame({
        "%s_open" % SYMBOL: [b["open"] for b in bars],
        "%s_high" % SYMBOL: [b["high"] for b in bars],
        "%s_low" % SYMBOL: [b["low"] for b in bars],
        "%s_close" % SYMBOL: [b["close"] for b in bars],
        "%s_ATR" % SYMBOL: atr,
        "%s_Is_Liquid" % SYMBOL: [1.0] * len(bars),
    }, index=index)
    broker = BaseBroker(initial_capital=float(STARTING_BALANCE),
                        dynamic_friction_bps=float(FRICTION_BPS),
                        leverage=float(LEVERAGE))
    engine = te.CentralPortfolioEngine(
        matrix_df=matrix, target_assets=[SYMBOL], broker=broker,
        strategy_class=STRATEGY_CLASS,
        strategy_params=copy.deepcopy(baseline_params),
        timeframe=TIMEFRAME)
    base_matrix = engine.raw_data_matrix
    n_rows = engine.n_intervals
    timestamps = engine.timestamps
    close_col = int(engine.asset_col_indices[0, 3])
    open_col = int(engine.asset_col_indices[0, 0])
    high_col = int(engine.asset_col_indices[0, 1])
    low_col = int(engine.asset_col_indices[0, 2])
    friction_rate = FRICTION_BPS / 10000.0

    # Output arrays, allocated once and reused (the counters are reset
    # before each kernel call).
    max_trades = 200000
    out_eq = np.zeros(n_rows, dtype=np.float64)
    out_mand = np.zeros(n_rows, dtype=np.int64)
    trade_ledger = np.zeros((max_trades, 8), dtype=np.float64)
    trade_counter = np.zeros(1, dtype=np.int64)
    labelled_log = np.zeros((max_trades, 12), dtype=np.float64)
    labelled_counter = np.zeros(1, dtype=np.int64)

    def run_kernel(data_matrix):
        """One kernel run on the given matrix; returns (equity curve, trades)."""
        trade_counter[0] = 0
        labelled_counter[0] = 0
        _fast_single_strategy_kernel(
            data_matrix=data_matrix,
            utc_minutes=engine.utc_minutes, utc_days=engine.utc_days,
            et_minutes=engine.et_minutes, et_days=engine.et_days,
            asset_col_indices=engine.asset_col_indices,
            boundary_mask=engine.is_complete_array,
            strat_type=int(engine.single_strat_type),
            strat_window=int(engine.single_lookback),
            strat_params=engine.single_param_vector,
            initial_cash=float(STARTING_BALANCE),
            leverage=float(LEVERAGE), friction_rate=float(friction_rate),
            vol_floor=float(engine.vol_floor),
            max_weight=float(engine.max_weight),
            warmup_idx=0, mandate_params=engine.mandate_params,
            out_strategy_eq=out_eq, out_mandate_state=out_mand,
            trade_ledger=trade_ledger, trade_counter=trade_counter,
            labelled_log=labelled_log,
            labelled_counter=labelled_counter,
            is_intraday=bool(engine.single_is_intraday))
        trades = engine._convert_labelled_log(labelled_log,
                                              int(labelled_counter[0]))
        return out_eq.copy(), trades

    # --- Verify the wiring: the unpermuted run must reproduce Stage 5. ---
    # Expected values are read from the Stage 5 report (stage5_baseline),
    # never hardcoded — the previous idea's numbers (53 trades, +0.93,
    # PF 1.184) were hardcoded here before and had to be replaced.
    base_eq, base_trades = run_kernel(base_matrix)
    base_metrics = validation.compute_metrics(base_trades)
    print("[STAGE6]   M3 kernel check on unpermuted data: n=%d expectancy "
          "%.2f PF %s total %.2f"
          % (base_metrics["n_trades"], base_metrics["expectancy"],
             base_metrics["profit_factor"], base_metrics["total_pnl"]))
    expected_n = stage5_baseline["n_trades"]
    expected_exp = stage5_baseline["expectancy"]
    expected_pf = stage5_baseline["profit_factor"]
    if expected_pf is None:
        pf_ok = base_metrics["profit_factor"] is None
    else:
        pf_ok = (base_metrics["profit_factor"] is not None
                 and abs(base_metrics["profit_factor"] - expected_pf) <= 0.01)
    if (base_metrics["n_trades"] != expected_n
            or abs(base_metrics["expectancy"] - expected_exp) > 0.10
            or not pf_ok):
        raise SystemExit(
            "[STAGE6] ABORT: the Module 3 kernel wiring does not reproduce "
            "the Stage 5 baseline (expected n=%d, expectancy %.2f, PF %s; "
            "got n=%d, expectancy %.2f, PF %s). Refusing "
            "to run the permutations on a wrong wiring."
            % (expected_n, expected_exp, expected_pf,
               base_metrics["n_trades"], base_metrics["expectancy"],
               base_metrics["profit_factor"]))
    baseline_sharpe = _sharpe_from_equity(base_eq, timestamps)
    print("[STAGE6]   M3 baseline Sharpe: %.4f" % baseline_sharpe)

    # --- Permute the market returns and re-run the strategy. ---
    # Shuffle the M1 close returns, rebuild the closes from the first
    # price, and update open/high/low the same way monte_carlo.py does
    # (open = new close, high = max(new close, original high), low =
    # min(new close, original low)). The ATR column is left unchanged,
    # as in monte_carlo.py.
    closes = base_matrix[:, close_col].copy()
    orig_high = base_matrix[:, high_col].copy()
    orig_low = base_matrix[:, low_col].copy()
    if len(closes) < 2:
        raise SystemExit("[STAGE6] ABORT: not enough bars to permute.")
    rets = np.diff(closes) / closes[:-1]
    rng = np.random.default_rng(RANDOM_SEED + 2)
    permuted_sharpes = np.empty(NUM_SIMULATIONS, dtype=float)
    for s in range(NUM_SIMULATIONS):
        shuffled = rng.permutation(rets)
        new_closes = np.empty(len(closes), dtype=np.float64)
        new_closes[0] = closes[0]
        new_closes[1:] = closes[0] * np.cumprod(1.0 + shuffled)
        sim_matrix = base_matrix.copy()
        sim_matrix[:, close_col] = new_closes
        sim_matrix[:, open_col] = new_closes
        sim_matrix[:, high_col] = np.maximum(new_closes, orig_high)
        sim_matrix[:, low_col] = np.minimum(new_closes, orig_low)
        sim_eq, _ = run_kernel(sim_matrix)
        permuted_sharpes[s] = _sharpe_from_equity(sim_eq, timestamps)
        if (s + 1) % 100 == 0:
            print("[STAGE6]   M3 permutations done: %d of %d"
                  % (s + 1, NUM_SIMULATIONS))

    beaten = int(np.sum(permuted_sharpes >= baseline_sharpe))
    p_value = float(beaten / NUM_SIMULATIONS)
    is_pass = p_value < PERMUTATION_P_GATE
    verdict = "PASS" if is_pass else "FAIL"
    print("[STAGE6]   M3 permuted Sharpe: mean %.4f, std %.4f, max "
          "%.4f; beaten %d of %d; p-value %.4f; verdict %s"
          % (float(np.mean(permuted_sharpes)),
             float(np.std(permuted_sharpes)),
             float(np.max(permuted_sharpes)), beaten, NUM_SIMULATIONS,
             p_value, verdict))
    if is_pass:
        reason = ("only %d of %d permuted runs beat the baseline's "
                  "Sharpe %.4f (p = %.4f < %.2f): the edge is not noise."
                  % (beaten, NUM_SIMULATIONS, baseline_sharpe, p_value,
                     PERMUTATION_P_GATE))
    else:
        sharpe_note = ("The baseline's Sharpe is %.4f (%s), so "
                       "%s permuted runs beat it."
                       % (baseline_sharpe,
                          "positive" if baseline_sharpe > 0 else
                          "negative" if baseline_sharpe < 0 else "zero",
                          "most" if baseline_sharpe <= 0 else "many"))
        reason = ("%d of %d permuted runs beat the baseline's "
                  "Sharpe %.4f (p = %.4f, not below %.2f): random markets "
                  "easily produce a result this good, so there is no edge "
                  "to defend. %s"
                  % (beaten, NUM_SIMULATIONS, baseline_sharpe, p_value,
                     PERMUTATION_P_GATE, sharpe_note))
    return {
        "num_simulations": NUM_SIMULATIONS,
        "random_seed": RANDOM_SEED + 2,
        "p_gate": PERMUTATION_P_GATE,
        "baseline_sharpe": baseline_sharpe,
        "kernel_check": {
            "n_trades": base_metrics["n_trades"],
            "expectancy": base_metrics["expectancy"],
            "profit_factor": base_metrics["profit_factor"],
            "total_pnl": base_metrics["total_pnl"],
        },
        "permuted_sharpe": {
            "mean": float(np.mean(permuted_sharpes)),
            "std": float(np.std(permuted_sharpes)),
            "max": float(np.max(permuted_sharpes)),
            "min": float(np.min(permuted_sharpes)),
        },
        "beaten_count": beaten,
        "p_value": p_value,
        "verdict": verdict,
        "reason": reason,
    }


def report_to_text(report):
    """Plain-text version of the stress test report."""
    lines = []
    lines.append("Stress Tests: %s on %s (validation part, %s timeframe)"
                 % (report["strategy"], report["symbol"],
                    report["timeframe"]))
    lines.append("Baseline (Stage 5, killed at Stage 4 — no variations tested): n=%d, expectancy %.2f, "
                 "profit factor %s, total PnL %.2f"
                 % (report["baseline"]["n_trades"],
                    report["baseline"]["expectancy"],
                    report["baseline"]["profit_factor"],
                    report["baseline"]["total_pnl"]))
    lines.append("")
    lines.append("Test 1 — Sensitivity (validation backtest at nearby settings):")
    for param in report["sensitivity"]["parameters"]:
        for s in param["settings"]:
            mark = " (baseline)" if s.get("is_baseline") else ""
            lines.append("  %s=%s%s: n=%d, expectancy %.2f, profit factor "
                         "%s, total PnL %.2f"
                         % (param["param"], s["value"], mark,
                            s["n_trades"], s["expectancy"],
                            s["profit_factor"], s["total_pnl"]))
    lines.append("  Sensitivity verdict: %s — %s"
                 % (report["sensitivity"]["verdict"],
                    report["sensitivity"]["reason"]))
    lines.append("")
    mc = report["monte_carlo"]
    lines.append("Test 2 — Monte Carlo (%d simulations per module):"
                 % mc["num_simulations"])
    m1 = mc["module1_reshuffle"]
    lines.append("  Module 1 — Return Reshuffling (without replacement):")
    lines.append("    Actual terminal equity: %.2f (total PnL %.2f)"
                 % (m1["actual_terminal_equity"], m1["actual_total_pnl"]))
    lines.append("    Reshuffled terminal equity: mean %.2f, std %.2f, "
                 "min %.2f, max %.2f"
                 % (m1["terminal_equity"]["mean"], m1["terminal_equity"]["std"],
                    m1["terminal_equity"]["min"], m1["terminal_equity"]["max"]))
    lines.append("    Actual max drawdown: %.2f (percentile %.1f of "
                 "reshuffled histories)"
                 % (m1["actual_max_drawdown"],
                    m1["actual_drawdown_percentile"]))
    lines.append("    Reshuffled max drawdown: worst %.2f, median %.2f, "
                 "best %.2f, 95th pct %.2f"
                 % (m1["max_drawdown"]["worst"], m1["max_drawdown"]["median"],
                    m1["max_drawdown"]["best"], m1["max_drawdown"]["p95"]))
    lines.append("    Reshuffled histories beating the actual terminal "
                 "equity: %d of %d"
                 % (m1["reshuffled_beat_actual"], m1["num_simulations"]))
    lines.append("    Top 5 wins %.2f, top 5 losses %.2f; total excl top "
                 "5 wins %.2f, excl top 5 losses %.2f; carried by a "
                 "handful: %s"
                 % (m1["concentration"]["top5_wins"],
                    m1["concentration"]["top5_losses"],
                    m1["concentration"]["total_excl_top5_wins"],
                    m1["concentration"]["total_excl_top5_losses"],
                    m1["concentration"]["carried_by_handful"]))
    lines.append("    Module 1 verdict: %s — %s" % (m1["verdict"], m1["reason"]))
    m2 = mc["module2_resample"]
    lines.append("  Module 2 — Return Resampling (with replacement):")
    lines.append("    Resampled terminal equity: mean %.2f, median %.2f, "
                 "worst %.2f, best %.2f, 5th pct %.2f"
                 % (m2["terminal_equity"]["mean"], m2["terminal_equity"]["median"],
                    m2["terminal_equity"]["worst"], m2["terminal_equity"]["best"],
                    m2["terminal_equity"]["p5"]))
    lines.append("    Ruin probability (equity hits zero): %.2f%%"
                 % m2["ruin_probability_pct"])
    lines.append("    Module 2 verdict: %s — %s" % (m2["verdict"], m2["reason"]))
    m3 = mc["module3_permutation"]
    lines.append("  Module 3 — Market Data Permutation (Timothy Masters):")
    lines.append("    Kernel check on unpermuted data: n=%d, expectancy "
                 "%.2f, profit factor %s, total PnL %.2f"
                 % (m3["kernel_check"]["n_trades"],
                    m3["kernel_check"]["expectancy"],
                    m3["kernel_check"]["profit_factor"],
                    m3["kernel_check"]["total_pnl"]))
    lines.append("    Baseline Sharpe: %.4f" % m3["baseline_sharpe"])
    lines.append("    Permuted Sharpe: mean %.4f, std %.4f, max %.4f, "
                 "min %.4f"
                 % (m3["permuted_sharpe"]["mean"], m3["permuted_sharpe"]["std"],
                    m3["permuted_sharpe"]["max"], m3["permuted_sharpe"]["min"]))
    lines.append("    Permuted runs beating the baseline Sharpe: %d of %d "
                 "(p-value %.4f, gate p < %.2f)"
                 % (m3["beaten_count"], m3["num_simulations"], m3["p_value"],
                    m3["p_gate"]))
    lines.append("    Module 3 verdict: %s — %s" % (m3["verdict"], m3["reason"]))
    lines.append("  Monte Carlo verdict: %s — %s"
                 % (mc["verdict"], mc["reason"]))
    lines.append("")
    lines.append("Overall verdict: %s — %s"
                 % (report["overall_verdict"], report["overall_reason"]))
    lines.append("Trial count: %d -> %d (a stress-test failure does not "
                 "increase the trial count)"
                 % (report["trial_count_before"], report["trial_count"]))
    return "\n".join(lines) + "\n"


def main():
    cfg = json.load(open("configs/config_backtest.json"))
    sim = cfg.get("simulation_settings", {})
    assert float(sim.get("leverage", 10.0)) == LEVERAGE, sim
    assert abs(float(sim.get("friction_per_trade_percentage", 0.005)) * 100
               - FRICTION_BPS) < 1e-9, sim
    print("[STAGE6] config: leverage %s, friction %s bps/side"
          % (LEVERAGE, FRICTION_BPS))

    # Baseline params: DEFAULT_PARAMS deep-copied, leverage set to 10.0 and
    # lot_step 0.01 added. Must equal config strategy_params + leverage.
    # This is the BASELINE (Stage 5 reference); the stress tests run on
    # the PASSING VARIATION's params, taken from the Stage 5 report below.
    baseline_params = copy.deepcopy(DEFAULT_PARAMS)
    baseline_params["leverage"] = LEVERAGE
    baseline_params["lot_step"] = 0.01
    cfg_params = dict(cfg["single_strategy_settings"]["strategy_params"])
    cfg_params["leverage"] = LEVERAGE
    assert baseline_params == cfg_params, (
        "baseline params %r != config %r" % (baseline_params, cfg_params))
    print("[STAGE6] baseline params match config + leverage 10: %s"
          % baseline_params)

    # Stage 5 baseline, for reference: the numbers this stage
    # stress-tests. The params are the exact params_used recorded in the
    # Stage 5 report (the baseline — no variation passed, none tested).
    if not os.path.exists(STAGE5_REPORT):
        raise SystemExit("[STAGE6] ABORT: Stage 5 report %s is missing; "
                         "run Stage 5 first." % STAGE5_REPORT)
    stage5 = json.load(open(STAGE5_REPORT))
    passed_number = stage5.get("passed_variation")
    if passed_number is not None:
        raise SystemExit(
            "[STAGE6] ABORT: a variation passed Stage 5 (V%d); this is the "
            "baseline-only Stage 6 path for a killed idea. Run the "
            "with-variations Stage 6 path instead." % passed_number)
    stage5_baseline = stage5["baseline"]
    params = copy.deepcopy(stage5_baseline["params_used"])
    assert params == baseline_params, (
        "Stage 5 baseline params %r != baseline %r"
        % (params, baseline_params))
    print("[STAGE6] Stage 5 baseline: n=%d expectancy %.2f "
          "PF %s total %.2f; stress-testing its exact params"
          % (stage5_baseline["n_trades"],
             stage5_baseline["expectancy"],
             stage5_baseline["profit_factor"],
             stage5_baseline["total_pnl"]))

    # Ledger: the strategy must be registered, and there must be no Stage 6
    # entry yet (this driver refuses to run twice — the stress test is
    # recorded once, like the holdout is spent once).
    ledger = trial_ledger.load_ledger(LEDGER_PATH)
    _, found = trial_ledger.find_strategy(ledger, STRATEGY_ID)
    if found is None:
        raise SystemExit(
            "[STAGE6] ABORT: strategy %r is not registered in the ledger; "
            "register it at Stage 1 before stress-testing it." % STRATEGY_ID)
    for entry in found.get("stage_entries", []):
        if entry.get("stage") == 6:
            raise SystemExit(
                "[STAGE6] ABORT: a Stage 6 entry already exists in the "
                "ledger (dated %s); refusing to run twice."
                % entry.get("date"))
    trials_before = trial_ledger.get_trial_count(ledger, strategy_id=STRATEGY_ID)
    print("[STAGE6] ledger trials before: %d (a stress-test failure adds 0)"
          % trials_before)

    # (Stage 5 report already loaded above for the baseline's params;
    # stage5_baseline is the result being stress-tested.)

    # Validation bars, loaded once (validation.py refuses any other part).
    loader = SplitAwareDataLoader(db_path="quant_vault.duckdb",
                                  manifest_path=MANIFEST_PATH)
    bars_df = validation.load_validation_bars(loader, SYMBOL)
    print("[STAGE6] validation M1 rows: %d (%s to %s)"
          % (len(bars_df), bars_df["timestamp"].iloc[0],
             bars_df["timestamp"].iloc[-1]))

    # --- Test 1: Sensitivity. ---
    print("[STAGE6] running sensitivity ...")
    sensitivity = run_sensitivity(bars_df, params)
    print("[STAGE6] sensitivity verdict: %s" % sensitivity["verdict"])

    # --- Test 2: Monte Carlo, all three modules. ---
    if not os.path.exists(STAGE5_LOG):
        raise SystemExit("[STAGE6] ABORT: Stage 5 log %s is missing; run "
                         "Stage 5 first." % STAGE5_LOG)
    log_df = pd.read_csv(STAGE5_LOG)
    pnls = log_df["Realized_PnL"].to_numpy(dtype=float)
    print("[STAGE6] Monte Carlo: %d validation trades from the Stage 5 log"
          % len(pnls))
    print("[STAGE6] running Module 1 (reshuffle, without replacement) ...")
    module1 = run_monte_carlo_module1(pnls)
    print("[STAGE6] Module 1 verdict: %s" % module1["verdict"])
    print("[STAGE6] running Module 2 (resample, with replacement) ...")
    module2 = run_monte_carlo_module2(pnls)
    print("[STAGE6] Module 2 verdict: %s" % module2["verdict"])
    print("[STAGE6] running Module 3 (market permutation, %d sims) ..."
          % NUM_SIMULATIONS)
    module3 = run_monte_carlo_module3(bars_df, params, stage5_baseline)
    print("[STAGE6] Module 3 verdict: %s" % module3["verdict"])

    # --- Monte Carlo verdict: pass only if ALL three modules pass. ---
    mc_modules = (("Module 1", module1), ("Module 2", module2),
                  ("Module 3", module3))
    mc_failed = [name for name, res in mc_modules if res["verdict"] != "PASS"]
    if not mc_failed:
        mc_verdict = "PASS"
        mc_reason = ("all three Monte Carlo modules pass: the result "
                     "survives reshuffling, resampling, and market "
                     "permutation.")
    else:
        mc_verdict = "FAIL"
        mc_reason = ("failed module(s): %s." % ", ".join(mc_failed))
    monte_carlo = {
        "num_simulations": NUM_SIMULATIONS,
        "module1_reshuffle": module1,
        "module2_resample": module2,
        "module3_permutation": module3,
        "verdict": mc_verdict,
        "reason": mc_reason,
    }

    # --- Overall verdict: pass only if BOTH tests pass. ---
    if sensitivity["verdict"] == "PASS" and mc_verdict == "PASS":
        overall = "PASS"
        overall_reason = ("both stress tests pass: the edge is stable "
                          "across nearby settings and survives reshuffling, "
                          "resampling, and market permutation.")
    else:
        overall = "FAIL"
        failed = []
        if sensitivity["verdict"] != "PASS":
            failed.append("sensitivity")
        if mc_verdict != "PASS":
            failed.append("Monte Carlo (%s)" % ", ".join(mc_failed))
        overall_reason = ("failed test(s): %s. The baseline "
                          "(killed at Stage 4, no variation tested) passed "
                          "Stage 5 with expectancy %.2f, profit factor %s, "
                          "but does not survive stress."
                          % ("; ".join(failed),
                             stage5_baseline["expectancy"],
                             stage5_baseline["profit_factor"]))

    report = {
        "stage": 6,
        "strategy": STRATEGY_CLASS_NAME,
        "strategy_id": STRATEGY_ID,
        "symbol": SYMBOL,
        "part": "validation",
        "timeframe": TIMEFRAME,
        "passing_variation": None,
        "variation_change": None,
        "baseline": {
            "n_trades": stage5_baseline["n_trades"],
            "expectancy": stage5_baseline["expectancy"],
            "expectancy_R": stage5_baseline["expectancy_R"],
            "profit_factor": stage5_baseline["profit_factor"],
            "total_pnl": stage5_baseline["total_pnl"],
            "recall": (stage5_baseline["recall"] or {}).get("recall")
                      if isinstance(stage5_baseline["recall"], dict)
                      else stage5_baseline["recall"],
        },
        "sensitivity": sensitivity,
        "monte_carlo": monte_carlo,
        "overall_verdict": overall,
        "overall_reason": overall_reason,
        "trial_count": trials_before,
        "trial_count_before": trials_before,
        "params_unchanged": True,
    }
    os.makedirs(os.path.dirname(REPORT_JSON), exist_ok=True)
    with open(REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")
    text = report_to_text(report)
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print("[STAGE6] wrote %s and %s" % (REPORT_JSON, REPORT_TXT))

    # --- Ledger: record the Stage 6 entry, then prove the count is
    # unchanged and the holdout is still locked. ---
    note = ("Stage 6 (baseline only, killed at Stage 4): sensitivity "
            "%s; Monte Carlo %s (M1 %s, M2 %s, M3 %s, p=%.4f); overall %s. "
            "Trial count unchanged."
            % (sensitivity["verdict"], mc_verdict,
               module1["verdict"], module2["verdict"], module3["verdict"],
               module3["p_value"], overall))
    trial_ledger.add_stage_entry(ledger, STRATEGY_ID, 6, note)
    trial_ledger.save_ledger(ledger, LEDGER_PATH)
    print("[STAGE6] Stage 6 entry recorded in the Trial Ledger.")
    ledger_after = trial_ledger.load_ledger(LEDGER_PATH)
    trials_after = trial_ledger.get_trial_count(ledger_after, strategy_id=STRATEGY_ID)
    assert trials_after == trials_before, (
        "trial count changed: %d -> %d" % (trials_before, trials_after))
    import data_split
    manifest = data_split.read_manifest(MANIFEST_PATH)
    assert manifest["holdout_state"] == "locked", (
        "holdout is %s, not locked" % manifest["holdout_state"])
    print("[STAGE6] ledger trials still %d; holdout still locked."
          % trials_after)
    return 0


if __name__ == "__main__":
    sys.exit(main())
