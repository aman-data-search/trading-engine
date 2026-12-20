<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-china-pmi-spillover-fade -->
<!-- family_id: mean-reversion-china-pmi-thin-book-spillover-ove-f16f4123 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 9a8e2670740b53a178d021ba9b1dd7c966dd5885e5987b16b7f3aef8e5a29df9 -->
# Strategy name
Intraday China PMI Spillover Fade

# Source
China National Bureau of Statistics official PMI release calendar: manufacturing PMI published 09:30 Beijing time (01:30 UTC) on the last day of the month it covers, weekends included, with February sometimes shifted for Spring Festival. China is the world's largest crude importer and second-largest consumer, so the first broad monthly reading of Chinese factory activity moves crude demand expectations. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, China PMI thin-book spillover overshoot fade. The NBS PMI lands at 01:30 UTC, in the thinnest part of the crude session, when European and US desks are absent and Asian headline flow dominates a shallow book. A PMI surprise reprices Chinese demand expectations immediately, but the first hour's move in crude is amplified by thin liquidity and by proxy hedging in the most liquid Asian-hours instrument; as liquidity returns toward the European morning, the part of the move that was liquidity amplification rather than information partially retraces. Family boundary: not ISM manufacturing overshoot (US release in deep US liquidity; here the thin-book Asian-hours amplification is the mechanism); not Shanghai session flow fade (that is recurring session flow, not a scheduled data release); not EIA/API inventory spike fade (supply data, US hours). Source vs target: NBS PMI as a China demand signal for crude futures vs USOIL.cash 5m CFD; differs in session (01:30 UTC release), costs (1bp round trip), microstructure (CFD feed vs NYMEX). Frozen simplification: release day is the last calendar day of the month by rule; February releases shifted for Spring Festival in some years are approximated by the same rule.

# Entry
5-minute bars, UTC clock. Last calendar day of the month only, entry at 02:30 UTC (60 minutes after the 01:30 UTC release): if the close has moved at least 2.0 x ATR(14) from the close 5 minutes before the release (01:25 UTC), fade it - SHORT after an up-move, LONG after a down-move - at that bar's close. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter at 03:30 UTC instead; entry_mode 2 = lower threshold 1.2 x ATR(14) at 02:30 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 10
atr_window: 14
stretch_mult: 2.0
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
