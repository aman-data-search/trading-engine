<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-options-expiry-pressure-fade -->
<!-- family_id: mean-reversion-monthly-options-expiry-dealer-hed-bfc55dd0 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 96cf0a14a8ebb8b5ba5bf0b4f77ab1ebbe9624b557aa6b7049a4d9cf6ae3ceb4 -->
# Strategy name
Intraday Options Expiry Pressure Fade

# Source
Ni, Pearson & Poteshman (2005) pinning; Baltussen, Terstegge & Whelan (2024) derivative payoff bias / third-Friday price pressure. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, monthly options-expiry dealer-hedging price-pressure fade. Into the third-Friday expiry, dealer delta-hedging and exercise/assignment flows are mechanical and one-sided intraday; the documented expiration-day price pressure partially reverses once the hedging need disappears at expiry. Family boundary: not half-hour rebalancing reversal (expiry calendar, not the equity rebalancing clock); not end-of-day reversal (third Friday only, afternoon entry after the morning hedging build-up). Source instrument vs target: US equity/index options underlyings (SPX/SPY) vs XAUUSD 5m CFD as a risk-flow spillover proxy; differs in session (US afternoon), costs (1bp round trip), microstructure (gold CFD has no listed-option pinning of its own, so transfer rests on cross-asset hedging spillover and is weaker).

# Entry
5-minute bars, ET clock. Third Friday of the month only. At the 14:00 ET bar close, move = close minus 09:30 ET close; if move >= 2.0 x ATR(14) SHORT, if move <= -2.0 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 15:00 ET; entry_mode 2 = threshold 1.5 x ATR at 14:00 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 17
atr_window: 14
stretch_mult: 2.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 1.5
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
