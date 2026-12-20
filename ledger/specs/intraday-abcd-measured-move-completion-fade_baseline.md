<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-abcd-measured-move-completion-fade -->
<!-- family_id: mean-reversion-abcd-measured-move-completion-fad-ec2f7afb -->
<!-- spec_version: baseline -->
<!-- content_sha256: 4b1c6c3df3e3d85351810baf7a7020caf8fb88ea5dc7d8d3372c8bac93a1a38e -->
# Strategy name
Intraday ABCD Measured Move Completion Fade

# Source
Harmonic ABCD pattern (Pesavento; Carney): two equal legs AB and CD separated by a Fibonacci retracement BC, with reversal expected at the AB=CD completion point D where measured-move objectives cluster. Published EURUSD tests put the plain pattern near break-even, so the large-leg and first-arrival rejection conditions below are Aman's own feasibility filters. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, ABCD measured-move completion fade. When a directional leg AB, a 0.382-0.886 retracement BC, and a second leg CD reaching the AB=CD projection complete, the move has arrived at the objective where measured-move traders take profit, harmonic limit orders fade, and late breakout flow has no further target to chase; first arrival at D that closes back inside the projection marks objective completion rather than acceptance beyond it, and price rotates back toward C. Family boundary: not Fibonacci deep-retracement cluster fade (the level is the AB=CD leg-equality projection from confirmed swing pivots, not a retracement cluster of a single leg); not double-top breakdown (D is a projected completion beyond B, not a retest of a prior high); not extreme-move reversal (trigger is the four-pivot measured-move structure, not a return multiple). Source vs target: daily/1-hour harmonic pattern tests on equities and EURUSD vs EURUSD 5m CFD; differs in timeframe (swing legs of hours, not days), session (London/NY FX), costs (1bp round trip), microstructure (dealer FX). Swing pivots are 2-bar fractals confirmed 2 bars later, so no pivot is used before it is knowable.

# Entry
5-minute bars, UTC clock, 07:00-19:00 UTC. Confirmed swing pivots (2-bar fractals) within the last 240 bars, alternating high/low, most recent three A, B, C. Bearish completion: A low, B high, C low; AB at least 4.0 x ATR(14); BC retraces 0.382-0.886 of AB; D = C + AB. SHORT on first arrival: prior close below D - 0.25 x ATR(14), current high at least D - 0.25 x ATR(14), current close at or below D. Bullish completion mirrored - LONG. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = no rejection confirm (first arrival close at or below D + 0.25 x ATR(14)); entry_mode 2 = AB at least 6.0 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 4.0
aux_mult: 0.25
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
entry_start_utc: 420
entry_end_utc: 1140
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
