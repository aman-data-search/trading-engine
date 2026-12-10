<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-asian-range-breakdown-short -->
<!-- family_id: the-overnight-asian-session-is-low-participation-b580b93d -->
<!-- spec_version: baseline -->
<!-- content_sha256: eefcbed0adb221ad9f9d13fc28d5f303a647784c07a8c1bda67c30aefaf0ffeb -->
# Strategy name
Intraday Asian Range Breakdown Short

# Source
Asian range breakout / London open. Tier 1 anchors: Ito & Hashimoto (interbank data — FX activity jumps at each centre's opening hour, London banks' euro share highest 08:00 London); BIS Triennial Survey April 2025 (UK ~38% of global FX turnover). Practitioner rule shape: breakoutalerts.io Asian Range Breakout; candlune.com London breakout on XAUUSD (gold forms tidy overnight ranges, expands well on the London/NY handoff). Free access only; nothing bought or signed in to. Entry, exit and sizing below are Aman's own, per the IDEA RULE (never copy a source as-is); the sources give the mechanism only, no tradeable entry/exit/sizing.

# Hypothesis
1. On XAUUSD, a 5-minute close below the low of the 00:00–07:00 UTC Asian range, at or after 07:00 UTC, is followed by further downside over the next 12 bars net of 1 bp round-trip costs: mean net move > 0.
2. The level matters, not just the time of day: downside continuation after a break of the Asian low is stronger than an unconditioned short entered at a random 07:00–10:00 UTC bar.

# Mechanism
The overnight (Asian) session is low-participation compression: fewer participants, thinner flow, so gold drifts in a tight high/low range. That range's high and low become visible levels where stops cluster — shorts' stops above the Asian high, longs' stops below the Asian low. When London opens and real volume arrives, a close below the Asian low fires the clustered stops below it and the move continues (momentum): forced selling plus momentum flows pile into the same direction. Short-only leg. Family boundary: this is NOT London→NY continuation (that conditions on London's own directional move; this uses the overnight range level, and fires before London's move exists); NOT stop-loss cascade breakdown (that uses the prior UTC calendar day's low; this uses the 7-hour overnight range, a different level built from a different session); NOT Donchian (a rolling intraday channel, no session concept); NOT ORB-30 (the first-30-minute NY range, a different session and a different level). Source instrument vs target instrument: Ito & Hashimoto and the BIS survey are FX (interbank spot, daily turnover shares); the practitioner rule shape is written for FX pairs and for XAUUSD. The target is XAUUSD on 5-minute bars. What differs: session (the sources describe FX centre openings; gold is a near-24h CFD whose Asian session is the same low-participation overnight window, but gold's London open is driven by LBMA / futures flows as well as FX flows); costs (1 bp round trip assumed here, versus interbank spreads in the sources); microstructure (gold CFDs have different tick structure and no single-stock jumps; the 5-minute range structure is the footprint, not the tick-level order book); DST simplification (the window is a fixed 00:00–07:00 UTC year-round — London opens 08:00 local, which is 08:00 UTC in winter (GMT) and 07:00 UTC in summer (BST), so the fixed 07:00 UTC entry start fires exactly at the London open in summer and one hour before it in winter; this is a deliberate simplification, recorded here, not a claim that London opens at 07:00 UTC all year). Why it should transfer: the mechanism is participation, not instrument — a low-participation session compresses price into a visible range, and the first real-volume session breaks it; gold's overnight session is the same compression, and its London open is the same volume arrival.

# Entry
Short only. 5-minute bars. Asian range = high/low of the 00:00–07:00 UTC window (84 five-minute bars, fixed UTC year-round). Entry on the first 5-minute close below the Asian low at or after 07:00 UTC, within the London morning window 07:00–10:00 UTC. Maximum 1 trade per UTC day. The entry signal is evaluated on the bar's close; the fill is at the next minute bar's open (engine convention).

# Exits
Stop loss: Asian low + 0.5 x Asian range (Asian range = Asian high − Asian low); R = stop loss minus entry close. Take profit: entry close minus 1.5 x R. Time exit: flat 36 bars after entry, or at 16:00 UTC, whichever comes first; any position still open at the next UTC day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. Exits are decided on 5-minute bar closes (engine convention); the stop loss and take profit are locked at entry and never move.

# Sizing
Risk 1.0% of equity per trade. Cash risk budget = equity x 0.01. Dollar risk per unit = R in points x point value (XAUUSD point value 100.0 from instruments.json). Position size = floor(cash risk budget / dollar risk per unit), at least 1 unit, floored to the lot step (0.01), capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and the noise-band strategy). Size moves inversely with R so dollar risk stays 1% of equity.

# Parameters
- asian_start_utc: 0 (00:00 UTC, start of the Asian range window, minutes from midnight UTC)
- asian_end_utc: 420 (07:00 UTC, end of the Asian range window)
- entry_start_utc: 420 (07:00 UTC, earliest entry minute)
- entry_end_utc: 600 (10:00 UTC, latest entry minute)
- sl_range_mult: 0.5 (stop loss = Asian low + this x Asian range)
- tp_mult: 1.5 (take profit = entry - this x R)
- time_exit_bars: 36 (time exit, bars after entry)
- time_exit_utc: 960 (16:00 UTC, time exit cutoff, minutes from midnight UTC)
- risk_pct: 0.01 (1.0% equity risk per trade)
- bar_minutes: 5 (5-minute bars)
- max_trades_daily: 1 (one trade per UTC day)
- bars_per_day: 264 (modal 5-minute bars per UTC day on XAUUSD; BTCUSD 276, US100 255, USOIL 264 — the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong; day logic uses the UTC day id, and bars_per_day is recorded as the modal day length)
- point_val: 100.0 (XAUUSD contract size from instruments.json; overridden by the registry when a symbol is given)
- lot_step: 0.01 (from instruments.json)
- leverage: 1.0 (broker leverage is set to 10.0 by the config/drivers at run time)

# Instruments
Spec instrument: XAUUSD. Momentum class for Stage 4: BTCUSD, US100.cash, XAUUSD, USOIL.cash. Source instrument (paper): FX interbank spot (Ito & Hashimoto; BIS survey) and XAUUSD in the practitioner rule shape. Target instrument: XAUUSD, 5-minute bars. What differs is recorded in Mechanism. All thresholds are instrument-relative (Asian range, R multiples), never absolute points of another instrument.

# Timeframes
Timeframe 5m. Session: Asian range 00:00–07:00 UTC, entries 07:00–10:00 UTC, time exit 16:00 UTC. History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (25/45/30, 1-day embargo). Engine clock note: the engine's JIT kernels normally run on ET minutes; this strategy runs on the UTC clock (the dispatcher passes minute_utc / day_utc to this strategy type, and generate_signal computes UTC minutes from the bar timestamp), because the spec's session and cutoffs are UTC.
