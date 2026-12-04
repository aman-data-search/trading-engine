"""Stage 1 intake — parse and validate a strategy spec, propose its family,
freeze it as the baseline version, and write the Trial Ledger entry.

Registration adds 0 trials (plan Section 3.2). No data-availability check.
No success criteria. A spec that fails validation is not registered: no
ledger entry, no frozen copy.

Accepted input formats (both carry the same 10 canonical fields — see the
Step 2 verify, which proves the ORB spec fits the template field-for-field):
1. Template format — ``strategy_spec_template.md``: ``# `` headings
   Strategy name, Source, Hypothesis, Mechanism, Entry, Exits, Sizing,
   Parameters, Instruments, Timeframes.
2. ORB legacy format — ``ORB_baseline_strategy.md``: ``# STRATEGY:``,
   ``SOURCE:``, ``CATEGORY:``, ``HYPOTHESIS:``, ``PREDICTS:``,
   ``DATA REQUIRED:``, ``SIGNAL GENERATION:``, ``ENTRY:``, ``EXIT:``,
   ``POSITION SIZING:``, ``PARAMETERS:``, ``VERDICT:``. VERDICT is intake
   metadata, not a spec field, and is ignored.
   Mapping: name <- STRATEGY; source <- SOURCE; hypothesis <- PREDICTS;
   mechanism <- HYPOTHESIS + CATEGORY; entry <- SIGNAL GENERATION + ENTRY;
   exits <- EXIT; sizing <- POSITION SIZING; parameters <- PARAMETERS;
   instruments <- DATA REQUIRED (instruments); timeframes <- DATA REQUIRED
   (timeframe / history / session).

Canonical fields (the 10 the template defines):
    Strategy name, Source, Hypothesis, Mechanism, Entry, Exits, Sizing,
    Parameters, Instruments, Timeframes

Completeness: every canonical field present and non-empty.
Internal consistency (structural only):
- Entry states a direction (long / short / both).
- Exits name a stop loss and a take profit.
- Sizing states the risk.
- Parameters list at least one parameter.
- Timeframes state a session and a history.
- If Exits names a time exit, Parameters must name the time cutoff.

Family is proposed by mechanism only (plan Section 3.1) via
``trial_ledger.family_id_for``. The frozen spec is written to
``runs/orb30/specs/<strategy_id>_baseline.md`` with a header recording the strategy id,
family id, date, spec version ("baseline"), and the SHA-256 of the spec
content, so a later edit is detectable. The spec itself is never edited.

Usage:
    python stage1_intake.py <spec.md> [--ledger PATH] [--specs-dir DIR]
Exit 0 on success, 1 with the errors listed on failure.
"""

import argparse
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trial_ledger

CANONICAL_FIELDS = [
    "Strategy name", "Source", "Hypothesis", "Mechanism", "Entry",
    "Exits", "Sizing", "Parameters", "Instruments", "Timeframes",
]

# ORB legacy section -> canonical field(s).
ORB_MAPPING = {
    "STRATEGY": ["Strategy name"],
    "SOURCE": ["Source"],
    "PREDICTS": ["Hypothesis"],
    "HYPOTHESIS": ["Mechanism"],
    "CATEGORY": ["Mechanism"],
    "SIGNAL GENERATION": ["Entry"],
    "ENTRY": ["Entry"],
    "EXIT": ["Exits"],
    "POSITION SIZING": ["Sizing"],
    "PARAMETERS": ["Parameters"],
    "DATA REQUIRED": ["Instruments", "Timeframes"],
}
ORB_METADATA = {"VERDICT"}  # Intake metadata, not a spec field.


def _strip_comments(text):
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def _clean(text):
    return _strip_comments(text).strip()


def _slug(text):
    slug = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return slug or "strategy"


def parse_template_format(text):
    """Parse ``# <Field>`` headings into {field: body}."""
    fields = {}
    pattern = re.compile(r"^# (.+)$", re.M)
    matches = list(pattern.finditer(text))
    for i, m in enumerate(matches):
        name = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        fields[name] = text[start:end]
    return fields


def parse_orb_format(text):
    """Parse the ORB legacy format into the canonical fields."""
    sections = {}

    m = re.search(r"^# STRATEGY:\s*(.+)$", text, flags=re.M)
    if m:
        sections["STRATEGY"] = m.group(1)

    header_re = re.compile(r"^([A-Z][A-Z ]+):", re.M)
    matches = list(header_re.finditer(text))
    for i, m in enumerate(matches):
        name = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sections[name] = text[start:end]

    fields = {f: "" for f in CANONICAL_FIELDS}
    for section, targets in ORB_MAPPING.items():
        content = sections.get(section, "")
        for target in targets:
            if target in ("Instruments", "Timeframes") and section == "DATA REQUIRED":
                fields[target] = _data_required_part(content, target)
            else:
                fields[target] = (fields[target] + "\n" + content).strip()
    return fields


def _data_required_part(content, target):
    """Split DATA REQUIRED into its Instruments / Timeframes lines."""
    lines = [ln.strip() for ln in content.strip().splitlines() if ln.strip()]
    if target == "Instruments":
        wanted = [ln for ln in lines if ln.lstrip("- ").lower().startswith("instruments")]
    else:
        wanted = [ln for ln in lines if not ln.lstrip("- ").lower().startswith("instruments")]
    return "\n".join(wanted)


def parse_spec(text):
    """Detect the format and return the canonical fields dict.

    Raises ValueError if the file matches neither known format.
    """
    if re.search(r"^# Strategy name\s*$", text, flags=re.M):
        raw = parse_template_format(text)
        return {f: raw.get(f, "") for f in CANONICAL_FIELDS}
    if re.search(r"^# STRATEGY:", text, flags=re.M):
        return parse_orb_format(text)
    raise ValueError(
        "Unrecognised spec format: expected the template format "
        "(# Strategy name, # Hypothesis, ...) or the ORB format "
        "(# STRATEGY:, SOURCE:, ENTRY:, ...)"
    )


def validate_spec(fields):
    """Return a list of errors (empty = valid)."""
    errors = []
    for field in CANONICAL_FIELDS:
        if not _clean(fields.get(field, "")):
            errors.append("Missing or empty field: %s" % field)
    if errors:
        return errors  # Consistency checks need content; stop here.

    entry = _clean(fields["Entry"]).lower()
    if "long" not in entry and "short" not in entry:
        errors.append("Entry does not state a direction (long / short / both)")

    exits = _clean(fields["Exits"]).lower()
    if "stop" not in exits:
        errors.append("Exits do not name a stop loss")
    if "profit" not in exits:
        errors.append("Exits do not name a take profit")

    sizing = _clean(fields["Sizing"]).lower()
    if "risk" not in sizing:
        errors.append("Sizing does not state the risk per trade")

    params = _clean(fields["Parameters"])
    param_lines = [ln for ln in params.splitlines() if ln.strip()]
    if not param_lines:
        errors.append("Parameters list no parameter")

    timeframes = _clean(fields["Timeframes"])
    if "et" not in timeframes.lower() and "utc" not in timeframes.lower():
        errors.append("Timeframes do not state a session")
    if not re.search(r"\d{4}", timeframes):
        errors.append("Timeframes do not state a history range")

    if "time" in exits and "time" not in _clean(fields["Parameters"]).lower():
        errors.append("Exits name a time exit but Parameters name no time cutoff")
    return errors


def freeze_spec(spec_text, strategy_id, family_id, specs_dir):
    """Write the frozen baseline copy. Returns the frozen file path."""
    os.makedirs(specs_dir, exist_ok=True)
    digest = hashlib.sha256(spec_text.encode("utf-8")).hexdigest()
    header = (
        "<!-- FROZEN BASELINE SPEC — do not edit in place. -->\n"
        "<!-- strategy_id: %s -->\n"
        "<!-- family_id: %s -->\n"
        "<!-- spec_version: baseline -->\n"
        "<!-- content_sha256: %s -->\n"
        % (strategy_id, family_id, digest)
    )
    frozen_path = os.path.join(specs_dir, "%s_baseline.md" % strategy_id)
    with open(frozen_path, "w", encoding="utf-8") as f:
        f.write(header + spec_text)
    return frozen_path


def run_intake(spec_path, ledger_path=None, specs_dir=None):
    """Parse, validate, freeze, register. Returns a result dict.

    Raises ValueError with the validation errors on failure; nothing is
    registered and nothing is frozen in that case.
    """
    with open(spec_path, "r", encoding="utf-8") as f:
        spec_text = f.read()
    fields = parse_spec(spec_text)
    errors = validate_spec(fields)
    if errors:
        raise ValueError("Spec failed validation:\n- " + "\n- ".join(errors))

    strategy_id = _slug(fields["Strategy name"])
    mechanism = _clean(fields["Mechanism"])
    family_id = trial_ledger.family_id_for(mechanism)

    if specs_dir is None:
        specs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs", "orb30", "specs")
    frozen_path = freeze_spec(spec_text, strategy_id, family_id, specs_dir)

    ledger = trial_ledger.load_ledger(ledger_path)
    trial_ledger.register_strategy(
        ledger, strategy_id, mechanism,
        spec_file=os.path.basename(frozen_path), spec_version="baseline")
    trial_ledger.save_ledger(ledger, ledger_path)
    count = trial_ledger.get_trial_count(ledger, strategy_id=strategy_id)
    return {
        "strategy_id": strategy_id,
        "family_id": family_id,
        "mechanism": mechanism,
        "frozen_spec": frozen_path,
        "trial_count": count,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Stage 1 intake: validate a spec, freeze it as the baseline, register it.")
    parser.add_argument("spec", help="Spec .md file (template or ORB format)")
    parser.add_argument("--ledger", default=None,
                        help="Ledger file (default: runs/orb30/state/trial_ledger.json)")
    parser.add_argument("--specs-dir", default=None,
                        help="Directory for frozen specs (default: runs/orb30/specs/)")
    args = parser.parse_args(argv)
    try:
        result = run_intake(args.spec, ledger_path=args.ledger, specs_dir=args.specs_dir)
    except (ValueError, FileNotFoundError) as e:
        print("INTAKE FAILED: %s" % e, file=sys.stderr)
        return 1
    print("Registered %(strategy_id)s" % result)
    print("  family:   %(family_id)s" % result)
    print("  frozen:   %(frozen_spec)s" % result)
    print("  trials:   %(trial_count)d (registration adds 0)" % result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
