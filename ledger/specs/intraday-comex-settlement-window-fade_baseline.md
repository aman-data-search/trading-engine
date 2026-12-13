<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-comex-settlement-window-fade -->
<!-- family_id: mean-reversion-futures-settlement-window-flow-fa-d8726499 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 4e8798884dcbf1a03059b4be7e4ee7bfed967983b6679bee2c23a7b4d5b8a23c -->
# Strategy name
Intraday COMEX Settlement Window Fade

# Source
CME COMEX gold futures settlement window (13:30 ET): settlement-period position squaring and benchmark-related flow concentrates directional pressure into the settlement print. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, futures settlement-window flow fade. Into the 13:30 ET COMEX settlement, participants square or mark positions against the settlement price, concentrating one-sided, price-insensitive flow in the preceding hour; once the settlement print is fixed that flow stops, and the settlement-driven component of the move unwinds in the following hour. Family boundary: not London fix fade (futures settlement window in New York, not the 16:00 London benchmark fix; different flow, different clock); not end-of-day reversal (midday settlement, not the close); not half-hour rebalancing reversal (no equity rebalancing clock). Source instrument vs target: COMEX gold futures (GC) vs XAUUSD 5m CFD; differs in session (settlement window entry), costs (1bp round trip), microstructure (CFD spot feed vs futures settlement auction).

# Entry
5-minute bars, ET clock, weekdays. At the 13:30 ET bar close, move = close minus 12:25 ET close; if move >= 1.5 x ATR(14) SHORT, if move <= -1.5 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 13:45 ET; entry_mode 2 = threshold 1.0 x ATR at 13:30 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 15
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
