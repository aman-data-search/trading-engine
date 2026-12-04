"""exploration.py — Stage 4 (Step 10): Sandbox exploration and diagnosis.

Purpose (master plan, Section 4 Stage 4): find out, on the sandbox only,
*why* the baseline behaves the way it does — before trying to fix it, and
before testing it anywhere else. This stage is for learning, not choosing.
Nothing here is proof that the strategy works. Proof comes later, on
validation and holdout.

Diagnostics in this module (all sandbox only, all OHLC + timestamp only,
Section 3.9):
- Entry isolation: the entry alone, no stop loss, no take profit, no
  filters — just the entry, and a fixed exit after a set number of bars
  (1, 5, 10, 20). Average move after entry at each horizon, gross and net
  of costs.
- MFE / MAE: how far price moves for and against the entry over the
  holding window.
- Recall: how many independently defined opportunities the baseline entry
  caught (Section 3.7). The opportunity set is defined by the caller,
  from price alone, before looking at what the entry did.
- Strategy-specific distributions: whatever the mechanism rests on
  (for an opening-range strategy, the range widths), supplied by the
  caller as value lists; this module only computes the statistics.
- Gross versus net: every diagnostic is reported gross and net of costs.

Guards enforced here (not just intended):
- Sandbox only. Every data fetch goes through the split-aware loader
  asking for the sandbox part and nothing else. There is no code path in
  this module that requests any other part, and ``load_bars`` refuses any
  part other than the sandbox before the loader is even called.
- Explore, don't tune. The baseline parameters are deep-copied on intake
  and never written to. The module contains no parameter-change code at
  all: no grid, no search, no picking a best setting. ``explore`` proves
  the caller's parameters are unchanged when it returns.
- No variation is tested here. Variations are only written down after
  diagnosis, in variations.py (Step 11), and tested later.
- OHLC + timestamp only. Bars are accepted only with exactly the five
  columns timestamp, open, high, low, close. A bar set carrying anything
  else is rejected.

This module is strategy-agnostic: it works the same for momentum, mean
reversion, intraday, swing — any timeframe, any market. What changes
between strategies is the entry rule and the opportunity / distribution
functions the caller supplies, not how the diagnostics work.

Standard library + pandas (bars arrive as DataFrames from the loader).
This module never imports the backtest engine, so it can be used without
pulling in the JIT kernels.
"""

import copy
import json
import math
import os
from datetime import datetime, timezone

import pandas as pd

ALLOWED_PART = "sandbox"
HORIZONS = (1, 5, 10, 20)
DEFAULT_HOLDING_BARS = 20
BAR_COLUMNS = ["timestamp", "open", "high", "low", "close"]
VALID_LABELS = ("SL", "TP", "TIME_EXIT")


class ExplorationError(ValueError):
    """Raised when exploration is asked to do something outside its rules."""


def load_bars(loader, symbol, part=ALLOWED_PART):
    """Bars for one instrument from the split-aware loader.

    ``part`` must be the sandbox — this module never reads any other part,
    and asking for one raises here, before the loader is called.
    """
    if part != ALLOWED_PART:
        raise ExplorationError(
            "exploration.py only ever reads the %s part; part %r is refused"
            % (ALLOWED_PART, part)
        )
    return loader.get_bars(symbol, ALLOWED_PART)


def load_sandbox_bars(loader, symbol):
    """Sandbox bars for one instrument, via the split-aware loader."""
    return load_bars(loader, symbol, ALLOWED_PART)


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
    rejected — there is nothing to diagnose.
    """
    if hasattr(bars, "columns"):
        if list(bars.columns) != BAR_COLUMNS:
            raise ExplorationError(
                "bars must have exactly the columns %s, got %s"
                % (BAR_COLUMNS, list(bars.columns))
            )
        records = bars.to_dict("records")
    elif isinstance(bars, list):
        records = bars
    else:
        raise ExplorationError(
            "bars must be a DataFrame or a list of dicts, got %r" % type(bars)
        )
    if not records:
        raise ExplorationError("empty bar set; nothing to diagnose")
    normalized = []
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            raise ExplorationError("bar %d is not a dict: %r" % (i, rec))
        if sorted(rec.keys()) != sorted(BAR_COLUMNS):
            raise ExplorationError(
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
            raise ExplorationError(
                "bars must be strictly time-ordered; bar %d (%s) is not after bar %d (%s)"
                % (i, normalized[i]["timestamp"], i - 1, normalized[i - 1]["timestamp"])
            )
    return normalized


def _check_strategy_class(strategy_cls):
    """Blueprint checks for a registered baseline class (Stage 3 rules).

    The class must have generate_signal, a non-zero strategy_type_id, and
    declare is_intraday_strategy; and it must not need anything beyond
    OHLC + time as a signal (requires_volume must be False, Section 3.9).
    """
    name = getattr(strategy_cls, "__name__", str(strategy_cls))
    if int(getattr(strategy_cls, "strategy_type_id", 0) or 0) == 0:
        raise ExplorationError(
            "%s has no strategy_type_id; it does not follow the blueprint" % name
        )
    if not hasattr(strategy_cls, "generate_signal"):
        raise ExplorationError(
            "%s has no generate_signal; it does not follow the blueprint" % name
        )
    if not hasattr(strategy_cls, "is_intraday_strategy"):
        raise ExplorationError(
            "%s does not declare is_intraday_strategy" % name
        )
    if bool(getattr(strategy_cls, "requires_volume", False)):
        raise ExplorationError(
            "%s needs more than OHLC + time as a signal and cannot be "
            "explored as a baseline (Section 3.9)" % name
        )
    return name


def _entries_from_class(strategy_cls, bars, params, symbol, allocated_equity):
    """Drive a registered baseline class bar by bar; collect its entries.

    An entry is a bar where target_units goes from flat (0) to non-zero.
    Entry price is that bar's close; direction is the sign of target_units;
    stop loss / take profit are the levels the strategy returned on that
    bar. Bars where the strategy opens nothing contribute no entry.
    """
    name = _check_strategy_class(strategy_cls)
    init_kwargs = dict(params)
    if symbol is not None:
        init_kwargs["symbol"] = symbol
    inst = strategy_cls(**init_kwargs)
    entries = []
    prev_units = 0.0
    for i, bar in enumerate(bars):
        payload = inst.generate_signal(dict(bar), allocated_equity)
        if not isinstance(payload, dict):
            raise ExplorationError(
                "%s.generate_signal returned %r, not a dict" % (name, payload)
            )
        units = payload.get("target_units", 0.0) or 0.0
        units = float(units)
        if prev_units == 0.0 and abs(units) > 1e-8:
            stop_loss = payload.get("stop_loss")
            take_profit = payload.get("take_profit")
            if stop_loss is None or take_profit is None:
                raise ExplorationError(
                    "%s opened a position on bar %d but returned "
                    "stop_loss=%r / take_profit=%r; a baseline must return "
                    "its actual levels, not None" % (name, i, stop_loss, take_profit)
                )
            risk = abs(float(bar["close"]) - float(stop_loss))
            entries.append({
                "index": i,
                "timestamp": bar["timestamp"].isoformat(),
                "entry_price": float(bar["close"]),
                "direction": 1 if units > 0 else -1,
                "stop_loss": float(stop_loss),
                "take_profit": float(take_profit),
                "risk": risk if risk > 0 else None,
            })
        prev_units = units
    return entries


def _entries_from_callable(entry_fn, bars, params):
    """Collect entries from a caller-supplied entry function.

    ``entry_fn(bars, params)`` returns a list of entry dicts, each with
    index (int, in range), entry_price (float), direction (+1 / -1), and
    optionally stop_loss / take_profit. The function receives the
    deep-copied parameters, never the caller's dict.
    """
    raw = entry_fn(bars, params)
    if not isinstance(raw, list):
        raise ExplorationError(
            "entry function must return a list of entries, got %r" % type(raw)
        )
    entries = []
    seen = set()
    for j, rec in enumerate(raw):
        if not isinstance(rec, dict):
            raise ExplorationError("entry %d is not a dict: %r" % (j, rec))
        for key in ("index", "entry_price", "direction"):
            if key not in rec:
                raise ExplorationError("entry %d is missing %r: %r" % (j, key, rec))
        index = int(rec["index"])
        if not 0 <= index < len(bars):
            raise ExplorationError(
                "entry %d has index %d outside the bar range 0..%d"
                % (j, index, len(bars) - 1)
            )
        if index in seen:
            raise ExplorationError("two entries share bar index %d" % index)
        seen.add(index)
        direction = int(rec["direction"])
        if direction not in (1, -1):
            raise ExplorationError(
                "entry %d has direction %r; expected +1 or -1" % (j, direction)
            )
        stop_loss = rec.get("stop_loss")
        take_profit = rec.get("take_profit")
        risk = None
        if stop_loss is not None:
            risk = abs(float(rec["entry_price"]) - float(stop_loss))
            if risk <= 0:
                raise ExplorationError(
                    "entry %d has zero risk (entry_price == stop_loss)" % j
                )
        entries.append({
            "index": index,
            "timestamp": bars[index]["timestamp"].isoformat(),
            "entry_price": float(rec["entry_price"]),
            "direction": direction,
            "stop_loss": None if stop_loss is None else float(stop_loss),
            "take_profit": None if take_profit is None else float(take_profit),
            "risk": risk,
        })
    entries.sort(key=lambda e: e["index"])
    return entries


def extract_entries(strategy, bars, params, symbol=None, allocated_equity=100000.0):
    """Entries for a baseline, as specified, on the given bars.

    ``strategy`` is either a registered baseline class (driven bar by bar
    through generate_signal) or a plain entry callable
    ``entry_fn(bars, params)``. ``params`` are deep-copied on intake and
    never written to; the caller's dict is compared before and after and
    any change raises — this module contains no parameter-change code.

    Returns (entries, params_used): entries is a list of entry dicts
    (index, timestamp, entry_price, direction, stop_loss, take_profit,
    risk); params_used is the deep copy actually used.
    """
    if not isinstance(params, dict):
        raise ExplorationError("params must be a dict, got %r" % type(params))
    params_before = copy.deepcopy(params)
    params_used = copy.deepcopy(params)
    if isinstance(strategy, type):
        entries = _entries_from_class(
            strategy, bars, params_used, symbol, allocated_equity
        )
    elif callable(strategy):
        entries = _entries_from_callable(strategy, bars, params_used)
    else:
        raise ExplorationError(
            "strategy must be a baseline class or an entry callable, got %r"
            % type(strategy)
        )
    if params != params_before:
        raise ExplorationError(
            "baseline parameters changed during entry extraction; "
            "exploration never changes parameters"
        )
    return entries, params_used


def entry_isolation(bars, entries, horizons=HORIZONS, cost_per_trade=0.0):
    """Entry isolation: the entry alone, fixed exit after N bars.

    For each horizon in ``horizons`` (bars after entry), the average move
    after entry across all entries that have enough bars left, gross and
    net of costs, in price points and in units of risk (R), plus the win
    rate (fraction of entries whose move was positive). No stop loss, no
    take profit, no filters — just the entry and a fixed exit. If the entry
    makes nothing at any horizon, the entry as specified has no edge.
    """
    cost = float(cost_per_trade)
    if cost < 0:
        raise ExplorationError("cost_per_trade must not be negative, got %r" % cost)
    result = {}
    for horizon in horizons:
        horizon = int(horizon)
        if horizon <= 0:
            raise ExplorationError("horizons must be positive bar counts, got %r" % horizon)
        moves = []
        for entry in entries:
            j = entry["index"] + horizon
            if j >= len(bars):
                continue
            move = (bars[j]["close"] - entry["entry_price"]) * entry["direction"]
            moves.append((move, entry["risk"]))
        n = len(moves)
        if n == 0:
            result[horizon] = {
                "n": 0, "mean_move_points_gross": None,
                "mean_move_points_net": None, "mean_move_R_gross": None,
                "mean_move_R_net": None, "win_rate": None,
            }
            continue
        mean_points = sum(m for m, _ in moves) / n
        mean_net_points = mean_points - cost
        r_moves = [(m, r) for m, r in moves if r]
        if r_moves:
            mean_r = sum(m / r for m, r in r_moves) / len(r_moves)
            mean_net_r = sum((m - cost) / r for m, r in r_moves) / len(r_moves)
        else:
            mean_r = None
            mean_net_r = None
        result[horizon] = {
            "n": n,
            "mean_move_points_gross": mean_points,
            "mean_move_points_net": mean_net_points,
            "mean_move_R_gross": mean_r,
            "mean_move_R_net": mean_net_r,
            "win_rate": sum(1 for m, _ in moves if m > 0) / n,
        }
    return result


def mfe_mae(bars, entries, holding_bars=DEFAULT_HOLDING_BARS):
    """MFE / MAE: how far price goes for and against each entry.

    Over the ``holding_bars`` bars after entry, the maximum favourable
    excursion (best move in the entry direction) and maximum adverse
    excursion (worst move against it), in price points and in units of
    risk (R), per entry and averaged. This tells whether the stop and
    target in the spec are in the right place at all.
    """
    holding_bars = int(holding_bars)
    if holding_bars <= 0:
        raise ExplorationError("holding_bars must be positive, got %r" % holding_bars)
    per_entry = []
    for entry in entries:
        window = bars[entry["index"] + 1: entry["index"] + 1 + holding_bars]
        if not window:
            continue
        direction = entry["direction"]
        price = entry["entry_price"]
        favourable = max((b["high"] - price) * direction for b in window)
        adverse = max((price - b["low"]) * direction for b in window)
        favourable = max(0.0, favourable)
        adverse = max(0.0, adverse)
        rec = {
            "index": entry["index"],
            "timestamp": entry["timestamp"],
            "mfe_points": favourable,
            "mae_points": adverse,
            "mfe_R": (favourable / entry["risk"]) if entry["risk"] else None,
            "mae_R": (adverse / entry["risk"]) if entry["risk"] else None,
        }
        per_entry.append(rec)
    if not per_entry:
        return {"n": 0, "per_entry": [], "mean_mfe_points": None,
                "mean_mae_points": None, "mean_mfe_R": None, "mean_mae_R": None}
    r_values = [r["mfe_R"] for r in per_entry if r["mfe_R"] is not None]
    a_values = [r["mae_R"] for r in per_entry if r["mae_R"] is not None]
    return {
        "n": len(per_entry),
        "per_entry": per_entry,
        "mean_mfe_points": sum(r["mfe_points"] for r in per_entry) / len(per_entry),
        "mean_mae_points": sum(r["mae_points"] for r in per_entry) / len(per_entry),
        "mean_mfe_R": (sum(r_values) / len(r_values)) if r_values else None,
        "mean_mae_R": (sum(a_values) / len(a_values)) if a_values else None,
    }


def recall_report(opportunities, entries):
    """Recall: how many independently defined opportunities the entry caught.

    ``opportunities`` is the opportunity set, defined from price alone
    before looking at what the entry did: each opportunity has
    start_index (first bar of the window), completion_index (first bar
    where the move reached the target size), and direction (+1 / -1).
    An opportunity is caught if an entry fired in the same direction at
    or after the window start and strictly before the move completed —
    a signal after the move is over does not count. Recall is
    caught / total. A baseline should have high recall even at low
    precision: precision can be fixed later by the classifier, but a
    trade the baseline never took is gone forever.
    """
    if not isinstance(opportunities, list):
        raise ExplorationError(
            "opportunities must be a list, got %r" % type(opportunities)
        )
    for j, opp in enumerate(opportunities):
        if not isinstance(opp, dict):
            raise ExplorationError("opportunity %d is not a dict: %r" % (j, opp))
        for key in ("start_index", "completion_index", "direction"):
            if key not in opp:
                raise ExplorationError(
                    "opportunity %d is missing %r: %r" % (j, key, opp)
                )
        if int(opp["direction"]) not in (1, -1):
            raise ExplorationError(
                "opportunity %d has direction %r; expected +1 or -1" % (j, opp["direction"])
            )
        if not 0 <= int(opp["start_index"]) <= int(opp["completion_index"]):
            raise ExplorationError(
                "opportunity %d has start_index %r after completion_index %r"
                % (j, opp["start_index"], opp["completion_index"])
            )
    caught = 0
    missed = []
    for j, opp in enumerate(opportunities):
        start = int(opp["start_index"])
        done = int(opp["completion_index"])
        direction = int(opp["direction"])
        hit = any(
            e["direction"] == direction and start <= e["index"] < done
            for e in entries
        )
        if hit:
            caught += 1
        else:
            missed.append(j)
    total = len(opportunities)
    return {
        "total_opportunities": total,
        "caught": caught,
        "missed": total - caught,
        "recall": (caught / total) if total else None,
        "missed_opportunity_indices": missed,
    }


def distribution_stats(values, thresholds=()):
    """Statistics for one strategy-specific distribution.

    ``values`` is the list of measured values (e.g. opening-range widths);
    ``thresholds`` are cut points to report the share above. This module
    only computes the statistics — what the distribution is, the caller
    decides, because it depends on the strategy's mechanism.
    """
    values = [float(v) for v in values]
    if not values:
        return {"n": 0, "min": None, "mean": None, "median": None,
                "p90": None, "max": None, "pct_over": {}}
    ordered = sorted(values)
    n = len(ordered)
    median = ordered[n // 2] if n % 2 == 1 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2.0
    p90_index = min(n - 1, int(math.ceil(0.9 * n)) - 1)
    pct_over = {}
    for threshold in thresholds:
        threshold = float(threshold)
        pct_over[str(threshold)] = sum(1 for v in values if v > threshold) / n
    return {
        "n": n,
        "min": ordered[0],
        "mean": sum(values) / n,
        "median": median,
        "p90": ordered[p90_index],
        "max": ordered[-1],
        "pct_over": pct_over,
    }


def label_summary(labelled_trades):
    """Label counts from the baseline's labelled trades (Stage 3 log).

    Cross-checks the diagnosis against what actually closed: how many
    trades hit the stop, the target, or the time exit, and the mean
    realised PnL per label. Records must carry Label and Realized_PnL
    (the Step 8 schema); an unknown label raises.
    """
    counts = {label: 0 for label in VALID_LABELS}
    pnl = {label: [] for label in VALID_LABELS}
    for j, rec in enumerate(labelled_trades):
        if not isinstance(rec, dict) or "Label" not in rec or "Realized_PnL" not in rec:
            raise ExplorationError(
                "labelled trade %d must carry Label and Realized_PnL: %r" % (j, rec)
            )
        label = str(rec["Label"])
        if label not in VALID_LABELS:
            raise ExplorationError(
                "unknown label %r in labelled trade %d (expected one of %s)"
                % (label, j, VALID_LABELS)
            )
        counts[label] += 1
        pnl[label].append(float(rec["Realized_PnL"]))
    total = sum(counts.values())
    return {
        "n": total,
        "counts": counts,
        "mean_pnl": {
            label: (sum(values) / len(values) if values else None)
            for label, values in pnl.items()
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


def explore(loader, symbol, strategy, params, cost_per_trade=0.0,
            opportunity_fn=None, distribution_fn=None, labelled_trades=None,
            holding_bars=DEFAULT_HOLDING_BARS, horizons=HORIZONS,
            allocated_equity=100000.0):
    """Run the full sandbox exploration for one baseline.

    ``loader`` is a split-aware loader; only its sandbox part is ever
    read. ``strategy`` is a registered baseline class or an entry
    callable; ``params`` are the baseline parameters, used as specified
    and never changed. ``cost_per_trade`` is the round-trip cost in price
    points, for the gross-versus-net comparison. ``opportunity_fn`` is an
    optional callable ``opportunity_fn(bars)`` returning the opportunity
    set (Section 3.7); ``distribution_fn`` is an optional callable
    ``distribution_fn(bars, entries)`` returning
    ``{name: {"values": [...], "thresholds": [...]}}`` for the
    strategy-specific distributions. ``labelled_trades`` is an optional
    list of labelled-trade records from the Stage 3 log, for the
    label cross-check.

    Returns the exploration report: entry isolation per horizon, MFE / MAE,
    recall, distributions, label summary, and the parameters as used.
    The report proves the guardrails: part is always the sandbox, and
    ``params_unchanged`` is True.
    """
    bars_df = load_sandbox_bars(loader, symbol)
    bars = _normalize_bars(bars_df)
    params_before = copy.deepcopy(params)
    entries, params_used = extract_entries(
        strategy, bars, params, symbol=symbol, allocated_equity=allocated_equity
    )
    isolation = entry_isolation(bars, entries, horizons=horizons,
                                cost_per_trade=cost_per_trade)
    mfe_mae_result = mfe_mae(bars, entries, holding_bars=holding_bars)
    recall = None
    if opportunity_fn is not None:
        opportunities = opportunity_fn(bars)
        recall = recall_report(opportunities, entries)
    distributions = None
    if distribution_fn is not None:
        raw = distribution_fn(bars, entries)
        if not isinstance(raw, dict):
            raise ExplorationError(
                "distribution_fn must return a dict, got %r" % type(raw)
            )
        distributions = {}
        for name, spec in raw.items():
            if not isinstance(spec, dict) or "values" not in spec:
                raise ExplorationError(
                    "distribution %r must be {\"values\": [...], "
                    "\"thresholds\": [...]}" % name
                )
            distributions[str(name)] = distribution_stats(
                spec["values"], spec.get("thresholds", ())
            )
    labels = None
    if labelled_trades is not None:
        labels = label_summary(labelled_trades)
    strategy_name = getattr(strategy, "__name__", str(strategy))
    return {
        "strategy": strategy_name,
        "symbol": symbol,
        "part": ALLOWED_PART,
        "timeframe_minutes": _timeframe_minutes(bars),
        "bars": len(bars),
        "bars_start": bars[0]["timestamp"].isoformat(),
        "bars_end": bars[-1]["timestamp"].isoformat(),
        "entries": entries,
        "entries_count": len(entries),
        "entry_isolation": {str(h): v for h, v in isolation.items()},
        "mfe_mae": mfe_mae_result,
        "recall": recall,
        "distributions": distributions,
        "label_summary": labels,
        "cost_per_trade": float(cost_per_trade),
        "holding_bars": int(holding_bars),
        "params": params_used,
        "params_unchanged": params_used == params_before and params == params_before,
    }


def write_report(report, path):
    """Write an exploration report to a JSON file. Returns the path."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")
    return path


def report_to_text(report):
    """One short human-readable summary of an exploration report."""
    lines = [
        "Exploration: %s on %s (%s part, %d bars, %.0f-minute bars)"
        % (report["strategy"], report["symbol"], report["part"],
           report["bars"], report["timeframe_minutes"] or 0),
        "Entries as specified: %d" % report["entries_count"],
        "Entry isolation (mean move after entry, gross / net):",
    ]
    for horizon, stats in sorted(report["entry_isolation"].items(),
                                 key=lambda kv: int(kv[0])):
        if stats["n"] == 0:
            lines.append("  %s bars: no entries with enough bars left" % horizon)
            continue
        lines.append(
            "  %s bars: n=%d, gross %s points (%s R), net %s points (%s R), "
            "win rate %.2f" % (
                horizon, stats["n"],
                _fmt(stats["mean_move_points_gross"]),
                _fmt(stats["mean_move_R_gross"]),
                _fmt(stats["mean_move_points_net"]),
                _fmt(stats["mean_move_R_net"]),
                stats["win_rate"],
            )
        )
    mm = report["mfe_mae"]
    if mm["n"]:
        lines.append(
            "MFE / MAE over %d bars: mean MFE %s points (%s R), mean MAE %s "
            "points (%s R)" % (
                report["holding_bars"], _fmt(mm["mean_mfe_points"]),
                _fmt(mm["mean_mfe_R"]), _fmt(mm["mean_mae_points"]),
                _fmt(mm["mean_mae_R"]),
            )
        )
    if report["recall"] is not None:
        rec = report["recall"]
        lines.append(
            "Recall: caught %d of %d opportunities (%.2f)"
            % (rec["caught"], rec["total_opportunities"],
               rec["recall"] if rec["recall"] is not None else 0.0)
        )
    if report["distributions"]:
        for name, stats in report["distributions"].items():
            lines.append(
                "Distribution %s: n=%d, median %s, p90 %s, max %s"
                % (name, stats["n"], _fmt(stats["median"]),
                   _fmt(stats["p90"]), _fmt(stats["max"]))
            )
    if report["label_summary"] is not None:
        lines.append(
            "Labelled trades: %s" % (report["label_summary"]["counts"],)
        )
    lines.append("Parameters unchanged: %s" % report["params_unchanged"])
    return "\n".join(lines)


def _fmt(value):
    """A number to 3 decimals, or 'n/a' for None."""
    if value is None:
        return "n/a"
    return "%.3f" % float(value)
