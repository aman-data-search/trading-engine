<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-pre-holiday-drift-long -->
<!-- family_id: momentum-pre-holiday-short-covering-and-seller-a-cc6517dd -->
<!-- spec_version: baseline -->
<!-- content_sha256: 03facf5ebbe05ede2f863b390cca85d896e8f52504b9976783e81c50f6ecf5fd -->
# Strategy name
Intraday Pre Holiday Drift Long

# Source
Lakonishok & Smidt (1988) and Ariel (1990) pre-holiday effect: returns on the trading day before US market holidays are abnormally high; Fabozzi, Ma & Briley (1994) inventory/short-aversion explanation. Out-of-sample work finds the premium largely a small-firm effect since 1983 — that decay is part of what this test measures. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. Long US100.cash from the morning of the last trading day before a US market holiday to the close earns the pre-holiday drift, positive mean net move net of 1 bp round-trip costs on at least one momentum-class instrument, US100.cash the home instrument.
2. The calendar condition carries any edge: requiring a positive prior day (entry_mode 1) or entering at 13:00 ET (entry_mode 2) should not beat the baseline if short-covering and seller absence before the closure drive the drift.

# Mechanism
Momentum, pre-holiday short-covering and seller-absence drift. Before a market closure, shorts cover rather than carry gap risk over the holiday, market makers trim inventory, and discretionary sellers defer — one-directional, price-insensitive demand with thin supply, concentrated in index instruments. Entering on the morning of the pre-holiday session and holding to the close rides that flow. Family boundary: not turn-of-month inflow (holiday calendar, not month boundary cash deployment); not Friday position squaring fade (this joins the covering flow long before scheduled closures on any weekday, it does not fade Friday squaring); not same-slot periodicity (calendar event, not clock slot). Source vs target: source is US equity indices (DJIA, CRSP); target US100.cash CFD 5-minute bars. What differs: session (CFD 23/5 vs RTH; the CFD trades on some US holidays, so the pre-holiday day is defined by the US equity calendar, not CFD closure), costs (1 bp round trip), microstructure (CFD tracks NQ; observed-holiday shifts and early closes are not modelled — stated weakness). Holiday set: New Year, MLK, Presidents, Good Friday, Memorial, Juneteenth (2022+), Independence Day, Labor, Thanksgiving, Christmas; pre-holiday day is the calendar day before the holiday.

# Entry
5-minute bars, ET clock. On a pre-holiday day (tomorrow is a US market holiday from the set above), LONG at the 09:35 ET bar close, unconditional. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = require close above the close one trading day ago (bars_per_day bars back); entry_mode 2 = enter 13:00 ET instead.

# Exits
Stop loss 2.5 x ATR(14) below entry close; take profit 3.75 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 78 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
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
entry_end_et: 575
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
