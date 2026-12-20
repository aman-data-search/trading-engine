<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-poor-extreme-auction-fade -->
<!-- family_id: mean-reversion-poor-extreme-incomplete-auction-f-9c18373f -->
<!-- spec_version: baseline -->
<!-- content_sha256: a86a5431bb855177045830d314ca58cb9fa65ceea667a72a0cc78d99a219ab98 -->
# Strategy name
Intraday Poor Extreme Auction Fade

# Source
Market Profile auction theory (Steidlmayer; Dalton, Mind Over Markets): a session extreme built by several periods stalling at the same price with no excess tail is a poor high/low, an unfinished auction where initiative flow tired rather than responsive flow rejecting price. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, poor-extreme incomplete-auction fade. A prior-day high where at least three 5-minute bars printed highs within 0.1 x ATR of the extreme and no bar rejected it with excess marks exhausted initiative buying parked at one price: trapped late longs sit at that level with no responsive sellers having proved it too far. When price returns to that poor high the next day and again closes back below it, the parked supply exits and price rotates back toward value; mirror at a poor low. Family boundary: not prior-day level bounce (any prior-day extreme does not qualify; the level must be a poor extreme with the multi-bar stall structure, and a clean excess extreme is excluded); not prior-day value-area POC fade (extreme structure, not point of control); not initial-balance failed auction (prior full session profile, not first-hour balance); not liquidity sweep reclaim (no sweep through the level required, the stall structure is the trigger). Source vs target: CBOT futures Market Profile vs XAUUSD 5m CFD; differs in session (near-24h UTC day as the profile session), costs (1bp round trip), microstructure (CFD feed, no TPO/volume). The prior-day slice is located by candle counters (bars_per_day bars before today's first bar), so short/holiday prior days shift the slice, a known noise source recorded not hidden.

# Entry
5-minute bars, UTC clock, 07:00-19:00 UTC. Prior-day slice = the bars_per_day bars preceding today's first bar. Poor high: at least 3 bars in the slice with high >= slice high - 0.1 x ATR(14). Poor low: at least 3 bars with low <= slice low + 0.1 x ATR(14). SHORT when a bar's high reaches within 0.25 x ATR(14) of a poor high and closes back below it; LONG symmetrically at a poor low. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = touch tolerance 0 (bar must reach the level); entry_mode 2 = poor-extreme count at least 2 bars.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 0.25
aux_mult: 3.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_utc: 420
entry_end_utc: 1140
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
