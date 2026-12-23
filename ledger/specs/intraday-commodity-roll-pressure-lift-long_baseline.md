<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-commodity-roll-pressure-lift-long -->
<!-- family_id: momentum-commodity-index-roll-pressure-lift-inde-fb94e629 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 0feb057c2c7d5fda070bccf528d306a47411c845aa94c15b62f23914456e529e -->
# Strategy name
Intraday Commodity Roll Pressure Lift Long

# Source
S&P GSCI roll methodology (one fifth rolled each of 5th-9th business days) and commodity index roll price-pressure literature (Mou; Dubois & Marechal 2021; Bessembinder et al. on roll-window market quality): scheduled passive selling of nearby, buying of deferred, spread recovers after roll completes. Mechanism only; entry/exit/sizing Aman's own.

# Hypothesis
1. On day-of-month 14-16 (just after the 5th-9th business-day GSCI roll window), a USOIL.cash morning already up at least 0.2% by 13:00 ET continues into the close with positive mean net move at the 35-bar horizon, net of 1 bp, on at least one momentum-class instrument, USOIL.cash home.
2. The mechanism-specific condition carries any edge: the weaker-threshold iteration (entry_mode 1) or the alternate-time iteration (entry_mode 2) should not beat the baseline if the stated flow is what drives it.

# Mechanism
Momentum, commodity index roll pressure lift. Index trackers must sell nearby WTI and buy deferred during the public 5th-9th business-day roll; that price-insensitive nearby selling depresses the front contract (the CFD tracks front), and when the window ends the pressure lifts and price recovers. Entering long after the window, only on a morning already rising (recovery underway), rides the lift rather than fading into active roll selling. Family boundary: not index-roll-window flow fade (equity futures roll, fade, during window; this is commodity roll, long after window, with recovery); not WTI expiry liquidation fade; not refinery restart. Source vs target: source WTI futures nearby/deferred; target USOIL.cash CFD 5m front-tracking. Differs: session, 1 bp costs, broker CFD roll may differ from GSCI and deferred buying does not directly lift front, main weakness.

# Entry
5-minute bars, ET clock. Day-of-month 14-16 only. At 13:00 ET bar close, if close at least 0.2% above 09:30 ET bar close (42 bars back), LONG. Max 1/day. Iterations: entry_mode 1 = threshold 0.1%; entry_mode 2 = enter 11:00 ET (18 bars back), same 0.2%.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 35 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 12
atr_window: 14
stretch_mult: 0.002
aux_mult: 0.0
sl_mult: 2.0
tp_mult: 3.0
time_exit_bars: 35
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 780
entry_end_et: 780
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: USOIL.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
