<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-winter-heating-demand-long -->
<!-- family_id: momentum-winter-heating-demand-pull-in-deep-wint-68171efe -->
<!-- spec_version: baseline -->
<!-- content_sha256: 9a85e358c530401499c3bc4b64ecf8a710c83a50dbc2554bd95aea3b9d4d197c -->
# Strategy name
Intraday Winter Heating Demand Long

# Source
EIA winter fuels / heating-oil seasonality (distillate demand peaks Oct-Mar, cold-snap demand inelastic, heating oil is the same distillate as diesel and pulls crude runs). Mechanism only; entry/exit/sizing Aman's own.

# Hypothesis
1. In Dec-Feb, a USOIL.cash morning already up at least 0.3% by 11:00 ET continues into the close with positive mean net move at the 59-bar horizon, net of 1 bp, on at least one momentum-class instrument, USOIL.cash home.
2. The mechanism-specific condition carries any edge: the weaker-threshold iteration (entry_mode 1) or the alternate-time iteration (entry_mode 2) should not beat the baseline if the stated flow is what drives it.

# Mechanism
Momentum, winter heating-demand pull. In deep winter, Northeast heating-oil and diesel demand is weather-driven and price-inelastic; cold forecasts arriving in the morning force distributors, utilities and refiners to secure distillate and crude runs through the day, and short covering adds to it. A strong winter morning up-move is the footprint of that demand repricing, persisting intraday as forecasts update. Long only with the move. Family boundary: not refinery restart (spring driving-season, calendar only); not hurricane premium (Aug-Oct supply disruption, prior-day trigger); not natgas storage spillover fade (scheduled print, fade). Source vs target: source heating oil/distillate and WTI; target USOIL.cash CFD 5m. Differs: session, 1 bp costs, crude is an imperfect proxy for distillate cracks and no temperature data in OHLC, main weakness.

# Entry
5-minute bars, ET clock. Months Dec-Feb only. At 11:00 ET bar close, if close at least 0.3% above 09:30 ET bar close (18 bars back), LONG. Max 1/day. Iterations: entry_mode 1 = threshold 0.15%; entry_mode 2 = enter 13:00 ET (42 bars back), same 0.3%.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 59 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 15
atr_window: 14
stretch_mult: 0.003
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
