<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-momentum-divergence-exhaustion-fade -->
<!-- family_id: mean-reversion-momentum-divergence-exhaustion-fa-7414b009 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 966d7e0ed3b51e49c4685ca3a63117e9fcc1c6a5a5b978255baed46a7569b457 -->
# Strategy name
Intraday Momentum Divergence Exhaustion Fade

# Source
Wilder (1978) RSI; momentum-divergence exhaustion as documented in technical-analysis literature and tested empirically with weak/mixed results (e.g. Lento 2007; Marshall, Young & Rose 2006 on FX/indices). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The divergence condition carries any edge: weakening it (entry_mode 1, stronger divergence required) or lengthening the swing window (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, momentum-divergence exhaustion fade. A new intraday price extreme made with materially weaker momentum (RSI) than the prior swing extreme means the marginal buyer/seller is exhausted: price reached the extreme on thinning one-sided flow, not fresh initiative, so it rotates back. Family boundary: not RSI2 oversold/overbought fade (no RSI level threshold is traded; the trigger is price-vs-RSI disagreement between two swing extremes); not TD9 exhaustion (no sequential count); not double-top breakdown (fade direction, no neckline break); not climax range exhaustion (no range-expansion condition). Source instrument vs target: daily equities/FX divergence studies vs EURUSD 5m CFD; differs in timeframe (intraday), costs (1bp round trip), microstructure (dealer CFD vs exchange/interbank).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. SHORT on the first bar whose close is the highest close of the last 48 bars while RSI(14) is above 55 and at least 5 points below RSI(14) at the prior swing high (highest close 12-47 bars back); LONG mirror at a 48-bar closing low with RSI(14) below 45 and at least 5 points above RSI at the prior swing low. Crossing bar only, both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = divergence at least 10 RSI points; entry_mode 2 = 96-bar swing window.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
atr_window: 14
stretch_mult: 1.0
aux_mult: 5.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
leverage: 10.0
entry_start_utc: 420
entry_end_utc: 1200
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
