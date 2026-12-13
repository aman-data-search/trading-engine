<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-ny-lunch-liquidity-reversal-fade -->
<!-- family_id: mean-reversion-midday-liquidity-trough-reversal-6bd9397e -->
<!-- spec_version: baseline -->
<!-- content_sha256: 479dc5338674181e28769b6b0978860d308dda2ef72ef0176394b37a0be15fec -->
# Strategy name
Intraday Ny Lunch Liquidity Reversal Fade

# Source
Admati & Pfleiderer (1988) theory of intraday patterns; Jain & Joh (1988) hourly NYSE volume/return patterns; documented US lunch-hour liquidity trough and Quantpedia lunch effect in US indices. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, midday liquidity-trough reversal. Intraday volume is U-shaped: discretionary traders cluster at the open and close where the book is deepest, Europe closes late NY morning, and the lunch window is left thin. A large morning move pushed into that thinning book partly reflects temporary price pressure from one-sided morning flow rather than new information (morning data is already priced), so as afternoon liquidity returns the pressure component unwinds. Family boundary: not end-of-day reversal (anchor is the lunch trough, predictor is the morning move, exit well before the close); not business-hours transition fade (specific NY lunch window after the European close, not a session handover in general); not London fix fade (no fixing flow); not half-hour rebalancing reversal (one lunch entry per day, not periodic rebalancing slots). Source instrument vs target: US equity indices vs EURUSD 5m CFD; differs in session (FX trades through lunch, but European participation still drops), costs (1bp round trip), microstructure (dealer FX book vs equity auction).

# Entry
5-minute bars, ET clock derived from UTC with US DST rule. At the 12:30 ET bar, morning move is close minus the 09:30 ET bar close. If the move is at least 3.0 x ATR(14) SHORT; if at most -3.0 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = entry at 12:00 ET; entry_mode 2 = threshold 2.0 x ATR at 12:30 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 23
atr_window: 14
stretch_mult: 3.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 2.0
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
