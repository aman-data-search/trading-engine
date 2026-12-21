<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-same-slot-flow-periodicity-long -->
<!-- family_id: momentum-same-slot-institutional-flow-periodicit-66973ff5 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 2ae529d43513b1f08fd5adcb98ba6d8b6cae23e3710985e6f5f6dcb5941efdaf -->
# Strategy name
Intraday Same Slot Flow Periodicity Long

# Source
Heston, Korajczyk & Sadka (2010, Journal of Finance), "Intraday Patterns in the Cross-Section of Stock Returns": return continuation at half-hour intervals that are exact multiples of a trading day, lasting at least 40 trading days, attributed to systematic trading and institutional fund flows executing at predictable times. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with US100.cash the mechanism's home instrument.
2. The same-slot condition carries any edge: weaker or stronger yesterday-slot thresholds should not beat the baseline if predictable same-time flow is the driver.

# Mechanism
Momentum, same-slot institutional flow periodicity. Large managers simplify execution by trading at the same time each day, and fund-flow autocorrelation means yesterday's buyers at a given clock slot are likely buying again in the same slot today; Heston-Korajczyk-Sadka find a stock's return in a half-hour slot positively predicts its return in the same slot on subsequent days for at least 40 trading days, stronger near the open and close. A strong up-slot yesterday therefore marks a recurring same-time buyer whose flow should lift the same slot today. Family boundary: not first-hour momentum continuation (that conditions on today's first half-hour predicting today's last half-hour, a within-day effect; this conditions on yesterday's same clock slot, a cross-day periodicity); not half-hour rebalancing reversal (opposite sign and a fixed rebalancing clock, not yesterday's realised slot return); not opening-range drift (no range, no breakout; entry is at fixed clock slots). Source vs target: source is US common stocks, half-hour slots in RTH; target is US100.cash CFD on 5-minute bars with hourly slots on the ET clock and yesterday located by the modal bars-per-day offset. What differs: instrument (index CFD vs single stocks — the cross-sectional effect may dilute in an index), session (CFD 23/5), costs (1 bp round trip), microstructure (no observable fund flow; yesterday's slot return is the proxy).

# Entry
5-minute bars, ET clock. At the 10:00, 11:00, 13:00, 14:00 and 15:00 ET slot-start bars, LONG at the close if yesterday's same one-hour slot returned more than +0.15% (close at slot end vs close at slot start, yesterday located one modal day of bars earlier) and today's close is already above yesterday's slot-end close. Maximum 3 trades per day. Stage 4 iterations: entry_mode 1 = yesterday-slot threshold loosened to +0.05%; entry_mode 2 = threshold tightened to +0.30%.

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.0 x ATR(14) above entry close (RR 1.0), frozen at entry; time exit 12 bars (the slot length); flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
atr_window: 14
stretch_mult: 0.0015
aux_mult: 1.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 12
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 3
entry_start_et: 600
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
