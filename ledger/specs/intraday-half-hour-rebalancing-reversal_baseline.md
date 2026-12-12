<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-half-hour-rebalancing-reversal -->
<!-- family_id: mean-reversion-infrequent-rebalancing-half-hour-dad9b369 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 13c544cb9c3f7d88e03a947a582abe027056640e77633709c9d5b85ace34f341 -->
# Strategy name
Intraday Half Hour Rebalancing Reversal

# Source
Bogousslavsky, Infrequent Rebalancing, Return Autocorrelation, and Seasonality (2015 draft, EPFL/SFI) and Heston, Korajczyk & Sadka (2010) intraday periodicity; mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (not a generic stretch) is what carries any edge: the Stage 4 iteration entries that weaken the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, infrequent-rebalancing half-hour reversal. Only a subset of agents rebalances in any half-hour, so a large half-hour move partly reflects temporary liquidity pressure from that subset; at the next rebalancing boundary the pressure unwinds and the move reverses. Family boundary: not extreme-move reversal (trigger is the clock-aligned half-hour return, not any large bar; horizon is the next half-hour); not consecutive-streak or engulfing (no candle pattern); not first-hour momentum (fades, all day, both directions). Source instrument vs target: NYSE half-hour stock returns vs USDJPY 5m CFD; differs in session (near-24h FX vs cash hours), costs (1bp), microstructure (dealer FX vs equity rebalancing flow) — transfer is a hypothesis, tested in sandbox.

# Entry
5-minute bars, UTC clock. At half-hour marks only (minute % 30 == 0): move = (close - close 6 bars ago)/ATR(14). SHORT when move >= +1.5 (fade up-move); LONG when move <= -1.5. Both directions, max 1 trade per UTC day. Stage 4 iterations: entry_mode 1 = same 6-bar fade on any bar (no clock alignment); entry_mode 2 = fade the prior 12-bar (hour) move at hour marks.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x risk; time exit 6 bars (next half-hour); flatten at first bar of a new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
atr_window: 14
stretch_mult: 1.5
sl_mult: 1.0
tp_mult: 1.0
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
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
