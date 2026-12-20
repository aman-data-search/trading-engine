<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-tokyo-nakane-fix-fade -->
<!-- family_id: mean-reversion-tokyo-nakane-fixing-flow-fade-jap-9f266738 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 3185384d550fc40986d63dc5dce72ce34755d123002d98facc16c40cbfe735fa -->
# Strategy name
Intraday Tokyo Nakane Fix Fade

# Source
Ito & Yamada, NBER WP 21518 (2015), 'Was the Forex Fixing Fixed?' - Tokyo 09:55 JST nakane fixing for Japanese bank/customer settlement; mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, Tokyo nakane fixing-flow fade. Japanese banks must settle the day's customer FX (importers, exporters, insurers) at each bank's own 09:55 JST nakane (telegraphic-transfer middle) rate, so dealing desks pre-hedge the accumulated commercial imbalance into the fixing in thin early-Tokyo liquidity; once the rate is struck at 09:55 JST (00:55 UTC) that one-sided hedging stops and the fixing-driven component of the morning move unwinds. Family boundary: not London WMR fix fade (Tokyo bank-by-bank nakane for domestic customer settlement, different forced trader, clock and liquidity); not gotobi importer-flow fade (that conditioned on 5/10 settlement days; this is the daily fixing hedge on every weekday); not ECB concertation fade (commercial bank fixing, not central-bank reference rate); not CLS settlement fade (fixing price formation, not settlement funding). Source vs target: USDJPY spot interbank vs USDJPY 5m CFD; differs in session (early Tokyo), costs (1bp round trip), microstructure (CFD feed vs EBS interbank), and Japanese holidays are traded as weekdays (recorded noise).

# Entry
5-minute bars, UTC clock, weekdays. At the 01:00 UTC bar close only: move = close minus 00:00 UTC close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 01:30 UTC on the move since 00:00 UTC; entry_mode 2 = threshold 0.5 x ATR(14) at 01:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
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
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
