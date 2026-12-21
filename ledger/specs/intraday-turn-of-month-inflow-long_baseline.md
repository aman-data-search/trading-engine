<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-turn-of-month-inflow-long -->
<!-- family_id: momentum-scheduled-institutional-inflow-price-pr-ee296d9f -->
<!-- spec_version: baseline -->
<!-- content_sha256: a94d252d1593a5a72a983164aa21cd86360ca663afbe11526a8c3b135599621b -->
# Strategy name
Intraday Turn Of Month Inflow Long

# Source
Ariel (1987) and Lakonishok & Smidt (1988) turn-of-the-month effect; Ogden (1990) salary/investment-flow explanation. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. Long US100.cash from the morning of the first trading days of the month (ET day-of-month 1-3) to the close earns the scheduled-inflow price pressure, positive mean net move net of 1 bp round-trip costs on at least one momentum-class instrument, US100.cash the home instrument.
2. The flow is calendar-scheduled: the same morning entry mid-month should not match it (tested only via the frozen variations' timing, not a separate family).

# Mechanism
Momentum, scheduled institutional inflow price pressure. Salaries, pension and 401(k) contributions, and fund subscriptions cluster at the month boundary and are invested into equity index products within the first trading days — predictable, one-directional, price-insensitive buying concentrated in index instruments. Entering on the morning of the first sessions and holding to the close rides that deployment flow. Family boundary: not month-end rebalancing fade (that fades month-end allocation selling of winners; this buys the new-money inflow at the month start — opposite flow, opposite timing); not quarter-end window dressing (monthly cash deployment, not quarterly marking); not same-slot periodicity (calendar flow, not clock slot). Source vs target: source is US equity indices; target US100.cash CFD 5-minute bars. What differs: session (CFD 23/5 vs RTH), costs (1 bp round trip), microstructure (CFD tracks NQ; day-of-month 1-3 approximates first trading days without a holiday calendar — stated weakness). Recent literature finds the effect much diminished since 2009; that decay is part of what the test measures.

# Entry
5-minute bars, ET clock. On ET day-of-month 1, 2 or 3, LONG at the 09:35 ET bar close, unconditional. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = require close above the close one trading day ago (bars_per_day bars back); entry_mode 2 = enter 10:30 ET instead.

# Exits
Stop loss 2.5 x ATR(14) below entry close; take profit 3.75 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 78 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
atr_window: 14
stretch_mult: 0.0
aux_mult: 0.0
sl_mult: 2.5
tp_mult: 3.75
time_exit_bars: 78
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 575
entry_end_et: 580
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
