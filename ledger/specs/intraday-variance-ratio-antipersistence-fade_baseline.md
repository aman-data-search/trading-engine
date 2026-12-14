<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-variance-ratio-antipersistence-fade -->
<!-- family_id: mean-reversion-variance-ratio-anti-persistence-r-140e6fbc -->
<!-- spec_version: baseline -->
<!-- content_sha256: 9f59cccec86af19bff4349f7045c20773da4f54e6488f0d132e83fe724bc9c44 -->
# Strategy name
Intraday Variance Ratio Antipersistence Fade

# Source
Lo & MacKinlay (1988) variance-ratio test; intraday anti-persistence in high-frequency futures (Hurst/variance-ratio literature: intraday returns anti-persistent, daily near random walk). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The anti-persistence condition carries any edge: a stricter variance-ratio bar (entry_mode 1) or longer aggregation (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, variance-ratio anti-persistence regime fade. When the variance of 30-minute returns grows materially slower than six times the 5-minute variance, successive returns are negatively autocorrelated: order-flow pressure is being absorbed and partially undone bar to bar rather than impounded as information. A directional stretch inside that regime is therefore more likely temporary pressure than repricing, and fading it harvests the negative autocorrelation. Family boundary: not OU half-life z-score fade (no price-level anchor or half-life; the trigger is the scaling of variance across horizons); not Kalman fair-value deviation (no state-space fair value); not Bollinger fade (no band deviation); not RSI2 (no oscillator level). Source instrument vs target: equity-index futures / FX intraday persistence studies vs EURUSD 5m CFD; differs in costs (1bp round trip), microstructure (dealer CFD vs exchange/interbank), estimator uses raw second moments (zero-mean approximation) over a rolling 8-hour window.

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Variance ratio VR(6) = mean squared overlapping 6-bar log return over the last 96 bars divided by 6 x mean squared 1-bar log return. First bar with VR(6) below 0.70 and the 12-bar move at least +1.0 x ATR(14) SHORT; first such bar with the 12-bar move at most -1.0 x ATR(14) LONG. Crossing bar only, both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = VR threshold 0.55; entry_mode 2 = VR(12) aggregation.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 7
atr_window: 14
stretch_mult: 0.70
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
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
