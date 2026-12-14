<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-wti-expiry-liquidation-fade -->
<!-- family_id: mean-reversion-expiry-forced-liquidation-fade-fi-b5666353 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 397ec30b4875c9fb463a4a606a959003bbc53c340a13e752bab8bb4f7ee60ec7 -->
# Strategy name
Intraday WTI Expiry Liquidation Fade

# Source
CME NYMEX WTI physically-settled futures expiry (trading terminates 3 business days before the 25th calendar day of the month before delivery); delivery-constrained forced-liquidation literature (Gilje, Ready, Roussanov & Taillard on negative WTI prices; Zimbidis & Sircar feedback model). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The expiry-day clock carries any edge: weakening the move threshold (entry_mode 1) or delaying entry to 20:00 UTC (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, expiry forced-liquidation fade. Financial holders who cannot take physical delivery at Cushing must close or roll expiring WTI longs/shorts regardless of price into the last trading day; that price-insensitive liquidation flow pushes the front contract away from the value the next contract and spot fundamentals imply, and the distortion partially unwinds once the deadline passes. Fading an unusually large afternoon move on the approximate expiry day trades that unwind. Family boundary: not commodity-index roll-window flow fade (that is scheduled index rolling on the 5th-9th business day; this is delivery-constraint liquidation on the expiry day itself, a different forced trader and clock); not EIA spike fade (no inventory release); not options-expiry pressure (physical delivery, not dealer gamma). Source instrument vs target: NYMEX WTI front-month futures vs USOIL.cash 5m CFD continuous series; differs in that the CFD may roll before expiry (recorded caveat: the test is whether any distortion survives in the CFD feed), expiry day approximated as the 3rd business day before the 25th ignoring holidays, costs (1bp round trip).

# Entry
5-minute bars, UTC clock. Approximate WTI expiry day only (3rd business day before the 25th calendar day, holidays ignored). At the 19:00 UTC bar close, move = close minus 14:00 UTC close; if move >= 0.75 x ATR(14) SHORT, if move <= -0.75 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 0.375 x ATR; entry_mode 2 = enter 20:00 UTC on the move since 14:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 12 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 9
atr_window: 14
stretch_mult: 0.75
aux_mult: 1.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 12
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
leverage: 10.0
entry_start_utc: 420
entry_end_utc: 1200
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
