<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-liquidity-sweep-reclaim-fade -->
<!-- family_id: mean-reversion-stop-cluster-sweep-and-reclaim-re-da8cea3c -->
<!-- spec_version: baseline -->
<!-- content_sha256: a84337e226fa4490f3355fbbd59a9458a9aeda03e64137c4546038969a28920d -->
# Strategy name
Intraday Liquidity Sweep Reclaim Fade

# Source
Wyckoff spring/upthrust and modern liquidity-sweep literature: stops cluster beyond obvious range extremes; a wick through the extreme that closes back inside has harvested those stops without acceptance. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, stop-cluster sweep and reclaim. Resting stop losses and breakout orders sit just beyond the prior four hours' high/low. A bar that wicks well beyond that extreme but closes back inside has triggered the forced flow and found no follow-through; breakout entrants are trapped and their covering, plus the absence of initiative trade beyond the level, rotates price back into the range. Family boundary: not broken-level retest failure (that enters on a retest rejection after a closing break, momentum direction; this fades a same-bar wick reclaim, opposite direction); not 2B failed breakout (anchor is the rolling 4-hour extreme and trigger is wick depth plus reclaim close, not a swing double top); not prior-day level bounce (rolling intraday extreme, not calendar level). Source instrument vs target: equity/futures range extremes vs USOIL.cash 5m CFD; differs in session (07:00-20:00 UTC), costs (1bp round trip), microstructure (CFD feed vs CME WTI).

# Entry
5-minute bars, UTC clock, entries 07:00-20:00 UTC. Prior range = high/low of the previous 48 bars excluding current. If current high exceeds prior high by more than 0.2 x ATR(14) and current close is back below prior high, SHORT; mirror LONG on a swept low. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = prior 24 bars; entry_mode 2 = sweep depth 0.5 x ATR.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 14
atr_window: 14
stretch_mult: 0.2
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
aux_mult: 0.5
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
