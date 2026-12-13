<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-initial-balance-failed-auction-fade -->
<!-- family_id: mean-reversion-initial-balance-failed-auction-th-37ed9e7f -->
<!-- spec_version: baseline -->
<!-- content_sha256: e621a84e2fb71894ceb06e4aa9248a2d5175b97c633197fc0790a5c3b0a704e0 -->
# Strategy name
Intraday Initial Balance Failed Auction Fade

# Source
Steidlmayer (1985) Market Profile / Dalton, Mind Over Markets — auction market theory: a range extension beyond the initial balance that finds no acceptance is a failed auction and rotates back into value. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, initial-balance failed auction. The first hour of the US session establishes an initial balance where two-sided trade agreed on value; stops and breakout orders cluster beyond its edges. An extension far beyond the balance that then closes back inside has probed for new value, found no acceptance, and trapped breakout traders whose exit flow pushes price back toward the balance midpoint. Family boundary: not ORB-30 (no opening-range breakout entry; this fades a failed extension, opposite direction, different anchor and session hour); not noise-band (no time-of-day noise envelope); not prior-day level bounce (anchor is today's first-hour balance, not yesterday's extreme); not liquidity sweep (anchor is the session balance and the trigger needs a close back inside after a large extension, not a single wick). Source instrument vs target: US futures (ES/GC) initial balance vs XAUUSD 5m CFD; differs in session (CFD near-24h, IB taken on the US morning), costs (1bp round trip assumed), microstructure (CFD feed vs CME auction).

# Entry
5-minute bars, ET clock. Initial balance = high/low of bars closing 09:35-10:30 ET. Between 10:35 and 12:30 ET, if price extended at least 0.5 x IB width beyond an IB edge (close basis) and then closes back inside the IB, enter against the extension (short after upside failure, long after downside failure). Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = fade the extension itself at 0.5 x width; entry_mode 2 = failed auction with 0.25 x width extension.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 11
atr_window: 14
stretch_mult: 0.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 0.25
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
