<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-business-hours-transition-fade -->
<!-- family_id: mean-reversion-business-hours-order-flow-transit-dc166cd4 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 10cab0b46bdd83e7dd3b65d1451f852384735c9640cdb1327ff0b433aa7f1f07 -->
# Strategy name
Intraday Business Hours Transition Fade

# Source
Breedon & Ranaldo (2013), Intraday Patterns in FX Returns and Order Flow. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, business-hours order-flow transition fade. Currencies depreciate during local business hours because local participants are net purchasers of foreign currency (invoice/hedging flow); when European hours end and US hours take over, that one-sided flow stops and the European-hours move partially unwinds. An unusually large European-hours move contains more of this temporary flow component. Family boundary: not London open drive reversal (that fades the opening drive; this fades the full European session at its close); not session TWAP deviation (no VWAP anchor, a clock transition). Source instrument vs target: spot FX order flow (EURUSD among majors) vs EURUSD 5m CFD; differs in costs (1bp round trip) and microstructure (CFD feed vs interbank), session identical.

# Entry
5-minute bars, ET clock, weekdays. At the 11:00 ET bar close, move = close minus 03:00 ET close (European business hours); if move >= 3.0 x ATR(14) SHORT, if move <= -3.0 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 11:30 ET; entry_mode 2 = threshold 2.0 x ATR at 11:00 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 18
atr_window: 14
stretch_mult: 3.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 2.0
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
