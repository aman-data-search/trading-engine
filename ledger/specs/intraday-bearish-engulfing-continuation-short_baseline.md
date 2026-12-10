<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-bearish-engulfing-continuation-short -->
<!-- family_id: after-a-short-up-move-a-large-down-bar-that-engu-0675125c -->
<!-- spec_version: baseline -->
<!-- content_sha256: c7fd4e2c66c9aaf57996260620b2ed6e9e52d5822c60d924c2db2bf4d27fa59c -->
<!-- DRAFT SPEC — Intraday Bearish Engulfing Continuation Short -->
<!-- strategy_id: intraday-bearish-engulfing-continuation-short -->
<!-- family: bearish-engulfing continuation (two-bar body-engulfing after an up-move) -->
<!-- spec_version: baseline (draft for Stage 1 intake) -->
# Strategy name
Intraday Bearish Engulfing Continuation Short

# Source
Steve Nison, Japanese Candlestick Charting Techniques (bearish engulfing pattern: a small up bar followed by a down bar whose real body fully covers the prior bar's body, signalling sellers taking control) and Thomas N. Bulkowski, Encyclopedia of Candlestick Charts (bearish engulfing statistics). Academic grounding: Lo, Mamaysky & Wang (2000), "Foundations of Technical Analysis", Journal of Finance 55(4), 1705–1765 — chart patterns carry some incremental information about short-horizon returns; Marshall, Young & Rose (2006) — unconditional candlestick patterns show no edge, so the pattern must be CONDITIONED on context (Caginalp & Laurent: reversal bars show edge only after a preceding trend). Honest framing: the pattern alone is weak; the test is whether it carries continuation when conditioned on a preceding up-move. Entry, exit and sizing below are Aman's own, per the IDEA RULE (never copy the source as it is); the sources give the mechanism only, no tradeable entry/exit/sizing. Free access only; nothing bought or signed in for.

# Hypothesis
1. On BTCUSD, after a short up-move, a bearish engulfing bar is followed by further downside over the next 12 bars net of 1 bp round-trip costs: mean net move > 0.
2. The continuation is stronger when the engulfing bar's body is large relative to the prior bar's body (the 1.5x body condition) than for a bare engulfing close with no size condition.

# Mechanism
After a short up-move, a large down bar that engulfs the prior up bar's body shows aggressive sellers overwhelming the buyers who pushed price up — the shift in control persists over the next bars (momentum continuation, short-only leg). The engulfing geometry is the observable footprint of the control shift: the sellers did not merely stall the up-move, they took price back through the whole range the buyers had just won, which traps the late buyers long at a loss and draws in momentum sellers. Momentum / slow information diffusion: the pattern is conditioned on a preceding up-move (per Caginalp & Laurent), so it fires only where there are buyers to trap. Family boundary: this is NOT consecutive down-bar streak (that needs consecutive closes down with no body-geometry condition and no preceding up-move context; this needs a two-bar engulfing geometry AFTER an up-move); NOT range-expansion bar continuation (that triggers on a single bar's range vs its recent median with a close-near-low condition; this triggers on a two-bar body-engulfing relation, with no range-vs-median test); NOT bear-flag breakdown (that needs a pole + flag consolidation; this needs no prior pattern); NOT double-top breakdown (that needs two peaks at a level). Source instrument vs target instrument: Nison and Bulkowski formulated and tested the pattern on US equities (daily bars); Lo, Mamaysky & Wang tested US equities (daily bars, 1962–1996). The target is BTCUSD on 5-minute bars. What differs: timeframe (daily bars in the sources versus 5-minute intraday bars here — the control shift is compressed from days to minutes); instrument (equities versus a crypto CFD — BTC moves on crypto-native flows, weekend trading and macro risk sentiment rather than equity earnings, but the buyer-to-seller control shift the body geometry records is the same); session (exchange hours versus a near-24h CFD session — the entry window is restricted to 07:00–22:00 UTC, when participation is present); microstructure (BTC CFDs have different tick structure and no single-stock jumps; the 5-minute body geometry is the footprint, not the tick-level order book); costs (1 bp round trip assumed here, versus equity commissions in the sources' eras). Why it should transfer: a two-bar body engulfing after an up-move is a market-structure fact about who won the bar, not an instrument-specific artefact, and the trapped-buyer unwind it implies exists in any market with momentum participants.

# Entry
Short only. 5-minute bars. Context: the net move over the 6 bars ending at bar t−1 is positive (close_{t−1} minus open_{t−6} > 0) — a preceding up-move, per the Caginalp & Laurent conditioning. Pattern: bar t−1 is an up bar (close > open); bar t is a down bar (close < open) whose body fully covers bar t−1's body (open_t >= close_{t−1} AND close_t <= open_{t−1}) AND whose body is >= 1.5x bar t−1's body. Entry on bar t's close; the fill is at the next minute bar's open (engine convention). Maximum 1 trade per UTC day; only during 07:00–22:00 UTC (entry_start_utc 420 to entry_end_utc 1320).

# Exits
Stop loss: entry + 1.0 x bar t's range (high minus low of the engulfing bar); R = stop loss minus entry close. Take profit: entry close minus 1.5 x R. Time exit: flat 24 bars after entry, or at 22:55 UTC, whichever comes first; any position still open at the next UTC day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. Exits are decided on 5-minute bar closes (engine convention); the stop loss and take profit are locked at entry and never move.

# Sizing
Risk 1.0% of equity per trade. Cash risk budget = equity x 0.01. Dollar risk per unit = R in points x point value (BTCUSD point value 1.0 from instruments.json). Position size = floor(cash risk budget / dollar risk per unit), at least 1 unit, floored to the lot step (0.01), capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and the noise-band strategy). Size moves inversely with R so dollar risk stays 1% of equity.

# Parameters
- context_bars: 6 (bars ending at bar t-1 whose net move must be positive)
- body_mult: 1.5 (engulfing bar body must be >= this x prior bar body)
- entry_start_utc: 420 (07:00 UTC, earliest entry minute)
- entry_end_utc: 1320 (22:00 UTC, latest entry minute)
- sl_range_mult: 1.0 (stop loss = entry + this x engulfing bar range)
- tp_mult: 1.5 (take profit = entry - this x R)
- time_exit_bars: 24 (time exit, bars after entry)
- time_exit_utc: 1375 (22:55 UTC, time exit cutoff, minutes from midnight UTC)
- risk_pct: 0.01 (1.0% equity risk per trade)
- bar_minutes: 5 (5-minute bars)
- max_trades_daily: 1 (one trade per UTC day)
- bars_per_day: 276 (modal 5-minute bars per UTC day on BTCUSD; XAUUSD 264, US100 255, USOIL 264 — the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong; day logic uses the UTC day id, and bars_per_day is recorded as the modal day length)
- point_val: 1.0 (BTCUSD contract size from instruments.json; overridden by the registry when a symbol is given)
- lot_step: 0.01 (from instruments.json)
- leverage: 1.0 (broker leverage is set to 10.0 by the config/drivers at run time)

# Instruments
Spec instrument: BTCUSD. Momentum class for Stage 4: BTCUSD, US100.cash, XAUUSD, USOIL.cash. Source instrument (paper): US equities, daily bars. Target instrument: BTCUSD, 5-minute bars. What differs is recorded in Mechanism. All thresholds are instrument-relative (body ratios, bar ranges, R), never absolute points of another instrument.

# Timeframes
Timeframe 5m. Session: near-24h UTC session; entries 07:00–22:00 UTC, time exit 22:55 UTC. History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (25/45/30, 1-day embargo). Engine clock note: the engine's JIT kernels normally run on ET minutes; this strategy runs on the UTC clock (the dispatcher passes minute_utc / day_utc to this strategy type, and generate_signal computes UTC minutes from the bar timestamp), because the spec's session and cutoffs are UTC.
