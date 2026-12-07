"""Trial Ledger — engine-side ledger for the 7-stage workflow.

Single source of truth for trial counting. The ledger is a JSON file in the
engine (default ``runs/orb30/state/trial_ledger.json``). There is no other
store: the old Trial Ledger Space was deleted 2026-12-03 by Aman's decision,
and the engine ledger file is the only record.

Rules enforced here (master plan, Section 3):
- A family is the same underlying mechanism ONLY (Section 3.1). Same market
  or overlapping data does not make a family; a different market does not
  make a new one. Family identity is derived from the mechanism text alone.
- Only trying a variation counts as a trial (Section 3.2). Registration
  adds 0 trials. A baseline validation run adds 0. A variation failing a
  stress test adds 0.
- One mechanism gets 3-5 trials only, not more (Section 3.3). This module
  refuses a 6th trial for a family.
- Holdout is used once per family, never again (Stage 7). This module
  refuses to mark a family holdout-used twice.
- Market / data reuse is recorded separately as a dataset-usage count
  (Section 3.2), not as family membership.

Ledger file format (``trial_ledger.json``):
    {
      "version": 1,
      "created": "2026-12-03",
      "families": {
        "<family_id>": {
          "mechanism": "<normalized mechanism text>",
          "trial_count": 0,
          "holdout_used": false,
          "dataset_usage": {"<dataset_key>": <count>},
          "trials": [{"variation": ..., "kind": ..., "date": ...}],
          "strategies": {
            "<strategy_id>": {
              "spec_version": "baseline",
              "spec_file": "<path>",
              "registered": "<date>",
              "stage_entries": [{"stage": 1, "date": ..., "note": ...}]
            }
          }
        }
      }
    }

Standard library only. No engine imports, so later stages can import this
module without pulling in the backtest code.
"""

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date

LEDGER_VERSION = 1
LEDGER_FILENAME = "trial_ledger.json"
MAX_TRIALS_PER_FAMILY = 5


def default_ledger_path():
    """Ledger file lives in runs/orb30/state/ (the run state folder)."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs", "orb30", "state", LEDGER_FILENAME)


def new_ledger():
    """An empty ledger. Starts fresh — count 0."""
    return {
        "version": LEDGER_VERSION,
        "created": date.today().isoformat(),
        "note": (
            "Engine-side Trial Ledger. Single source of truth. "
            "The old Trial Ledger Space was deleted 2026-12-03 by Aman's decision."
        ),
        "families": {},
    }


def load_ledger(path=None):
    """Load the ledger file, or return a fresh empty ledger if it does not exist."""
    path = path or default_ledger_path()
    if not os.path.exists(path):
        return new_ledger()
    with open(path, "r", encoding="utf-8") as f:
        ledger = json.load(f)
    if ledger.get("version") != LEDGER_VERSION:
        raise ValueError(
            "Unsupported ledger version %r (expected %d) in %s"
            % (ledger.get("version"), LEDGER_VERSION, path)
        )
    return ledger


def save_ledger(ledger, path=None):
    """Write the ledger atomically (temp file + replace), so a crash cannot corrupt it."""
    path = path or default_ledger_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(ledger, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp_path, path)
    return path


def normalize_mechanism(mechanism):
    """One canonical form of a mechanism text: lowercase, whitespace collapsed."""
    if not mechanism or not str(mechanism).strip():
        raise ValueError("Mechanism must be a non-empty string")
    return re.sub(r"\s+", " ", str(mechanism).strip().lower())


def family_id_for(mechanism):
    """Deterministic family id from the mechanism text alone.

    Same mechanism text -> same id. Different mechanism -> different id.
    Market, timeframe, and parameters are deliberately NOT part of the id:
    they are variants, not families (Section 3.1).
    """
    normalized = normalize_mechanism(mechanism)
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")[:48].strip("-")
    digest = hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:8]
    return "%s-%s" % (slug, digest) if slug else digest


def find_family(ledger, mechanism=None, family_id=None):
    """Return (family_id, family dict) or (None, None) if not found."""
    if family_id is not None:
        family = ledger["families"].get(family_id)
        return (family_id, family) if family is not None else (None, None)
    if mechanism is not None:
        fid = family_id_for(mechanism)
        family = ledger["families"].get(fid)
        return (fid, family) if family is not None else (None, None)
    raise ValueError("Pass mechanism or family_id")


def find_strategy(ledger, strategy_id):
    """Return (family_id, strategy dict) for a strategy, or (None, None)."""
    for fid, family in ledger["families"].items():
        strategy = family["strategies"].get(strategy_id)
        if strategy is not None:
            return fid, strategy
    return None, None


def register_strategy(ledger, strategy_id, mechanism, spec_file=None,
                      spec_version="baseline"):
    """Register a strategy. Registration adds 0 trials (Section 3.2).

    A second strategy with the same mechanism joins the same family.
    A different mechanism creates a new family. Re-registering the same
    strategy with the same mechanism is idempotent: the existing entry is
    returned, nothing is duplicated.
    """
    if not strategy_id or not str(strategy_id).strip():
        raise ValueError("strategy_id must be a non-empty string")
    mechanism = normalize_mechanism(mechanism)
    family_id = family_id_for(mechanism)

    existing_fid, existing = find_strategy(ledger, strategy_id)
    if existing is not None:
        if existing_fid != family_id:
            raise ValueError(
                "Strategy %r is already registered under a different mechanism "
                "(family %s); a changed mechanism is a new strategy, not a re-register"
                % (strategy_id, existing_fid)
            )
        return family_id, existing

    family = ledger["families"].get(family_id)
    if family is None:
        family = {
            "mechanism": mechanism,
            "trial_count": 0,
            "holdout_used": False,
            "dataset_usage": {},
            "trials": [],
            "strategies": {},
        }
        ledger["families"][family_id] = family

    strategy = {
        "spec_version": spec_version,
        "spec_file": spec_file,
        "registered": date.today().isoformat(),
        "stage_entries": [
            {
                "stage": 1,
                "date": date.today().isoformat(),
                "note": "Registered as baseline version; trial count 0.",
            }
        ],
    }
    family["strategies"][strategy_id] = strategy
    return family_id, strategy


def get_trial_count(ledger, mechanism=None, family_id=None, strategy_id=None):
    """Read the trial count for a family (by mechanism, family id, or strategy)."""
    if strategy_id is not None:
        family_id, _ = find_strategy(ledger, strategy_id)
        if family_id is None:
            raise ValueError("Strategy %r is not registered" % strategy_id)
    fid, family = find_family(ledger, mechanism=mechanism, family_id=family_id)
    if family is None:
        return 0
    return family["trial_count"]


def add_trial(ledger, strategy_id, variation, kind, reason=None):
    """Count one tuning attempt for the strategy's family (Section 3.2).

    ``kind`` must be one of the three variation types (Section 3.3):
    "parameter", "filter", or "entry". A run is not a trial — only call this
    when a variation is actually tried. Refuses a 6th trial for a family:
    one mechanism gets 3-5 trials only, not more.
    Returns the family's new trial count.
    """
    if kind not in ("parameter", "filter", "entry"):
        raise ValueError(
            "Variation kind must be 'parameter', 'filter', or 'entry', got %r" % kind
        )
    family_id, _ = find_strategy(ledger, strategy_id)
    if family_id is None:
        raise ValueError("Strategy %r is not registered" % strategy_id)
    family = ledger["families"][family_id]
    if family["trial_count"] >= MAX_TRIALS_PER_FAMILY:
        raise ValueError(
            "Family %s already used %d trials (max %d); one mechanism gets "
            "3-5 trials only, not more" % (family_id, family["trial_count"],
                                           MAX_TRIALS_PER_FAMILY)
        )
    family["trial_count"] += 1
    family["trials"].append({
        "strategy_id": strategy_id,
        "variation": variation,
        "kind": kind,
        "reason": reason,
        "date": date.today().isoformat(),
    })
    return family["trial_count"]


def record_dataset_use(ledger, strategy_id, dataset_key):
    """Record one use of a dataset (market / timeframe) for validation honesty.

    Dataset reuse is a separate count, not family membership and not a trial
    (Section 3.2). Returns the new usage count for that dataset key.
    """
    family_id, _ = find_strategy(ledger, strategy_id)
    if family_id is None:
        raise ValueError("Strategy %r is not registered" % strategy_id)
    usage = ledger["families"][family_id]["dataset_usage"]
    usage[dataset_key] = usage.get(dataset_key, 0) + 1
    return usage[dataset_key]


def mark_holdout_used(ledger, strategy_id):
    """Mark the strategy's family holdout as used. Refuses a second use."""
    family_id, _ = find_strategy(ledger, strategy_id)
    if family_id is None:
        raise ValueError("Strategy %r is not registered" % strategy_id)
    family = ledger["families"][family_id]
    if family["holdout_used"]:
        raise ValueError(
            "Holdout for family %s is already used; it can never be used again "
            "for this family" % family_id
        )
    family["holdout_used"] = True
    return True


def add_stage_entry(ledger, strategy_id, stage, note):
    """Append a stage entry to a strategy's audit trail."""
    _, strategy = find_strategy(ledger, strategy_id)
    if strategy is None:
        raise ValueError("Strategy %r is not registered" % strategy_id)
    strategy["stage_entries"].append({
        "stage": stage,
        "date": date.today().isoformat(),
        "note": note,
    })
    return strategy["stage_entries"]


def _build_parser():
    parser = argparse.ArgumentParser(description="Trial Ledger: register, count, trial, holdout.")
    parser.add_argument("--ledger", default=None, help="Ledger file (default: runs/orb30/state/trial_ledger.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("register", help="Register a strategy (0 trials)")
    p.add_argument("strategy_id")
    p.add_argument("mechanism")
    p.add_argument("--spec-file", default=None)
    p.add_argument("--spec-version", default="baseline")

    p = sub.add_parser("trial", help="Count one tuning attempt for a family")
    p.add_argument("strategy_id")
    p.add_argument("variation")
    p.add_argument("kind", choices=["parameter", "filter", "entry"])
    p.add_argument("--reason", default=None)

    p = sub.add_parser("count", help="Read a family's trial count")
    p.add_argument("strategy_id")

    p = sub.add_parser("holdout", help="Mark a family's holdout as used (once only)")
    p.add_argument("strategy_id")

    p = sub.add_parser("show", help="Print the whole ledger as JSON")
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    ledger = load_ledger(args.ledger)
    if args.command == "register":
        family_id, _ = register_strategy(
            ledger, args.strategy_id, args.mechanism,
            spec_file=args.spec_file, spec_version=args.spec_version)
        save_ledger(ledger, args.ledger)
        print("Registered %s in family %s; trial count 0" % (args.strategy_id, family_id))
    elif args.command == "trial":
        count = add_trial(ledger, args.strategy_id, args.variation, args.kind,
                          reason=args.reason)
        save_ledger(ledger, args.ledger)
        print("Trial counted for %s; family trial count now %d" % (args.strategy_id, count))
    elif args.command == "count":
        print(get_trial_count(ledger, strategy_id=args.strategy_id))
    elif args.command == "holdout":
        mark_holdout_used(ledger, args.strategy_id)
        save_ledger(ledger, args.ledger)
        print("Holdout marked used for %s" % args.strategy_id)
    elif args.command == "show":
        print(json.dumps(ledger, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
