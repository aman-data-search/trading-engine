<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-fomc-statement-overshoot-fade -->
<!-- family_id: mean-reversion-fomc-statement-overshoot-fade-the-eaf8d4dc -->
<!-- spec_version: baseline -->
<!-- content_sha256: 98022673501481388d01394fa91475685c062e28a40fcd8e0b77c714fc505a9d -->
# Strategy name
Intraday FOMC Statement Overshoot Fade

# Source
Federal Reserve FOMC meeting calendar (8 scheduled meetings/year, statement 14:00 ET, press conference 14:30 ET) and high-frequency gold reaction literature (Dornbusch overshooting: initial response to monetary shocks overshoots, then retracts); mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, FOMC statement overshoot fade. The 14:00 ET statement is traded in the first minutes by headline algorithms on the rate decision and statement wording alone, before the press conference and the full projections are digested; an outsized first-15-minute gold move therefore contains an overshooting component (real-yield repricing overshoot plus stop/liquidation flow in thin post-release liquidity) that partially retraces over the following hour. Family boundary: not NFP spike fade (central-bank policy statement with a press conference still to come, 8 scheduled days/year, not a monthly data release); not Treasury auction concession fade (policy announcement, not auction supply concession); not extreme-move reversal (trigger is the named scheduled statement window). Source vs target: COMEX gold futures announcement studies vs XAUUSD 5m CFD; differs in session (statement-time entry), costs (1bp round trip assumed; release spreads are wider in reality - recorded caveat), microstructure (CFD feed); scheduled statement dates 2018-2026 are encoded, the unscheduled March 2020 actions are excluded.

# Entry
5-minute bars, ET clock. Scheduled FOMC statement days only (encoded 2018-2026 calendar). At the 14:15 ET bar close: move = close minus 13:55 ET close. If move >= +1.5 x ATR(14), SHORT; if move <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 14:30 ET on the move since 13:55 ET; entry_mode 2 = threshold 1.0 x ATR(14) at 14:15 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
