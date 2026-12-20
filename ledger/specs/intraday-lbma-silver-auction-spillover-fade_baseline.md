<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-lbma-silver-auction-spillover-fade -->
<!-- family_id: mean-reversion-lbma-silver-auction-spillover-fad-888ba625 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 04e4d7a2836b1ad89a06fff459d3a70d782b883a8ced4cf4d8ff84e2d13170e0 -->
# Strategy name
Intraday LBMA Silver Auction Spillover Fade

# Source
ICE Benchmark Administration LBMA Gold and Silver Price methodology: silver auction 12:00 London time, 30-second rounds, imbalance shared equally among direct participants; mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, LBMA silver auction spillover fade. The once-daily 12:00 London silver benchmark auction concentrates price-insensitive benchmark orders (producers, fabricators, investment products referencing the print) into a few 30-second rounds, and any residual imbalance is shared equally among direct participants, who hedge it in spot immediately after; gold, traded by the same bullion desks and arbitraged against silver, absorbs part of that hedging pressure, and the auction-driven component unwinds once the print is set and hedges are placed. Family boundary: not LBMA gold auction flow fade (silver auction at noon, spillover into gold via desk hedging and gold-silver arbitrage, not the gold auction's own 10:30/15:00 flow); not COMEX pit-open or settlement fades (London OTC benchmark auction, not futures clocks). Source vs target: LBMA silver auction (loco London silver) vs XAUUSD 5m CFD; transfer rests on bullion-desk hedging spillover and is weaker than a direct silver instrument (none of the 6 is silver); differs in metal, session, costs (1bp round trip), microstructure (CFD spot feed vs auction platform).

# Entry
5-minute bars, London clock, weekdays. At the 12:15 London bar close only: move = close minus 11:30 London close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 12:45 London on the move since 11:30 London; entry_mode 2 = threshold 0.5 x ATR(14) at 12:15 London.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
atr_window: 14
stretch_mult: 1.0
aux_mult: 0.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_utc: 0
entry_end_utc: 1439
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
