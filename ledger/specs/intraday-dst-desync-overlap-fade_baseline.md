<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-dst-desync-overlap-fade -->
<!-- family_id: mean-reversion-clock-desynchronisation-liquidity-b5f51b02 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 7a0730a75c36c35d56d23612821aa2000495deaa42d4898edb025f8a4a94033c -->
# Strategy name
Intraday Dst Desync Overlap Fade

# Source
Documented US/EU daylight-saving transition asymmetry: the US springs forward on the second Sunday of March and falls back on the first Sunday of November, Europe on the last Sundays of March and October, leaving two-to-three-week shoulder windows each year when the London-New York offset narrows from five hours to four and the peak-liquidity overlap shifts an hour earlier in UTC; execution algorithms' volume curves and desk staffing are calibrated to the normal offset. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The desynchronisation calendar carries any edge: the same entry on normal-offset days is not tested, and within mismatch days a smaller threshold or a later entry should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, clock-desynchronisation liquidity-mismatch fade. During the DST shoulder windows, New York flow arrives an hour earlier relative to London than staffing, VWAP/TWAP volume curves and fixing-hedge schedules assume; the shifted overlap concentrates US order flow against a European book that is thinner than the flow expects, so directional pressure overshoots and partially unwinds as the London close passes and the book rebalances. Fading an unusually large move across the shifted overlap, only on mismatch days, trades that temporary mismatch pressure. Family boundary: not business-hours transition fade (that fades the European session every day; this exists only on the roughly four mismatch weeks a year and keys on the shifted overlap); not London open drive reversal (no opening drive; a calendar-regime condition); not NY lunch liquidity reversal fade (a clock-regime effect, not a midday lull). Source vs target: interbank spot EURUSD session structure vs EURUSD 5m CFD; differs in microstructure (dealer CFD), costs (1bp round trip); US/EU DST dates use the standard rules, date-level approximation.

# Entry
5-minute bars, UTC clock, only on days when US DST status differs from EU DST status. At the 16:00 UTC bar close only: move = close minus 12:00 UTC close (start of the shifted overlap). If move >= +2.0 x ATR(14), SHORT; if move <= -2.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 1.5 x ATR(14); entry_mode 2 = enter 17:00 UTC on the move since 12:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 9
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
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
