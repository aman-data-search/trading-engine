# Systematic Edge Extraction Framework (SEEF) — Baseline v1.0
Stage 1 of the Systematic Trading Pipeline: Idea Generation → Pseudocode

---

## PART A — CONCEPTUAL MODEL

### A.0 Definition of "edge" (working definition, not philosophy)

An edge is a **repeatable deviation from a random walk** that:
1. Has a **plausible causal mechanism** (not just an observed pattern)
2. Survives **realistic transaction costs**
3. Is **statistically distinguishable from noise** (not just curve-fit to history)
4. Persists **recently**, not just in a historical window that no longer reflects the market's current microstructure/regime

If any one of these four fails, it's not an edge — it's a decoration. This is the filter that governs everything below.

---

### A.1 The Pipeline

```
SOURCE  →  HYPOTHESIS  →  CATEGORIZE  →  FORMALIZE (pseudocode)  →  ABLATION PLAN  →  VERDICT
```

- **Source**: where the raw idea comes from (see A.2)
- **Hypothesis**: state the causal mechanism in one sentence before touching data
- **Categorize**: mean-reversion or momentum (or a hybrid/seasonal variant), and which sub-family (see A.3)
- **Formalize**: pseudocode with entry / exit / sizing as three *separate* components (see A.5)
- **Ablation plan**: how you will later prove any added rule is real, not noise (see A.6) — you design this now, execute it in Stage 2 (Backtesting)
- **Verdict**: Kill / Refine / Promote to Stage 2

Every idea gets logged even if killed at any stage. A killed idea with a documented reason is worth more than an unfiled one — it stops you from re-researching the same dead end in six months.

---

### A.2 Idea Sourcing (Chan Ch.2, Table 2.1 + practical additions from the videos)

| Tier | Source type | Examples |
|---|---|---|
| 1 | Academic / free research | SSRN, NBER, Quantpedia (aggregator — start here), Google Scholar, ResearchGate, business school working papers |
| 2 | Institutional research (public) | NY Fed papers, central bank research |
| 3 | Retail-strategy reverse-engineering | YouTube/forum strategies **treated as raw material, never trusted at face value** — the value is in re-deriving *why* they might work and testing whether the claimed edge is real or curve-fit |
| 4 | Blogs / podcasts / Twitter | Flirting with Models, Quantocracy, epchan.blogspot.com |
| 5 | Your own market observation | Anomalies you notice directly in data (e.g., "why does return X cluster at time Y") |

**Tactical rule:** Tier 3 sources (retail strategies) are the *most common* input but require the most skepticism — per Video 2, a strategy can be 100% mechanical, back-test cleanly, and still be worthless without a mechanism. Treat every retail strategy as: "here is a pattern someone found — my job is to find the mechanism or kill it," never "here is an edge I can copy."

---

### A.3 Categorization — every edge is one of two things

**Mean-reversion**
- Requires (or benefits from) stationarity/cointegration — testable via Augmented Dickey-Fuller / Engle-Granger cointegration test
- Causal families: overreaction correction, dealer/market-maker inventory unwind (Video 1), forced rebalancing, statistical arbitrage between cointegrated pairs
- Exit logic: fixed holding period from **half-life** (Ornstein-Uhlenbeck: `halflife = -ln(2)/θ`, θ from regressing Δspread on lagged spread), or target price (the mean), never an arbitrary stop-loss (a stop-loss on a reversal thesis exits at the worst possible time)

**Momentum**
- Causal families: slow information diffusion, incremental large-order execution, herding, overnight risk premium/dealer positioning (Video 1), persistent roll returns, seasonal/calendar effects
- Exit logic: fixed holding period (the mechanism's average "lifetime"), or exit on a reversed entry signal (the momentum thesis breaking = your stop-loss for free, no extra parameter)

**Tactical rule:** if you can't put your idea into one of these two buckets and name *which* causal family, you don't understand it well enough to pseudocode yet. Go back to hypothesis.

---

### A.4 Causal Parameter Derivation — anchoring parameter ranges to mechanism, not to the optimizer

**Yes, this works, and you're already using it without naming it** — the half-life formula in A.3 (`halflife = -ln(2)/θ`) *is* causal parameter derivation applied to one specific parameter (mean-reversion holding period). The general version: **every free parameter in your pseudocode should first get a mechanism-derived candidate range before it ever touches an optimizer.** This is the single strongest lever against data-snooping, stronger than any post-hoc statistical safeguard, because it shrinks the search space *before* you look at performance data at all.

**The method, generalized:**

For each parameter, ask: *"What real-world periodic or structural process operates on a timescale (or magnitude) that would produce this effect — and what is the natural jitter around that timescale?"* Then derive a band, not a point.

**A working library of mechanism-implied timescales/anchors** (starting point — extend per-strategy):

| Real-world process | Approx. trading-day period | Where it shows up |
|---|---|---|
| Monthly cycle (inventory, payrolls, options expiry) | ~21 | short lookbacks, monthly momentum/reversal |
| NFP / monthly macro data | ~21 (1st Friday) | event-anchored strategies |
| FOMC cycle | ~33–40 (6–8 weeks) | macro-regime filters |
| Quarterly earnings cycle | ~60–65 | PEAD-style momentum, quarterly SMA |
| Quarterly index reconstitution / institutional rebalancing | ~63 | forced-flow mean-reversion |
| Options expiry (monthly) | ~21, with weekly opex sub-cycles | gamma-driven reversal/pinning |
| Annual cycle (tax-loss harvesting, Russell reconstitution) | ~252 | seasonal strategies (Ch.7) |
| Futures roll/contract cycle | contract-specific (quarterly for many financials) | roll-yield/carry strategies |
| Overnight/session structure | intraday, not day-count | overnight drift (Video 1) |

**Your SMA example, done properly:** SMA(20) anchored to "one trading month" isn't just a round number — it's testable against the *actual* mechanism: if the causal story is monthly institutional rebalancing or inventory cycles, the derived band isn't "exactly 20," it's something like **18–23** (allowing for month-length variation, weekends/holidays). SMA(60) anchored to quarterly earnings similarly derives to roughly **58–65**, not a bare 60. You then optimize *only within that band*, never across an arbitrary 5-to-200 grid.

**Two failure modes to guard against, even here:**
1. **False precision** — don't treat the derived number as exact. Real-world cycles have jitter (earnings dates vary by company, FOMC gaps aren't perfectly regular). The output of this step is a *narrow, defensible band*, not a single magic number.
2. **Convergent vs. coincidental anchors** — if two *independent* causal stories both point near the same value (e.g., quarterly earnings AND quarterly rebalancing both suggest ~60), that's a stronger signal than one mechanism alone. If you're stretching to make a mechanism fit a number you already like, that's the opposite — reject it.

**This does not replace ablation (A.6), it precedes it.** After deriving the band, still: (a) run the split-sample test on any parameter you keep, and (b) plot performance across the *entire* derived band, not just at the single value — a smooth, hump-shaped response curve peaking near your causal estimate is strong corroborating evidence; a knife-edge spike even within a theory-justified band is a red flag that you're still fitting noise, just within a smaller haystack.

**Practical consequence for the pseudocode template's PARAMETERS field:** every parameter entry should now include a `mechanism-derived range` alongside the `value/range to test` — if you can't state a mechanism-derived range for a parameter, that parameter is a bigger overfitting risk than one that has one, and should be flagged accordingly.

---

### A.5 Formalize — Pseudocode Standard (this is the deliverable of Stage 1)

Every idea that survives categorization gets converted into this exact structure — non-negotiable, because Stage 2 (Verification/Backtesting) consumes this format directly:

```
STRATEGY: <name>
SOURCE: <paper/video/observation + link>
CATEGORY: <mean-reversion | momentum> / <causal family>
HYPOTHESIS: <one sentence — the mechanism, stated as a falsifiable claim>
PREDICTS: <what specific, falsifiable pattern the mechanism implies —
           e.g. "effect concentrates at time X" or "effect stronger
           conditional on Y" — this is what you test in ablation>

DATA REQUIRED:
  - instrument(s), bar size, history length, any survivorship-bias-free
    requirement

SIGNAL GENERATION:
  - <the raw computation: range, z-score, indicator, filter condition>

ENTRY:
  - condition: <precise, no ambiguity>
  - direction: long/short/both

EXIT:
  - type: <fixed holding period | target price/half-life | stop |
           reversed entry signal>
  - value: <derived from mechanism, not arbitrary>

POSITION SIZING:
  - method: <fixed unit | volatility-targeted (fixed $ risk per trade) |
             other>
  - NOTE: sizing is a separate research axis from entry/exit — do not
    skip it; it is frequently the highest-ROI lever (Video 2, Video 3)

PARAMETERS (count and list every free parameter):
  - <param>: mechanism-derived range = <band from A.4, e.g. "18-23">
             optimization range tested = <should stay within the band
             above unless you can justify why>
             (if no mechanism-derived range exists for this parameter,
             flag it — higher overfitting risk)

ABLATION / FALSIFIABILITY PLAN (design now, run in Stage 2):
  - split-sample test: does every added filter/condition improve BOTH
    halves of the data independently? If it only helps one half → cut it
  - regime robustness: performance in most recent N years vs. full history
  - what would prove this mechanism WRONG (not just "what improves the
    backtest")

VERDICT: [ ] Kill  [ ] Refine  [ ] Promote to Stage 2
KILL REASON (if applicable): <one line, for the log>
```

---

### A.6 Ablation Discipline (the single most-skipped step)

Per Video 3's delta-filter test: any time you add a rule/filter/parameter to a base strategy, you do not know if it's real until you've shown it improves performance in **at least two independent sub-samples** (e.g., first half vs. second half of your data), not just the aggregate. An improvement that shows up only in the aggregate but not in both halves is very likely curve-fit, not edge. This applies to every threshold, filter, and condition you're tempted to add — including ones from the original source paper.

This step is *designed* in Stage 1 (you decide what the split-sample test will check) and *executed* in Stage 2 — but if you don't design it now, you won't think to run it later, and you'll ship an overfit strategy.

---

### A.7 Market Regime Mapping (understanding, not screening)

This is deliberately **not** a filter or a go/no-go gate — every idea gets a regime map regardless of what it says, unlike the earlier gates. Its purpose is diagnostic: **know in advance which market conditions your strategy's mechanism predicts it should outperform in, and which it should underperform in — so that at Stage 2, a bad quarter can be checked against that prediction before you touch the code.**

**Why this matters, concretely:** without a regime map, every underperforming stretch in a backtest looks like a flaw demanding a fix — a new filter, a re-optimized parameter, an added indicator. That reflex is exactly how overfitting enters (Part B.1's high-risk methods get invoked to "solve" a problem that may not be a problem at all). Video 1's overnight-drift strategy had a genuinely bad 2024 in a low-volatility melt-up — that's not a bug to patch, it's the mechanism (dealer inventory unwind) correctly predicting weakness in a regime where dealers never built much inventory to unwind. Video 3's ORB strategy performed very differently in 2021–23 versus 2024–26 — a regime map, done at idea time, would have flagged this as an expected characteristic rather than something discovered as a surprise during evaluation.

**The method — derive the regime map from the HYPOTHESIS field, not separately from it:**

For any strategy, ask: *given the stated causal mechanism, what background market condition makes that mechanism stronger, and what condition makes it weak or absent?* This is not a new research step — it's making explicit what the mechanism (A.5's HYPOTHESIS) already implies, the same way A.4 makes a parameter's range explicit from the same mechanism.

**A working taxonomy of regime dimensions** (a strategy may be sensitive to one or several of these — not all will apply):

| Regime dimension | Typical characterization | How to identify it |
|---|---|---|
| Volatility regime | High vol vs. low vol | Realized volatility percentile (trailing 20/60-day), VIX level/percentile |
| Trend regime | Trending vs. mean-reverting/choppy | ADX, Hurst exponent, autocorrelation sign of returns |
| Macro/business cycle | Expansion vs. recession/contraction | NBER recession dating (lagged, so not usable live — use as historical label only), ISM PMI, yield curve slope |
| Risk sentiment | Risk-on vs. risk-off | Credit spreads (e.g., HY-IG spread), VIX level, safe-haven flows |
| Rate regime | Rising vs. falling, high vs. low absolute level | Fed funds trajectory, real yield level |
| Correlation/dispersion regime | Broad correlated moves vs. idiosyncratic dispersion | Cross-sectional return dispersion, average pairwise correlation |
| Liquidity regime | Normal vs. stressed | Bid-ask spreads, funding spreads (e.g., TED-spread-style measures) |

**Template addition — every promoted idea (A.5) gets this appended:**

```
REGIME MAP:
  - EXPECTED OUTPERFORMANCE: <regime characteristic(s)> because <link back
    to HYPOTHESIS — why does the mechanism get stronger here>
  - EXPECTED UNDERPERFORMANCE: <regime characteristic(s)> because <link
    back to HYPOTHESIS — why does the mechanism weaken or vanish here>
  - IDENTIFICATION CRITERIA: <specific, computable indicator(s) and
    threshold/percentile used to classify current regime>
  - HISTORICAL LABELED PERIODS (fill in during Stage 2 once backtested):
    <e.g., "2024 = low-vol melt-up = underperformance regime, as predicted">
```

**How this is used in Stage 2, concretely:** when a backtest shows a weak stretch, the first diagnostic question is *not* "what do I add or change" — it's "classify this stretch using the IDENTIFICATION CRITERIA above; does it match an already-predicted underperformance regime?"
- **If yes** — the strategy did what its own mechanism predicted. No action needed. This is confirmation the mechanism understanding is correct, not a defect.
- **If no** — the strategy underperformed in a regime the mechanism *didn't* predict weakness in. This is a genuine anomaly, and *now* you have a specific, falsifiable reason to investigate a variant (Part B) — not a vague "the equity curve looks bad" impulse, but a concrete mismatch between predicted and actual behavior.

This turns regime awareness into the same kind of falsifiable, mechanism-anchored discipline as the rest of the framework, rather than a post-hoc narrative applied after the fact to explain away any result.

---

## PART B — VARIANT GENERATION: SOURCING STRATEGY MODIFICATIONS

Once a baseline strategy is coded and backtested, the next decision is what variants to try before you touch the optimizer. Not all variant-generation methods carry the same overfitting risk — this section ranks them, then supplies a library of Tier 1-documented general timing/calendar regularities as grounded material for the low-risk end.

### B.1 Variant Generation Methods, Ranked by Overfitting Risk

| Rank | Method | Why |
|---|---|---|
| Highest risk | LLM-suggested modifications ("here's my strategy, how do I improve it?") | The suggestion has no accountability to a specific, checkable mechanism — it's pattern-matched to what "sounds like" a good trading idea, and you have no way to trace *why* it should work before you've already tested it against your own data (which is itself a data-snooping act if you iterate this way repeatedly) |
| High risk | Gut-feel / experience-based ("maybe this filter helps") | Same problem as above minus the illusion of authority — you're generating a hypothesis and testing it on the same data in the same sitting, which is the textbook data-snooping loop Chan warns about (A.0, A.6) |
| Low risk | **Same-source derivation** — modifications suggested by the *original* paper/observation's own mechanism (Video 1's red-day filter came from the NY Fed paper's own second prediction, not a guess) | The variant is a *deduction* from a mechanism you already hypothesized and stated before looking at performance — it's testing a falsifiable prediction of your existing hypothesis, not inventing a new one to chase a number |
| Low risk | **Independent-literature derivation** — a *different*, separately-documented paper/finding applied as a filter or condition (Video 3's ORB strategy was itself grounded in the intraday-momentum paper, independent of Fabio's original write-up) | The variant carries its own separate causal mechanism and its own separate body of evidence — if it works, you have two independent reasons it should, which is a form of corroboration, not fitting |

**The operating rule:** before adding any variant, you should be able to answer "which of these four methods produced this idea, and if it's the top two, what specific falsifiable prediction am I testing, not just what number am I chasing." A variant with no traceable source is functionally the same as an extra unconstrained parameter (A.4) — same overfitting cost, just hidden in the structure of the code rather than in a number.

### B.2 Library of Documented Cross-Strategy Timing/Calendar Regularities

These are Tier 1-sourced, general market regularities — not tied to any one strategy's mechanism — that can serve as a principled *additional filter or condition* on top of a strategy you've already built, the same role the red-day filter played for the overnight drift strategy. Each one has its own independent causal literature, so applying one is a Rank-3 (independent-literature) move, not a guess.

| Effect | Direction / finding | Key source(s) | Caveat |
|---|---|---|---|
| **Day-of-week / Monday effect** | Monday returns historically lower than other weekdays | Cross (1973); French (1980, *JFE*); Gibbons & Hess (1981) | Multiple studies find this has weakened/reversed since the 1990s as it became well-known — treat as a candidate to *test for decay*, not assume |
| **Turn-of-the-month / week-of-month effect** | Returns concentrated in the first few days of the month and the last day of the prior month; first week of month significantly positive, other weeks statistically indistinguishable from zero | Ariel (1987); Lakonishok & Smidt (1988); Sharma & Narayan (2014) | Attributed to institutional portfolio rebalancing/window dressing — a real mechanism, but check recency per A.0 |
| **January effect** | Higher returns in January, historically linked to tax-loss-selling reversal | Rozeff & Kinney (1976); Keim (1983) | Well-documented but widely known — likely partially arbitraged; check whether it persists in your specific instrument/recent years |
| **Pre-holiday effect** | Market return on the final trading day before a holiday has been found to run **more than 10x the average daily return**; documented across many countries | Ariel (1990); see Quantpedia's "Pre-Holiday Effect" writeup for a current aggregated summary | Lower liquidity on these days — factor into transaction cost/slippage assumptions, not just the raw return |
| **Pre-FOMC announcement drift** | Large excess U.S. equity returns in the 24 hours before scheduled FOMC announcements; at one point accounted for over 80% of the annual U.S. equity premium | Lucca & Moench (2015, *Journal of Finance*; NY Fed Staff Report 512) | **Important explicit example for A.0's recency gate**: follow-up research found this drift largely disappeared after 2015, especially for FOMC meetings with press conferences — a textbook case of a real, published, mechanism-backed effect decaying with awareness/competition. Test this explicitly before relying on it. |
| **Triple witching / options expiration effects** | Third Friday of Mar/Jun/Sep/Dec (quarterly index/options/futures expiration) shows elevated volume, and historically some downward price pressure/volatility clustering around the event | Stoll & Whaley (1987) on expiration-day effects; ongoing quarterly documentation | Effect size has been shrinking as expirations have become staggered (weekly options now common) — another recency check candidate |
| **Intraday (first-half-hour → last-half-hour) momentum** | First half-hour return (from prior close) predicts the last half-hour return; effect is *stronger* on high-volatility days, high-volume days, recession days, and macro-news-release days | Gao, Han, Li & Zhou (2018, *Journal of Financial Economics*) — this is the paper underlying Video 3's Fabio strategy | The paper's own conditioning variables (volatility, volume, recession, news days) are themselves candidate filters — i.e., this single paper supplies multiple independent, literature-backed variant ideas, not just one |
| **Volatility targeting / volatility-managed sizing** | Scaling exposure inversely to trailing realized variance (`w_t = c / σ²_{t-1}`) raises Sharpe ratio and specifically cuts drawdown depth, because volatility is far more persistent/forecastable than returns and shocks to it aren't offset by proportional return shocks | Moreira & Muir (2017, *Journal of Finance*; NBER WP 22208) across market/value/momentum/carry/betting-against-beta factors; Barroso & Santa-Clara (2015, *JFE*) applied specifically to momentum, nearly doubling Sharpe and "virtually eliminating" crashes; Harvey, Hoyle, Korgaonkar, Rattray, Sargaison & Van Hemert (2018) confirms the drawdown-reduction effect specifically | Operates on the **sizing axis**, not the timing/entry axis like the rest of this table — it doesn't change *when* you trade, only *how much*, which is exactly why it stacks on top of almost any other filter in this library without conflicting with it; empirically demonstrated in your own sources too (Video 2's gold strategy, Video 3's ORB strategy both roughly doubled+ their return/drawdown ratio from this alone) |

**How this integrates with the framework:**
- Any filter pulled from this library still goes through the full A.5 pseudocode template and the A.6 Ablation Discipline split-sample test — being literature-backed lowers the *prior* risk of overfitting, it doesn't exempt the variant from verification.
- The Pre-FOMC example is worth internalizing as the standing caution for this entire section: **a real, published, peer-reviewed, mechanism-backed effect can still decay to nothing.** "It's in the literature" answers the *causal mechanism* requirement (A.0), it does not answer the *recency* requirement (A.0/A.3) — those are two separate gates and this library only helps you clear the first one.
- This library is a starting point, not exhaustive — extend it as you encounter more documented regularities in your own Tier 1 sourcing (A.2).

---

*This document is the baseline. Amendments/extensions get appended below in future sessions, not silently overwritten — so we keep a visible history of how the framework evolves.*
