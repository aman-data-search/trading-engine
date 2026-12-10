<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-range-expansion-bar-continuation-short -->
<!-- family_id: contraction-expansion-volatility-expansion-momen-b5118a37 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 55da53972997c23adf2a124e01d804dc93cbdc7dc4a2c8d311bb33efe7f22696 -->
# Strategy name
Intraday Range Expansion Bar Continuation Short

# Source
Toby Crabel (1990), Day Trading with Short Term Price Patterns and Opening Range Breakout — the contraction–expansion principle: stretches of small ranges give way to stretches of big ranges; a wide bar after contraction marks the start of a larger directional move. Also Holmberg, Lönnbark & Lundström (2013), Finance Research Letters 10, 27–33 (opening-range / contraction–expansion effects on crude oil futures — crude is the paper's own instrument class). Free access only; nothing bought or signed in to. Entry, exit and sizing below are Aman's own, per the IDEA RULE (never copy a source as-is); the sources give the mechanism only, no tradeable entry/exit/sizing.

# Hypothesis
1. On USOIL.cash, a 5-minute bar whose range is at least 2.0x the median range of the prior 20 five-minute bars and whose close sits in the bottom 25% of its range is followed on average by further downside over the next 12 bars (60 minutes), net of 1 bp round-trip costs: mean net move > 0.
2. The expansion strength matters, not just the direction: expansion bars with a range multiple of 3.0x or more continue better over 12 bars than expansion bars in the 2.0–3.0x band.

# Mechanism
Contraction–expansion / volatility-expansion momentum. Ranges cluster: quiet stretches of small bars are followed by stretches of big bars, because volatility regimes persist. A single bar that is much wider than its recent bars AND closes near its low is not a one-bar event — it is the first bar of the new, wider regime, and it shows sellers in control (the close near the low means sellers held price down into the close rather than buyers stepping back in). The expansion is the start of a larger directional move, so the next bars continue down (momentum): late sellers chase, early shorts add, and the wider regime gives the move room to run. Short-only leg. Family boundary: this is NOT NR7 volatility expansion (that triggers on contraction — the narrowest range of 7 bars — then waits for an expansion out of the contraction; this triggers directly on the wide bar itself, with no contraction precondition and no narrowest-range condition); NOT consecutive down-bar streak (that needs consecutive closes down over several bars; this is a single-bar range/close geometry, one bar only); NOT bear-flag breakdown (that needs an impulsive pole plus a flag consolidation; this needs no prior pattern at all); NOT stop-loss cascade breakdown (no level breach is involved — the trigger is a bar's own range and close position, not a break through a prior low). Source instrument vs target instrument: Crabel tested US equities / futures price patterns on intraday bars; Holmberg, Lönnbark & Lundström tested crude oil futures (CL). The target is USOIL.cash (WTI crude CFD) on 5-minute bars. What differs: session (the sources describe US-session futures patterns; the CFD trades near-24h, so entries are restricted to 07:00–16:00 UTC to avoid thin overnight hours); costs (1 bp round trip assumed here, versus futures commissions/spreads in the sources); microstructure (a CFD tracks the WTI futures price with its own spread and no order-book depth; the 5-minute range structure is the footprint, not the tick-level order book). Why it should transfer: the mechanism is volatility-regime persistence, not instrument — crude is a momentum-prone commodity whose intraday ranges cluster strongly, and the paper's own instrument class is crude oil futures, the direct proxy for USOIL.cash (WTI only, not Brent).

# Entry
Short only. 5-minute bars, UTC clock. Expansion bar = a 5-minute bar whose range (high − low) is at least 2.0x the median range of the prior 20 five-minute bars AND whose close sits in the bottom 25% of its range ((close − low) / range ≤ 0.25). Entry on the expansion bar's close: the signal is evaluated on the bar's close and the fill is at the next minute bar's open (engine convention). Entries only during 07:00–16:00 UTC (entry_start_utc 420 to entry_end_utc 960). Maximum 1 trade per UTC day, no re-entry after an exit.

# Exits
Stop loss: entry close + 1.0 x the expansion bar's range; R = stop loss minus entry close (R = the expansion bar's range). Take profit: entry close minus 1.5 x R. Time exit: flat 24 bars (2 hours) after entry, or at 22:00 UTC, whichever comes first; any position still open at the next UTC day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. Exits are decided on 5-minute bar closes (engine convention); the stop loss and take profit are locked at entry and never move.

# Sizing
Risk 1.0% of equity per trade. Cash risk budget = equity x 0.01. Dollar risk per unit = R in points x point value (USOIL.cash point value 100.0 from instruments.json). Position size = floor(cash risk budget / dollar risk per unit), at least 1 unit, floored to the lot step (0.01), capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and the noise-band strategy). Size moves inversely with R so dollar risk stays 1% of equity. Note: USOIL dollar figures are 1/100th of real-contract dollars (registry point value 100 vs broker $1/pt/unit settlement) — profit factor, R and recall are unaffected.

# Parameters
- expansion_mult: 2.0 (expansion bar range must be at least this x the median range of the prior 20 five-minute bars)
- close_frac: 0.25 (expansion bar close must sit in the bottom this fraction of its range)
- lookback_bars: 20 (median-range lookback, five-minute bars)
- require_prev_down: 0 (0 = no extra condition; 1 = the bar before the expansion bar must also have closed down — an entry-iteration flag, off in the baseline)
- entry_start_utc: 420 (07:00 UTC, entry window start, minutes from midnight UTC)
- entry_end_utc: 960 (16:00 UTC, entry window end)
- sl_range_mult: 1.0 (stop loss = entry close + this x the expansion bar's range)
- tp_mult: 1.5 (take profit = entry close - this x R)
- time_exit_bars: 24 (time exit, bars after entry)
- time_exit_utc: 1320 (22:00 UTC, time exit cutoff, minutes from midnight UTC)
- risk_pct: 0.01 (1.0% equity risk per trade)
- bar_minutes: 5 (5-minute bars)
- max_trades_daily: 1 (one trade per UTC day)
- bars_per_day: 264 (modal 5-minute bars per UTC day on USOIL.cash; BTCUSD 276, XAUUSD 264, US100.cash 255 — the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong; day logic uses the UTC day id, and bars_per_day is recorded as the modal day length)
- point_val: 100.0 (USOIL.cash contract size from instruments.json; overridden by the registry when a symbol is given)
- lot_step: 0.01 (from instruments.json)
- leverage: 1.0 (broker leverage is set to 10.0 by the config/drivers at run time)

# Instruments
Spec instrument: USOIL.cash. Momentum class for Stage 4: BTCUSD, US100.cash, XAUUSD, USOIL.cash. Source instrument (papers): US equities/futures intraday bars (Crabel); crude oil futures CL (Holmberg, Lönnbark & Lundström 2013). Target instrument: USOIL.cash (WTI crude CFD), 5-minute bars. What differs is recorded in Mechanism. All thresholds are instrument-relative (multiples of the median range, fractions of the bar's own range, R), never absolute points of another instrument.

# Timeframes
Timeframe 5m. Session: entries 07:00–16:00 UTC only; positions flat by 22:00 UTC. History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (25/45/30, 1-day embargo). Engine clock note: the engine's JIT kernels normally run on ET minutes; this strategy runs on UTC minutes (the dispatcher passes minute_utc/day_utc to this strategy type, and generate_signal computes UTC minutes from the bar timestamp), because the spec's entry window and cutoff are UTC.
