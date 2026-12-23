<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-drip-pay-date-reinvestment-long -->
<!-- family_id: momentum-dividend-reinvestment-pay-date-buying-a-df629f9a -->
<!-- spec_version: baseline -->
<!-- content_sha256: ed0a7cb28b002478360fe5f0b2bcb37fe67d7968fd483faa4c64e7077420b13e -->
# Strategy name
Intraday DRIP Pay Date Reinvestment Long

# Source
Berkman & Koch, DRIPs and the Dividend Pay Date Effect (EFMA 2013): predictable reinvestment buying on dividend pay dates, up to ~40bp abnormal return in high-yield DRIP stocks. Mechanism only.

# Hypothesis
1. The long entry below has positive mean net move at 59-bar horizon, net 1bp round trip, on at least one momentum-class instrument, home US100.cash.
2. Weaker threshold (entry_mode 1) or 13:00 ET entry (entry_mode 2) should not beat baseline if the named flow is real.

# Mechanism
Momentum, dividend reinvestment pay-date buying. Automatic DRIP reinvestment is price-insensitive buying concentrated on pay dates, which cluster late in the month; morning strength above prior close late-month is its footprint and continues into close. Family boundary: not payroll contribution (401k), not turn-of-month inflow (generic calendar flows), not fund-flow chasing. Source vs target: source US high-yield single stocks; target US100.cash CFD 5m. Differs: NASDAQ yield lower, pay-date calendar proxied by day-of-month — main weakness.

# Entry
5-minute bars, ET clock. At 11:00 ET bar close, LONG if mechanism condition holds (see Parameters stretch_mult; prior close approximated bars_per_day back from 15:55 ET bar). Maximum 1 trade per day, long only. Stage 4 iterations: entry_mode 1 weaker threshold, entry_mode 2 enter 13:00 ET.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above (RR 1.5), frozen at entry; time exit 59 bars; flatten 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped 0.99 x equity / price. Leverage 10. point_val 1.0.

# Parameters
mechanism: 20
atr_window: 14
stretch_mult: 0.001
aux_mult: 0.0
sl_mult: 2.0
tp_mult: 3.0
time_exit_bars: 59
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 660
entry_end_et: 660
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01
time_exit_et cutoff named for intake: 955

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target in Mechanism.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
