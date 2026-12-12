<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-eia-inventory-spike-fade -->
<!-- family_id: mean-reversion-scheduled-news-spike-fade-the-fir-cb293783 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 0627431f87635e9572ca2dd0e31c75dea4c92a4a4b6d1189ac64bd220b929e45 -->
# Strategy name
Intraday EIA Inventory Spike Fade

# Source
EIA Weekly Petroleum Status Report (Wednesdays 10:30 ET) as scheduled inventory news; scheduled-news overreaction/liquidity mechanism. Entry/exit/sizing are Aman's own; no inventory values are used, OHLC + time only.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (not a generic stretch) is what carries any edge: the Stage 4 iteration entries that weaken the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, scheduled-news spike fade. The first minutes after the EIA release concentrate algorithmic headline trading on the crude stock number before gasoline/distillate/Cushing detail is digested; an outsized first-15-minute move overshoots the full-report implication and partly retraces within the hour. Family boundary: not extreme-move reversal (trigger is a named scheduled release at a fixed ET time on Wednesdays only, not any large move); not NR7/range expansion (no volatility pattern, fades the news move). Source instrument vs target: WTI futures reaction to EIA vs USOIL.cash CFD; differs in contract roll, session, costs (1bp), microstructure (CFD spread widening at release). Holiday weeks when EIA shifts to Thursday are traded as Wednesdays anyway — a known noise source, recorded not hidden.

# Entry
5-minute bars, ET clock, Wednesdays only. At 10:45 ET: move = (close - close 3 bars ago, i.e. 10:30 ET)/ATR(14). SHORT when move >= +1.5; LONG when move <= -1.5. Both directions, max 1 trade per ET day. Stage 4 iterations: entry_mode 1 = enter 11:00 ET on the 30-minute post-release move; entry_mode 2 = same 10:45 entry with threshold 0.75 x stretch.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x risk; time exit 12 bars (1 hour); flatten at first bar of a new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
atr_window: 14
stretch_mult: 1.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 12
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
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
