"""holdout.py — Stage 7 (Step 16): Holdout, the one final exam.

Purpose (master plan, Section 4 Stage 7): run the frozen strategy
exactly once on the locked holdout data (latest 30%), and report the
result side by side with validation. That is the whole stage. Everything
is frozen before this stage starts: no more fixes, no more tuning, no
more changes to code or parameters, no more variations.

How a holdout run works:
- The strategy must already be registered in the ledger (Stage 1). If
  the family's holdout is already marked used there, the run is refused
  before anything is unlocked — a second run on the same family never
  gets as far as touching the data.
- The holdout is unlocked once through data_split.unlock_holdout, then
  read once through the split-aware loader. The loader itself consumes
  the one allowed read in the split manifest, so the manifest is the
  hard lock: after the read it is "used" and can never be read again,
  even from a fresh loader.
- The frozen strategy runs once as a single backtest, using the engine's
  normal backtest (the same runner validation uses), on the holdout bars
  only. There is no code path in this module that requests any other
  part, and load_bars refuses any part other than holdout before the
  loader is even called.
- On a completed run, the holdout is marked used in the ledger
  (trial_ledger.mark_holdout_used) and a Stage 7 stage entry is written.
  The ledger is the audit record; the manifest is the lock. They are
  marked at different moments by design: the manifest is spent by the
  data read, the ledger only by a completed run. A run that crashes
  after the read still spent its one read — unlock refuses afterwards —
  so there is no retry that peeks twice.

What the holdout reports (plan, Stage 7): the holdout result side by
side with the validation result — expectancy, profit factor, win rate,
and number of trades, net of costs; recall, on the same independently
defined opportunity set as in exploration; drawdown and the largest
losing run. The report is in the same format as the validation report
(same strategy / symbol / part / bars / params fields, same result
shape), with the validation result alongside it and a comparison
section. This module does NOT set a pass or fail threshold: success is
decided by Aman, manually. The comparison only describes whether the
holdout held up against validation or collapsed — expectancy turned
negative, profit factor dropped below 1.0, recall dropped sharply
(more than 0.20, the same operational definition validation uses for
"sharply"). A collapsed holdout is a fail in practice; a holdout that
held up is what you are looking for. Either way the holdout is used,
and there is no second run.

Logs: the labelled log (Step 8 writer, one row per closed trade) is
written when logs_dir / file_prefix are given, exactly as in
validation. The original trade log for run_analysis.py is written by
the same run through main.py (Step 9 wiring), exactly as in the earlier
stages — this module's backtest runner returns labelled trades only,
so it cannot write the original log's open / close rows itself.

Guards enforced here (not just intended):
- Holdout only. Every data fetch goes through the split-aware loader
  asking for the holdout part and nothing else.
- One run per family. The ledger refuses a family whose holdout is
  already used, and the manifest refuses any second unlock or read.
- Parameters are never changed by the holdout run. The baseline
  parameters are deep-copied on intake; the backtest runner receives a
  copy and the copy is compared after the run — any change raises.
- The config dates must match the split manifest (same cross-check as
  validation, when a config path and a manifest path are both given).
- OHLC + timestamp only. Bars are accepted only with exactly the five
  columns timestamp, open, high, low, close, and the engine matrix
  built by the runner carries only OHLC, ATR, and the liquid flag — no
  other market data column is read or created.

This module is strategy-agnostic, like validation. What changes between
strategies is the strategy class and its parameters, not how the
holdout works.

Standard library + pandas, plus the Stage 1-5 modules (trial_ledger,
data_split, validation for the engine backtest runner, metrics, and
config / manifest cross-check, and exploration for the recall
definition). The backtest engine itself is imported lazily inside the
runner, so this module can be imported without pulling in the JIT
kernels; a caller may also inject its own backtest_fn with the same
contract.
"""

import copy
import json
import math
import os
from datetime import datetime, timezone

import pandas as pd

import data_split
import trial_ledger
import validation as validation_module
from exploration import recall_report

ALLOWED_PART = "holdout"
BAR_COLUMNS = ["timestamp", "open", "high", "low", "close"]
VALID_LABELS = ("SL", "TP", "TIME_EXIT")
LABELED_TRADE_KEYS = [
    "Trade_ID", "Strategy_ID", "Symbol", "direction",
    "Entry_Date", "Entry_Price", "Exit_Date", "Exit_Price",
    "Stop_Loss", "Take_Profit", "Label", "Realized_PnL", "duration",
]
DEFAULT_RECALL_DROP_LIMIT = 0.20
DEFAULT_TIMEFRAME = "30m"
DEFAULT_STARTING_BALANCE = 100000.0
DEFAULT_FRICTION_BPS = 0.5
DEFAULT_LEVERAGE = 1


class HoldoutError(ValueError):
    """Raised when the holdout is asked to do something outside its rules."""


# ---------------------------------------------------------------------------
# Data access — holdout part only
# ---------------------------------------------------------------------------

def load_bars(loader, symbol, part=ALLOWED_PART):
    """Bars for one instrument from the split-aware loader.

    ``part`` must be the holdout — this module never reads any other
    part, and asking for one raises here, before the loader is called.
    The loader itself refuses a holdout read before unlock and after
    its one allowed read, and consumes that read when it serves it.
    """
    if part != ALLOWED_PART:
        raise HoldoutError(
            "holdout.py only ever reads the %s part; part %r is refused"
            % (ALLOWED_PART, part)
        )
    return loader.get_bars(symbol, ALLOWED_PART)


def load_holdout_bars(loader, symbol):
    """Holdout bars for one instrument, via the split-aware loader."""
    return load_bars(loader, symbol, ALLOWED_PART)


# ---------------------------------------------------------------------------
# Normalization — bars and labelled trades (mirrors validation.py)
# ---------------------------------------------------------------------------
# These checks are kept local, mirroring validation.py's, so this module
# does not depend on validation.py internals: same Step 8 schema, same
# OHLC + timestamp only rule, same time-ordering rule.

def _to_datetime(value):
    """A timestamp value to a naive UTC datetime.

    Timezone-aware inputs are converted to UTC FIRST: stripping the tz
    without converting keeps the session-timezone clock reading.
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
    rejected — there is nothing to run the holdout on.
    """
    if hasattr(bars, "columns"):
        if list(bars.columns) != BAR_COLUMNS:
            raise HoldoutError(
                "bars must have exactly the columns %s, got %s"
                % (BAR_COLUMNS, list(bars.columns))
            )
        records = bars.to_dict("records")
    elif isinstance(bars, list):
        records = bars
    else:
        raise HoldoutError(
            "bars must be a DataFrame or a list of dicts, got %r" % type(bars)
        )
    if not records:
        raise HoldoutError("empty bar set; nothing to run the holdout on")
    normalized = []
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            raise HoldoutError("bar %d is not a dict: %r" % (i, rec))
        if sorted(rec.keys()) != sorted(BAR_COLUMNS):
            raise HoldoutError(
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
            raise HoldoutError(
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
    raise HoldoutError("unknown direction %r in labelled trade" % (direction,))


def _normalize_labelled_trades(trades):
    """Labelled trades to the Step 8 schema, validated.

    Returns a list of dicts with typed values. A record missing a
    required key, carrying an unknown label, or with a non-positive risk
    (|entry - stop|) is rejected — a labelled log that cannot be read
    exactly is not a result.
    """
    if not isinstance(trades, list):
        raise HoldoutError(
            "labelled trades must be a list, got %r" % type(trades))
    normalized = []
    for j, rec in enumerate(trades):
        if not isinstance(rec, dict):
            raise HoldoutError("labelled trade %d is not a dict: %r" % (j, rec))
        for key in LABELED_TRADE_KEYS:
            if key not in rec:
                raise HoldoutError(
                    "labelled trade %d is missing required key %r: %r" % (j, key, rec))
        label = str(rec["Label"])
        if label not in VALID_LABELS:
            raise HoldoutError(
                "unknown label %r in labelled trade %d (expected one of %s)"
                % (label, j, VALID_LABELS))
        risk = abs(float(rec["Entry_Price"]) - float(rec["Stop_Loss"]))
        if risk <= 0:
            raise HoldoutError(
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
# Strategy blueprint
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
        raise HoldoutError(
            "%s has no generate_signal; it does not follow the blueprint" % name)
    if not hasattr(strategy_cls, "is_intraday_strategy"):
        raise HoldoutError(
            "%s does not declare is_intraday_strategy" % name)
    if bool(getattr(strategy_cls, "requires_volume", False)):
        raise HoldoutError(
            "%s needs more than OHLC + time as a signal and cannot be "
            "run on holdout as a baseline (Section 3.9)" % name)
    type_id = int(getattr(strategy_cls, "strategy_type_id", 0) or 0)
    if type_id != 0:
        for attr in ("pack_params", "evaluate_jit"):
            if not hasattr(strategy_cls, attr):
                raise HoldoutError(
                    "%s is a JIT strategy (strategy_type_id %d) but is "
                    "missing %s" % (name, type_id, attr))
    return name


# ---------------------------------------------------------------------------
# Largest losing run
# ---------------------------------------------------------------------------

def largest_losing_run(labelled_trades):
    """The largest run of consecutive losing trades (plan, Stage 7).

    ``labelled_trades`` is a list of Step 8 records (normalized here).
    Trades are taken in exit order. Returns {"count": n, "total_pnl": x}:
    the length of the longest run of trades with Realized_PnL < 0 and the
    total PnL of that run. A zero-PnL trade breaks a run; with no losing
    trade the run is 0 trades and 0.0 PnL.
    """
    trades = _normalize_labelled_trades(labelled_trades)
    ordered = sorted(trades, key=lambda t: (t["Exit_Date"], t["Trade_ID"]))
    best_count = 0
    best_pnl = 0.0
    run_count = 0
    run_pnl = 0.0
    for trade in ordered:
        pnl = trade["Realized_PnL"]
        if pnl < 0:
            run_count += 1
            run_pnl += pnl
            if run_count > best_count:
                best_count = run_count
                best_pnl = run_pnl
        else:
            run_count = 0
            run_pnl = 0.0
    return {"count": best_count, "total_pnl": best_pnl}


# ---------------------------------------------------------------------------
# Validation side-by-side and the comparison
# ---------------------------------------------------------------------------

def _summarize_validation_report(validation_report):
    """The validation result to compare against, or None.

    The variation that passed validation if there is one, otherwise the
    baseline — the frozen strategy the holdout is testing is the one
    that went forward. Returns the same metric fields the holdout
    result carries, or None when no validation report was given.
    """
    if validation_report is None:
        return None
    if not isinstance(validation_report, dict):
        raise HoldoutError(
            "validation_report must be a validation report dict, got %r"
            % type(validation_report))
    passed = validation_report.get("passed_variation")
    if passed is not None:
        results = validation_report.get("variations") or []
        for result in results:
            if result.get("run") == "variation_%d" % passed and result.get("tested"):
                chosen = result
                break
        else:
            raise HoldoutError(
                "validation report says variation %s passed, but no tested "
                "variation result matches it" % (passed,))
        run_name = "variation_%d" % passed
    else:
        chosen = validation_report.get("baseline")
        if chosen is None:
            raise HoldoutError(
                "validation report has no baseline result to compare against")
        run_name = "baseline"
    recall = chosen.get("recall")
    return {
        "run": run_name,
        "n_trades": chosen.get("n_trades"),
        "win_rate": chosen.get("win_rate"),
        "expectancy": chosen.get("expectancy"),
        "expectancy_R": chosen.get("expectancy_R"),
        "profit_factor": chosen.get("profit_factor"),
        "total_pnl": chosen.get("total_pnl"),
        "max_drawdown": chosen.get("max_drawdown"),
        "recall": (recall or {}).get("recall") if isinstance(recall, dict) else None,
    }


def _comparison(holdout_metrics, holdout_recall, validation_summary,
                recall_drop_limit=DEFAULT_RECALL_DROP_LIMIT):
    """Holdout against validation, side by side — descriptive only.

    This is NOT a gate: the plan gives the engine no pass / fail
    threshold for holdout; Aman decides. The comparison only says
    whether the holdout held up or collapsed, using the plan's own
    practical description: expectancy turned negative, profit factor
    dropped below 1.0, or recall dropped sharply (more than
    recall_drop_limit against validation — the same operational
    definition validation uses for "sharply", a parameter, not a plan
    rule). With no validation report, there is nothing to compare
    against and the summary says so.
    """
    if validation_summary is None:
        return {
            "validation_run": None,
            "expectancy_holdout": holdout_metrics["expectancy"],
            "expectancy_validation": None,
            "profit_factor_holdout": holdout_metrics["profit_factor"],
            "profit_factor_validation": None,
            "win_rate_holdout": holdout_metrics["win_rate"],
            "win_rate_validation": None,
            "n_trades_holdout": holdout_metrics["n_trades"],
            "n_trades_validation": None,
            "recall_holdout": holdout_recall,
            "recall_validation": None,
            "recall_drop": None,
            "expectancy_sign_changed": None,
            "profit_factor_below_one": None,
            "recall_collapsed": None,
            "held_up": None,
            "summary": "no validation report given; nothing to compare against",
        }
    val_expectancy = validation_summary["expectancy"]
    val_pf = validation_summary["profit_factor"]
    val_recall = validation_summary["recall"]
    hold_expectancy = holdout_metrics["expectancy"]
    hold_pf = holdout_metrics["profit_factor"]
    expectancy_sign_changed = (
        hold_expectancy is not None and val_expectancy is not None
        and (hold_expectancy > 0) != (val_expectancy > 0))
    profit_factor_below_one = (
        hold_pf is not None and hold_pf < 1.0)
    recall_drop = None
    recall_collapsed = None
    if holdout_recall is not None and val_recall is not None:
        recall_drop = val_recall - holdout_recall
        recall_collapsed = recall_drop > recall_drop_limit
    held_up = not (
        expectancy_sign_changed
        or (profit_factor_below_one is True)
        or (recall_collapsed is True))
    if holdout_metrics["n_trades"] == 0:
        held_up = False
    if held_up:
        summary = "holdout held up against validation"
    else:
        reasons = []
        if expectancy_sign_changed:
            reasons.append("expectancy changed sign")
        if profit_factor_below_one:
            reasons.append("profit factor below 1.0")
        if recall_collapsed:
            reasons.append(
                "recall dropped sharply (%.3f > limit %.2f)"
                % (recall_drop, recall_drop_limit))
        if holdout_metrics["n_trades"] == 0:
            reasons.append("no closed trades on holdout")
        summary = "holdout collapsed against validation: %s" % "; ".join(reasons)
    return {
        "validation_run": validation_summary["run"],
        "expectancy_holdout": hold_expectancy,
        "expectancy_validation": val_expectancy,
        "profit_factor_holdout": hold_pf,
        "profit_factor_validation": val_pf,
        "win_rate_holdout": holdout_metrics["win_rate"],
        "win_rate_validation": validation_summary["win_rate"],
        "n_trades_holdout": holdout_metrics["n_trades"],
        "n_trades_validation": validation_summary["n_trades"],
        "recall_holdout": holdout_recall,
        "recall_validation": val_recall,
        "recall_drop": recall_drop,
        "expectancy_sign_changed": expectancy_sign_changed,
        "profit_factor_below_one": profit_factor_below_one,
        "recall_collapsed": recall_collapsed,
        "held_up": held_up,
        "summary": summary,
    }

# ---------------------------------------------------------------------------
# Recall — re-checked on holdout, from the labelled trades
# ---------------------------------------------------------------------------

def _entries_from_labelled_trades(labelled_trades, bars):
    """Entries (bar index, direction) from a run's labelled trades.

    Entry_Date is matched to the holdout bars by timestamp. A trade
    whose entry is not on a holdout bar means the backtest did not run
    on these bars, and that is refused — recall must be measured on the
    same bars the backtest ran on.
    """
    index_by_time = {b["timestamp"]: i for i, b in enumerate(bars)}
    entries = []
    for trade in labelled_trades:
        entry_time = trade["Entry_Date"]
        if entry_time not in index_by_time:
            raise HoldoutError(
                "labelled trade %d entered at %s, which is not a holdout "
                "bar; recall cannot be measured on different bars"
                % (trade["Trade_ID"], entry_time))
        entries.append({
            "index": index_by_time[entry_time],
            "direction": trade["direction"],
        })
    return entries


def recall_for_run(labelled_trades, bars, opportunity_fn):
    """Recall for one holdout run, or None when not measured.

    ``opportunity_fn(bars)`` returns the opportunity set, defined from
    price alone before looking at what the entry did (Section 3.7) — the
    same contract as exploration.explore and validation.recall_for_run.
    Returns the recall_report dict.
    """
    if opportunity_fn is None:
        return None
    opportunities = opportunity_fn(bars)
    entries = _entries_from_labelled_trades(labelled_trades, bars)
    return recall_report(opportunities, entries)


# ---------------------------------------------------------------------------
# Holdout — unlock once, run once, mark used, refuse a second run
# ---------------------------------------------------------------------------

def run_holdout(loader, symbol, strategy, params, validation_report=None,
                backtest_fn=None, opportunity_fn=None, ledger=None,
                strategy_id=None, config_path=None, manifest_path=None,
                timeframe=DEFAULT_TIMEFRAME,
                starting_balance=DEFAULT_STARTING_BALANCE,
                friction_bps=DEFAULT_FRICTION_BPS, leverage=DEFAULT_LEVERAGE,
                recall_drop_limit=DEFAULT_RECALL_DROP_LIMIT,
                logs_dir=None, file_prefix=None):
    """Run Stage 7 holdout for one frozen strategy.

    ``loader`` is a split-aware loader; only its holdout part is ever
    read. ``strategy`` is the frozen baseline / variation class that
    passed Stages 5 and 6; ``params`` are its frozen parameter values,
    used as specified and never changed. ``validation_report`` is the
    Stage 5 report for the side-by-side comparison (optional, but the
    comparison is empty without it). ``backtest_fn`` is the single
    backtest runner, with the contract backtest_fn(strategy, params,
    symbol, bars_df, timeframe) returning labelled trades; the default
    runs the engine (validation.run_engine_backtest).
    ``opportunity_fn`` is an optional callable opportunity_fn(bars)
    returning the opportunity set for the recall re-check, on the same
    definition as exploration. ``ledger`` is an optional loaded ledger
    dict (see trial_ledger); when given, the strategy must already be
    registered in it, a family whose holdout is already used is refused
    before anything is unlocked, and a completed run marks the holdout
    used and writes a Stage 7 stage entry. ``config_path`` optionally
    checks the symbol is in the config target_assets list;
    ``manifest_path`` is the manifest for the holdout state machine
    (unlock once, read once). Dates come only from the manifest.
    ``logs_dir`` / ``file_prefix`` optionally write
    the run's labelled log (Step 8 writer).

    Order of operations, and what each refusal protects:
    1. Blueprint check on the strategy class.
    2. Ledger pre-check: unregistered strategy, or a family whose
       holdout is already used, is refused before the manifest is
       touched — a second run never gets as far as unlocking.
    3. Config symbol check, when a path is given.
    4. Manifest state: "used" refuses; "locked" is unlocked once here;
       "unlocked" (unlocked earlier, never read) proceeds, and the
       report records that it was already unlocked — the loader's
       single read still enforces the one-read rule either way.
    5. The holdout bars are read (the loader consumes the one allowed
       read in the manifest), the frozen strategy runs once, and the
       report is built. The runner gets a copy of the params, checked
       after the run — any change raises.
    6. Only on a completed run: the holdout is marked used in the
       ledger and the Stage 7 stage entry is written. The manifest was
       already spent by the read in step 5, so a run that crashes
       there cannot be retried either — unlock refuses afterwards.
       That is the intended strictness: the holdout is touched once.

    Returns the holdout report, in the same format as the validation
    report: the holdout result, the validation result alongside it, the
    comparison, and holdout_used True. A holdout run never counts a
    trial — the trial count is read, not changed.
    """
    strategy_name = _check_strategy_class(strategy)
    strategy_id = strategy_id or strategy_name

    # 2. Ledger pre-check — before the manifest is touched.
    family_id = None
    trial_count = None
    if ledger is not None:
        family_id, _ = trial_ledger.find_strategy(ledger, strategy_id)
        if family_id is None:
            raise HoldoutError(
                "strategy %r is not registered in the ledger; register it "
                "at Stage 1 before running the holdout" % strategy_id)
        if ledger["families"][family_id]["holdout_used"]:
            raise HoldoutError(
                "holdout for family %s is already used; it can never be "
                "used again for this family" % family_id)
        trial_count = trial_ledger.get_trial_count(ledger, strategy_id=strategy_id)
        dataset_key = "%s:%s:holdout" % (symbol, timeframe)
        trial_ledger.record_dataset_use(ledger, strategy_id, dataset_key)

    # 3. Config symbol check, when a path is given. Dates come only
    # from the manifest; there is no config copy to cross-check.
    config = None
    manifest = None
    if config_path is not None:
        try:
            config = validation_module.load_validation_config(config_path)
        except validation_module.ValidationError as exc:
            raise HoldoutError(str(exc)) from exc
        if symbol not in config["target_assets"]:
            raise HoldoutError(
                "symbol %r is not in the config target_assets list %s"
                % (symbol, config["target_assets"]))

    # 4. Manifest state: unlock once here, or proceed if already unlocked.
    manifest_path = manifest_path or data_split.default_manifest_path()
    if manifest is None:
        manifest = data_split.read_manifest(manifest_path)
    state = data_split.holdout_state(manifest)
    if state == data_split.HOLDOUT_USED:
        raise HoldoutError(
            "holdout is already used; it can never be read again")
    manifest_was_already_unlocked = (state == data_split.HOLDOUT_UNLOCKED)
    if state == data_split.HOLDOUT_LOCKED:
        data_split.unlock_holdout(manifest_path)

    # 5. The one holdout read, then the one run.
    bars_df = load_holdout_bars(loader, symbol)
    bars = _normalize_bars(bars_df)
    params_before = copy.deepcopy(params)
    params_used = copy.deepcopy(params)

    runner = backtest_fn or validation_module.run_engine_backtest
    passed_params = copy.deepcopy(params_used)
    raw = runner(strategy, passed_params, symbol, bars_df, timeframe)
    if passed_params != params_used:
        raise HoldoutError(
            "the backtest runner changed the parameters; the holdout "
            "never changes parameters")
    labelled_trades = _normalize_labelled_trades(raw)

    metrics = validation_module.compute_metrics(labelled_trades)
    holdout_recall = recall_for_run(labelled_trades, bars, opportunity_fn)
    losing_run = largest_losing_run(labelled_trades)

    result = {
        "run": "holdout",
        "variation": None,
        "trial_count_after": trial_count,
        "tested": True,
        "not_tested_reason": None,
        "labelled_trades": labelled_trades,
        "n_trades": metrics["n_trades"],
        "win_rate": metrics["win_rate"],
        "expectancy": metrics["expectancy"],
        "expectancy_R": metrics["expectancy_R"],
        "profit_factor": metrics["profit_factor"],
        "profit_factor_unbounded": metrics["profit_factor_unbounded"],
        "total_pnl": metrics["total_pnl"],
        "max_drawdown": metrics["max_drawdown"],
        "label_counts": metrics["label_counts"],
        "largest_losing_run": losing_run,
        "recall": holdout_recall,
        "gate": None,
        "gate_note": "holdout is not gated; Aman decides pass / fail from the comparison",
        "params_used": copy.deepcopy(params_used),
        "params_unchanged": params_used == params_before,
    }
    if logs_dir is not None and file_prefix is not None:
        from labeled_trade_log import write_labeled_trade_log
        write_labeled_trade_log(
            labelled_trades, file_prefix, logs_dir=logs_dir)

    validation_summary = _summarize_validation_report(validation_report)
    comparison = _comparison(
        metrics,
        (holdout_recall or {}).get("recall") if holdout_recall else None,
        validation_summary, recall_drop_limit=recall_drop_limit)

    # 6. Only on a completed run: mark the holdout used in the ledger.
    if ledger is not None:
        trial_ledger.mark_holdout_used(ledger, strategy_id)
        trial_ledger.add_stage_entry(
            ledger, strategy_id, 7,
            "Stage 7: holdout run once on %s (%d bars, %d closed trades, "
            "expectancy %s, profit factor %s); holdout marked used."
            % (symbol, len(bars), metrics["n_trades"],
               _fmt(metrics["expectancy"]), _fmt(metrics["profit_factor"])))

    if params != params_before or params_used != params_before:
        raise HoldoutError(
            "baseline parameters changed during the holdout run; the "
            "holdout never changes parameters")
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
        "manifest_was_already_unlocked": manifest_was_already_unlocked,
        "result": result,
        "validation": validation_summary,
        "comparison": comparison,
        "gate": {
            "gated": False,
            "note": "holdout is not gated; Aman decides pass / fail from the comparison",
        },
        "holdout_used": True,
        "trial_count": trial_count,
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
    """Write a holdout report to a JSON file. Returns the path."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True, default=str)
        f.write("\n")
    return path


def report_to_text(report):
    """One short human-readable summary of a holdout report."""
    lines = [
        "Holdout: %s on %s (%s part, %d bars, %s timeframe)"
        % (report["strategy"], report["symbol"], report["part"],
           report["bars"], report["timeframe"]),
        "Holdout used: %s; trial count unchanged at %s"
        % (report["holdout_used"], report["trial_count"]),
    ]
    result = report["result"]
    lines.append(
        "Holdout run: n=%d, win rate %s, expectancy %s (%s R), "
        "profit factor %s, total PnL %s, max drawdown %s, largest "
        "losing run %d trades (%s)"
        % (result["n_trades"], _fmt(result["win_rate"]),
           _fmt(result["expectancy"]), _fmt(result["expectancy_R"]),
           _fmt(result["profit_factor"]), _fmt(result["total_pnl"]),
           _fmt(result["max_drawdown"]),
           result["largest_losing_run"]["count"],
           _fmt(result["largest_losing_run"]["total_pnl"])))
    if result["recall"] is not None:
        lines.append(
            "Recall: %.3f (%d of %d opportunities)"
            % (result["recall"]["recall"], result["recall"]["caught"],
               result["recall"]["total_opportunities"]))
    comparison = report["comparison"]
    if comparison["validation_run"] is None:
        lines.append("Validation: no validation report given to compare against.")
    else:
        lines.append(
            "Validation (%s): n=%s, win rate %s, expectancy %s, "
            "profit factor %s"
            % (comparison["validation_run"],
               comparison["n_trades_validation"],
               _fmt(comparison["win_rate_validation"]),
               _fmt(comparison["expectancy_validation"]),
               _fmt(comparison["profit_factor_validation"])))
        lines.append("Comparison: %s" % comparison["summary"])
    lines.append("Parameters unchanged: %s" % report["params_unchanged"])
    lines.append("Gate: not gated — Aman decides pass / fail.")
    return "\n".join(lines)


def _fmt(value):
    """A number to 3 decimals, or 'n/a' for None."""
    if value is None:
        return "n/a"
    return "%.3f" % float(value)
