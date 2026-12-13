<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-kijun-midpoint-deviation-fade -->
<!-- family_id: mean-reversion-range-midpoint-equilibrium-deviat-e0a2e41a -->
<!-- spec_version: baseline -->
<!-- content_sha256: 8a1a915114926e0c8fc81182aeac52639d78d161b497c6dc2f0cc85d49abe4a7 -->
# Strategy name
Intraday Kijun Midpoint Deviation Fade

# Source
Hosoda Ichimoku Kinko Hyo kijun-sen (26-period high/low midpoint as equilibrium); documented midpoint-equilibrium mechanism. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, range-midpoint equilibrium deviation fade. The midpoint of the recent high/low range is a visible equilibrium anchor (50% retracement of the range); a close stretched far from it without a range expansion means one side has pushed price to the range edge where resting interest on the other side concentrates, so price gravitates back toward the midpoint. Family boundary: not Bollinger band fade (anchor is the range midpoint, not a moving average, and the band is ATR-scaled deviation, not standard deviation); not floor pivot fade (rolling intraday midpoint, not prior-day pivot levels); not prior-day level bounce (no calendar level). Source instrument vs target: Japanese equity/FX charting practice vs EURUSD 5m CFD; differs in timeframe (intraday 5m vs daily origin), costs (1bp round trip), microstructure.

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Kijun = (highest high + lowest low of last 26 bars)/2. First bar where close - kijun >= 1.5 x ATR(14) SHORT; first bar where close - kijun <= -1.5 x ATR(14) LONG. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = 52-bar midpoint; entry_mode 2 = threshold 1.0 x ATR.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 20
atr_window: 14
stretch_mult: 1.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
aux_mult: 1.0
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
