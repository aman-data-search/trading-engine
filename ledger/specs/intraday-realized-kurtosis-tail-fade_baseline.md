<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-realized-kurtosis-tail-fade -->
<!-- family_id: mean-reversion-realized-kurtosis-tail-concentrat-2ac9481e -->
<!-- spec_version: baseline -->
<!-- content_sha256: 068ec4d5e869eb63b1bc0d28ed6871265553cda23dff596b7083f89c4885d9fc -->
# Strategy name
Intraday Realized Kurtosis Tail Fade

# Source
Amaya, Christoffersen, Jacobs and Vasquez (2015), realized moments from intraday returns: realized kurtosis RKurt = N x sum(r^4) / RV^2 measures tail heaviness / jump concentration of the return distribution. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations raising the kurtosis bar or shortening the window should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, realized-kurtosis tail-concentration fade. When a session's move is produced by a few outsized bars rather than steady two-way trade, realized kurtosis spikes: the displacement is jump-driven, liquidity was thin at the jump, and stops/liquidations rather than informed repricing did the work. Jump displacements in otherwise range-bound instruments partially retrace as liquidity refills and forced flow exhausts, so fading the direction of a kurtosis-spike displacement back toward the pre-jump mean harvests the refill. Family boundary: not semivariance asymmetry fade (sign asymmetry of squared returns, second moment split by sign; this is fourth-moment tail concentration regardless of sign); not realized skewness lottery fade (third moment); not jump-share bipower fade (jump variation share of total variation, a variance decomposition, not distributional tail shape); not GARCH standardized shock fade (conditional-volatility-standardized single shock). Source vs target: US equities intraday realized moments vs XAUUSD 5m CFD; differs in session (near-24h CFD vs cash equity session), costs (1 bp round trip), microstructure (CFD feed vs exchange tape, no volume used).

# Entry
5-minute bars, UTC clock, 07:00-19:00 UTC. Compute realized kurtosis over the trailing 48 log returns: RKurt = 48 x sum(r^4) / (sum(r^2))^2. On the bar where RKurt crosses above 6.0 (previous bar at or below), if the 48-bar price move is at least +1.0 x ATR(14) go SHORT; if at most -1.0 x ATR(14) go LONG. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = kurtosis bar raised to 9.0; entry_mode 2 = window shortened to 24 returns.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 10
atr_window: 14
stretch_mult: 1.0
aux_mult: 6.0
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
