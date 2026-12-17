<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-prior-close-reference-magnet-fade -->
<!-- family_id: mean-reversion-prior-close-reference-magnet-fade-5b72cd04 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 7ab55bb52be8dd307299f39c9ded821ad49e3a61e9543f86f1741407aa245417 -->
# Strategy name
Intraday Prior Close Reference Magnet Fade

# Source
Reference-price / anchoring literature (Tversky & Kahneman 1974 anchoring-and-adjustment; prior close as the universal P&L, margin and performance benchmark marked on every desk's screen). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, prior-close reference magnet fade. Yesterday's close is the one price every participant is marked against: intraday P&L, margin and day-change percentages are all computed from it, so profit-taking, loss-anchored exits and benchmark-aware flow cluster as displacement from that reference grows. A fresh stretch of 2.5 ATR from the prior close without a new information regime is where that anchored flow leans against further extension, rotating price back toward the reference. Family boundary: not prior-day level bounce (anchor is the prior close, not the prior high/low extremes, and entry is on displacement from it, not a rejected touch of it); not overnight-move fade (no fixed entry time and the displacement can build intraday, not only overnight); not session TWAP / Asian anchor fades (anchor is the prior settlement reference, not a session mean or range midpoint); not round-number fade (reference is calendar-derived, not a round figure). Source vs target: behavioural anchoring evidence and equity prior-close practice vs XAUUSD 5m CFD (gold desks mark to prior close; UTC day boundary is the documented convention); differs in session (near-24h UTC, no cash close), costs (1bp round trip), microstructure (dealer CFD).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Anchor = close of the last bar of the prior UTC day (located positionally by bars-per-day slice). SHORT on fresh cross close - anchor >= 2.5 x ATR(14) (prior bar displacement below threshold); LONG on fresh cross anchor - close >= 2.5 x ATR(14). Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = stretch 2.0 x ATR; entry_mode 2 = stretch 3.0 x ATR.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 10
atr_window: 14
stretch_mult: 2.5
aux_mult: 0.0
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
