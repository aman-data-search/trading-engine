<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-realized-skewness-lottery-fade -->
<!-- family_id: mean-reversion-realized-skewness-lottery-demand-c5f32b2b -->
<!-- spec_version: baseline -->
<!-- content_sha256: 4da33084651022af63a92f7105e892a599afa5d071b3a16565abc33399eccbf6 -->
# Strategy name
Intraday Realized Skewness Lottery Fade

# Source
Amaya, Christoffersen, Jacobs & Vasquez (2015, Journal of Financial Economics), realized skewness from intraday returns negatively predicts subsequent returns; lottery-demand interpretation (Bali, Cakici & Whitelaw). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The skewness condition carries any edge: a stricter skewness threshold (entry_mode 1) or shorter window (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, realized-skewness lottery-demand fade. When intraday returns over the last four hours are strongly positively skewed, the move was carried by a few large up-bars — lottery-like payoff chasing / one-sided chasing flow that overpays for upside convexity; that premium unwinds and price reverts. Mirror for negative skewness (capitulation asymmetry). Family boundary: not extreme-move reversal (trigger is the third moment of the return distribution, not move size; a large smooth move has low skewness and does not trigger); not climax range exhaustion (no single-bar range condition); not OU z-score fade (no price-level anchor). Source instrument vs target: weekly cross-section of US equities vs XAUUSD 5m CFD time series; differs in timeframe (intraday), cross-section vs single instrument, costs (1bp round trip), microstructure (gold CFD vs exchange equities).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Realized skewness of the last 48 five-minute log returns, sqrt(48) x sum(r^3) / (sum(r^2))^1.5. First bar with skewness above +1.0 and the 48-bar move above +1.0 x ATR(14) SHORT; first bar with skewness below -1.0 and the 48-bar move below -1.0 x ATR(14) LONG. Crossing bar only, both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = skewness threshold 1.5; entry_mode 2 = 24-bar window.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
atr_window: 14
stretch_mult: 1.0
aux_mult: 1.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
leverage: 10.0
entry_start_utc: 420
entry_end_utc: 1200
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
