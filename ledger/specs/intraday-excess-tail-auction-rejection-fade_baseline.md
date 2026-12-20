<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-excess-tail-auction-rejection-fade -->
<!-- family_id: mean-reversion-excess-tail-auction-rejection-fad-526a41c2 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 1f9c8653b9dee6d64adab02bbb0e69914d410803af12964dbb790ebb0a160eb8 -->
# Strategy name
Intraday Excess Tail Auction Rejection Fade

# Source
Market Profile auction theory (Steidlmayer; Dalton, Mind Over Markets): excess is a single-print tail at a session extreme proving responsive flow ended the auction on price; a tail is only proven by later periods refusing to return. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, excess-tail auction rejection fade. A prior-day high made by one bar alone, with a long upper wick (price probed up and was slammed back within the bar) and no later bar that day returning near it, is excess: responsive sellers with size proved that price too high and ended the auction there. When price rotates back to that tail the next day, the same responsive supply is expected to defend it again and rotate price back toward value; mirror at an excess low with a buying tail. Family boundary: not poor-extreme incomplete-auction fade (the exact opposite profile signature - multi-bar flat extreme with NO tail, an unfinished auction; here the extreme must be single-bar with a proven rejection tail and a clean excess extreme is required, a poor extreme is excluded); not prior-day level bounce (any prior-day extreme does not qualify - uniqueness, wick tail and later-refusal conditions must all hold); not wick absorption fade (prior full-session profile structure, not a two-hour wick-effort window). Source vs target: CBOT futures Market Profile vs XAUUSD 5m CFD; differs in session (near-24h UTC day as the profile session), costs (1bp round trip), microstructure (CFD feed, no TPO/volume - bar wick and uniqueness proxy the single-print tail). The prior-day slice is located by candle counters (bars_per_day bars before today's first bar), so short/holiday prior days shift the slice, a known noise source recorded not hidden.

# Entry
5-minute bars, UTC clock, 07:00-19:00 UTC. Prior-day slice = the bars_per_day bars preceding today's first bar. Excess high: slice high H made by exactly one bar with high >= H - 0.1 x ATR(14), that bar's upper wick (H - max(open, close)) at least 0.5 x ATR(14), and the extreme bar at least 12 bars before the slice end (later periods refused to return). Excess low mirrored. SHORT when a bar's high reaches within 0.25 x ATR(14) of an excess high and closes back below it; LONG symmetrically at an excess low. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = touch tolerance 0 (bar must reach the level); entry_mode 2 = tail at least 1.0 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
atr_window: 14
stretch_mult: 0.25
aux_mult: 0.5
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
