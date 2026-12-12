<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-weekend-gap-fade -->
<!-- family_id: mean-reversion-weekend-overreaction-fade-weekend-4dc8486c -->
<!-- spec_version: baseline -->
<!-- content_sha256: 1c436fe6779e062ab16cb09cbb6aba35fbaffc4dd35377c121d816f971470370 -->
# Strategy name
Intraday Weekend Gap Fade

# Source
Dao, McGroarty & Urquhart (2016), "A calendar effect: Weekend overreaction (and subsequent reversal) in spot FX rates", Journal of Multinational Financial Management — after a large Friday-close to Monday-open gap, most spot FX markets reverse over multiple horizons, robust to costs. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (weekend gap size vs Friday volatility) is what carries any edge: Stage 4 iteration entries that weaken/delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, weekend overreaction fade. Weekend news is priced in a thin Sunday/Monday reopen with few participants and wide spreads, so a large gap from Friday's close contains an overreaction component that reverses as full liquidity returns on Monday. Family boundary: not overnight-move fade (that fades every night's move at 07:00 ET; this is only the weekend gap, entered at the Monday reopen); not extreme-move reversal (trigger is the calendar gap vs Friday close, not an intraday move); not opening-range/ORB (no range breakout). Source instrument vs target: spot FX majors vs EURUSD 5m CFD; differs in session (23/5 CFD, Monday 00:00 UTC reopen vs spot Sunday evening), costs (1bp round trip assumed; reopen spreads are wider in reality — a recorded caveat), microstructure (CFD broker feed vs interbank spot).

# Entry
5-minute bars, UTC clock. On Monday at the 00:00 UTC bar, gap = close minus Friday's last close. If gap >= 1.5 x ATR(14) measured at Friday's last bar, SHORT; if gap <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day (Mondays only). Stage 4 iterations: entry_mode 1 = enter Monday 01:00 UTC on the same gap; entry_mode 2 = threshold 0.75 x stretch at 00:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x risk (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 6
atr_window: 14
stretch_mult: 1.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 0.75
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
