<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-hedging-pressure-level-fade -->
<!-- family_id: mean-reversion-producer-consumer-hedging-pressur-c5880253 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 61564384e9d7f978f8bf6c9cef8f990bb626e98110fd928efa54f55e7b4669d9 -->
# Strategy name
Intraday Hedging Pressure Level Fade

# Source
Hedging-pressure hypothesis: Keynes (1930) normal backwardation; De Roon, Nijman & Veld (2000) hedging pressure and futures returns; Acharya, Lochstoer & Ramadorai (2010) limits to arbitrage and hedging in commodity markets; Hamilton & Wu (2014) risk premia in crude oil futures. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The multi-day extreme (hedgeable level) condition carries the edge: removing it, or widening it to 5 days, should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, producer/consumer hedging-pressure level fade. Commercial hedgers trade price-insensitively when price reaches levels that lock in budgets: producers sell forward into rallies that reach multi-day highs (locking in revenue), consumers (airlines, refiners, shippers) buy forward into drops that reach multi-day lows (locking in input costs). That mandated hedging flow leans against the move beyond its information content, and the pressure component unwinds once the day's hedging tranche is done. A large US-commercial-hours move that carries price to a 3-day extreme therefore contains a temporary hedging-pressure component to fade. Family boundary: not index roll-window flow fade (commercial hedging at price levels, not a published index roll calendar); not WTI expiry liquidation fade (no expiry calendar); not EIA inventory spike fade (no inventory release; the trigger is the price level plus intraday move); not liquidity sweep reclaim fade (close at/beyond the multi-day extreme after a large session move, not a wick reclaim of a 4-hour extreme); not extreme-move reversal (the extreme-level condition is essential, tested by entry_mode 2). Source vs target: NYMEX WTI futures commercial hedging vs USOIL.cash 5m CFD (front-month proxy); differs in microstructure (exchange futures vs dealer CFD), costs (1bp round trip), and hedging programmes execute over days, so the intraday tranche timing is an assumption tested in the sandbox.

# Entry
5-minute bars, ET clock derived from UTC with US DST rules. Window 09:00-14:00 ET. Move = close minus 09:00 ET close. Prior extreme = highest high / lowest low of the prior 3 UTC days (modal bars-per-day slice). If move >= +1.0 x ATR(14) and close >= prior 3-day high, SHORT; if move <= -1.0 x ATR(14) and close <= prior 3-day low, LONG. First trigger only, max 1 trade per day. Stage 4 iterations: entry_mode 1 = prior 5-day extreme; entry_mode 2 = no extreme condition, move threshold 1.5 x ATR(14).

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
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
