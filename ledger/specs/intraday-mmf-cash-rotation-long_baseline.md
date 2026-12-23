<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-mmf-cash-rotation-long -->
<!-- family_id: momentum-money-market-fund-cash-rotation-cash-pa-46820681 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 03330b87a924b52b5521a9f3eb659461d15fe0dc4f621e21e8c2ffc9561e9e3d -->
# Strategy name
Intraday MMF Cash Rotation Long

# Source
T. Rowe Price 'Putting cash to work in 2024' (money-fund stockpile ~$6tn, cash likely to move into risk assets as Fed easing approaches); counterpoint Morgan Stanley 'Why Money Market Funds Aren't Cash On The Sidelines' (rotation may not come; MMF AUM lags cuts ~12 months). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The long entry below has positive mean net move at 59-bar horizon, net 1bp round trip, on at least one momentum-class instrument, home US100.cash.
2. Weaker threshold (entry_mode 1) or 13:00 ET entry (entry_mode 2) should not beat baseline if the named flow is real.

# Mechanism
Momentum, money-market-fund cash rotation. Cash parked in money funds during equity drawdowns/high front-end yields is a stored bid: when deployment starts, price-insensitive allocation buying follows for days. Proxy: 10-session decline >=2% (cash parked) + prior session up >=0.3% (deployment starting) + reclaim above prior close at 11:00 ET. Family boundary: not fund-flow chasing (equity-fund inflows chasing past returns; this is yield-driven cash leaving money funds); not payroll/DRIP/turn-of-month (scheduled contributions/reinvestment). Source vs target: source US money funds/equities; target US100.cash CFD 5m. Differs: MMF flows unobserved in OHLC, price footprint proxy only, CFD 23/5, 1bp costs. Weakness: Morgan Stanley argues rotation may never arrive; proxy may capture generic dip-reclaim.

# Entry
5-minute bars, ET clock. At 11:00 ET bar close, LONG if prior 10 sessions net down >=2% (stretch_mult), prior session up >=0.3% (aux_mult), close above prior session close (prior close approximated bars_per_day back from 15:55 ET bar). Maximum 1 trade per day, long only. Stage 4 iterations: entry_mode 1 weaker threshold, entry_mode 2 enter 13:00 ET.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above (RR 1.5), frozen at entry; time exit 59 bars; flatten 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped 0.99 x equity / price. Leverage 10. point_val 1.0.

# Parameters
mechanism: 21
atr_window: 14
stretch_mult: 0.02
aux_mult: 0.003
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
