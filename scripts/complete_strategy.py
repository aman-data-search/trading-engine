"""Complete a strategy — archive it to the Master Ledger, then delete its run.

Run this once, when a strategy has finished all 6 stages (profitable or
losing). It moves the durable record out of runs/ and into the Master
Ledger, then deletes the bulky run folder.

What it does, in order:
1. Builds the compact entry from the per-run ledger and stage reports
   (key numbers only, no trade lists) via master_ledger.
2. Refuses if the mechanism is already in the Master Ledger (a mechanism
   is recorded once and never tested twice), and refuses if the run has
   no Stage 6 entry (the run is not complete yet).
3. Copies the frozen spec to ledger/specs/.
4. Adds the entry to ledger/master_trial_ledger.json and saves it.
5. Regenerates ledger/master_trial_ledger.csv from the JSON.
6. Verifies the archive (the entry is in the saved JSON, the CSV has
   its row, the spec copy exists) and ONLY THEN deletes runs/<strategy>/.
7. Prints what was archived and what was deleted.

What it does not do: it never edits the Master Ledger by hand, never
touches the holdout lock for another mechanism, and never deletes a run
that has not been archived first. If any step fails, runs/ is left alone.

Run from the repo root with the venv:
    python scripts/complete_strategy.py
Outputs: ledger/master_trial_ledger.json, ledger/master_trial_ledger.csv,
ledger/specs/<strategy_id>_baseline.md. runs/<strategy>/ is deleted.

================================================================================
EDIT FOR YOUR STRATEGY — change ONLY this section for a new strategy.
Everything below it reads these values; nothing strategy-specific is
hardcoded in the body.
================================================================================
- STRATEGY_ID: the strategy id registered at Stage 1, exactly as in the
  Trial Ledger.
- RUN_DIR: the per-run folder to archive and then delete (e.g.
  "runs/orb30").
- SPEC_SRC: the frozen spec file to copy into ledger/specs/ (e.g.
  "runs/orb30/specs/intraday-opening-range-imbalance-drift-orb-30_baseline.md").
- COMPLETED_DATE: the date the strategy completed, YYYY-MM-DD.
================================================================================
"""

import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root (this script lives in scripts/)

import master_ledger

# --------------------------------------------------------------------------
# EDIT FOR YOUR STRATEGY (see the instructions in the docstring above)
# --------------------------------------------------------------------------
STRATEGY_ID = "intraday-broken-level-retest-failure-short"
RUN_DIR = "runs/intraday-broken-level-retest-failure-short"
SPEC_SRC = "runs/intraday-broken-level-retest-failure-short/specs/intraday-broken-level-retest-failure-short_baseline.md"
COMPLETED_DATE = "2026-12-10"
# --------------------------------------------------------------------------


def main():
    run_dir = os.path.abspath(RUN_DIR)
    if not os.path.isdir(run_dir):
        raise SystemExit(
            "[COMPLETE] ABORT: run folder %r does not exist." % RUN_DIR)
    if not os.path.exists(SPEC_SRC):
        raise SystemExit(
            "[COMPLETE] ABORT: frozen spec %r does not exist." % SPEC_SRC)

    # 1. Build the compact entry from the per-run files.
    print("[COMPLETE] building the archive entry for %s ..." % STRATEGY_ID)
    entry = master_ledger.build_entry_from_run(
        run_dir, STRATEGY_ID, spec_src=SPEC_SRC)
    entry["completed"] = COMPLETED_DATE
    print("[COMPLETE] entry: family %s, status %s, died at stage %s, "
          "trials %s, holdout used %s"
          % (entry["family_id"], entry["status"],
             entry["died_at_stage"], entry["trial_count"],
             entry["holdout_used"]))

    # 2-3. Add it to the Master Ledger (refuses duplicates) and save.
    ledger = master_ledger.load_master_ledger()
    if master_ledger.is_mechanism_tested(ledger, entry["family_id"]):
        raise SystemExit(
            "[COMPLETE] ABORT: mechanism %r is already in the Master "
            "Ledger; it was already tested and is never tested twice."
            % entry["family_id"])
    master_ledger.add_mechanism(ledger, entry)
    if ledger.get("created") is None:
        ledger["created"] = COMPLETED_DATE
    master_path = master_ledger.save_master_ledger(ledger)
    print("[COMPLETE] saved %s" % master_path)

    # 4. Regenerate the CSV view from the JSON.
    csv_path = master_ledger.to_csv(ledger)
    print("[COMPLETE] regenerated %s" % csv_path)

    # 5. Verify the archive BEFORE deleting anything.
    saved = master_ledger.load_master_ledger()
    if not master_ledger.is_mechanism_tested(saved, entry["family_id"]):
        raise SystemExit(
            "[COMPLETE] ABORT: the entry is not in the saved Master Ledger; "
            "runs/ is left alone.")
    spec_dest = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "ledger", "specs",
        os.path.basename(SPEC_SRC))
    if not os.path.exists(spec_dest):
        raise SystemExit(
            "[COMPLETE] ABORT: the spec copy %r does not exist; runs/ is "
            "left alone." % spec_dest)
    with open(csv_path, "r", encoding="utf-8") as f:
        csv_text = f.read()
    if entry["family_id"] not in csv_text:
        raise SystemExit(
            "[COMPLETE] ABORT: the family is not in the CSV; runs/ is "
            "left alone.")
    print("[COMPLETE] archive verified: JSON entry, CSV row, and spec copy "
          "all present.")

    # 6. Delete the run folder — only now that the archive is verified.
    shutil.rmtree(run_dir)
    print("[COMPLETE] deleted %s" % RUN_DIR)
    print("[COMPLETE] done. %s is now recorded in the Master Ledger "
          "(%s) with a CSV view (%s). Commit all three plus the spec "
          "to git." % (STRATEGY_ID, master_path, csv_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
