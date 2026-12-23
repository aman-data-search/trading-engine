<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-hurricane-disruption-premium-long -->
<!-- family_id: momentum-hurricane-season-supply-disruption-prem-20280062 -->
<!-- spec_version: baseline -->
<!-- content_sha256: cf8ed81ac8e3f7782c559303669871b9d66a4c83c47e7dd31af98aaf7e108c3e -->
# Strategy name
Intraday Hurricane Disruption Premium Long

# Source
EIA/BSEE Gulf hurricane shut-in record and USAEE hurricane landfall study (WTI price increases persist weeks after Gulf landfalls; Gulf about 13% of US crude production, over half of US refining on Gulf Coast). Mechanism only; entry/exit/sizing Aman's own.

# Hypothesis
1. In Aug-Oct peak hurricane season, after a prior session up at least 1% (disruption premium being priced) with price still above prior close at 11:00 ET, USOIL.cash continues up into the close with positive mean net move at the 59-bar horizon, net of 1 bp, on at least one momentum-class instrument, USOIL.cash home.
2. The mechanism-specific condition carries any edge: the weaker-threshold iteration (entry_mode 1) or the alternate-time iteration (entry_mode 2) should not beat the baseline if the stated flow is what drives it.

# Mechanism
Momentum, hurricane-season supply-disruption premium. Gulf storms shut in offshore production and Gulf Coast refining within hours; shut-ins, evacuations and damage assessments unfold over days, so a large up day in peak season is often the first instalment of a multi-day repricing as forecasts, BSEE reports and restart delays arrive, and shorts cover into it. Long only with the move, never fading a storm spike. Family boundary: not refinery restart (spring demand, calendar only, no prior up-day); not EIA/API report fades (scheduled prints, fade); not OPEC overshoot fade. Source vs target: source WTI around landfalls; target USOIL.cash CFD 5m. Differs: session, 1 bp costs, no storm data in OHLC so season plus prior up-day also captures non-storm rallies, main weakness; refinery outages can cut crude demand, partially offsetting.

# Entry
5-minute bars, ET clock. Months Aug-Oct only. At 11:00 ET bar close, if prior session rose at least 1% (prior close vs close before it, prior close approximated bars_per_day-59 bars back) and close above prior close, LONG. Max 1/day. Iterations: entry_mode 1 = prior-session threshold 0.5%; entry_mode 2 = enter 13:00 ET, same conditions.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 59 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 13
atr_window: 14
stretch_mult: 0.01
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
