"""validation.py — Stage 5 (Step 12): Validation, single backtests only.

Purpose (master plan, Section 4 Stage 5): test the baseline and the
variations, once each, on data neither of them was diagnosed on — and find
out whether any of them actually works, or whether the whole mechanism
fails here. This is the first time a result counts as evidence.

How validation runs (plan, Section 4 Stage 5 and Section 3.4):
- First, the baseline. One single backtest using the baseline strategy
  itself, exactly as specced, on the validation set. This run is the
  reference and does NOT increase the trial count.
- Then, the variations, one at a time, in the order they were frozen.
  Trying a variation is what increases the count: variation 1 is trial 1,
  variation 2 is trial 2, and so on. After a variation passes the gate,
  testing STOPS — the remaining variations on the list are not tested.
- No tuning, no walk-forward, no parameter grid. No variation is created
  after seeing validation results — the list is fixed before validation
  starts, and this module never adds to it.

The gate — what a variation has to pass to go forward (plan, Stage 5):
- Expectancy is positive, AND
- Profit factor is greater than 1.0.
Both have to hold, on the validation set, net of costs. Recall is also
re-checked for each variation: a variation that improves profit factor
but drops recall sharply is a bad trade, even if it passes the numbers
above. "Sharply" has no number in the plan; this module's operational
definition is a recall drop of more than 0.20 against the baseline
(recall_drop_limit, a parameter — not a plan rule), and the recall
numbers are reported so the decision is auditable.

Metrics are computed from the labelled trades (Stage 3 log, Step 8
schema), whose Realized_PnL is net of costs as recorded by the broker:
win rate, expectancy (mean Realized_PnL, net), expectancy in R
(price-based, from entry / exit / stop levels), profit factor (gross
wins over gross losses), total PnL, and max drawdown of the cumulative
PnL curve. The report matches the exploration format: same strategy /
symbol / part / bars / params fields, plus the baseline result, each
variation result in order, and the gate verdicts.

Guards enforced here (not just intended):
- Validation only. Every data fetch goes through the split-aware loader
  asking for the validation part and nothing else. There is no code path
  in this module that requests any other part, and ``load_bars`` refuses
  any part other than validation before the loader is even called.
- The config dates must match the split manifest. When a config path and
  a manifest path are both given, the validation dates in
  config_backtest.json are checked against the manifest and a mismatch
  refuses the run — the config is the single source of dates, the
  manifest is the lock record, and they must agree.
- Baseline first, variations in order, once each. The baseline run never
  counts a trial; each variation tried counts exactly one trial in the
  ledger (when a ledger is given); a variation that passes the gate stops
  the sequence, and the untested remainder is recorded as not tested.
- Parameters are never changed by validation. The baseline parameters
  are deep-copied on intake; a parameter variation applies exactly one
  change (the variation's "from" value must match the baseline value,
  or the variation is refused); the backtest runner receives a copy and
  the copy is compared after the run — any change raises.
- Filter / entry variations are never guessed. A filter or entry
  variation needs a caller-supplied variant_fn that maps
  (strategy, params, variation) to the variant to run; without one, the
  variation is refused rather than approximated.
- OHLC + timestamp only. Bars are accepted only with exactly the five
  columns timestamp, open, high, low, close, and the engine matrix built
  here carries only OHLC, ATR, and the liquid flag — no other market
  data column is read or created.

This module is strategy-agnostic: it works the same for momentum, mean
reversion, intraday, swing — any timeframe, any market. What changes
between strategies is the strategy class and its parameters, not how
validation works.

Standard library + pandas, plus the Stage 1-4 modules (trial_ledger,
data_split, variations, exploration for the recall definition). The
backtest engine itself is imported lazily inside run_engine_backtest, so
this module can be imported without pulling in the JIT kernels; a caller
may also inject its own backtest_fn with the same contract.
"""

import copy
import json
import math
import os
from datetime import datetime, timezone

import pandas as pd

import data_split
import trial_ledger
import variations as variations_module
from exploration import recall_report

ALLOWED_PART = "validation"
BAR_COLUMNS = ["timestamp", "open", "high", "low", "close"]
VALID_LABELS = ("SL", "TP", "TIME_EXIT")
LABELED_TRADE_KEYS = [
    "Trade_ID", "Strategy_ID", "Symbol", "direction",
    "Entry_Date", "Entry_Price", "Exit_Date", "Exit_Price",
    "Stop_Loss", "Take_Profit", "Label", "Realized_PnL", "duration",
]
MIN_VARIATIONS = 3
MAX_VARIATIONS = 5
DEFAULT_RECALL_DROP_LIMIT = 0.20
ATR_PERIOD = 14
DEFAULT_TIMEFRAME = "30m"
DEFAULT_STARTING_BALANCE = 100000.0
DEFAULT_FRICTION_BPS = 10
DEFAULT_LEVERAGE = 1


class ValidationError(ValueError):
    """Raised when validation is asked to do something outside its rules."""


# ---------------------------------------------------------------------------
# Data access — validation part only
# ---------------------------------------------------------------------------

def load_bars(loader, symbol, part=ALLOWED_PART):
    """Bars for one instrument from the split-aware loader.

    ``part`` must be the validation — this module never reads any other
    part, and asking for one raises here, before the loader is called.
    """
    if part != ALLOWED_PART:
        raise ValidationError(
            "validation.py only ever reads the %s part; part %r is refused"
            % (ALLOWED_PART, part)
        )
    return loader.get_bars(symbol, ALLOWED_PART)


def load_validation_bars(loader, symbol):
    """Validation bars for one instrument, via the split-aware loader."""
    return load_bars(loader, symbol, ALLOWED_PART)


# ---------------------------------------------------------------------------
# Config — the validation dates (Step 13)
# ---------------------------------------------------------------------------

def load_validation_config(config_path=None):
    """Read the validation configuration from config_backtest.json.

    Returns the data_split section (sandbox / validation / holdout dates
    and fractions), the single top-level target_assets list, the
    benchmark_instrument key, and the run bounds. The fractions must sum
    to 1.0 and the parts must be contiguous and chronological, or this
    raises — a config that disagrees with itself is not run.
    """
    path = config_path or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "config_backtest.json")
    if not os.path.exists(path):
        raise ValidationError("No backtest config at %s" % path)
    with open(path, "r", encoding="utf-8") as f:
        config = json.load(f)
    split = config.get("data_split")
    if not isinstance(split, dict):
        raise ValidationError(
            "config %s has no data_split section; Step 13 replaced the old "
            "train / validation / testing splits with it" % path)
    for part in ("sandbox", "validation", "holdout"):
        bounds = split.get(part)
        if not isinstance(bounds, dict) or "start_date" not in bounds or "end_date" not in bounds:
            raise ValidationError(
                "data_split in %s is missing %s start_date / end_date" % (path, part))
    fractions = split.get("fractions", {})
    total = sum(float(fractions.get(p, 0.0)) for p in ("sandbox", "validation", "holdout"))
    if abs(total - 1.0) > 1e-9:
        raise ValidationError(
            "data_split fractions in %s sum to %r, not 1.0" % (path, total))
    target_assets = config.get("target_assets")
    if not isinstance(target_assets, list) or not target_assets:
        raise ValidationError(
            "config %s has no single top-level target_assets list" % path)
    if "benchmark_instrument" not in config:
        raise ValidationError(
            "config %s has no benchmark_instrument key; Step 13 declares the "
            "benchmark state explicitly (null = disabled)" % path)
    return {
        "path": path,
        "split": split,
        "target_assets": list(target_assets),
        "benchmark_instrument": config.get("benchmark_instrument"),
        "single_run_bounds": config.get("single_run_bounds"),
    }


def check_config_matches_manifest(config, manifest):
    """The config dates must match the split manifest, or refuse the run.

    ``config`` is the dict from load_validation_config (which carries the
    split under "split") or a plain config dict (which carries it under
    "data_split"); ``manifest`` is the dict from
    data_split.read_manifest. Every part present in both must agree on
    its start and end dates. A mismatch means the config and the lock
    record disagree about what the validation set is, and validation
    must not run on an undefined set.
    """
    if isinstance(config, dict):
        split = config.get("data_split", config.get("split"))
    else:
        split = None
    if not isinstance(split, dict):
        raise ValidationError("config has no data_split section to check")
    parts = manifest.get("parts") if isinstance(manifest, dict) else None
    if not isinstance(parts, dict):
        raise ValidationError("manifest has no parts section to check")
    mismatches = []
    for part in ("sandbox", "validation", "holdout"):
        cfg = split.get(part)
        man = parts.get(part)
        if not isinstance(cfg, dict) or not isinstance(man, dict):
            continue
        # Config dates are start_date / end_date; the manifest records
        # the same dates under start / end.
        for cfg_key, man_key in (("start_date", "start"), ("end_date", "end")):
            cfg_date = str(cfg.get(cfg_key, ""))[:10]
            man_date = str(man.get(man_key, man.get(cfg_key, "")))[:10]
            if cfg_date and man_date and cfg_date != man_date:
                mismatches.append(
                    "%s %s: config %s != manifest %s"
                    % (part, cfg_key, cfg_date, man_date))
    if mismatches:
        raise ValidationError(
            "config dates do not match the split manifest: %s"
            % "; ".join(mismatches))
    return True


# ---------------------------------------------------------------------------
# Normalization — bars and labelled trades
# ---------------------------------------------------------------------------

def _to_datetime(value):
    """A timestamp value to a naive UTC datetime.

    Timezone-aware inputs are converted to UTC FIRST: stripping the tz
    without converting keeps the session-timezone clock reading (e.g. a
    PKT reading from DuckDB) and mislabels it as UTC, shifting every bar
    by hours. Same bug class as the main.py line-317 fix (Stage 3).
    """
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value
    ts = pd.to_datetime(value)
    if hasattr(ts, "to_pydatetime"):
        ts = ts.to_pydatetime()
    if isinstance(ts, datetime) and ts.tzinfo is not None:
        ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
    return ts


def _normalize_bars(bars):
    """Bars to a list of dicts with exactly timestamp/open/high/low/close.

    Accepts a pandas DataFrame (as the loader returns) or a list of dicts.
    Anything carrying extra columns or keys is rejected: baselines use
    OHLC + timestamp only. Bars must be time-ordered; an empty bar set is
    rejected — there is nothing to validate on.
    """
    if hasattr(bars, "columns"):
        if list(bars.columns) != BAR_COLUMNS:
            raise ValidationError(
                "bars must have exactly the columns %s, got %s"
                % (BAR_COLUMNS, list(bars.columns))
            )
        records = bars.to_dict("records")
    elif isinstance(bars, list):
        records = bars
    else:
        raise ValidationError(
            "bars must be a DataFrame or a list of dicts, got %r" % type(bars)
        )
    if not records:
        raise ValidationError("empty bar set; nothing to validate on")
    normalized = []
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            raise ValidationError("bar %d is not a dict: %r" % (i, rec))
        if sorted(rec.keys()) != sorted(BAR_COLUMNS):
            raise ValidationError(
                "bar %d must have exactly the keys %s, got %s"
                % (i, BAR_COLUMNS, sorted(rec.keys()))
            )
        normalized.append({
            "timestamp": _to_datetime(rec["timestamp"]),
            "open": float(rec["open"]),
            "high": float(rec["high"]),
            "low": float(rec["low"]),
            "close": float(rec["close"]),
        })
    for i in range(1, len(normalized)):
        if normalized[i]["timestamp"] <= normalized[i - 1]["timestamp"]:
            raise ValidationError(
                "bars must be strictly time-ordered; bar %d (%s) is not after bar %d (%s)"
                % (i, normalized[i]["timestamp"], i - 1, normalized[i - 1]["timestamp"])
            )
    return normalized


def _direction_sign(direction):
    """A labelled-trade direction to +1 (long) or -1 (short)."""
    if isinstance(direction, (int, float)) and not isinstance(direction, bool):
        if int(direction) == 1:
            return 1
        if int(direction) == -1:
            return -1
    text = str(direction).strip().upper()
    if text in ("LONG", "BUY", "L", "+1"):
        return 1
    if text in ("SHORT", "SELL", "S", "-1"):
        return -1
    raise ValidationError("unknown direction %r in labelled trade" % (direction,))


def _normalize_labelled_trades(trades):
    """Labelled trades to the Step 8 schema, validated.

    Returns a list of dicts with typed values. A record missing a
    required key, carrying an unknown label, or with a non-positive risk
    (|entry - stop|) is rejected — a labelled log that cannot be read
    exactly is not a result.
    """
    if not isinstance(trades, list):
        raise ValidationError(
            "labelled trades must be a list, got %r" % type(trades))
    normalized = []
    for j, rec in enumerate(trades):
        if not isinstance(rec, dict):
            raise ValidationError("labelled trade %d is not a dict: %r" % (j, rec))
        for key in LABELED_TRADE_KEYS:
            if key not in rec:
                raise ValidationError(
                    "labelled trade %d is missing required key %r: %r" % (j, key, rec))
        label = str(rec["Label"])
        if label not in VALID_LABELS:
            raise ValidationError(
                "unknown label %r in labelled trade %d (expected one of %s)"
                % (label, j, VALID_LABELS))
        risk = abs(float(rec["Entry_Price"]) - float(rec["Stop_Loss"]))
        if risk <= 0:
            raise ValidationError(
                "labelled trade %d has zero risk (entry_price == stop_loss)" % j)
        normalized.append({
            "Trade_ID": int(rec["Trade_ID"]),
            "Strategy_ID": str(rec["Strategy_ID"]),
            "Symbol": str(rec["Symbol"]),
            "direction": _direction_sign(rec["direction"]),
            "Entry_Date": _to_datetime(rec["Entry_Date"]),
            "Entry_Price": float(rec["Entry_Price"]),
            "Exit_Date": _to_datetime(rec["Exit_Date"]),
            "Exit_Price": float(rec["Exit_Price"]),
            "Stop_Loss": float(rec["Stop_Loss"]),
            "Take_Profit": float(rec["Take_Profit"]),
            "Label": label,
            "Realized_PnL": float(rec["Realized_PnL"]),
            "duration": int(rec["duration"]),
        })
    return normalized


# ---------------------------------------------------------------------------
# Metrics and the gate
# ---------------------------------------------------------------------------

def compute_metrics(labelled_trades):
    """Win rate, expectancy, profit factor, drawdown — from labelled trades.

    ``labelled_trades`` is a list of Step 8 records (normalized here).
    Realized_PnL is net of costs as recorded by the broker, so expectancy
    and profit factor are net figures. Expectancy in R is price-based:
    direction * (exit - entry) / |entry - stop| per trade, averaged.
    Max drawdown is the largest peak-to-trough decline of the cumulative
    PnL curve, in the same units as Realized_PnL (negative or zero).
    With no losing trades and at least one win, the profit factor is
    unbounded (profit_factor None, profit_factor_unbounded True). With
    no trades at all, every rate is None.
    """
    trades = _normalize_labelled_trades(labelled_trades)
    n = len(trades)
    counts = {label: 0 for label in VALID_LABELS}
    for trade in trades:
        counts[trade["Label"]] += 1
    if n == 0:
        return {
            "n_trades": 0, "win_rate": None, "expectancy": None,
            "expectancy_R": None, "profit_factor": None,
            "profit_factor_unbounded": False, "total_pnl": 0.0,
            "max_drawdown": 0.0, "label_counts": counts,
        }
    pnls = [t["Realized_PnL"] for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    if gross_loss == 0:
        profit_factor = None
        unbounded = gross_win > 0
    else:
        profit_factor = gross_win / gross_loss
        unbounded = False
    r_values = []
    for trade in trades:
        risk = abs(trade["Entry_Price"] - trade["Stop_Loss"])
        r_values.append(
            trade["direction"] * (trade["Exit_Price"] - trade["Entry_Price"]) / risk)
    peak = 0.0
    running = 0.0
    max_drawdown = 0.0
    for pnl in pnls:
        running += pnl
        peak = max(peak, running)
        max_drawdown = min(max_drawdown, running - peak)
    return {
        "n_trades": n,
        "win_rate": len(wins) / n,
        "expectancy": sum(pnls) / n,
        "expectancy_R": sum(r_values) / len(r_values),
        "profit_factor": profit_factor,
        "profit_factor_unbounded": unbounded,
        "total_pnl": sum(pnls),
        "max_drawdown": max_drawdown,
        "label_counts": counts,
    }


def gate_result(metrics, baseline_recall=None, recall=None,
                recall_drop_limit=DEFAULT_RECALL_DROP_LIMIT):
    """The Stage 5 gate for one variation's validation result.

    Passes only if expectancy is positive AND profit factor is greater
    than 1.0 (or unbounded — wins with no losses), both net of costs,
    AND recall did not drop sharply against the baseline. Recall is only
    judged when it was measured for both the baseline and this variation;
    otherwise the recall leg passes as "not measured" and says so.
    A run with no closed trades fails: there is no evidence to pass on.
    Returns the verdict with one leg per condition and the reasons.
    """
    reasons = []
    if metrics["n_trades"] == 0:
        return {
            "passed": False, "expectancy_ok": False,
            "profit_factor_ok": False, "recall_ok": False,
            "reasons": ["no closed trades; no evidence to pass on"],
        }
    expectancy_ok = metrics["expectancy"] is not None and metrics["expectancy"] > 0
    if not expectancy_ok:
        reasons.append(
            "expectancy %.4f is not positive"
            % (metrics["expectancy"] if metrics["expectancy"] is not None else 0.0))
    if metrics["profit_factor_unbounded"]:
        profit_factor_ok = True
    elif metrics["profit_factor"] is not None and metrics["profit_factor"] > 1.0:
        profit_factor_ok = True
    else:
        profit_factor_ok = False
        reasons.append(
            "profit factor %s is not greater than 1.0"
            % (_fmt(metrics["profit_factor"]),))
    recall_ok = True
    if baseline_recall is not None and recall is not None:
        drop = baseline_recall - recall
        if drop > recall_drop_limit:
            recall_ok = False
            reasons.append(
                "recall dropped sharply: baseline %.3f to %.3f (drop %.3f > limit %.2f)"
                % (baseline_recall, recall, drop, recall_drop_limit))
    else:
        reasons.append("recall not measured for this run; recall leg not judged")
    passed = expectancy_ok and profit_factor_ok and recall_ok
    if passed and not reasons:
        reasons.append("expectancy positive and profit factor above 1.0, net of costs")
    return {
        "passed": passed,
        "expectancy_ok": expectancy_ok,
        "profit_factor_ok": profit_factor_ok,
        "recall_ok": recall_ok,
        "reasons": reasons,
    }


# ---------------------------------------------------------------------------
# Strategy blueprint and variation application
# ---------------------------------------------------------------------------

def _check_strategy_class(strategy_cls):
    """Blueprint checks for a baseline class (Stage 3 rules).

    The class must have generate_signal and declare is_intraday_strategy,
    and must not need anything beyond OHLC + time as a signal
    (requires_volume must be False, Section 3.9). Its strategy_type_id
    decides how the engine runs it: 0 is the Python fallback loop, a
    non-zero id is a JIT strategy and then pack_params and evaluate_jit
    are also required, because the JIT path calls them.
    """
    name = getattr(strategy_cls, "__name__", str(strategy_cls))
    if not hasattr(strategy_cls, "generate_signal"):
        raise ValidationError(
            "%s has no generate_signal; it does not follow the blueprint" % name)
    if not hasattr(strategy_cls, "is_intraday_strategy"):
        raise ValidationError(
            "%s does not declare is_intraday_strategy" % name)
    if bool(getattr(strategy_cls, "requires_volume", False)):
        raise ValidationError(
            "%s needs more than OHLC + time as a signal and cannot be "
            "validated as a baseline (Section 3.9)" % name)
    type_id = int(getattr(strategy_cls, "strategy_type_id", 0) or 0)
    if type_id != 0:
        for attr in ("pack_params", "evaluate_jit"):
            if not hasattr(strategy_cls, attr):
                raise ValidationError(
                    "%s is a JIT strategy (strategy_type_id %d) but is "
                    "missing %s" % (name, type_id, attr))
    return name


def _validate_variation_record(variation):
    """One variation record, in the frozen-list shape (Step 11).

    Each record is a dict with kind (one of the three variation types),
    change (one single change, in the shape for its kind), and a
    non-empty reason. This mirrors variations.py; a record that fails
    here never reaches a backtest.
    """
    if not isinstance(variation, dict):
        raise ValidationError("variation must be a dict, got %r" % type(variation))
    kind = variation.get("kind")
    if kind not in variations_module.VARIATION_KINDS:
        raise ValidationError(
            "variation kind must be one of %s, got %r"
            % (variations_module.VARIATION_KINDS, kind))
    change = variation.get("change")
    if not isinstance(change, dict):
        raise ValidationError(
            "variation change must be a dict, got %r" % type(change))
    if kind == "parameter":
        if sorted(change.keys()) != ["from", "parameter", "to"]:
            raise ValidationError(
                "a parameter change must be exactly {\"parameter\": <name>, "
                "\"from\": <old>, \"to\": <new>}, got %r" % (change,))
        if change["from"] == change["to"]:
            raise ValidationError(
                "a parameter change must actually change the value "
                "(from %r to %r)" % (change["from"], change["to"]))
    elif kind == "filter":
        if sorted(change.keys()) != ["filter"]:
            raise ValidationError(
                "a filter change must be exactly {\"filter\": <the single "
                "added condition>}, got %r" % (change,))
        if not isinstance(change["filter"], str) or not change["filter"].strip():
            raise ValidationError(
                "a filter change needs a non-empty condition, got %r"
                % (change["filter"],))
    else:  # kind == "entry"
        if sorted(change.keys()) != ["entry"]:
            raise ValidationError(
                "an entry change must be exactly {\"entry\": <the single "
                "entry tweak>}, got %r" % (change,))
        if not isinstance(change["entry"], str) or not change["entry"].strip():
            raise ValidationError(
                "an entry change needs a non-empty tweak, got %r"
                % (change["entry"],))
    if not isinstance(variation.get("reason"), str) or not variation["reason"].strip():
        raise ValidationError(
            "a variation needs a non-empty reason (which diagnostic it "
            "answers); got %r" % (variation.get("reason"),))
    return copy.deepcopy(variation)


def _validate_variation_list(variations):
    """The frozen list: 3-5 variation records, each validated."""
    if not isinstance(variations, list):
        raise ValidationError(
            "variations must be a list of %d-%d variation records, got %r"
            % (MIN_VARIATIONS, MAX_VARIATIONS, type(variations)))
    if len(variations) < MIN_VARIATIONS or len(variations) > MAX_VARIATIONS:
        raise ValidationError(
            "a frozen variation list has %d-%d variations, got %d"
            % (MIN_VARIATIONS, MAX_VARIATIONS, len(variations)))
    return [_validate_variation_record(v) for v in variations]


def _apply_parameter_variation(params, variation):
    """Baseline params with one parameter changed, as the variation says.

    The variation's "from" value must match the baseline value for that
    parameter — a variation that does not start from the baseline is
    refused, not silently applied on top of something else.
    """
    change = variation["change"]
    name = change["parameter"]
    if name not in params:
        raise ValidationError(
            "parameter variation names %r, which is not a baseline "
            "parameter (baseline has %s)" % (name, sorted(params.keys())))
    if params[name] != change["from"]:
        raise ValidationError(
            "parameter variation for %r starts from %r, but the baseline "
            "value is %r; the variation does not match the baseline"
            % (name, change["from"], params[name]))
    new_params = copy.deepcopy(params)
    new_params[name] = copy.deepcopy(change["to"])
    return new_params


def _apply_variation(strategy, params, variation, variant_fn=None):
    """(strategy, params) for one variation, from the baseline.

    - "parameter": the one parameter change, applied here.
    - "filter" / "entry": the change is a condition or a tweak in words,
      not something this module can express for an arbitrary strategy
      class — the caller supplies variant_fn(strategy, params, variation)
      returning (strategy, params) for the variant. Without one, the
      variation is refused rather than approximated.
    Returns (strategy_cls, params). The baseline params are never written to.
    """
    kind = variation["kind"]
    if kind == "parameter":
        return strategy, _apply_parameter_variation(params, variation)
    if variant_fn is None:
        raise ValidationError(
            "a %r variation (%r) needs a variant_fn; a filter / entry "
            "change cannot be applied generically, so it is refused "
            "rather than guessed" % (kind, variation["change"]))
    result = variant_fn(strategy, copy.deepcopy(params), copy.deepcopy(variation))
    if not isinstance(result, tuple) or len(result) != 2:
        raise ValidationError(
            "variant_fn must return (strategy, params), got %r" % (result,))
    variant_strategy, variant_params = result
    if not isinstance(variant_params, dict):
        raise ValidationError(
            "variant_fn must return params as a dict, got %r" % type(variant_params))
    return variant_strategy, variant_params


# ---------------------------------------------------------------------------
# Backtest — the engine's normal backtest, on validation bars
# ---------------------------------------------------------------------------

def _atr_series(bars, period=ATR_PERIOD):
    """Mean true range over ``period`` bars (Wilder-style, rolling mean).

    The engine's matrix carries an ATR column; this computes it from the
    validation bars themselves, OHLC only. A zero ATR (flat bars) is
    floored at 1.0 so no strategy divides by zero — the floor is a data
    guard, not a signal.
    """
    trs = []
    prev_close = None
    for bar in bars:
        if prev_close is None:
            tr = bar["high"] - bar["low"]
        else:
            tr = max(bar["high"] - bar["low"],
                     abs(bar["high"] - prev_close),
                     abs(bar["low"] - prev_close))
        trs.append(tr)
        prev_close = bar["close"]
    atr = []
    for i in range(len(trs)):
        window = trs[max(0, i - period + 1): i + 1]
        value = sum(window) / len(window)
        atr.append(value if value > 0 else 1.0)
    return atr


def run_engine_backtest(strategy_cls, params, symbol, bars_df,
                        timeframe=DEFAULT_TIMEFRAME,
                        starting_balance=DEFAULT_STARTING_BALANCE,
                        friction_bps=DEFAULT_FRICTION_BPS,
                        leverage=DEFAULT_LEVERAGE):
    """One single backtest through the engine, on the given bars.

    This is the engine's normal backtest (main.py / CentralPortfolioEngine,
    SINGLE mode): the bars are built into the engine matrix — OHLC plus
    the ATR column and the liquid flag, no other market data column —
    and the strategy class runs with exactly the params given. Returns
    the engine's labelled trades (Step 8 schema), one per closed trade.
    The engine is imported here, lazily, so importing this module does
    not pull in the JIT kernels.
    """
    import trading_engine as te
    from execution_handler import BaseBroker

    _check_strategy_class(strategy_cls)
    bars = _normalize_bars(bars_df)
    index = pd.DatetimeIndex([b["timestamp"] for b in bars])
    if index.tz is None:
        index = index.tz_localize("UTC")
    atr = _atr_series(bars)
    matrix = pd.DataFrame({
        "%s_open" % symbol: [b["open"] for b in bars],
        "%s_high" % symbol: [b["high"] for b in bars],
        "%s_low" % symbol: [b["low"] for b in bars],
        "%s_close" % symbol: [b["close"] for b in bars],
        "%s_ATR" % symbol: atr,
        "%s_Is_Liquid" % symbol: [1.0] * len(bars),
    }, index=index)
    broker = BaseBroker(initial_capital=float(starting_balance),
                        dynamic_friction_bps=int(friction_bps),
                        leverage=float(leverage))
    engine = te.CentralPortfolioEngine(
        matrix_df=matrix,
        target_assets=[symbol],
        broker=broker,
        strategy_class=strategy_cls,
        strategy_params=copy.deepcopy(params),
        timeframe=timeframe,
    )
    engine.run()
    return list(engine.labelled_trades)


# ---------------------------------------------------------------------------
# Recall — re-checked on validation, from the labelled trades
# ---------------------------------------------------------------------------

def _entries_from_labelled_trades(labelled_trades, bars):
    """Entries (bar index, direction) from a run's labelled trades.

    Entry_Date is matched to the validation bars by timestamp. A trade
    whose entry is not on a validation bar means the backtest did not
    run on these bars, and that is refused — recall must be measured on
    the same bars the backtest ran on.
    """
    index_by_time = {b["timestamp"]: i for i, b in enumerate(bars)}
    entries = []
    for trade in labelled_trades:
        entry_time = trade["Entry_Date"]
        if entry_time not in index_by_time:
            raise ValidationError(
                "labelled trade %d entered at %s, which is not a validation "
                "bar; recall cannot be measured on different bars"
                % (trade["Trade_ID"], entry_time))
        entries.append({
            "index": index_by_time[entry_time],
            "direction": trade["direction"],
        })
    return entries


def recall_for_run(labelled_trades, bars, opportunity_fn):
    """Recall for one validation run, or None when not measured.

    ``opportunity_fn(bars)`` returns the opportunity set, defined from
    price alone before looking at what the entry did (Section 3.7) — the
    same contract as exploration.explore. Returns the recall_report dict.
    """
    if opportunity_fn is None:
        return None
    opportunities = opportunity_fn(bars)
    entries = _entries_from_labelled_trades(labelled_trades, bars)
    return recall_report(opportunities, entries)


# ---------------------------------------------------------------------------
# Validation — baseline first, then variations in order, once each
# ---------------------------------------------------------------------------

def validate(loader, symbol, strategy, params, variations,
             backtest_fn=None, variant_fn=None, opportunity_fn=None,
             ledger=None, strategy_id=None, config_path=None,
             manifest_path=None, timeframe=DEFAULT_TIMEFRAME,
             starting_balance=DEFAULT_STARTING_BALANCE,
             friction_bps=DEFAULT_FRICTION_BPS, leverage=DEFAULT_LEVERAGE,
             recall_drop_limit=DEFAULT_RECALL_DROP_LIMIT,
             logs_dir=None, file_prefix=None):
    """Run Stage 5 validation for one baseline and its frozen variations.

    ``loader`` is a split-aware loader; only its validation part is ever
    read. ``strategy`` is a registered baseline class; ``params`` are the
    baseline parameters, used as specified and never changed.
    ``variations`` is the frozen list of 3-5 variation records from
    Stage 4. ``backtest_fn`` is the single-backtest runner, with the
    contract backtest_fn(strategy, params, symbol, bars_df, timeframe)
    returning labelled trades; the default runs the engine
    (run_engine_backtest). ``variant_fn`` maps a filter / entry variation
    to its variant; without one those variations are refused.
    ``opportunity_fn`` is an optional callable opportunity_fn(bars)
    returning the opportunity set for the recall re-check.
    ``ledger`` is an optional loaded ledger dict (see trial_ledger);
    when given, the strategy must already be registered in it, each
    variation tried counts exactly one trial, and a Stage 5 stage entry
    is written. ``config_path`` / ``manifest_path`` optionally cross-check
    the config dates against the split manifest. ``logs_dir`` /
    ``file_prefix`` optionally write each run's labelled log (Step 8
    writer) as <file_prefix>_baseline / _variation_N.

    Returns the validation report: the baseline result, each variation
    result in order (untested ones marked not tested), the variation
    that passed the gate if any, and the trial count. The report proves
    the guardrails: part is always the validation, and
    ``params_unchanged`` is True.
    """
    strategy_name = _check_strategy_class(strategy)
    frozen = _validate_variation_list(variations)
    strategy_id = strategy_id or strategy_name

    config = None
    manifest = None
    if config_path is not None or manifest_path is not None:
        config = load_validation_config(config_path)
        manifest = data_split.read_manifest(manifest_path)
        check_config_matches_manifest(config, manifest)
        if symbol not in config["target_assets"]:
            raise ValidationError(
                "symbol %r is not in the config target_assets list %s"
                % (symbol, config["target_assets"]))

    trial_count_before = None
    if ledger is not None:
        _, found = trial_ledger.find_strategy(ledger, strategy_id)
        if found is None:
            raise ValidationError(
                "strategy %r is not registered in the ledger; register it "
                "at Stage 1 before validating it" % strategy_id)
        trial_count_before = trial_ledger.get_trial_count(
            ledger, strategy_id=strategy_id)
        dataset_key = "%s:%s:validation" % (symbol, timeframe)
        trial_ledger.record_dataset_use(ledger, strategy_id, dataset_key)
    else:
        trial_count_before = 0
    trial_count = trial_count_before

    bars_df = load_validation_bars(loader, symbol)
    bars = _normalize_bars(bars_df)
    params_before = copy.deepcopy(params)
    params_used = copy.deepcopy(params)

    runner = backtest_fn or run_engine_backtest

    def _run_one(run_strategy, run_params, run_name):
        """One single backtest; the runner gets a copy, checked after."""
        passed_params = copy.deepcopy(run_params)
        raw = runner(run_strategy, passed_params, symbol, bars_df, timeframe)
        if passed_params != run_params:
            raise ValidationError(
                "the backtest runner changed the parameters for %s; "
                "validation never changes parameters" % run_name)
        return _normalize_labelled_trades(raw)

    # --- Baseline first: the reference, count 0. ---
    baseline_trades = _run_one(strategy, params_used, "baseline")
    baseline_metrics = compute_metrics(baseline_trades)
    baseline_recall = recall_for_run(baseline_trades, bars, opportunity_fn)
    baseline_result = {
        "run": "baseline",
        "variation": None,
        "trial_count_after": trial_count,
        "tested": True,
        "not_tested_reason": None,
        "labelled_trades": baseline_trades,
        "n_trades": baseline_metrics["n_trades"],
        "win_rate": baseline_metrics["win_rate"],
        "expectancy": baseline_metrics["expectancy"],
        "expectancy_R": baseline_metrics["expectancy_R"],
        "profit_factor": baseline_metrics["profit_factor"],
        "profit_factor_unbounded": baseline_metrics["profit_factor_unbounded"],
        "total_pnl": baseline_metrics["total_pnl"],
        "max_drawdown": baseline_metrics["max_drawdown"],
        "label_counts": baseline_metrics["label_counts"],
        "recall": baseline_recall,
        "gate": None,
        "gate_note": "baseline is the reference; it is not gated",
        "params_used": copy.deepcopy(params_used),
        "params_unchanged": params_used == params_before,
    }
    if logs_dir is not None and file_prefix is not None:
        from labeled_trade_log import write_labeled_trade_log
        write_labeled_trade_log(
            baseline_trades, "%s_baseline" % file_prefix, logs_dir=logs_dir)

    # --- Variations, in order, once each, stopping at the first pass. ---
    variation_results = []
    passed_variation = None
    for j, variation in enumerate(frozen):
        number = j + 1
        if passed_variation is not None:
            variation_results.append({
                "run": "variation_%d" % number,
                "variation": copy.deepcopy(variation),
                "trial_count_after": trial_count,
                "tested": False,
                "not_tested_reason": (
                    "variation %d passed the gate; testing stopped, "
                    "remaining variations were not tested" % passed_variation),
                "labelled_trades": [],
                "n_trades": None, "win_rate": None, "expectancy": None,
                "expectancy_R": None, "profit_factor": None,
                "profit_factor_unbounded": False, "total_pnl": None,
                "max_drawdown": None, "label_counts": None,
                "recall": None, "gate": None,
                "gate_note": None,
                "params_used": None, "params_unchanged": None,
            })
            continue
        # Apply first, then count: a variation that cannot be applied
        # (wrong "from" value, filter/entry with no variant_fn) was never
        # tried, so it must not count as a trial. Only a variation that
        # is actually about to be run counts.
        variant_strategy, variant_params = _apply_variation(
            strategy, params_used, variation, variant_fn=variant_fn)
        if ledger is not None:
            trial_count = trial_ledger.add_trial(
                ledger, strategy_id,
                "%s: %s" % (variation["kind"], json.dumps(variation["change"], sort_keys=True)),
                variation["kind"], reason=variation["reason"])
        else:
            trial_count += 1
        variant_trades = _run_one(
            variant_strategy, variant_params, "variation_%d" % number)
        variant_metrics = compute_metrics(variant_trades)
        variant_recall = recall_for_run(variant_trades, bars, opportunity_fn)
        gate = gate_result(
            variant_metrics,
            baseline_recall=(baseline_recall or {}).get("recall")
            if baseline_recall else None,
            recall=(variant_recall or {}).get("recall") if variant_recall else None,
            recall_drop_limit=recall_drop_limit)
        variation_results.append({
            "run": "variation_%d" % number,
            "variation": copy.deepcopy(variation),
            "trial_count_after": trial_count,
            "tested": True,
            "not_tested_reason": None,
            "labelled_trades": variant_trades,
            "n_trades": variant_metrics["n_trades"],
            "win_rate": variant_metrics["win_rate"],
            "expectancy": variant_metrics["expectancy"],
            "expectancy_R": variant_metrics["expectancy_R"],
            "profit_factor": variant_metrics["profit_factor"],
            "profit_factor_unbounded": variant_metrics["profit_factor_unbounded"],
            "total_pnl": variant_metrics["total_pnl"],
            "max_drawdown": variant_metrics["max_drawdown"],
            "label_counts": variant_metrics["label_counts"],
            "recall": variant_recall,
            "gate": gate,
            "gate_note": None,
            "params_used": copy.deepcopy(variant_params),
            # True by construction: _run_one raises if the runner mutates
            # the params it was given, so reaching this report means the
            # variant ran with exactly these params.
            "params_unchanged": True,
        })
        if logs_dir is not None and file_prefix is not None:
            from labeled_trade_log import write_labeled_trade_log
            write_labeled_trade_log(
                variant_trades, "%s_variation_%d" % (file_prefix, number),
                logs_dir=logs_dir)
        if gate["passed"]:
            passed_variation = number

    if ledger is not None:
        tested = [r for r in variation_results if r["tested"]]
        note = (
            "Stage 5: validated baseline (count 0) and %d variation(s) in "
            "order on %s; trial count %d -> %d; %s."
            % (len(tested), symbol, trial_count_before, trial_count,
               ("variation %d passed the gate" % passed_variation)
               if passed_variation is not None else "no variation passed the gate"))
        trial_ledger.add_stage_entry(ledger, strategy_id, 5, note)

    if params != params_before or params_used != params_before:
        raise ValidationError(
            "baseline parameters changed during validation; validation "
            "never changes parameters")
    strategy_name = getattr(strategy, "__name__", str(strategy))
    return {
        "strategy": strategy_name,
        "strategy_id": strategy_id,
        "symbol": symbol,
        "part": ALLOWED_PART,
        "timeframe": timeframe,
        "timeframe_minutes": _timeframe_minutes(bars),
        "bars": len(bars),
        "bars_start": bars[0]["timestamp"].isoformat(),
        "bars_end": bars[-1]["timestamp"].isoformat(),
        "params": copy.deepcopy(params_used),
        "params_unchanged": params_used == params_before and params == params_before,
        "config": config,
        "manifest_matches_config": True if config is not None else None,
        "baseline": baseline_result,
        "variations": variation_results,
        "passed_variation": passed_variation,
        "trial_count_before": trial_count_before,
        "trial_count": trial_count,
        "gate": {
            "expectancy_gt_zero": True,
            "profit_factor_gt_one": True,
            "recall_drop_limit": recall_drop_limit,
        },
    }


def _timeframe_minutes(bars):
    """Median bar spacing in minutes, from the timestamps."""
    gaps = []
    for i in range(1, len(bars)):
        delta = bars[i]["timestamp"] - bars[i - 1]["timestamp"]
        gaps.append(delta.total_seconds() / 60.0)
    if not gaps:
        return None
    gaps.sort()
    n = len(gaps)
    return gaps[n // 2] if n % 2 == 1 else (gaps[n // 2 - 1] + gaps[n // 2]) / 2.0


def write_report(report, path):
    """Write a validation report to a JSON file. Returns the path."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True, default=str)
        f.write("\n")
    return path


def report_to_text(report):
    """One short human-readable summary of a validation report."""
    lines = [
        "Validation: %s on %s (%s part, %d bars, %s timeframe)"
        % (report["strategy"], report["symbol"], report["part"],
           report["bars"], report["timeframe"]),
        "Trial count: %d -> %d"
        % (report["trial_count_before"], report["trial_count"]),
    ]
    base = report["baseline"]
    lines.append(
        "Baseline (reference, count 0): n=%d, win rate %s, expectancy %s "
        "(%s R), profit factor %s, total PnL %s"
        % (base["n_trades"], _fmt(base["win_rate"]), _fmt(base["expectancy"]),
           _fmt(base["expectancy_R"]), _fmt(base["profit_factor"]),
           _fmt(base["total_pnl"])))
    for result in report["variations"]:
        if not result["tested"]:
            lines.append(
                "Variation %s: not tested (%s)"
                % (result["run"], result["not_tested_reason"]))
            continue
        gate = result["gate"]
        lines.append(
            "Variation %s (%s, count %d): n=%d, win rate %s, expectancy %s "
            "(%s R), profit factor %s, gate %s"
            % (result["run"], result["variation"]["kind"],
               result["trial_count_after"], result["n_trades"],
               _fmt(result["win_rate"]), _fmt(result["expectancy"]),
               _fmt(result["expectancy_R"]), _fmt(result["profit_factor"]),
               "PASS" if gate["passed"] else "FAIL"))
        for reason in gate["reasons"]:
            lines.append("    - %s" % reason)
    if report["passed_variation"] is not None:
        lines.append(
            "Passed: variation %d goes to Stage 6."
            % report["passed_variation"])
    else:
        lines.append("No variation passed the gate.")
    lines.append("Parameters unchanged: %s" % report["params_unchanged"])
    return "\n".join(lines)


def _fmt(value):
    """A number to 3 decimals, or 'n/a' for None."""
    if value is None:
        return "n/a"
    return "%.3f" % float(value)
