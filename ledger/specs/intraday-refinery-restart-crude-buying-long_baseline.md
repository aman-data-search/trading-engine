<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-refinery-restart-crude-buying-long -->
<!-- family_id: momentum-refinery-restart-seasonal-crude-buying-c84d8b29 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 16321c2bd58092cca42e4b9d7c27c1e7c613a5095ab2a6b6b64280a3003914d3 -->
# Strategy name
Intraday Refinery Restart Crude Buying Long

# Source
EIA Today in Energy on spring refinery maintenance and summer gasoline demand; Stock Trader's Almanac seasonal crude pattern (mid-February to mid-May) as summarised in free secondary sources; Quayyoum et al., Seasonality in crude oil returns. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 59-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The seasonal window plus morning-strength confirmation carries any edge: an unconditional entry in the window (entry_mode 1) or a later 13:00 ET entry (entry_mode 2) should not beat the baseline if refinery-restart buying is the flow being ridden.

# Mechanism
Momentum, refinery-restart seasonal crude buying. US refineries shut for maintenance in late winter, then restart in spring and must buy crude to build summer-grade gasoline ahead of the Memorial Day to Labor Day driving season, when gasoline demand peaks. That crude buying is physical, calendar-scheduled and relatively price-insensitive: a refinery that has restarted needs feedstock regardless of the day's price. On spring days when the morning session already shows buying pressure, part of that pressure is the restart bid working through US commercial hours, and it should persist into the afternoon rather than reverse. Family boundary: not EIA/API inventory spike fade (no inventory release, no fade; calendar physical demand, long continuation); not WTI expiry liquidation fade (no expiry calendar); not hedging-pressure level fade (no price-level trigger; the trigger is the season plus morning strength); not OPEC overshoot fade (no OPEC event). Source vs target: source is NYMEX WTI futures and US refinery crude intake; target USOIL.cash CFD 5-minute bars. What differs: session (CFD 23/5 vs NYMEX hours; 11:00 ET approximates late-morning US commercial flow), costs (1 bp round trip), microstructure (no refinery-intake data in OHLC — the calendar window plus morning strength is a proxy that also captures generic spring momentum, the main weakness; the seasonal effect is documented mainly at multi-week horizon, so the intraday slice may be too small to survive costs).

# Entry
5-minute bars, ET clock. In the seasonal window 15 February to 15 May inclusive, at the 11:00 ET bar close: if close is at least +0.2% above the 09:30 ET close (18 bars back), LONG. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = unconditional long at 11:00 ET in the window; entry_mode 2 = enter 13:00 ET with the same +0.2% condition measured from the 09:30 ET close (42 bars back).

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 59 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 6
atr_window: 14
stretch_mult: 0.002
aux_mult: 0.0
sl_mult: 2.0
tp_mult: 3.0
time_exit_bars: 59
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 660
entry_end_et: 660
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: USOIL.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
