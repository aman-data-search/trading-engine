<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-gotobi-importer-flow-fade -->
<!-- family_id: mean-reversion-scheduled-importer-flow-exhaustio-a126822f -->
<!-- spec_version: baseline -->
<!-- content_sha256: b167c87a261f10405daa2479fdabc7379a46665aaf4596f7e693622c83e0b84c -->
# Strategy name
Intraday Gotobi Importer Flow Fade

# Source
Ito & Yamada (NBER WP 22820) on the Tokyo fixing and gotobi settlement days; Bessho, Sugimoto & Suzuki (2023, arXiv:2301.13204) on the gotobi anomaly in USDJPY. Mechanism only; entry/exit/sizing are Aman's own — this fades the post-fix exhaustion rather than copying the documented pre-fix drift trade.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument.
2. The gotobi calendar condition carries any edge: a smaller morning-move threshold (entry_mode 1) or a later entry (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, scheduled importer-flow exhaustion fade. On gotobi settlement days (5th/10th/15th/20th/25th/30th and month-end) Japanese importers' price-insensitive dollar buying is concentrated into the 09:55 JST Tokyo fix; banks pre-position for it, so the Tokyo-morning USDJPY move contains a temporary flow component that unwinds once the scheduled demand is met at the fix. Fading an unusually large morning move just after the fix trades that unwind. Family boundary: not London-fix fade (different fix, different flow: Japanese importer settlement demand on a settlement calendar, not WM/Reuters index rebalancing); not month-end rebalancing fade (gotobi days through the month, Tokyo morning, importer flow); not business-hours transition fade (a dated settlement calendar plus fix clock, not a daily session transition). Source instrument vs target: spot USDJPY interbank vs USDJPY 5m CFD; differs in costs (1bp round trip) and microstructure (dealer CFD vs interbank); weekend gotobi dates are not shifted in this baseline.

# Entry
5-minute bars, UTC clock. Gotobi days only (day of month 5, 10, 15, 20, 25, 30, or month-end). At the 01:00 UTC bar (10:00 JST, just after the fix), if the move from the 00:00 UTC close exceeds +0.5 x ATR(14) SHORT; if below -0.5 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 0.25 x ATR(14); entry_mode 2 = entry at 01:30 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 12 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
atr_window: 14
stretch_mult: 0.5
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
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
