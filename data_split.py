"""data_split.py — Stage 2: Data Split and Protection.

Splits the available history into three chronological parts, *before* any
test or tuning, and locks the last part so it cannot be peeked at:

- Sandbox — 25% (earliest) — exploration and diagnosis only.
- Validation — 45% (middle) — single backtests only, no tuning.
- Holdout — 30% (latest) — one final check only, at the very end.

Rules enforced here (master plan, Section 4 Stage 2):
- Chronological, never random. Sandbox is the earliest period, validation
  the middle, holdout the latest.
- Same dates across everything. One split, shared by all instruments.
- Split by calendar time, not by bar count.
- Boundaries are purged. Any trade or observation whose outcome window
  crosses a split boundary is removed, with a small gap (embargo) after
  each boundary.
- Holdout is locked in code, not just in intention. It cannot be read
  before it is unlocked, it can be unlocked only once, and after its one
  read it is marked used and can never be read again.

The lock state lives in the split manifest (``split_manifest.json`` by
default, next to this module). The manifest is the split's record: exact
start and end dates, instruments, bars per part, purge / embargo settings,
and the holdout state. The Trial Ledger gets a Stage 2 stage entry from
the workflow runner, not from this module — the split is per dataset, the
ledger is per family, and this module stays strategy-agnostic.

Standard library only.
"""

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta

MANIFEST_VERSION = 1
MANIFEST_FILENAME = "split_manifest.json"

SANDBOX_FRACTION = 0.25
VALIDATION_FRACTION = 0.45
HOLDOUT_FRACTION = 0.30

DEFAULT_EMBARGO_DAYS = 1
DEFAULT_MIN_BARS_PER_PART = 30

HOLDOUT_LOCKED = "locked"
HOLDOUT_UNLOCKED = "unlocked"
HOLDOUT_USED = "used"
HOLDOUT_STATES = (HOLDOUT_LOCKED, HOLDOUT_UNLOCKED, HOLDOUT_USED)

PARTS = ("sandbox", "validation", "holdout")


def default_manifest_path():
    """Manifest lives in runs/orb30/state/ (the run state folder)."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs", "orb30", "state", MANIFEST_FILENAME)


def _to_date(value):
    """Accept a date, a datetime, or an ISO 'YYYY-MM-DD' string; return a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    raise ValueError("Expected a date, datetime, or 'YYYY-MM-DD' string, got %r" % (value,))


def compute_split(start, end, sandbox_fraction=SANDBOX_FRACTION,
                  validation_fraction=VALIDATION_FRACTION,
                  holdout_fraction=HOLDOUT_FRACTION):
    """Chronological 25 / 45 / 30 split by calendar time.

    Returns {"sandbox": {"start": date, "end": date}, "validation": {...},
    "holdout": {...}} with whole-day, inclusive, contiguous parts: each
    part starts the day after the previous part ends.

    Boundaries are placed by fraction of the total timespan in days:
    sandbox ends at start + floor(25% of span), validation ends at
    start + floor(70% of span). For the plan's ORB example history
    2015-01-01 to 2026-06-30 this gives exactly sandbox 2015-01-01 to
    2017-11-15, validation 2017-11-16 to 2023-01-17, holdout 2023-01-18
    to 2026-06-30.
    """
    fractions = (sandbox_fraction, validation_fraction, holdout_fraction)
    if any(not isinstance(f, (int, float)) or f <= 0 for f in fractions):
        raise ValueError("Split fractions must be positive numbers, got %r" % (fractions,))
    if abs(sum(fractions) - 1.0) > 1e-9:
        raise ValueError("Split fractions must sum to 1.0, got %r" % (sum(fractions),))

    start = _to_date(start)
    end = _to_date(end)
    if start >= end:
        raise ValueError("History start %s must be before end %s" % (start, end))

    span_days = (end - start).days
    sandbox_end = start + timedelta(days=int(sandbox_fraction * span_days))
    validation_end = start + timedelta(
        days=int((sandbox_fraction + validation_fraction) * span_days))

    split = {
        "sandbox": {"start": start, "end": sandbox_end},
        "validation": {"start": sandbox_end + timedelta(days=1), "end": validation_end},
        "holdout": {"start": validation_end + timedelta(days=1), "end": end},
    }
    return split


def part_for_date(split, value):
    """Which part a date (or datetime) falls in, or None if outside the history."""
    day = _to_date(value)
    for part in PARTS:
        bounds = split[part]
        if bounds["start"] <= day <= bounds["end"]:
            return part
    return None


def _embargo_windows(split, embargo_days):
    """The embargo windows: the first ``embargo_days`` days of the part
    following each boundary (validation and holdout)."""
    windows = []
    for part in ("validation", "holdout"):
        start = split[part]["start"]
        windows.append((start, start + timedelta(days=embargo_days - 1)))
    return windows


def purge_boundary_crossers(trades, split, embargo_days=DEFAULT_EMBARGO_DAYS):
    """Remove trades whose outcome window crosses a split boundary, and
    trades entered inside the embargo gap after a boundary.

    ``trades`` is a list of dicts with "entry" and "exit" (dates, datetimes,
    or 'YYYY-MM-DD' strings). Returns (kept, purged) where each purged
    trade is the original dict plus a "purge_reason" key:

    - "crosses_boundary": entry and exit fall in different parts.
    - "entry_in_embargo": entry falls in the embargo window after a boundary.
    - "outside_history": entry or exit falls outside the split history.

    A trade fully inside one part, entered outside the embargo windows,
    is kept.
    """
    if embargo_days < 0:
        raise ValueError("embargo_days must be >= 0, got %r" % (embargo_days,))
    windows = _embargo_windows(split, embargo_days) if embargo_days else []
    kept, purged = [], []
    for trade in trades:
        entry = _to_date(trade["entry"])
        exit_ = _to_date(trade["exit"])
        entry_part = part_for_date(split, entry)
        exit_part = part_for_date(split, exit_)
        if entry_part is None or exit_part is None:
            purged.append(dict(trade, purge_reason="outside_history"))
        elif entry_part != exit_part:
            purged.append(dict(trade, purge_reason="crosses_boundary"))
        elif any(start <= entry <= end for start, end in windows):
            purged.append(dict(trade, purge_reason="entry_in_embargo"))
        else:
            kept.append(trade)
    return kept, purged


def check_sufficient_data(split, bars_per_part=None,
                          min_bars_per_part=DEFAULT_MIN_BARS_PER_PART):
    """Flag any part too thin to be meaningful for this strategy's timeframe.

    ``bars_per_part`` maps part name to bar count (or None if unknown).
    Returns a list of warning strings; empty means every part with a known
    count is sufficient (or no counts were supplied, so nothing was checked).
    The threshold is a caller-supplied heuristic — the plan does not pin a
    number — and is recorded in the manifest so the check is auditable.
    """
    warnings = []
    if not bars_per_part:
        return warnings
    for part in PARTS:
        count = bars_per_part.get(part)
        if count is None:
            continue
        if count < min_bars_per_part:
            warnings.append(
                "Part %r has only %d bars (minimum %d); too thin to be meaningful"
                % (part, count, min_bars_per_part)
            )
    return warnings


def _instruments_from_registry():
    """Instrument names from configs/instruments.json, if present."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "configs", "instruments.json")
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        registry = json.load(f)
    instruments = registry.get("instruments", registry)
    if isinstance(instruments, dict):
        return sorted(instruments.keys())
    return []


def write_manifest(split, path=None, instruments=None, embargo_days=DEFAULT_EMBARGO_DAYS,
                   bars_per_part=None, min_bars_per_part=DEFAULT_MIN_BARS_PER_PART):
    """Write the split manifest. The holdout starts locked.

    Manifest format:
        {"version": 1, "created": "YYYY-MM-DD",
         "history": {"start": ..., "end": ...},
         "fractions": {"sandbox": 0.25, "validation": 0.45, "holdout": 0.30},
         "embargo_days": 1, "min_bars_per_part": 30,
         "parts": {"sandbox": {"start": ..., "end": ..., "bars": ...}, ...},
         "instruments": [...], "warnings": [...],
         "holdout_state": "locked"}
    """
    path = path or default_manifest_path()
    if instruments is None:
        instruments = _instruments_from_registry()
    warnings = check_sufficient_data(split, bars_per_part, min_bars_per_part)
    manifest = {
        "version": MANIFEST_VERSION,
        "created": date.today().isoformat(),
        "history": {
            "start": split["sandbox"]["start"].isoformat(),
            "end": split["holdout"]["end"].isoformat(),
        },
        "fractions": {
            "sandbox": SANDBOX_FRACTION,
            "validation": VALIDATION_FRACTION,
            "holdout": HOLDOUT_FRACTION,
        },
        "embargo_days": embargo_days,
        "min_bars_per_part": min_bars_per_part,
        "parts": {
            part: {
                "start": split[part]["start"].isoformat(),
                "end": split[part]["end"].isoformat(),
                "bars": (bars_per_part or {}).get(part),
            }
            for part in PARTS
        },
        "instruments": sorted(instruments),
        "warnings": warnings,
        "holdout_state": HOLDOUT_LOCKED,
    }
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp_path, path)
    return manifest


def read_manifest(path=None):
    """Load and validate a split manifest."""
    path = path or default_manifest_path()
    if not os.path.exists(path):
        raise FileNotFoundError("No split manifest at %s — run the split first" % path)
    with open(path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    if manifest.get("version") != MANIFEST_VERSION:
        raise ValueError(
            "Unsupported manifest version %r (expected %d) in %s"
            % (manifest.get("version"), MANIFEST_VERSION, path)
        )
    if manifest.get("holdout_state") not in HOLDOUT_STATES:
        raise ValueError(
            "Invalid holdout_state %r in %s"
            % (manifest.get("holdout_state"), path)
        )
    return manifest


def split_from_manifest(manifest):
    """Rebuild the date-part split dict from a manifest."""
    split = {}
    for part in PARTS:
        bounds = manifest["parts"][part]
        split[part] = {
            "start": _to_date(bounds["start"]),
            "end": _to_date(bounds["end"]),
        }
    return split


def holdout_state(manifest):
    """The holdout lock state: 'locked', 'unlocked', or 'used'."""
    return manifest["holdout_state"]


def is_holdout_readable(manifest):
    """True only while the holdout is unlocked and not yet read once."""
    return manifest["holdout_state"] == HOLDOUT_UNLOCKED


def _save_manifest(manifest, path):
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp_path, path)
    return manifest


def unlock_holdout(manifest_path=None):
    """Unlock the holdout once. Refuses if it is already unlocked or used —
    it can never be unlocked twice."""
    path = manifest_path or default_manifest_path()
    manifest = read_manifest(path)
    state = manifest["holdout_state"]
    if state != HOLDOUT_LOCKED:
        raise ValueError(
            "Holdout cannot be unlocked: it is already %s; it can only be "
            "unlocked once" % state
        )
    manifest["holdout_state"] = HOLDOUT_UNLOCKED
    return _save_manifest(manifest, path)


def consume_holdout_read(manifest_path=None):
    """Mark the holdout as read after its one allowed read. Called by the
    data loader after a successful holdout read. Refuses unless the holdout
    is currently unlocked — after this it can never be read again."""
    path = manifest_path or default_manifest_path()
    manifest = read_manifest(path)
    state = manifest["holdout_state"]
    if state != HOLDOUT_UNLOCKED:
        raise ValueError(
            "Holdout read cannot be consumed: holdout is %s, not unlocked" % state
        )
    manifest["holdout_state"] = HOLDOUT_USED
    return _save_manifest(manifest, path)


def _build_parser():
    parser = argparse.ArgumentParser(description="Data Split and Protection: 25 / 45 / 30, holdout locked.")
    parser.add_argument("--manifest", default=None, help="Manifest file (default: runs/orb30/state/split_manifest.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("split", help="Compute the split and write the manifest (holdout locked)")
    p.add_argument("--start", required=True, help="History start, YYYY-MM-DD")
    p.add_argument("--end", required=True, help="History end, YYYY-MM-DD")
    p.add_argument("--instruments", nargs="*", default=None, help="Instruments the split covers (default: from instruments.json)")
    p.add_argument("--embargo-days", type=int, default=DEFAULT_EMBARGO_DAYS)

    sub.add_parser("unlock", help="Unlock the holdout once (refuses a second unlock)")
    sub.add_parser("show", help="Print the manifest as JSON")
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    if args.command == "split":
        split = compute_split(args.start, args.end)
        manifest = write_manifest(split, path=args.manifest,
                                  instruments=args.instruments,
                                  embargo_days=args.embargo_days)
        for part in PARTS:
            bounds = manifest["parts"][part]
            print("%-10s %s to %s" % (part, bounds["start"], bounds["end"]))
        print("Holdout locked. Manifest: %s" % (args.manifest or default_manifest_path()))
        if manifest["warnings"]:
            for warning in manifest["warnings"]:
                print("WARNING: %s" % warning)
    elif args.command == "unlock":
        manifest = unlock_holdout(args.manifest)
        print("Holdout unlocked once. It can now be read exactly once.")
    elif args.command == "show":
        print(json.dumps(read_manifest(args.manifest), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
