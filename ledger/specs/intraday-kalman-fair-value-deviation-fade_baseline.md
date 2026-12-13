<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-kalman-fair-value-deviation-fade -->
<!-- family_id: mean-reversion-latent-fair-value-deviation-fade-596329b4 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 73bb6610bbeedddcf0a8ff870cfa86dc8ea010b170f2629de721c26f19b0c662 -->
# Strategy name
Intraday Kalman Fair Value Deviation Fade

# Source
Kalman (1960) state-space filtering; statistical-arbitrage fair-value estimation with Kalman filters (e.g. conditional factor model stat arb, arXiv 2023). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, latent fair-value deviation fade. Observed price is a noisy measurement of a slowly drifting latent fair value; a Kalman local-level filter separates the two by signal-to-noise ratio rather than a fixed window. A close far from the filtered level is mostly measurement noise / temporary price pressure, not a fair-value jump, and reverts toward the level. Family boundary: not Bollinger band fade (anchor is a recursively estimated latent state with no fixed window and no sigma band); not session TWAP fade (anchor updates by Kalman gain, not cumulative session mean); not kijun midpoint fade (no range midpoint); not OU z-score fade (no half-life condition, deviation measured in ATR from the filtered level). Source instrument vs target: daily US equities stat arb / EURUSD studies vs EURUSD 5m CFD; differs in timeframe (intraday), costs (1bp round trip), microstructure (single instrument, no factor model).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Kalman local-level filter over the last 200 closes up to the previous bar, measurement variance ATR(14)^2, process variance 0.001 x measurement variance. First bar closing at least 1.5 x ATR(14) above the filtered level SHORT; first bar closing at least 1.5 x ATR(14) below it LONG (crossing bar only). Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = process variance ratio 0.01 (faster level); entry_mode 2 = threshold 1.0 x ATR.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 22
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
