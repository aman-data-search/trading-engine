<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-range-close-vol-divergence-fade -->
<!-- family_id: mean-reversion-range-vs-close-volatility-diverge-274c56ef -->
<!-- spec_version: baseline -->
<!-- content_sha256: 0c799bc1723483167e44f0a3329655425cfa0e0d2c9792458918fdcbf5720f9a -->
# Strategy name
Intraday Range Close Vol Divergence Fade

# Source
Parkinson (1980) and Garman-Klass (1980) range-based volatility estimators vs close-to-close volatility; Becker, highs/lows and overreaction in intraday price movements (upside/downside volatility ratios react sensitively to non-persistent, overreacting price changes; under an Ornstein-Uhlenbeck log-price process intraday upside/downside volatility are increased). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, range-vs-close volatility divergence (auction overreaction) fade. Under driftless Brownian motion the Parkinson range estimator and the close-to-close estimator agree in expectation. When range volatility runs far above close-to-close volatility over several hours, the auction has repeatedly explored extremes that closes refused to ratify: excursions are non-persistent overreactions being corrected within the bar, the signature of a mean-reverting (Ornstein-Uhlenbeck-like) intraday regime rather than an information-driven trend. In that regime, a close stretched far from the window mean is more likely overreaction than repricing, so fading it toward the mean is paid. Family boundary: not GARCH standardized-shock fade (no conditional-variance model; the signal is the ratio of two estimators); not realized kurtosis/skewness fade (no return-distribution moments); not variance-ratio antipersistence (no multi-horizon return variance scaling); not Bollinger band fade (the stretch alone is not the signal - the estimator-divergence regime gate is). Source vs target: estimator literature on equities/FX vs XAUUSD 5m CFD, where stop-run excursions in gold frequently leave closes unmoved; differs in session (near-24h), costs (1bp round trip), microstructure (CFD dealer feed).

# Entry
5-minute bars, UTC clock, 07:00-19:00 UTC. Over the last 48 bars compute Parkinson volatility (mean of (ln(H/L))^2 / (4 ln 2), square root) and close-to-close volatility (root mean squared log close return). Baseline: ratio at least 1.6 AND close at least 2.0 x ATR(14) from the 48-bar mean close; fade toward the mean - SHORT above it, LONG below it - at that bar's close. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = ratio threshold 0.8 x baseline (1.28); entry_mode 2 = 24-bar estimation window instead of 48.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 8
atr_window: 14
stretch_mult: 1.6
aux_mult: 2.0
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
