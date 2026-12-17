<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-regression-residual-detrended-fade -->
<!-- family_id: mean-reversion-detrended-residual-fade-regressin-5e3a2c6b -->
<!-- spec_version: baseline -->
<!-- content_sha256: f6b34d88cb9bc030951f440326f31b92228fe01721d19d43e67249a435fa6ade -->
# Strategy name
Intraday Regression Residual Detrended Fade

# Source
Residual mean-reversion / statistical-arbitrage literature (Avellaneda & Lee 2010): the component of price unexplained by its systematic part is flow-driven and mean-reverts. Here the systematic part is the intraday linear drift itself. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, detrended-residual fade. Regressing closes on time over 48 bars removes the session drift; a residual beyond 2 residual standard deviations is price stretched away from its own drift path by temporary flow, and the residual - not the raw price - is the stationary object that reverts. Family boundary: not Bollinger-band fade (anchor is a fitted drift line and residual dispersion, not a moving mean plus price sigma); not Kalman fair-value fade (no state-space filter; plain OLS detrending); not OU half-life z-score fade (no OU fit; residual z against drift); not Kijun midpoint fade (no midpoint anchor). Source vs target: daily equity stat-arb residuals vs USDJPY 5m CFD; differs in timeframe, session (Tokyo/London/NY), costs (1bp), microstructure (dealer FX).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. OLS of closes on bar index over the last 48 bars; residual z = last residual / residual std. SHORT on fresh cross z >= +2.0 (prior bar z < +2.0), LONG on fresh cross z <= -2.0. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = 96-bar window; entry_mode 2 = z threshold 2.5.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
atr_window: 14
stretch_mult: 2.0
aux_mult: 48.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
entry_start_utc: 420
entry_end_utc: 1200
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
