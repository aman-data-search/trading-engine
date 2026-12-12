<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-end-of-day-reversal -->
<!-- family_id: mean-reversion-end-of-day-price-pressure-reversa-7b345676 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 10418706c639e10d021b615c6ea7dac8aebd490c992710231498c8563d726c68 -->
# Strategy name
Intraday End Of Day Reversal

# Source
Baltussen, Da & Soebhag, End-of-Day Reversal (working paper, 2025/2026 draft): rest-of-day return negatively predicts last-half-hour return in US stocks; mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (not a generic stretch) is what carries any edge: the Stage 4 iteration entries that weaken the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, end-of-day price-pressure reversal. Attention-induced dip-buying and short-seller risk management near the close push intraday losers up and winners down in the last half hour, reversing the rest-of-day move. Family boundary: not London-fix fade (anchor is the US cash close 16:00 ET and the predictor is the whole rest-of-day move, not a fix window); not overnight fade (position closes before the close, no overnight leg); not first-hour momentum. Source instrument vs target: cross-section of US stocks vs single-instrument XAUUSD CFD — the cross-sectional sort cannot transfer directly, so this tests the time-series analogue (fade own rest-of-day stretch); differs in session, costs (1bp), microstructure (gold dealer/ETF close flow vs equity closing auction).

# Entry
5-minute bars, ET clock. At 15:30 ET only: move = (close - close 72 bars ago, i.e. 09:30 ET)/ATR(14). SHORT when move >= +2.0; LONG when move <= -2.0. Both directions, max 1 trade per ET day. Stage 4 iterations: entry_mode 1 = enter 15:00 ET (move since 09:30); entry_mode 2 = enter 15:45 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 0.5 x risk; time exit 6 bars (16:00 ET close); flatten at first bar of a new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
atr_window: 14
stretch_mult: 2.0
sl_mult: 1.0
tp_mult: 0.5
time_exit_bars: 6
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
