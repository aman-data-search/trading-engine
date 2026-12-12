<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-prior-day-level-bounce -->
<!-- family_id: mean-reversion-prior-day-extreme-level-bounce-th-0d08d1c3 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 6af34e450325342ee1edec949ce04a058ec0b8e58d41554117133f63ddbe2e1c -->
<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-prior-day-level-bounce -->
# Strategy name
Intraday Prior Day Level Bounce

# Source
Osler (2000), "Support for Resistance: Technical Analysis and Intraday Exchange Rates", FRBNY Economic Policy Review 6(2) — published support/resistance levels have significant predictive power for intraday trend interruptions; Lo, Mamaysky & Wang (2000), "Foundations of Technical Analysis: Computational Algorithms, Statistical Inference, and Empirical Implementation", Journal of Finance 55(4):1705–1765 — technical patterns carry incremental information. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. On 5-minute bars, a bar that touches the prior UTC day's high/low (within 0.25 x ATR(14)) and closes back inside the level (a rejection) is followed by a move back toward the prior day's midpoint within the next 24 bars (2 hours) more often than continuation through the level.
2. The fade direction (long at the prior-day low, short at the prior-day high) has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument.
3. The rejection matters: touches that close back inside the level revert better than touches that close through the level (tested in Stage 4 as the touch-without-rejection iteration entry).

# Mechanism
Mean reversion, prior-day extreme level bounce. The prior UTC day's high and low are the most-watched levels in the market: resting orders (stops and limit orders) and trapped positions cluster there, so a test of the level that is rejected — price touches the level and closes back inside — marks a failed test, and the trapped flow unwinds back toward the day's mean (the prior-day midpoint). Osler (2000) found published support/resistance levels significantly predict intraday trend interruptions on FX spot; Lo, Mamaysky & Wang (2000) found technical patterns carry incremental information beyond random price paths. The family is the prior-day-extreme bounce itself: fading a rejected test of the prior calendar day's high/low.
Family boundary: NOT broken-level retest failure (that enters AFTER a break plus a retest, fading the retest as momentum resumption; this enters AT the unbroken level, fading the test — opposite trigger, opposite direction logic); NOT round-number bounce (levels are calendar extremes, not round figures); NOT ORB (not the opening range); NOT Donchian breakdown (levels are prior-day extremes, not a rolling channel).
Source instrument vs target instrument: Osler tested published S/R levels on FX spot; Lo, Mamaysky & Wang tested technical patterns on US equities. The target is the prior UTC day's high/low on XAUUSD 5-minute CFD bars (gold's prior-day extremes are heavily watched; XAUUSD can mean-revert intraday). What differs: level source (published S/R levels and chart patterns to prior-day extremes computed from our own bars); instrument (FX spot / US equities to XAUUSD gold CFD); session (FX spot sessions / equity RTH to a near-24h UTC 23/5 CFD cycle with a daily 1-trade cap); costs (the papers' frictionless closes to 1 bp round trip on the CFD); microstructure (intraday noise and spread are large relative to 5-minute moves, so a 0.25 x ATR touch tolerance is needed to define a test at all).

# Entry
5-minute bars. Levels = the prior UTC calendar day's high and low, computed from 5-minute bars (the prior day is located by candle counters, never minute arithmetic). LONG when a bar's low touches the prior-day low (low <= prior-day low + 0.25 x ATR(14)) AND the bar closes back above the prior-day low (rejection). SHORT symmetrically: a bar's high touches the prior-day high (high >= prior-day high - 0.25 x ATR(14)) AND the bar closes back below the prior-day high. Both directions. Maximum 1 trade per UTC day. No session filter; entries may fire on any bar of the UTC day once the prior-day slice is formed.

# Exits
Stop loss: 0.5 x ATR(14, 5-minute) beyond the level (below the prior-day low for a long, above the prior-day high for a short), set at entry. Take profit: the prior-day midpoint ((prior-day high + prior-day low) / 2), frozen at entry. Time exit: 24 bars (2 hours) after the entry bar. Intraday flatten: a position still open at the first bar of a new UTC day is flattened as a time exit. Labels are exactly SL, TP, TIME_EXIT. Note: if the midpoint is closer than 0.5R from entry on a given day, that is a property of the day, not a reason to skip the trade — no skip rule is added to the baseline; it is recorded as a diagnostic in Stage 4.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at the engine's purchasing-power cap (0.99 x allocated equity / entry price, floored to the lot step). Leverage 10.

# Parameters
atr_window: 14
touch_mult: 0.25
sl_buffer_mult: 0.5
tp_mode: 0
tp_mult: 1.5
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
bars_per_day: 264
point_val: 100.0
lot_step: 0.01
leverage: 10.0

# Instruments
Spec instrument: XAUUSD. Stage 4 class (mean-reverting class for this batch): XAUUSD, EURUSD, USDJPY, USOIL.cash. Source instrument: FX spot (Osler 2000), US equities (Lo, Mamaysky & Wang 2000). Target instrument: XAUUSD 5-minute CFD bars. What differs: level source (published S/R levels / chart patterns to prior-day extremes from our own bars), instrument (FX spot / US equities to XAUUSD gold CFD), session (FX spot sessions / equity RTH to the 23/5 CFD cycle), costs (1 bp round trip), microstructure (gold's prior-day extremes are heavily watched; intraday noise is large relative to 5-minute moves).

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
