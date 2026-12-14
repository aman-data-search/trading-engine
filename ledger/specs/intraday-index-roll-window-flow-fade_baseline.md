<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-index-roll-window-flow-fade -->
<!-- family_id: mean-reversion-predictable-index-roll-flow-exhau-6ad3508a -->
<!-- spec_version: baseline -->
<!-- content_sha256: 66028ae93f24e8b52f1c0101c40fb630c87d874b65d1f0f8b3e84034db63c8a0 -->
# Strategy name
Intraday Index Roll Window Flow Fade

# Source
Mou (2011) on commodity index roll front-running; Frenk & Turbeville (2011) on the GSCI roll period (5th-9th business day) distorting WTI futures spreads; Bessembinder et al. (2016) on liquidity provision around the roll. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The roll-window calendar condition carries any edge: a smaller move threshold (entry_mode 1) or a later entry (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, predictable index-roll flow exhaustion fade. Commodity index products must sell the front WTI contract and buy the next during the published 5th-9th business-day roll window, price-insensitively and in size; that scheduled flow pressures the front month intraday beyond fundamentals, and the pressure component unwinds as the day's roll tranche completes into the settlement. Fading an unusually large roll-day afternoon move trades the unwind of that temporary pressure. Family boundary: not options-expiry pressure fade (monthly futures index roll calendar, not options expiry hedging); not EIA inventory spike fade (no inventory release; a published roll schedule); not COMEX settlement window fade (WTI roll window days, afternoon move fade, not a daily settlement clock). Source instrument vs target: NYMEX WTI futures calendar spreads vs USOIL.cash 5m CFD (front-month proxy); differs in that only the front leg is tradeable here (no spread), costs 1bp round trip, microstructure CFD vs exchange futures.

# Entry
5-minute bars, UTC clock. Roll-window days only (5th-9th business day of the month, Monday-Friday count). At the 19:00 UTC bar, if the move from the 14:00 UTC close exceeds +1.0 x ATR(14) SHORT; if below -1.0 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 0.5 x ATR(14); entry_mode 2 = entry at 20:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 12 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 1.0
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
