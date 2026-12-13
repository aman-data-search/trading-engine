<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-spread-spike-liquidity-fade -->
<!-- family_id: mean-reversion-liquidity-withdrawal-overshoot-fa-5bb3f4f4 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 9f4d6c1e8d28a37d39b45edcf2fc7578cb4385a61081e96ddb4b7ef4054dcc9d -->
# Strategy name
Intraday Spread Spike Liquidity Fade

# Source
Corwin & Schultz (2012) high-low bid-ask spread estimator, Journal of Finance; liquidity-withdrawal price pressure in market microstructure (Roll 1984 bid-ask bounce). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, liquidity-withdrawal overshoot fade. When the estimated spread suddenly widens relative to its recent baseline, market makers have pulled back and the same order flow moves price further; a directional move made during that thin-book window contains a temporary price-pressure component that unwinds when liquidity returns. The Corwin-Schultz estimator separates the spread component of high-low ranges from volatility using adjacent bars, so a spike in the estimate times the liquidity withdrawal from OHLC alone. Family boundary: not climax range exhaustion fade (trigger is the spread estimate ratio, not range size); not liquidity sweep reclaim (no level sweep/reclaim); not rollover illiquidity spike fade (any intraday liquidity withdrawal 07:00-20:00 UTC, not the daily rollover window); not extreme move reversal (move alone is not the trigger; it must coincide with a spread spike). Source instrument vs target: daily US equities spread estimation vs USOIL.cash 5m CFD; differs in timeframe (estimator applied at 5m frequency, averaged over 6 pairs vs prior 42), costs (1bp round trip assumed, which understates true cost during a spread spike - a stated caveat), microstructure (CFD dealer book vs exchange book).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Corwin-Schultz spread per adjacent bar pair, floored at zero; ratio is mean of last 6 pairs over mean of prior 42 pairs. First bar where the ratio crosses at least 2.0 and the 6-bar move is at least 1.0 x ATR(14) up SHORT; first such bar with the 6-bar move at least 1.0 x ATR(14) down LONG. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = ratio threshold 1.5; entry_mode 2 = move threshold 1.5 x ATR.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 25
atr_window: 14
stretch_mult: 2.0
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
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
