<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-asian-equilibrium-anchor-fade -->
<!-- family_id: mean-reversion-overnight-equilibrium-anchor-fade-1e6fe76b -->
<!-- spec_version: baseline -->
<!-- content_sha256: 25a0a7b528d72938e99ec6591f3eb3d0c3db368c5fe816c29304e8e151dde8d6 -->
# Strategy name
Intraday Asian Equilibrium Anchor Fade

# Source
Auction market theory / session value-area practice (Steidlmayer market profile): the overnight Asian session forms a balance area; documented session structure — Asian volatility is systematically suppressed, London open converts the compressed range into directional legs, and excursions away from overnight value that fail to attract follow-through revert to the balance midpoint. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (deviation from the Asian balance anchor) is what carries any edge: Stage 4 iteration entries that change the anchor/window should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, overnight equilibrium anchor fade. During the low-volatility Asian session dealers and commercial flow establish a balance price; the Asian range midpoint is that equilibrium. A London-morning excursion 2x ATR away from it without new information is partly inventory imbalance from the session transition and reverts toward balance. Family boundary: not Asian-range breakdown (no break trigger, fade toward midpoint not continuation); not session-TWAP fade (anchor is the completed Asian balance, not a cumulative session mean); not floor-pivot fade (anchor is today's traded balance, not prior-day H/L/C formula); not London-open drive reversal (deviation from anchor any time 08:00-12:00 UTC, not the 08:00-08:30 drive). Source vs target: FX session structure documented on EURUSD spot vs EURUSD 5m CFD; differs in session definition (00:00-07:00 UTC balance window), costs (1bp round trip), microstructure (CFD feed).

# Entry
5-minute bars, UTC clock. Anchor = midpoint of Asian range (high/low of 00:00-07:00 UTC bars). Between 08:00 and 12:00 UTC, if close - anchor >= 2.0 x ATR(14), SHORT; if <= -2.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = anchor is Asian mean typical price; entry_mode 2 = window 07:00-11:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x risk (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 9
atr_window: 14
stretch_mult: 2.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 0.75
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h session (UTC day), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
