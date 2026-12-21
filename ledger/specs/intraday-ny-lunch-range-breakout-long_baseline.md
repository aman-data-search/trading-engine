<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-ny-lunch-range-breakout-long -->
<!-- family_id: momentum-participation-return-range-expansion-ov-be484645 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 253813c3b0976523e09e1d4acc5a090f94dd7afdae394390fbea6c2b4e041ae5 -->
# Strategy name
Intraday NY Lunch Range Breakout Long

# Source
Intraday U-shaped volume/participation (Admati & Pfleiderer 1988; Harris, Trading and Exchanges): institutional participation troughs over the NY lunch window and returns in the afternoon. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. A compressed 11:30-13:30 ET lunch range broken upward after 13:30 ET continues into the afternoon as returning institutional flow executes in the breakout direction, positive mean net move at the 24-bar horizon net of 1 bp round-trip costs on at least one momentum-class instrument, US100.cash the home instrument.
2. Compression carries the edge: breaking an already-wide lunch range should not beat the baseline.

# Mechanism
Momentum, participation-return range expansion. Over lunch, discretionary institutional desks step away, depth thins and price compresses into a narrow range that reflects little committed flow. When desks return for the afternoon, deferred orders execute; a close above the lunch-range high is the first committed directional flow of the afternoon and the deferred buying behind it should continue the move toward the close. Family boundary: not opening-range breakout (anchor is the midday participation trough, not the open; no overnight-information story); not initial-balance failed auction fade (that fades the range break; this goes with the afternoon break); not NR7 expansion (compression is defined by the lunch clock window, not a rolling narrow-range rank). Source vs target: source is US equities/NQ futures intraday participation; target US100.cash CFD 5-minute bars. What differs: session (CFD 23/5 vs RTH), costs (1 bp round trip), microstructure (no volume in OHLC — compression is range width in ATR units, the proxy weakness).

# Entry
5-minute bars, ET clock. Lunch range = high/low of 11:30-13:30 ET bars; compression requires range width at most 8.0 x ATR(14). From 13:35 to 15:00 ET, first close above the lunch high — LONG at that close. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = no compression filter; entry_mode 2 = breakout buffer, close above lunch high + 0.25 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.5 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 24 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
atr_window: 14
stretch_mult: 8.0
aux_mult: 0.25
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 815
entry_end_et: 900
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
