<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-prior-day-value-area-poc-fade -->
<!-- family_id: mean-reversion-prior-day-value-acceptance-fade-p-8055e711 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 4d2402f9b58c8e87160e8db387d4cba506d589d884695ec4e52f45193fe1384d -->
# Strategy name
Intraday Prior Day Value Area Poc Fade

# Source
Steidlmayer Market Profile / auction market theory (CBOT, 1980s): point of control and 70% value area from time-at-price. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, prior-day value acceptance fade. Prices where the prior day spent most time (point of control) and the 70% value area around it are prices both sides accepted as fair; an excursion beyond the value area that is not accepted (no time building there) is a failed auction probe and price rotates back toward value. Family boundary: not initial-balance failed auction (anchor is the full prior day time-at-price profile, not today's first hour range); not floor pivot fade (profile is measured from traded closes, not a prior-day H/L/C formula); not prior-day level bounce (levels are value-area edges/POC, not prior high/low); not session TWAP fade (anchor is the modal accepted price, not a mean). Source instrument vs target: CBOT futures sessions vs XAUUSD 5m CFD; differs in session (near-24h CFD, prior bars_per_day bars as the profile day), costs (1bp round trip), microstructure (no volume, time-at-price from 5m closes in 24 bins).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Profile from the prior bars_per_day 5m closes in 24 price bins; POC is the modal bin centre; value area expands from POC until 70% of closes are covered, giving VAH/VAL. First bar closing at least 0.5 x ATR(14) beyond VAH SHORT; first bar closing at least 0.5 x ATR(14) beyond VAL LONG (crossing bar only). Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = deviation from POC at least 2.0 x ATR; entry_mode 2 = 1.0 x ATR beyond the value area.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 21
atr_window: 14
stretch_mult: 0.5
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
