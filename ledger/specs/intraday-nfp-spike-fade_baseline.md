<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-nfp-spike-fade -->
<!-- family_id: mean-reversion-scheduled-announcement-spike-fade-eb7d68e3 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 3b5361316d9a1794cbf4182c1932e2ef73dcf0c39d3ee5cfaf87421aa2221086 -->
# Strategy name
Intraday NFP Spike Fade

# Source
US Bureau of Labor Statistics Employment Situation (nonfarm payrolls), first Friday 08:30 ET; announcement overreaction literature (initial headline reaction partially reverses as revisions/wages are digested). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, scheduled-announcement spike fade. The payrolls headline is traded in the first minutes by headline algos on thin pre-release liquidity, before revisions and average hourly earnings are priced; a large first-15-minute move therefore contains an overreaction component that partially retraces over the next hour as the full report is digested. Family boundary: not EIA inventory spike fade (macro labour release, monthly, gold/FX channel via real yields, not oil inventories); not extreme-move reversal (trigger is the calendar release window, not any large move); not London fix fade (no benchmark fix flow). Source instrument vs target: US rates/FX announcement studies vs XAUUSD 5m CFD; differs in session (release-time entry), costs (1bp round trip assumed; release spreads are wider in reality — recorded caveat), microstructure (CFD feed).

# Entry
5-minute bars, ET clock. First Friday of the month only. At the 08:45 ET bar close, move = close minus 08:25 ET close; if move >= 1.5 x ATR(14) SHORT, if move <= -1.5 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 09:00 ET on the same move; entry_mode 2 = threshold 1.0 x ATR at 08:45 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 13
atr_window: 14
stretch_mult: 1.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 1.0
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
