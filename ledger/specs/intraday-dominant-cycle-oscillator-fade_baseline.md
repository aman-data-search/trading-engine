<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-dominant-cycle-oscillator-fade -->
<!-- family_id: mean-reversion-dominant-cycle-oscillator-fade-re-f84fd470 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 7dd8b366313a3e8950f7364a610ee2142bdefeba89fb05a90157af57f0710ca5 -->
# Strategy name
Intraday Dominant Cycle Oscillator Fade

# Source
Ehlers, Rocket Science for Traders / Cycle Analytics for Traders: price = trend + dominant cycle; a detrended, power-normalised oscillator isolates the cyclic component, whose extremes mark cycle turning points in cycle mode. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, dominant-cycle oscillator fade. Removing a 24-bar mean detrends price; normalising the detrended value by its own recent RMS power gives a bounded cycle-phase oscillator. A fresh push to an oscillator extreme means the cyclic component - not the trend - is at its amplitude peak, and in cycle mode the next half-cycle rotates back toward the trend line. Family boundary: not Bollinger-band fade (anchor is detrended cycle amplitude normalised by its own power, not a mean plus price sigma band); not regression-residual fade (no OLS drift fit; mean detrending plus power normalisation); not RSI2/TD9 (no momentum oscillator or count); not Kalman fade (no state-space fair value). Source vs target: Ehlers' futures/equity cycle work vs USDJPY 5m CFD (yen crosses show session-driven cyclic flow Tokyo/London/NY); differs in session (near-24h UTC), costs (1bp round trip), microstructure (dealer FX, no volume); fixed 24-bar detrend instead of Hilbert dominant-period estimation is the documented simplification under test.

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Detrended d[i] = close[i] - mean(close[i-23..i]). Power = RMS of d over last 48 bars. Oscillator = d[i]/power. SHORT on fresh cross oscillator >= +1.2 (prior bar below), LONG on fresh cross <= -1.2. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = threshold 0.9; entry_mode 2 = 36-bar detrend mean.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 8
atr_window: 14
stretch_mult: 1.2
aux_mult: 24.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
entry_start_utc: 420
entry_end_utc: 1200
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
