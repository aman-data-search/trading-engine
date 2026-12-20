<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-opec-ministerial-overshoot-fade -->
<!-- family_id: mean-reversion-opec-ministerial-decision-oversho-ee99b5f3 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 8f3cb8f65c719191a138604088ac8008264e77c6a0f6a2f318844fec3b27e293 -->
# Strategy name
Intraday OPEC Ministerial Overshoot Fade

# Source
OPEC/OPEC+ ministerial meeting calendar (encoded 2018-2026 ONOMM dates) and announcement-effect literature: OPEC meeting dates and production announcements predict oil-market jumps, and quota-cut price gains fade within days (event-study literature on WTI futures; Verdad summary of 2015-2022 cuts). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, OPEC+ ministerial decision overshoot fade. On ministerial meeting days the production decision leaks and is then confirmed in headlines through the Vienna afternoon; the first move is traded by headline algorithms and stop/liquidation flow before compliance, baselines and exemptions in the full text are digested, so an outsized meeting-day move contains an overshooting component that partially retraces into the US session. Family boundary: not EIA/API inventory spike fade (cartel supply decision, no inventory release); not WTI/Brent expiry liquidation (no contract expiry); not extreme-move reversal (trigger is the encoded ministerial calendar). Source vs target: WTI futures announcement studies vs USOIL.cash 5m CFD; differs in session (Vienna-afternoon entry), costs (1bp round trip; meeting-day spreads wider in reality, recorded caveat), microstructure (CFD feed, front-month roll). Encoded ONOMM dates are the scheduled ministerial days; some decisions were announced the following day or leaked early, a known noise source recorded not hidden.

# Entry
5-minute bars, UTC clock. Encoded OPEC+ ministerial meeting days only. At the 15:00 UTC bar close: move = close minus 09:00 UTC close. If move >= +1.5 x ATR(14), SHORT; if move <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 16:00 UTC on the move since 09:00 UTC; entry_mode 2 = threshold 1.0 x ATR(14) at 15:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
atr_window: 14
stretch_mult: 1.5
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
