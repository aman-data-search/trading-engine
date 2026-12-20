<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-ice-brent-expiry-liquidation-spillover-fade -->
<!-- family_id: mean-reversion-ice-brent-expiry-liquidation-spil-e516ca4a -->
<!-- spec_version: baseline -->
<!-- content_sha256: 3a44692caad598ca2abe4038b4d98b488f2bc5c0c51d281abfeb8ecd47bf32a3 -->
# Strategy name
Intraday ICE Brent Expiry Liquidation Spillover Fade

# Source
ICE Brent Crude futures contract specification: trading ceases at the end of the settlement period on the last business day of the second month preceding the contract month, cash settlement against the ICE Brent Index; mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, ICE Brent expiry liquidation spillover fade. On the last business day of each month the front Brent contract expires; holders who cannot elect physical delivery via EFP must close or roll regardless of price into the 19:28-19:30 London settlement window, and that price-insensitive liquidation in the Brent leg is hedged and arbitraged into WTI, pushing the crude complex away from the value the next contract implies; once the expiry deadline passes the distortion partially unwinds. Family boundary: not WTI expiry liquidation fade (Brent cash-settled expiry on the month-end clock, spillover into WTI, not Cushing physical-delivery liquidation on the WTI expiry day); not commodity index roll-window fade (expiry-day liquidation, not the scheduled 5th-9th business day index roll); not Platts MOC fade (futures expiry, not physical assessment window). Source vs target: ICE Brent front-month futures vs USOIL.cash (WTI) 5m CFD; transfer rests on Brent-WTI arbitrage linkage; differs in grade, expiry clock, costs (1bp round trip), microstructure (CFD continuous series may roll on its own schedule - recorded caveat); expiry day approximated as last Mon-Fri business day of the month, holidays ignored.

# Entry
5-minute bars, UTC clock. Last business day of the month only (Mon-Fri count, holidays ignored). At the 19:00 UTC bar close: move = close minus 14:00 UTC close. If move >= +0.75 x ATR(14), SHORT; if move <= -0.75 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 20:00 UTC on the move since 14:00 UTC; entry_mode 2 = threshold 0.375 x ATR(14) at 19:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
atr_window: 14
stretch_mult: 0.75
aux_mult: 0.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_utc: 0
entry_end_utc: 1439
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
