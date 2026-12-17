<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-comex-pit-open-imbalance-fade -->
<!-- family_id: mean-reversion-comex-pit-open-imbalance-fade-the-2504f00e -->
<!-- spec_version: baseline -->
<!-- content_sha256: 533787d124caafef57e0ab813e0e95baf87fc3fb53d2cdbfe4a751d43e1009a5 -->
# Strategy name
Intraday COMEX Pit-Open Imbalance Fade

# Source
CME COMEX gold floor session open 08:20 ET as a daily order-imbalance/price-discovery event (opening-auction imbalance literature, e.g. Madhavan & Panchapagesan on opening auctions). Mechanism only; entry/exit/sizing are Aman's own. Known contamination: 08:30 ET US data releases fall inside the move window on release days, recorded not hidden.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, COMEX pit-open imbalance fade. The 08:20 ET floor open concentrates overnight accumulated orders and floor locals' inventory adjustment into the first half hour; an unusually large 08:20-08:50 ET move contains temporary opening-imbalance pressure beyond information, which partly unwinds once the opening flow is absorbed. Family boundary: not COMEX settlement window fade (open imbalance, not settlement squaring); not US equity-open auction hedge fade (gold floor open, not equity open hedging); not London open drive reversal (New York gold open clock). Source vs target: COMEX gold futures (GC) floor open vs XAUUSD 5m CFD; differs in microstructure (CFD spot feed vs futures floor), session, costs (1bp round trip).

# Entry
5-minute bars, ET clock. At the 08:50 ET bar close only: move = close minus 08:20 ET close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 09:20 ET on the 08:20-08:50 ET move; entry_mode 2 = threshold 0.75 x ATR at 08:50 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 7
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
