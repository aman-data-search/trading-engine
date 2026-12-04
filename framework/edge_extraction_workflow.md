---
name: systematic-edge-extraction
description: Execute Stage 1 (Idea Generation) of the Systematic Edge Extraction Framework (SEEF) — take a trading idea from a source (or find one), extract its causal mechanism, formalize it into language-agnostic pseudocode, generate risk-ranked variants, and lock in a falsifiability/ablation plan before Stage 2 (Backtesting) ever runs. Use this whenever the user wants to extract a trading edge, process a research paper/video/article into a strategy, or develop a new systematic trading strategy from scratch. Trigger on phrases like "let's extract an edge," "process this paper/source," "find me a strategy idea," or "let's develop a new strategy."
---

# SEEF Execution Protocol (`skills.md`)

**Version:** Baseline v1.2
**Objective:** Systematically convert raw market observations or literature into testable, language-agnostic pseudocode and a strict, pre-registered falsifiability plan — or definitively kill the idea before it costs any backtesting time.

**Core discipline governing every phase below:** Stage 1 is design, not execution. You do not have an execution engine or historical data loaded yet, so nothing in this protocol runs an ablation test — it only *specifies* one, in writing, before Stage 2 begins. If split-sample dates and hurdle rates aren't locked in before the backtesting software opens, the goalposts will move to protect a curve-fit result. Lock them in here.

---

## Phase 1: Intake & Source Hunting

**Step 1.1 — Source Query**

Ask: *"Do you have a specific source (URL, paper, video, observation) to process, or are we hunting for a new anomaly today?"*

- **Path A (Source Provided):** ingest fully, proceed to Phase 2.
- **Path B (Hunting Required):** ask for **Instrument preference** and **Edge Classification leaning** (e.g., "FX mean-reversion," "no preference") — at most 2-3 quick questions, skip entirely if the user already named a topic.

**Step 1.2 — The Signal Extraction Hunt (Path B only)**

- Generate institutional/microstructure search keywords covering the SEEF sub-families relevant to the chosen edge class.
- Query Tier 1 sources: Quantpedia (start here — pre-aggregated, highest signal-to-time ratio), SSRN, NBER, Google Scholar, ResearchGate.
- **Triage filter:** discard papers with no structural causal mechanism, or that rely on since-changed regulatory/market-structure conditions.
- **Bounded search, not a fixed quota:** run a minimum of 3 distinct, reformulated queries across at least 2 different Tier 1 source types. Keep searching only while promising leads keep surfacing — stop once queries stop returning new relevant material, not at an arbitrary count. Some genuine microstructure effects have 3-5 quality papers total, not 20; forcing a fixed number either pads with weak sources or burns search budget this triage stage isn't supposed to cost.
- **Output:** a short Markdown list of surviving candidates (however many genuinely survive — typically 3-8), each with: Claimed Edge, Proposed Mechanism, Verdict (survives triage / doesn't), search keywords used, direct URL.
- Present the survivors to the user (max 4 at a time if presenting as a choice) — never auto-select one for them.

---

## Phase 2: Deep Extraction & Dissection

Once a source is locked, extract these six fields. Mark any field explicitly **MISSING** rather than leaving it blank or fudging it.

1. **Hypothesis (Causal Mechanism)** — 1-3 distinct, falsifiable *why*'s, stated or clearly implied. No mechanism, only a pattern → flag **NO-WHY**, don't auto-kill, attempt Phase 3 first. A NO-WHY idea that survives Phase 3 with no mechanism found is never promoted for live capital — at most kept for sizing-methodology research value.
2. **Observations** — secondary findings, asides, or conditional predictions the source itself makes. These are the highest-value seed for Phase 4's same-source variants — tag each one now.
3. **Parameter Values — always mechanism-derived, never merely "noted if convenient."** For every free parameter, derive a mechanism-implied range now using the A.4 method (what real-world periodic/structural process operates on this timescale, and what's the natural jitter around it?) — do this regardless of whether the source gives you a number. If the source states a value, log it alongside your independently derived band; agreement corroborates, disagreement is worth investigating, not ignoring. This step is mandatory for every parameter, not conditional on the source being generous with specifics.
4. **Exact Strategy Mechanics** — precise Signal Generation, Entry, Exit, and Position Sizing (kept separate, never merged). If the source leaves a threshold unspecified (common — e.g., an undefined delta/confirmation value): **this is not a gap-fill research trigger.** Log it as an open parameter to be resolved via the split-sample test in Phase 4.3, not something to hunt for in more sources.
5. **Meta Data** — asset class, instrument, timeframe/bar size, session hours, required history length, data-quality requirements (e.g., survivorship-bias-free). Usually explicit in source; if genuinely ambiguous, infer a default and flag it as an assumption.
6. **Market Regime Map — derived from the Hypothesis, never independently sourced.** Build directly from field 1 using the A.7 method: what regime makes the mechanism stronger, what regime makes it weaker/vanish, and what's the computable identification criteria for classifying current regime. This field is essentially always completable once a Hypothesis exists — it should almost never trigger Phase 3 on its own.

---

## Phase 3: Reverse-Engineering Protocol (Gap-Filling)

**Only triggers for genuinely blocking gaps** — in practice, almost always field 1 (Hypothesis, if truly absent) and occasionally field 5 (Metadata, if truly ambiguous). Fields 3 and 6 are derived, not sourced — route work there instead of here. Field 4's unspecified thresholds go to Phase 4.3, not here. Treat this phase as reserved for upgrading incomplete strategies (retail videos, forum posts, gut patterns) to a mechanism-backed status, or killing them.

**Step 3.1 — First-Principles Translation**

Convert retail terminology or an absent mechanism into institutional/microstructure search terms (e.g., "RSI < 20 bounce" → "mean-reversion" AND "dealer inventory unwind" AND "liquidity provision").

**Step 3.2 — Targeted Database Query**

State in one sentence exactly what's missing (e.g., "need: documented causal explanation for why this pattern would reverse"). Search 3+ distinct, reformulated queries targeting that specific gap — not the whole strategy — across at least 2 Tier 1 source types. Log every URL checked, found supportive or not.

**Step 3.3 — Validation, Synthesis, or Kill Gate**

- **Condition A (Upgrade):** supporting literature found → synthesize the aggregate Causal Mechanism, feed it into Phase 2's fields 3 and 6 (now properly derivable), merge into the strategy, continue to Phase 4.
- **Condition B (Kill Switch):** triggers if either (a) 3+ independent papers actively contradict the proposed logic, or (b) the reformulated-query pass across ≥2 Tier 1 source types (Step 3.2) returns zero supporting literature. This is the concrete cap — "exhaustive" means this specific bar was met, not an unverifiable claim of having searched everything. Terminate immediately, log: name, source, one-line kill reason. Do not proceed to pseudocode. Sunk research time is not a reason to lower the bar.

---

## Phase 4: Categorization, Formalization & Ablation Design

**Step 4.1 — Categorization**

Classify as **Mean-Reversion** or **Momentum**, and name the specific causal sub-family. This must follow directly from the Hypothesis — if you can't name the sub-family, go back to Phase 2/3.

**Step 4.2 — Pseudocode Generation**

Produce **`baseline_strategy.md`** using the strict A.5 template — Hypothesis, Predicts, Data Required, Signal Generation, Entry, Exit, Position Sizing, Parameters (mechanism-derived range + source value), Regime Map, Verdict. Entry/Exit/Sizing stay strictly separated.

Produce **`strategy_variants.md`** — every variant carries an explicit **Rank**, and ungrounded ideas are never blended in with grounded ones:

- **Rank: Low (same-source)** — from a Phase 2 field-2 Observation.
- **Rank: Low (independent-literature)** — from a *separate* documented finding (check the B.2 library first: day-of-week, turn-of-month, pre-holiday, pre-FOMC drift, triple witching, intraday momentum, volatility targeting; search fresh if the strategy's asset/timeframe suggests something not yet catalogued).
- **Rank: High (unvalidated)** — gut-feel or LLM-brainstormed ideas. Only include if the user explicitly wants them explored, and keep them clearly segregated at the bottom of the file, never mixed with the ranked-low entries above.

Each variant entry:
```
VARIANT: <name>
RANK: <Low (same-source) | Low (independent-literature) | High (unvalidated)>
SOURCE: <citation, or "N/A - unvalidated">
DELTA FROM BASELINE: <exactly what's added/removed/changed>
RATIONALE: <one sentence tying it back to a mechanism>
```

**Step 4.3 — Ablation & Falsifiability Plan (design only — nothing here executes)**

Produce **`ablation_plan.md`**. This document distinguishes two separate tools — don't conflate them:

```
ABLATION PLAN: <strategy-name>

1. OVERALL TRAIN/TEST PARTITION (for the strategy as a whole)
   - Specify exact independent date ranges, e.g.:
     In-Sample: <YYYY–YYYY>   Out-of-Sample: <YYYY–YYYY>
   - This is separate from item 2 below — it validates the STRATEGY,
     not any individual filter within it.

2. PER-FILTER SPLIT-SAMPLE TEST (for each variant in strategy_variants.md)
   - Baseline control: the naked mechanism, mechanism-derived parameter
     bands only, tested FIRST before any variant is layered on.
   - Falsifiability hurdle (explicit rule): "Any filter added to the
     baseline must improve key metrics across BOTH independent
     sub-samples. If it improves the aggregate but fails in one
     sub-sample, it is curve-fit noise and will be killed."

3. OPEN THRESHOLDS (from Phase 2 field 4)
   - List every entry/exit value the source left unspecified.
   - These get resolved HERE, via item 2's test — never via more
     research.

4. PARAMETER SENSITIVITY CHECK (from Phase 2 field 3)
   - For each mechanism-derived band: plot performance across the
     ENTIRE band, not just at one value. Smooth hump near the causal
     estimate = corroborating. Knife-edge spike, even inside the band,
     = still fitting noise.

5. REGIME VERIFICATION (from Phase 2 field 6)
   - Mandate: any underperforming stretch found in Stage 2 must first
     be classified against the Regime Map's identification criteria
     BEFORE it triggers a variant or parameter change. Matches a
     predicted underperformance regime → no action, mechanism working
     as designed. Doesn't match → genuine anomaly, worth investigating.

6. FALSIFIABILITY STATEMENT
   - One sentence: what result would prove this mechanism WRONG — not
     what would improve the backtest.

7. VARIANT COUNT
   - Total variants tried (baseline + every entry in strategy_variants.md): <N>
   - Required input to Deflated Sharpe Ratio / Probability of Backtest
     Overfitting corrections in Stage 2 — track now so it isn't lost.

VERDICT: [ ] Kill  [ ] Refine  [ ] Promote to Stage 2
```

---

## Phase 5: Verdict & Handoff

- **Killed** at any phase: log name, source, one-line kill reason. Stop.
- **Promoted**: present all three files together — `baseline_strategy.md`, `strategy_variants.md`, `ablation_plan.md`. This trio is the complete Stage 1 deliverable, handed to Stage 2 (Backtesting/Verification) with its falsifiability terms already locked in.

---

*This SKILL.md is the baseline execution protocol for SEEF Stage 1. Amend by appending, not silent overwrite, so we retain a visible history of how the workflow evolves.*
