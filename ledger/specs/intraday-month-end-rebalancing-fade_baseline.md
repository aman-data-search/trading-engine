<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-month-end-rebalancing-fade -->
<!-- family_id: mean-reversion-month-end-hedge-rebalancing-flow-4dc7534f -->
<!-- spec_version: baseline -->
<!-- content_sha256: b690ab7afe06db7c6683686d0dcc40d39851a23f7a37e38b1f1962cf3d2c6cab -->
# Strategy name
Intraday Month End Rebalancing Fade

# Source
Melvin & Prins (2015), Equity Hedging and Exchange Rates at the London 4pm Fix. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, month-end hedge-rebalancing flow fade. Funds hedging foreign equity exposure resize currency hedges at month-end, concentrated into the 16:00 London fix on the last business day; the flow is price-insensitive (a hedge-ratio rule, not a view), so the move into the fix contains a temporary flow component that unwinds once the fix print is set and the orders are done. Family boundary: not the daily London fix fade (that fades the benchmark window every day; this trades only the last business day, where the causal flow is hedge resizing, an order of magnitude larger); not end-of-day reversal (midday fix clock, calendar-gated). Source instrument vs target: spot FX majors around the WM/Reuters fix vs EURUSD 5m CFD; differs in session (fix window entry), costs (1bp round trip), microstructure (CFD feed vs interbank fix trading).

# Entry
5-minute bars, ET clock. Last business day of the month only. At the 11:05 ET bar close (just after the 16:00 London fix), move = close minus 09:05 ET close; if move >= 1.5 x ATR(14) SHORT, if move <= -1.5 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 11:30 ET; entry_mode 2 = threshold 1.0 x ATR at 11:05 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 16
atr_window: 14
stretch_mult: 1.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 1.0
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
