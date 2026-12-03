"""variations.py — Stage 4 (Step 11): the frozen variation list.

Purpose (master plan, Section 4 Stage 4 and Section 3.3): once diagnosis
is done, write down 3-5 variations, based on what the diagnostics showed,
with a reason for each one — which diagnostic it answers, and what it is
expected to change — and freeze the list *before* any validation test.
No variation is added after seeing validation results.

A variation is ONLY one of three things (Section 3.3):
1. Parameter value change — tweaking one parameter or all parameters
   counts the same: it is one variation.
2. Filter added to an entry.
3. Changing / tweaking the entry itself.

Each variation is a SINGLE change from the baseline: one parameter, one
filter, or one entry tweak. A variation that changes two things at once
is not a variation — it is two variations, and it is refused here.

Limits enforced here (not just intended):
- 3-5 variations per mechanism, not more. A 6th variation is refused.
- The trial count from trial_ledger.py: no variation is generated if
  the mechanism's trial count is already at the max (5), and the total
  of trials already tried plus variations frozen can never exceed 5 —
  one mechanism gets 3-5 trials only.
- Every variation carries a reason. A variation with no reason is refused.
- A variation that is none of the three types is refused.

Recording the frozen list is NOT a trial. Trials are counted when a
variation is actually tried, in Stage 5 (validation.py calls
trial_ledger.add_trial). This module only records the list, and writes a
Stage 4 stage entry to the ledger — it never increments the trial count.

Standard library only, plus trial_ledger.py (same directory, stdlib-only).
This module never imports the backtest engine.
"""

import copy
from datetime import date

import trial_ledger

VARIATION_KINDS = ("parameter", "filter", "entry")
MIN_VARIATIONS = 3
MAX_VARIATIONS = 5


class VariationError(ValueError):
    """Raised when a variation breaks the Stage 4 rules."""


def _validate_change(kind, change):
    """One single change from the baseline, in the shape for its kind.

    - "parameter": {"parameter": <name>, "from": <old value>, "to": <new value>}
      — exactly these keys, and "from" must differ from "to". Tweaking one
      parameter or all parameters counts the same: one variation.
    - "filter": {"filter": <the single added condition, as text>}
      — exactly this key.
    - "entry": {"entry": <the single entry tweak, as text>}
      — exactly this key.
    Anything else is refused: a change that is not a dict, a dict with
    the wrong keys, or a parameter change with from == to.
    """
    if kind not in VARIATION_KINDS:
        raise VariationError(
            "variation kind must be one of %s, got %r"
            % (VARIATION_KINDS, kind)
        )
    if not isinstance(change, dict):
        raise VariationError(
            "change must be a dict describing one single change, got %r"
            % type(change)
        )
    if kind == "parameter":
        if sorted(change.keys()) != ["from", "parameter", "to"]:
            raise VariationError(
                "a parameter change must be exactly {\"parameter\": <name>, "
                "\"from\": <old>, \"to\": <new>}, got %r" % (change,)
            )
        if not isinstance(change["parameter"], str) or not change["parameter"].strip():
            raise VariationError(
                "a parameter change needs a non-empty parameter name, got %r"
                % (change["parameter"],)
            )
        if change["from"] == change["to"]:
            raise VariationError(
                "a parameter change must actually change the value "
                "(from %r to %r)" % (change["from"], change["to"])
            )
    elif kind == "filter":
        if sorted(change.keys()) != ["filter"]:
            raise VariationError(
                "a filter change must be exactly {\"filter\": <the single "
                "added condition>}, got %r" % (change,)
            )
        if not isinstance(change["filter"], str) or not change["filter"].strip():
            raise VariationError(
                "a filter change needs a non-empty condition, got %r"
                % (change["filter"],)
            )
    else:  # kind == "entry"
        if sorted(change.keys()) != ["entry"]:
            raise VariationError(
                "an entry change must be exactly {\"entry\": <the single "
                "entry tweak>}, got %r" % (change,)
            )
        if not isinstance(change["entry"], str) or not change["entry"].strip():
            raise VariationError(
                "an entry change needs a non-empty tweak, got %r"
                % (change["entry"],)
            )
    return copy.deepcopy(change)


def new_variation(kind, change, reason, baseline_strategy_id, mechanism):
    """One variation record, validated. A variation with no reason fails.

    The record carries the kind, the single change, the reason (which
    diagnostic it answers and what it is expected to change), and the
    baseline it varies, so a frozen list is self-describing.
    """
    if not isinstance(reason, str) or not reason.strip():
        raise VariationError(
            "a variation needs a non-empty reason (which diagnostic it "
            "answers); got %r" % (reason,)
        )
    if not baseline_strategy_id or not str(baseline_strategy_id).strip():
        raise VariationError("baseline_strategy_id must be a non-empty string")
    if not mechanism or not str(mechanism).strip():
        raise VariationError("mechanism must be a non-empty string")
    return {
        "kind": kind,
        "change": _validate_change(kind, change),
        "reason": reason.strip(),
        "baseline_strategy_id": str(baseline_strategy_id),
        "mechanism": trial_ledger.normalize_mechanism(mechanism),
        "created": date.today().isoformat(),
    }


class VariationList:
    """The frozen list of 3-5 variations for one mechanism.

    Build it with add(), then freeze() it. Once frozen, nothing can be
    added — the list that goes into validation is fixed. ``ledger`` is an
    optional loaded ledger dict (see trial_ledger.load_ledger); when it
    is given, the mechanism's trial count is enforced, so the total of
    trials already tried plus variations frozen can never exceed 5.
    """

    def __init__(self, mechanism, baseline_strategy_id, ledger=None):
        if not mechanism or not str(mechanism).strip():
            raise VariationError("mechanism must be a non-empty string")
        if not baseline_strategy_id or not str(baseline_strategy_id).strip():
            raise VariationError("baseline_strategy_id must be a non-empty string")
        self.mechanism = trial_ledger.normalize_mechanism(mechanism)
        self.baseline_strategy_id = str(baseline_strategy_id)
        self.ledger = ledger
        self._variations = []
        self._frozen = False

    def _trial_count(self):
        """Trials already tried for this mechanism, or 0 with no ledger."""
        if self.ledger is None:
            return 0
        return trial_ledger.get_trial_count(
            self.ledger, strategy_id=self.baseline_strategy_id
        )

    def add(self, kind, change, reason):
        """Add one variation. Refuses a 6th, a reason-less one, a wrong
        kind, a multi-change, and any addition once the mechanism's trial
        count is already at the max."""
        if self._frozen:
            raise VariationError(
                "variation list is frozen; no variation can be added after "
                "freezing (Section 3.3)"
            )
        if len(self._variations) >= MAX_VARIATIONS:
            raise VariationError(
                "cannot add a 6th variation for mechanism %r; one mechanism "
                "gets 3-5 variations only, not more" % self.mechanism
            )
        if self._trial_count() + len(self._variations) >= MAX_VARIATIONS:
            raise VariationError(
                "mechanism %r already used %d trials and has %d variations "
                "frozen; adding another would exceed the 5-trial max"
                % (self.mechanism, self._trial_count(), len(self._variations))
            )
        variation = new_variation(
            kind, change, reason, self.baseline_strategy_id, self.mechanism
        )
        self._variations.append(variation)
        return variation

    def freeze(self):
        """Freeze the list. Requires 3-5 variations, each with a reason
        (enforced by add()). Returns a deep copy of the frozen list."""
        if self._frozen:
            return copy.deepcopy(self._variations)
        if len(self._variations) < MIN_VARIATIONS:
            raise VariationError(
                "cannot freeze %d variation(s); a mechanism needs %d-%d, "
                "not fewer" % (len(self._variations), MIN_VARIATIONS, MAX_VARIATIONS)
            )
        if len(self._variations) > MAX_VARIATIONS:
            raise VariationError(
                "cannot freeze %d variations; a mechanism gets %d at most"
                % (len(self._variations), MAX_VARIATIONS)
            )
        self._frozen = True
        return copy.deepcopy(self._variations)

    @property
    def count(self):
        """Variations recorded so far."""
        return len(self._variations)

    @property
    def is_frozen(self):
        return self._frozen

    def to_list(self):
        """A deep copy of the variations recorded so far."""
        return copy.deepcopy(self._variations)


def generate_variations(baseline_spec, findings, mechanism,
                        baseline_strategy_id, ledger=None):
    """Build the frozen 3-5 variation list from diagnostic findings.

    ``baseline_spec`` is the frozen baseline spec (dict or spec text; it
    is recorded on the list for traceability, not edited). ``findings``
    is a list of 3-5 diagnostic findings, each a dict with kind (one of
    the three variation types), change (one single change), reason
    (which diagnostic it answers and what it is expected to change),
    and optionally diagnostic (the exploration result it answers).
    Fewer than 3 or more than 5 findings is refused — the list is 3-5,
    no more, no fewer. A mechanism whose trial count is already at the
    max gets no variation at all (enforced by VariationList.add).

    Returns the frozen list (a deep copy). Raises VariationError on any
    rule break; on failure nothing is recorded.
    """
    if not isinstance(findings, list):
        raise VariationError(
            "findings must be a list of 3-%d diagnostic findings, got %r"
            % (MAX_VARIATIONS, type(findings))
        )
    if len(findings) < MIN_VARIATIONS or len(findings) > MAX_VARIATIONS:
        raise VariationError(
            "need %d-%d findings to generate variations, got %d"
            % (MIN_VARIATIONS, MAX_VARIATIONS, len(findings))
        )
    variation_list = VariationList(mechanism, baseline_strategy_id, ledger=ledger)
    for j, finding in enumerate(findings):
        if not isinstance(finding, dict):
            raise VariationError("finding %d is not a dict: %r" % (j, finding))
        for key in ("kind", "change", "reason"):
            if key not in finding:
                raise VariationError(
                    "finding %d is missing %r: %r" % (j, key, finding)
                )
        variation_list.add(finding["kind"], finding["change"], finding["reason"])
    frozen = variation_list.freeze()
    for variation, finding in zip(frozen, findings):
        if finding.get("diagnostic"):
            variation["diagnostic"] = str(finding["diagnostic"])
    if isinstance(baseline_spec, dict):
        spec_name = baseline_spec.get("strategy_id") or baseline_spec.get("name")
    else:
        spec_name = str(baseline_spec)[:120]
    for variation in frozen:
        variation["baseline_spec"] = spec_name
    return frozen


def record_variation_list(ledger, strategy_id, variation_list, note=None):
    """Write the frozen list to the ledger as a Stage 4 stage entry.

    Recording the list is NOT a trial — the trial count is untouched.
    ``variation_list`` must be a frozen VariationList (or a frozen list
    of variation dicts from generate_variations). Returns the strategy's
    stage entries after appending.
    """
    if isinstance(variation_list, VariationList):
        if not variation_list.is_frozen:
            raise VariationError(
                "cannot record an unfrozen variation list; freeze it first"
            )
        variations = variation_list.to_list()
    elif isinstance(variation_list, list):
        variations = variation_list
        if not MIN_VARIATIONS <= len(variations) <= MAX_VARIATIONS:
            raise VariationError(
                "cannot record %d variations; a frozen list has %d-%d"
                % (len(variations), MIN_VARIATIONS, MAX_VARIATIONS)
            )
    else:
        raise VariationError(
            "variation_list must be a frozen VariationList or a frozen list, "
            "got %r" % type(variation_list)
        )
    text = note or (
        "Stage 4: froze %d variations (%s) for %s; trial count unchanged."
        % (len(variations),
           ", ".join(sorted(set(v["kind"] for v in variations))),
           strategy_id)
    )
    return trial_ledger.add_stage_entry(ledger, strategy_id, 4, text)
