<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-inside-bar-false-breakout-fade -->
<!-- family_id: mean-reversion-inside-bar-false-breakout-hikkake-e217e8c9 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 969c6507975e5c58e888242a95703d95d544e1e06c833de253d821e3c057fa1d -->
# Strategy name
Intraday Inside Bar False Breakout Fade

# Source
Hikkake pattern (Chesler, Quantifying Market Deception, 2003) and inside-bar false-breakout literature: an inside bar marks volatility contraction with breakout stops clustered both sides; a break that immediately fails traps breakout flow whose exits fuel the reversal. Published futures tests put the plain pattern near break-even, so the mother-bar expansion condition below is Aman's own feasibility filter. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, inside-bar false-breakout (hikkake) trapped-flow fade. A wide mother bar followed by an inside bar is a volatility contraction after expansion: breakout stops and breakout entries cluster just outside the inside bar's range while two-sided trade pauses. When price breaks one side and then closes through the opposite side of the inside bar within one bar, the breakout flow is trapped on the wrong side and its forced exits, plus the stops beyond the other side, rotate price back through the contraction range. Family boundary: not NR7 volatility-expansion momentum (opposite sign - this fades the failed break after contraction, it does not enter with the expansion); not liquidity sweep reclaim (the trapped level is the inside bar's own range after a mother-bar contraction, not a prior session extreme sweep); not 2B failed breakout (no double-top level structure; the trigger is the two-bar contraction sequence). Source vs target: daily futures hikkake tests vs EURUSD 5m CFD; differs in timeframe (days to 5 minutes), session (London/NY FX), costs (1bp round trip), microstructure (dealer FX, no central order book).

# Entry
5-minute bars, UTC clock, 07:00-19:00 UTC. Sequence over bars m (mother), m+1 (inside), m+2 (break), i=m+3 (confirm): mother range at least 1.0 x ATR(14); inside bar high below mother high and low above mother low, inside range at most 0.6 x mother range. Upside trap: break bar high above inside high, confirm bar close below inside low - SHORT at confirm close. Downside trap mirrored - LONG. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = weaker confirm (close back inside the inside bar's range only); entry_mode 2 = mother range at least 1.5 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
atr_window: 14
stretch_mult: 1.0
aux_mult: 0.6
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
