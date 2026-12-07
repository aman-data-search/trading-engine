"""Master Trial Ledger — the long-term record of every mechanism tested.

The per-run ledger (runs/<strategy>/state/trial_ledger.json) lives inside
runs/, which is gitignored and deleted when a strategy completes. That
ledger is the source of truth DURING a run, but it does not survive the
run. This module is the record AFTER a run: one small file, tracked in
git, that remembers every mechanism ever tested, forever.

What it stores, one entry per mechanism (family):
- The mechanism text and family ID, the strategy ID, and the instruments.
- Which stage it died or passed at, and the outcome of every stage run.
- The key numbers only (expectancy, profit factor, trades, recall,
  holdout result) — NOT the trade lists. The stage reports embed the
  full trade lists and are hundreds of KB; this record is a few KB.
- The trial count used, and whether the holdout is spent for this
  mechanism.
- The date it completed, and the path to the frozen spec (saved in
  ledger/specs/).

What it does NOT store: the labelled trade logs, the stage reports, the
split manifest, or the per-run ledger. Those are bulky run artifacts.
They are deleted with runs/<strategy>/ when the strategy completes.

Two rules this file enforces:
1. A mechanism is recorded once. Adding a family ID that is already in
   the master ledger is refused — a mechanism is never tested twice.
2. The holdout is spent per mechanism, not per category. A different
   mechanism (even another intraday momentum mechanism) is a different
   family and gets its own fresh holdout. The holdout_used flag here is
   what a future Stage 1 / Stage 7 checks, even after runs/ is gone.

Files:
- ledger/master_trial_ledger.json — the source of truth (this module
  reads and writes it). Tracked in git. Small (a few KB per mechanism).
- ledger/master_trial_ledger.csv — a flat view, one row per mechanism,
  generated FROM the JSON by to_csv(). Open it in Excel or Sheets to
  scan everything at a glance. Never edit it by hand; regenerate it.
- ledger/specs/<strategy_id>_baseline.md — the frozen spec for each
  completed mechanism. Tracked in git.

How a strategy completes (see scripts/complete_strategy.py):
1. Build its entry from the per-run ledger and stage reports.
2. Add the entry to the master ledger and save it.
3. Copy the frozen spec to ledger/specs/.
4. Regenerate the CSV view.
5. Delete runs/<strategy>/.
6. Commit the master ledger, the CSV, and the spec to git.

Size: about 8 KB per mechanism (entry + spec). 100 mechanisms is
under 1 MB, and it lives in git forever.
"""

import copy
import csv
import json
import os
import shutil

DEFAULT_MASTER_LEDGER_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ledger",
    "master_trial_ledger.json")
DEFAULT_CSV_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ledger",
    "master_trial_ledger.csv")
DEFAULT_SPECS_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ledger", "specs")

# CSV columns, one row per mechanism. Flat summary only — the JSON holds
# the full nested record (every stage, every number).
CSV_COLUMNS = [
    "family_id",
    "mechanism",
    "strategy_id",
    "instruments",
    "status",
    "died_at_stage",
    "stage4_outcome",
    "validation_trades",
    "validation_expectancy",
    "validation_profit_factor",
    "validation_recall",
    "stage6_outcome",
    "stage6_monte_carlo_p_value",
    "holdout_trades",
    "holdout_expectancy",
    "holdout_profit_factor",
    "holdout_recall",
    "holdout_comparison",
    "trial_count",
    "holdout_used",
    "completed",
    "spec_file",
]


def empty_ledger():
    """A new, empty master ledger."""
    return {"created": None, "version": 1, "families": {}}


def load_master_ledger(path=None):
    """Load the master ledger, or an empty one if it does not exist yet."""
    path = path or DEFAULT_MASTER_LEDGER_PATH
    if not os.path.exists(path):
        return empty_ledger()
    with open(path, "r", encoding="utf-8") as f:
        ledger = json.load(f)
    if "families" not in ledger:
        ledger["families"] = {}
    return ledger


def save_master_ledger(ledger, path=None):
    """Save the master ledger, creating the parent directory if needed."""
    path = path or DEFAULT_MASTER_LEDGER_PATH
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(ledger, f, indent=2, sort_keys=True)
        f.write("\n")
    return path


def is_mechanism_tested(ledger, family_id):
    """True if this mechanism (family) is already in the master ledger."""
    return family_id in ledger.get("families", {})


def holdout_used(ledger, family_id):
    """True if the holdout is spent for this mechanism. False if untested."""
    family = ledger.get("families", {}).get(family_id)
    if family is None:
        return False
    return bool(family.get("holdout_used", False))


def add_mechanism(ledger, entry):
    """Add one completed mechanism. Refuses a family ID already recorded.

    ``entry`` must carry at least: family_id, mechanism, strategy_id,
    status, trial_count, holdout_used, completed. Returns the family ID.
    Raises ValueError if the mechanism is already in the ledger — a
    mechanism is recorded once and never tested twice.
    """
    family_id = entry.get("family_id")
    if not family_id:
        raise ValueError("entry must carry a family_id")
    if is_mechanism_tested(ledger, family_id):
        raise ValueError(
            "mechanism %r is already in the master ledger; it was already "
            "tested and is never tested twice" % family_id)
    ledger.setdefault("families", {})[family_id] = copy.deepcopy(entry)
    return family_id


def _csv_row(family_id, entry):
    """One flat CSV row for a mechanism entry. Numbers only, no trade lists."""
    stages = entry.get("stages", {})
    s4 = stages.get("4", {}) or stages.get(4, {})
    s5 = stages.get("5", {}) or stages.get(5, {})
    s6 = stages.get("6", {}) or stages.get(6, {})
    s7 = stages.get("7", {}) or stages.get(7, {})

    def num(d, key):
        value = d.get(key)
        if value is None:
            return ""
        if isinstance(value, float):
            return "%.2f" % value
        return value

    return {
        "family_id": family_id,
        "mechanism": entry.get("mechanism", ""),
        "strategy_id": entry.get("strategy_id", ""),
        "instruments": "; ".join(entry.get("instruments", [])),
        "status": entry.get("status", ""),
        "died_at_stage": entry.get("died_at_stage", ""),
        "stage4_outcome": s4.get("outcome", ""),
        "validation_trades": num(s5, "n_trades"),
        "validation_expectancy": num(s5, "expectancy"),
        "validation_profit_factor": num(s5, "profit_factor"),
        "validation_recall": num(s5, "recall"),
        "stage6_outcome": s6.get("outcome", ""),
        "stage6_monte_carlo_p_value": num(s6, "monte_carlo_p_value"),
        "holdout_trades": num(s7, "n_trades"),
        "holdout_expectancy": num(s7, "expectancy"),
        "holdout_profit_factor": num(s7, "profit_factor"),
        "holdout_recall": num(s7, "recall"),
        "holdout_comparison": s7.get("comparison", ""),
        "trial_count": entry.get("trial_count", ""),
        "holdout_used": entry.get("holdout_used", ""),
        "completed": entry.get("completed", ""),
        "spec_file": entry.get("spec_file", ""),
    }


def to_csv(ledger, csv_path=None):
    """Regenerate the CSV view from the JSON. The JSON is the source of
    truth; the CSV is derived and never edited by hand."""
    csv_path = csv_path or DEFAULT_CSV_PATH
    directory = os.path.dirname(os.path.abspath(csv_path))
    os.makedirs(directory, exist_ok=True)
    families = ledger.get("families", {})
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for family_id in sorted(families):
            writer.writerow(_csv_row(family_id, families[family_id]))
    return csv_path


def build_entry_from_run(run_dir, strategy_id, spec_src=None):
    """Build a master-ledger entry from a completed per-run directory.

    Reads runs/<strategy>/state/trial_ledger.json and the stage reports
    (stage4, stage5, stage6, stage7 JSON) and returns the compact entry
    (key numbers only, no trade lists). ``spec_src`` is the frozen spec
    file to copy into ledger/specs/; when given, the entry's spec_file
    points at the copy. Raises ValueError if the mechanism is not
    complete (no Stage 7 entry means the run is not finished).
    """
    run_dir = os.path.abspath(run_dir)
    state_dir = os.path.join(run_dir, "state")
    with open(os.path.join(state_dir, "trial_ledger.json"),
              "r", encoding="utf-8") as f:
        run_ledger = json.load(f)

    family_id = None
    strategy = None
    for fid, fam in run_ledger.get("families", {}).items():
        if strategy_id in fam.get("strategies", {}):
            family_id = fid
            strategy = fam["strategies"][strategy_id]
            family = fam
            break
    if family_id is None:
        raise ValueError(
            "strategy %r is not in %s" % (strategy_id, state_dir))

    stage_entries = {e.get("stage"): e for e in
                     strategy.get("stage_entries", [])}
    if 7 not in stage_entries:
        raise ValueError(
            "strategy %r has no Stage 7 entry; the run is not complete, "
            "so it cannot be archived yet" % strategy_id)

    def _load_stage(stage_dir, pattern):
        """Load the first JSON report matching pattern in a stage folder."""
        folder = os.path.join(run_dir, stage_dir)
        if not os.path.isdir(folder):
            return None
        for name in sorted(os.listdir(folder)):
            if name.endswith(".json") and pattern in name:
                with open(os.path.join(folder, name),
                          "r", encoding="utf-8") as f:
                    return json.load(f)
        return None

    s4 = _load_stage("stage4", "exploration_report")
    s5 = _load_stage("stage5", "validation_report")
    s6 = _load_stage("stage6", "stress_report")
    s7 = _load_stage("stage7", "holdout_report")

    # Stage 5 numbers come from the baseline result in the validation report.
    s5_base = (s5 or {}).get("baseline", {}) if s5 else {}
    s5_recall = (s5_base.get("recall") or {}).get("recall")
    # Stage 7 numbers come from the holdout result.
    s7_result = (s7 or {}).get("result", {}) if s7 else {}
    s7_recall = (s7_result.get("recall") or {}).get("recall")
    s7_comparison = ((s7 or {}).get("comparison") or {}).get("summary", "")
    # Stage 6 Monte Carlo p-value comes from Module 3.
    s6_mc = (s6 or {}).get("monte_carlo", {}) if s6 else {}
    s6_m3 = s6_mc.get("module3_permutation", {}) if s6_mc else {}
    # Stage 4 outcome: killed if there is a Stage 4 kill entry, else passed.
    s4_note = (stage_entries.get(4) or {}).get("note", "")
    s4_outcome = "killed" if "KILLED" in s4_note else (
        "passed" if 4 in stage_entries else "")

    # Overall status: the FIRST stage where the mechanism was determined
    # dead. A kill at Stage 4 means the mechanism died there, even if a
    # walkthrough carried it through Stages 5-7 afterwards (those are
    # machinery tests, not a live candidate). A mechanism that passes
    # Stage 4 but fails Stage 5 died at 5, and so on.
    s5_failed = (s5_base.get("expectancy") is not None
                 and s5_base.get("expectancy") <= 0)
    s6_failed = ((s6 or {}).get("overall_verdict") or "").lower() == "fail"
    s7_collapsed = bool(s7) and not (
        (s7.get("comparison") or {}).get("held_up", False))
    if s4_outcome == "killed":
        status = "killed"
        died_at_stage = 4
    elif s5_failed:
        status = "failed"
        died_at_stage = 5
    elif s6_failed:
        status = "failed"
        died_at_stage = 6
    elif s7_collapsed:
        status = "failed"
        died_at_stage = 7
    else:
        status = "passed"
        died_at_stage = None

    entry = {
        "family_id": family_id,
        "mechanism": family.get("mechanism", ""),
        "strategy_id": strategy_id,
        "instruments": [],
        "status": status,
        "died_at_stage": died_at_stage,
        "stages": {
            "1": {"outcome": "registered",
                  "note": (stage_entries.get(1) or {}).get("note", "")},
            "4": {"outcome": s4_outcome,
                  "note": s4_note},
            "5": {"outcome": ("failed" if s5_base.get("expectancy") is not None
                              and s5_base.get("expectancy") <= 0 else "passed"),
                  "n_trades": s5_base.get("n_trades"),
                  "expectancy": s5_base.get("expectancy"),
                  "profit_factor": s5_base.get("profit_factor"),
                  "total_pnl": s5_base.get("total_pnl"),
                  "recall": s5_recall,
                  "note": (stage_entries.get(5) or {}).get("note", "")},
            "6": {"outcome": ((s6 or {}).get("overall_verdict") or "").lower()
                  or ("failed" if 6 in stage_entries else ""),
                  "monte_carlo_p_value": s6_m3.get("p_value"),
                  "note": (stage_entries.get(6) or {}).get("note", "")},
            "7": {"outcome": ("collapsed" if s7 and not
                              (s7.get("comparison") or {}).get("held_up", False)
                              else "held_up" if s7 else ""),
                  "n_trades": s7_result.get("n_trades"),
                  "expectancy": s7_result.get("expectancy"),
                  "profit_factor": s7_result.get("profit_factor"),
                  "total_pnl": s7_result.get("total_pnl"),
                  "recall": s7_recall,
                  "comparison": s7_comparison,
                  "note": (stage_entries.get(7) or {}).get("note", "")},
        },
        "trial_count": None,
        "holdout_used": bool(family.get("holdout_used", False)),
        "completed": None,
        "spec_file": "",
    }

    # Trial count and instruments from the run ledger / manifest.
    try:
        from trial_ledger import get_trial_count as _get_trials
        entry["trial_count"] = _get_trials(
            run_ledger, strategy_id=strategy_id)
    except Exception:
        entry["trial_count"] = None
    manifest_path = os.path.join(state_dir, "split_manifest.json")
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        entry["instruments"] = sorted(manifest.get("instruments", []))

    # Copy the frozen spec into ledger/specs/ when a source is given.
    if spec_src and os.path.exists(spec_src):
        os.makedirs(DEFAULT_SPECS_DIR, exist_ok=True)
        dest = os.path.join(
            DEFAULT_SPECS_DIR, os.path.basename(spec_src))
        shutil.copyfile(spec_src, dest)
        entry["spec_file"] = os.path.relpath(
            dest, os.path.dirname(os.path.abspath(__file__)))
    return entry
