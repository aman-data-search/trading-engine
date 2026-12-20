<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-semivariance-asymmetry-fade -->
<!-- family_id: mean-reversion-realized-semivariance-asymmetry-f-df87a13d -->
<!-- spec_version: baseline -->
<!-- content_sha256: 3e6b515f7bfffe198767b76481dafe386cfcc6a30091c7a20238910a6d048d8a -->
# Strategy name
Intraday Semivariance Asymmetry Fade

# Source
Realized semivariance literature (Barndorff-Nielsen, Kinnebrock & Shephard 2010; Bollerslev, Li & Zhao realized semibetas; Liu et al. 2023, time-series momentum reversal and realized semivariance in commodity futures): the split of realized variance into upside and downside semivariance carries information about one-sided price pressure and subsequent reversal. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, realized semivariance asymmetry fade. When almost all of the last four hours' realized variance came from same-signed bars, the move was one-sided forced/chasing flow rather than two-sided price discovery; liquidity providers who absorbed that flow hold skewed inventory and shade prices back, so the move partially retraces. The trigger is the variance split, not the move size: a large two-sided move has balanced semivariances and does not trigger. Family boundary: not realized skewness lottery fade (second-moment sign split, not third moment; a few large bars with offsetting variance do not trigger the same way); not jump-share bipower fade (no jump/diffusion decomposition); not GARCH standardized shock fade (no conditional-volatility model); not streak exhaustion (variance-weighted, not bar count). Source vs target: equity/commodity-futures realized-variance studies vs XAUUSD 5m CFD time series; differs in timeframe (intraday 4-hour window), cross-section vs single instrument, costs (1bp round trip), microstructure (gold CFD vs exchange futures).

# Entry
5-minute bars, UTC clock, 07:00-19:00 UTC. Over the last 48 five-minute log returns: RS+ = sum of squared positive returns, RS- = sum of squared negative returns, asymmetry = (RS+ - RS-) / (RS+ + RS-). First bar where asymmetry crosses above +0.6 with the 48-bar move above +1.0 x ATR(14): SHORT. First bar where asymmetry crosses below -0.6 with the 48-bar move below -1.0 x ATR(14): LONG. Crossing bar only, both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = asymmetry threshold 0.75; entry_mode 2 = 24-bar window.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
