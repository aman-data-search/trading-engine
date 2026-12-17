<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-permutation-entropy-collapse-fade -->
<!-- family_id: mean-reversion-permutation-entropy-collapse-exha-af912cb2 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 6c3d09c3eaf959a1b3b7c3305de0babbceb28e9486b2ea256a54d29c7dd3b1be -->
# Strategy name
Intraday Permutation-Entropy Collapse Fade

# Source
Bandt & Pompe (2002), Permutation Entropy: A Natural Complexity Measure for Time Series, Physical Review Letters 88, 174102; entropy-as-market-state literature (low ordinal-pattern entropy = ordered/predictable path). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, permutation-entropy collapse exhaustion fade. When one-sided flow dominates, the ordinal pattern of closes becomes mechanically ordered and permutation entropy (m=3) collapses; combined with a stretched 36-bar move, that ordered path marks crowded, late flow with few marginal participants left in that direction, so the stretch rotates back. Family boundary: not Hawkes intensity exhaustion (ordinal-pattern complexity of closes, not decayed count of large bars); not efficiency-ratio regime range fade (entropy of pattern distribution, not net/path ratio, and traded as exhaustion at stretch not range regime); not variance-ratio antipersistence (no return autocorrelation ratio). Source vs target: general time-series complexity measure vs USDJPY 5m CFD; differs in timeframe and microstructure, costs 1bp round trip.

# Entry
5-minute bars, UTC 07:00-20:00. Move = close minus close 36 bars ago; normalized permutation entropy (m=3, 6 ordinal patterns) over the last 36 closes. If move >= +2.0 x ATR(14) and entropy <= 0.85, SHORT; if move <= -2.0 x ATR(14) and entropy <= 0.85, LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = 24-bar entropy window; entry_mode 2 = entropy threshold 0.92 x 0.85.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 9
atr_window: 14
stretch_mult: 2.0
aux_mult: 0.85
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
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
