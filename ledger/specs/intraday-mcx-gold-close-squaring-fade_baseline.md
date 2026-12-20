<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-mcx-gold-close-squaring-fade -->
<!-- family_id: mean-reversion-mcx-gold-close-squaring-fade-indi-2efa1cd6 -->
<!-- spec_version: baseline -->
<!-- content_sha256: e4bce4dc9697c9abda545890104815a834543edd71e24c0e08bac5d862531b31 -->
# Strategy name
Intraday MCX Gold Close Squaring Fade

# Source
MCX (Multi Commodity Exchange of India) trade timings: bullion trades 09:00-23:30 IST, extended to 23:55 IST while US clocks are on standard time, to keep overlap with COMEX; mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, MCX gold close squaring fade. India is one of the largest physical gold markets and MCX gold is heavily retail and leveraged; into the 23:30/23:55 IST close, intraday leveraged positions must be squared or carried with overnight margin, and brokers auto-square client books in the final hour, concentrating price-insensitive flow that bullion desks hedge in spot gold; once MCX closes that forced squaring stops and the close-driven component of the late-evening move partially unwinds in the thinner post-close session. Family boundary: not closing-auction pressure fade (leveraged retail auto-squaring at an Indian commodity close, not US equity passive closing-auction flow); not COMEX settlement window fade (MCX session close, not the 13:30 ET settlement print); not end-of-day reversal (trigger is the MCX close clock). Source vs target: MCX gold futures (INR, 1kg) vs XAUUSD 5m CFD; transfer rests on desk hedging of MCX flow into spot; differs in currency, session (late evening UTC), costs (1bp round trip), microstructure (CFD feed); Indian holidays traded as weekdays - recorded noise; entry fixed at 18:30 UTC, after both the 23:30 IST (18:00 UTC) and 23:55 IST (18:25 UTC) closes.

# Entry
5-minute bars, UTC clock, weekdays. At the 18:30 UTC bar close only: move = close minus 17:30 UTC close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 19:00 UTC on the move since 17:30 UTC; entry_mode 2 = threshold 0.5 x ATR(14) at 18:30 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 9
atr_window: 14
stretch_mult: 1.0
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
