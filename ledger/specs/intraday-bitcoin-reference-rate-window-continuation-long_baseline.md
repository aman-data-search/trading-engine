<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-bitcoin-reference-rate-window-continuation-long -->
<!-- family_id: momentum-microstructure-benchmark-flow-desks-hed-ad1bdee8 -->
<!-- spec_version: baseline -->
<!-- content_sha256: e086ffe1f63843aa7ab8a42c65b76d72b85519c9c1cd239627df286c49dd0fa5 -->
# Strategy name
Intraday Bitcoin Reference Rate Window Continuation Long

# Source
CME CF Bitcoin Reference Rate methodology (CF Benchmarks: 15:00-16:00 London calculation window, 12 five-minute partitions, volume-weighted median per partition, equally weighted average; CME bitcoin futures settle to the BRR). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The long entry below has positive expectancy net of 1 bp round-trip costs on BTCUSD in sandbox and validation.
2. The calculation-window clock carries any edge: entries outside the 15:00-16:00 London window should not beat the baseline if benchmark replication flow is real.

# Mechanism
Momentum, microstructure benchmark flow. Desks hedging or replicating the BRR must trade across the 15:00-16:00 London window, one twelfth of size per equally weighted partition, so benchmark-linked flow is mechanically concentrated in that hour every day. Signature: timing clock 15:00-16:00 London is observed (published methodology); directional continuation following the pre-window move is inferred (creation/hedging flow chases strength; net sign unobserved, weakest link). Generic null: a 15:00 London long after an up day is generic momentum at a clock; the signature adds entry at window open, exit at window close, the London clock itself (DST-correct rather than a fixed ET hour), and a predictor measured to the window open. Family boundary: not LBMA auction flow (crypto reference-rate partitions, not a precious-metal auction); not funding-rate reset (no perpetual payment); not basis-arbitrage spot buying (no basis condition, window clock only). Source vs target: constituent spot exchanges / CME futures vs BTCUSD CFD; differs in session (CFD 23/5), costs (1 bp round trip), microstructure (benchmark flow unobserved in CFD OHLC).

# Entry
5-minute bars, London clock, every trading day. At the 15:00 London bar close, pre-window return = close / close at prior trading day 16:00 London - 1; if return > 0.50% LONG at that close. Max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 14:30 London same trigger; entry_mode 2 = threshold 0.00% at 15:00 London.

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.5 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit at 16:00 London (12 bars); flatten new London day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10. point_val 1.0.

# Parameters
mechanism: 27
atr_window: 14
stretch_mult: 0.005
aux_mult: 0.0
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 12
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 900
entry_end_et: 900
time_exit_et: 960
leverage: 10.0
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: BTCUSD. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target recorded in Mechanism.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), London clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
