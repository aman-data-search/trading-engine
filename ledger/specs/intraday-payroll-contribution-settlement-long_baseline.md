<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-payroll-contribution-settlement-long -->
<!-- family_id: momentum-payroll-contribution-settlement-flow-40-86b1705f -->
<!-- spec_version: baseline -->
<!-- content_sha256: 7f938fe67102c0d143a8f106ba15b3794c27d2d0926f7c94f7ae4a12a0f96070 -->
# Strategy name
Intraday Payroll Contribution Settlement Long

# Source
Payday-effect / 401(k) clearing-lag research (semi-monthly pay, contribution pipeline 3-7 business days, excess returns peaking at lag 7-8) and Chen & Baronyan on retirement share-class flows following payroll schedules set in advance. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. On payroll-settlement-window days (day-of-month 8-10 and 22-24, roughly 5-7 trading days after 1st/15th semi-monthly pay), a US100.cash morning already up at 14:00 ET continues into the close with positive mean net move at the 23-bar horizon, net of 1 bp costs, on at least one momentum-class instrument, US100.cash home.
2. The mechanism-specific condition carries any edge: the weaker-threshold iteration (entry_mode 1) or the alternate-time iteration (entry_mode 2) should not beat the baseline if the stated flow is what drives it.

# Mechanism
Momentum, payroll contribution settlement flow. 401(k)/TSP deductions from 1st/15th semi-monthly pay are batched by payroll providers, processed by recordkeepers and invested days later; the buying is price-insensitive, calendar-predictable and concentrated in equity index funds. Entering long in the afternoon of the settlement window, only when the morning is already up (flow footprint present), rides that forced bid into the close. Family boundary: not turn-of-month inflow (month-boundary cash, not mid-cycle payroll settlement lag); not fund-flow chasing (no past-return condition); not buyback reclaim (buyer is retirement contributions, no down-day/reclaim). Source vs target: source S&P 500 daily; target US100.cash CFD 5m. Differs: session 23/5 vs RTH, costs 1 bp, no flow data in OHLC so calendar window plus morning-up is the proxy; biweekly payers dilute concentration, main weakness.

# Entry
5-minute bars, ET clock. Day-of-month 8-10 or 22-24 only. At 14:00 ET bar close, if close is at least 0.1% above the 09:30 ET bar close (54 bars back), LONG. Max 1 trade/day. Stage 4 iterations: entry_mode 1 = no morning-up threshold (0.0%); entry_mode 2 = enter 11:00 ET, morning-up from 09:30 (18 bars back), same 0.1%.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 23 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 11
atr_window: 14
stretch_mult: 0.001
aux_mult: 0.0
sl_mult: 2.0
tp_mult: 3.0
time_exit_bars: 23
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 840
entry_end_et: 840
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
