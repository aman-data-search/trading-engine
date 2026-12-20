<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-friday-position-squaring-fade -->
<!-- family_id: mean-reversion-friday-position-squaring-flow-fad-3318cebd -->
<!-- spec_version: baseline -->
<!-- content_sha256: ec5bb6815425a7a1a7eb842938067e4e391c66f9c130d64a85208630f6f1df46 -->
# Strategy name
Intraday Friday Position Squaring Fade

# Source
Weekend-risk position management in leveraged FX/CFD markets: desks and leveraged traders cut or close speculative positions before the Friday close because stops do not protect against weekend gaps, and liquidity thins into Friday evening. Calendar-effect literature on FX weekend behaviour (Dao, McGroarty & Urquhart 2016, weekend overreaction in spot FX) documents the weekend as a distinct flow regime. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, Friday position-squaring flow fade. Leveraged positions built during the week face unhedgeable weekend gap risk, so winners take profit and losers cut into Friday evening, in thinning liquidity. That squaring flow is price-insensitive and one-sided against the week's move: after a large two-day rise, Friday-evening flow is net selling from long profit-taking; after a large fall, net buying from short covering. Entering against the two-day move at 19:00 UTC on Friday, before the squaring window completes, harvests that flow. Family boundary: not weekend gap fade (that trades the Monday reopening gap; this trades Friday-evening flow and exits the same day); not end-of-day reversal (that is a daily close effect, not Friday-specific weekend-risk squaring); not month-end/quarter-end rebalancing (weekly, not calendar-month, flow). Source vs target: FX weekend-flow literature vs EURUSD 5m CFD; differs in costs (1bp round trip) and microstructure (CFD dealer feed, Friday close 22:59 UTC).

# Entry
5-minute bars, UTC clock. Fridays only, entry at 19:00 UTC: if the close has moved at least 12.0 x ATR(14) from the close 48 hours earlier (2 x bars_per_day bars back), fade it - SHORT after an up-move, LONG after a down-move - at that bar's close. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter at 17:00 UTC instead; entry_mode 2 = lower threshold 8.0 x ATR(14) at 19:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 9
atr_window: 14
stretch_mult: 12.0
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
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
