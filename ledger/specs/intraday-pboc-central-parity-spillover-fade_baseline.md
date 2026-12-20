<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-pboc-central-parity-spillover-fade -->
<!-- family_id: mean-reversion-pboc-central-parity-spillover-fad-81292e07 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 8c8029d3c013aec469821395fe6f68332239de13bd2e14db8b9ae9dbb8cf242b -->
# Strategy name
Intraday PBOC Central Parity Spillover Fade

# Source
PBOC/CFETS central parity mechanism: CFETS announces RMB central parity rates at 09:15 Beijing time each working day, formed from market-maker quotes referencing prior close and major-currency moves, with onshore USD/CNY trading in a +/-2% band around it; mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, PBOC central parity spillover fade. The 09:15 Beijing central parity print is read by Asia FX desks as the day's policy signal for the yuan; positioning and hedging in the liquid Asia proxies (USDJPY first) overshoots in thin early-Tokyo liquidity as desks react to the fixing surprise before onshore CNY trading (09:30 Beijing) reveals how much of the signal the band will actually transmit, and the overshoot component partially retraces once onshore trading opens. Family boundary: not Tokyo nakane fix fade (Chinese central-bank parity signal spilling into yen, not Japanese bank customer settlement); not ECB concertation fade (managed-band parity with a policy signal, not a reference rate); not Shanghai session flow fade (the 09:15 fixing print, not Shanghai trading-session flow). Source vs target: USD/CNY central parity (onshore managed FX) vs USDJPY 5m CFD as Asia proxy; transfer rests on regional proxy hedging and is weaker than a CNY instrument (none of the 6 is CNY); differs in currency, session, costs (1bp round trip), microstructure (CFD feed); Chinese holidays traded as weekdays - recorded noise.

# Entry
5-minute bars, UTC clock, weekdays. At the 01:30 UTC bar close only (15 min after the 01:15 UTC parity print): move = close minus 00:30 UTC close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 02:00 UTC on the move since 00:30 UTC; entry_mode 2 = threshold 0.5 x ATR(14) at 01:30 UTC.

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
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
