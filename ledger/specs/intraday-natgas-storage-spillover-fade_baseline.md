<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-natgas-storage-spillover-fade -->
<!-- family_id: mean-reversion-natural-gas-storage-report-spillo-72cf4bb6 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 32b72d5af703bc91f2296a52e17797b9f0266ce63c6dcedba46d70a674290d83 -->
# Strategy name
Intraday Natgas Storage Spillover Fade

# Source
EIA Weekly Natural Gas Storage Report (Thursdays 10:30 ET) and energy-complex spillover: crude and natural gas are traded by overlapping energy desks and basket algorithms despite different fundamentals (gas = weather/storage, crude = global supply/demand), so a gas headline move drags crude in the first minutes. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, natural-gas storage report spillover fade into crude. The Thursday 10:30 ET gas storage number is a Henry Hub weather/storage event with almost no direct implication for global crude balances, but energy-complex algorithms and cross-margin liquidation transmit the first gas move into WTI; that spillover component in crude is flow, not information, and should retrace within the hour as crude traders re-price on crude fundamentals. Family boundary: not EIA petroleum inventory spike fade (the release is the gas report, the traded instrument is crude, and the claim is cross-commodity spillover, not digestion of crude detail); not API petroleum report fade (different report, different day/time, spillover not own-market); not extreme-move reversal (trigger is the named Thursday 10:30 ET release). Source vs target: NYMEX Henry Hub reaction and WTI futures spillover vs USOIL.cash 5m CFD; differs in session (release-time entry), costs (1bp round trip; release spreads wider in reality, recorded caveat), microstructure (CFD feed). Holiday weeks when EIA shifts the gas report are traded as Thursdays anyway, a known noise source recorded not hidden.

# Entry
5-minute bars, ET clock, Thursdays only. At the 10:45 ET bar close: move = close minus 10:30 ET close. If move >= +1.5 x ATR(14), SHORT; if move <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 11:00 ET on the move since 10:30 ET; entry_mode 2 = threshold 1.0 x ATR(14) at 10:45 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
atr_window: 14
stretch_mult: 1.5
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
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
