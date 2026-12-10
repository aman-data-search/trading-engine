<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-lower-high-swing-low-breakdown-short -->
<!-- family_id: a-lower-high-shows-buyers-could-not-reach-the-pr-5da025ea -->
<!-- spec_version: baseline -->
<!-- content_sha256: 78623b7724449d3d98ee49bdf0687295360e98e08192c36a42175ea1bcb8b3e0 -->
# Strategy name
Intraday Lower High Swing Low Breakdown Short

# Source
Dow theory (Dow, 1900s; Edwards & Magee, 1948, Technical Analysis of Stock Trends) — a downtrend is a sequence of lower highs and lower lows; breaking the most recent swing low after a lower high confirms the trend. Academic support: Lo, Mamaysky & Wang (2000), "Foundations of Technical Analysis: Computational Algorithms, Statistical Inference, and Empirical Implementation", Journal of Finance 55(4) — chart patterns carry incremental information; Hurst, Ooi & Pedersen (2017), "A Century of Evidence on Trend-Following Investing", Journal of Portfolio Management — trend following works across asset classes and horizons. Entry, exit and sizing below are Aman's own, per the IDEA RULE (never copy the paper as it is); the papers give the mechanism only, no tradeable entry/exit/sizing.

# Hypothesis
1. On XAUUSD, a 5-minute close below the most recent swing low after a lower high is followed by further downside over the next 12 bars net of 1 bp round-trip costs: mean net move > 0.

# Mechanism
A lower high shows buyers could not reach the prior high (weakening demand); breaking the swing low confirms sellers control the tape and triggers trend-following flows plus stops below the swing low. Momentum / slow information diffusion: the lower-high / lower-low sequence is the observable footprint of a downtrend already in progress, and the swing-low break is the point where the trend confirms and late sellers pile in. Family boundary: this is NOT bear flag (no impulsive pole, no consolidation — the setup is a lower high + swing-low break, which can form slowly); NOT Donchian (the trigger is the last swing low in a lower-high / lower-low sequence, not the lowest low of a fixed lookback); NOT double-top (no matched peaks required — the second high must be LOWER, not within 1.5%; the trough is a swing low, not a matched-peak trough); NOT stop-loss cascade (the entry is on the swing-low break in a confirmed lower-high / lower-low structure, not on a stop-cluster level). Source instrument vs target instrument: Dow theory was formulated on US equities (Dow Jones Industrial Average, daily bars); Lo, Mamaysky & Wang tested US equities (daily bars, 1962-1996); Hurst, Ooi & Pedersen tested trend following across futures (monthly bars, 1880-2015). The target is XAUUSD on 5-minute bars. What differs: timeframe (daily/monthly bars in the sources versus 5-minute intraday bars here — the trend structure is compressed from days to minutes); instrument (equity indices / futures versus a gold CFD — gold trends on macro flows, central-bank demand and real-rate moves rather than equity earnings, but the lower-high / lower-low tape structure is the same); session (exchange hours versus a near-24h CFD session — the entry window is restricted to before 20:00 UTC, when the trend-confirmation flow is actually present); microstructure (gold CFDs have different tick structure and no single-stock jumps; the 5-minute swing structure is the footprint, not the tick-level order book); costs (1 bp round trip assumed here, versus equity commissions in the sources' eras). Why it should transfer: a downtrend defined by lower highs and lower lows is a market-structure fact, not an instrument-specific artefact, and the swing-low break is where trend followers and stop orders cluster in any market.

# Entry
Short only. 5-minute bars. A swing high is a 5-minute bar whose high is greater than the highs of the 3 bars either side (swing_lookback 3); a swing low is a bar whose low is lower than the lows of the 3 bars either side. Sequence: swing high H1, then swing low L1, then swing high H2 with H2 lower than H1 (a lower high). Entry on the first 5-minute close below L1 after H2 is confirmed. Maximum 1 trade per UTC day; no entry after 20:00 UTC (entry_cutoff_utc 1200). The entry signal is evaluated on the bar's close; the fill is at the next minute bar's open (engine convention).

# Exits
Stop loss: H2 + 0.1 x ATR(14) (ATR(14) on 5-minute bars, ending at the entry bar); R = stop loss minus entry close. Take profit: entry close minus 1.5 x R. Time exit: flat 24 bars after entry, or at 22:55 UTC, whichever comes first; any position still open at the next UTC day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. Exits are decided on 5-minute bar closes (engine convention); the stop loss and take profit are locked at entry and never move.

# Sizing
Risk 1.0% of equity per trade. Cash risk budget = equity x 0.01. Dollar risk per unit = R in points x point value (XAUUSD point value 100.0 from instruments.json). Position size = floor(cash risk budget / dollar risk per unit), at least 1 unit, floored to the lot step (0.01), capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and the noise-band strategy). Size moves inversely with R so dollar risk stays 1% of equity.

# Parameters
- swing_lookback: 3 (bars either side defining a swing high / swing low)
- atr_window: 14 (ATR window, 5-minute bars)
- sl_buffer_mult: 0.1 (stop loss = H2 + this x ATR(14))
- tp_mult: 1.5 (take profit = entry - this x R)
- time_exit_bars: 24 (time exit, bars after entry)
- entry_cutoff_utc: 1200 (20:00 UTC, latest entry minute; no entry after 20:00 UTC)
- time_exit_utc: 1375 (22:55 UTC, time exit cutoff, minutes from midnight UTC)
- break_filter_mult: 0.0 (entry requires close below L1 minus this x ATR(14); 0.0 = no filter, a plain close below L1)
- risk_pct: 0.01 (1.0% equity risk per trade)
- bar_minutes: 5 (5-minute bars)
- max_trades_daily: 1 (one trade per UTC day)
- bars_per_day: 264 (modal 5-minute bars per UTC day on XAUUSD; BTCUSD 276, US100 255, USOIL 264 — the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong; day logic uses the UTC day id, and bars_per_day is recorded as the modal day length)
- point_val: 100.0 (XAUUSD contract size from instruments.json; overridden by the registry when a symbol is given)
- lot_step: 0.01 (from instruments.json)
- leverage: 1.0 (broker leverage is set to 10.0 by the config/drivers at run time)

# Instruments
Spec instrument: XAUUSD. Momentum class for Stage 4: BTCUSD, US100.cash, XAUUSD, USOIL.cash. Source instrument (paper): US equities / futures, daily and monthly bars. Target instrument: XAUUSD, 5-minute bars. What differs is recorded in Mechanism. All thresholds are instrument-relative (swing structure, ATR multiples, R), never absolute points of another instrument.

# Timeframes
Timeframe 5m. Session: near-24h UTC session; entries any time up to 20:00 UTC, time exit 22:55 UTC. History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (25/45/30, 1-day embargo). Engine clock note: the engine's JIT kernels normally run on ET minutes; this strategy runs on the UTC clock (the dispatcher passes minute_utc / day_utc to this strategy type, and generate_signal computes UTC minutes from the bar timestamp), because the spec's session and cutoffs are UTC.
