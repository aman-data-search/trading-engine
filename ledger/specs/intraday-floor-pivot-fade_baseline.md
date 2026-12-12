<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-floor-pivot-fade -->
<!-- family_id: mean-reversion-coordinated-floor-pivot-level-fad-37a1ed70 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 36544133d7f29cb6226f5822bdf476b4a63ed3eb9f20d99cd093ba8301036a08 -->
# Strategy name
Intraday Floor Pivot Fade

# Source
Floor-trader pivot points (Person 2004, A Complete Guide to Technical Trading Tactics; standard pivot formula P=(H+L+C)/3); mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (not a generic stretch) is what carries any edge: the Stage 4 iteration entries that weaken the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, coordinated floor-pivot level fade. Pivots are computed identically by every floor/screen trader before the session, so resting orders coordinate at S2/R2; a rejected touch of S2/R2 means the coordinated flow absorbed the probe and price reverts toward the pivot. Family boundary: not prior-day level bounce (levels are formula-derived S2/R2, typically beyond prior extremes, not the prior high/low themselves; causal story is coordinated computed levels, not trapped positions at extremes); not round-number fade (levels are not round figures); not broken-level retest (no break+retest). Source instrument vs target: equity/futures floor pivots vs EURUSD 5m CFD with UTC-day prior H/L/C; differs in day definition (UTC vs exchange session), costs (1bp), microstructure (screen FX vs pit).

# Entry
5-minute bars, UTC clock. Prior UTC day H/L/C by bars_per_day slice; P=(H+L+C)/3, S2=P-(H-L), R2=P+(H-L). LONG when bar low touches S2 within 0.25 x ATR(14) and closes above S2; SHORT symmetrically at R2. Both directions, max 1 trade per UTC day. Stage 4 iterations: entry_mode 1 = touch without rejection; entry_mode 2 = fade S1/R1 instead of S2/R2.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x risk; time exit 24 bars; flatten at first bar of a new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 2.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 0.25
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01
time_exit cutoff: time_exit_bars bars after entry

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
