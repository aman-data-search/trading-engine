<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-index-rebalance-forced-buying-long -->
<!-- family_id: momentum-benchmarked-index-rebalance-forced-buyi-77fe4f5d -->
<!-- spec_version: baseline -->
<!-- content_sha256: 6bd4ecb02a6791f5682b88466efb3ce5748178509b5de59f7af76727e1fecb88 -->
# Strategy name
Intraday Index Rebalance Forced Buying Long

# Source
Index-rebalance price-pressure literature (Shleifer 1986; Harris & Gurel 1986; Greenwood 2005; Chen, Noronha & Singal 2004) and S&P Dow Jones Indices quarterly rebalance mechanics: index funds must trade additions/deletions at the closing price on the effective date (third Friday of Mar/Jun/Sep/Dec) to minimise tracking error. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. Long US100.cash on the afternoon of a quarterly index-rebalance Friday, when the session is already positive, earns the forced closing-auction buying pressure, positive mean net move net of 1 bp round-trip costs on at least one momentum-class instrument, US100.cash the home instrument.
2. The rebalance calendar plus positive session carries any edge: unconditional entry (entry_mode 1) or a later 15:00 ET entry (entry_mode 2) should not beat the baseline if benchmarked closing flow is what lifts the close.

# Mechanism
Momentum, benchmarked index-rebalance forced buying into the close. Trillions benchmarked to the index must hold the new composition at Friday's closing price; additions and up-weighted names are bought price-insensitively in the closing auction, arbitrageurs pre-position through the afternoon, and dealers hedge the residual imbalance in index futures. On a session already trading positive, the net benchmark flow is more likely buy-dominated (additions/up-weights of rising names) and the afternoon drift into the close should continue. Family boundary: not index roll window flow fade (that fades commodity futures roll pressure on WTI; this joins equity index-rebalance closing buying); not closing auction pressure fade (that fades generic uninformed closing pressure on XAUUSD; this is the quarterly rebalance calendar specifically, long only, joining the forced flow); not quarter-end window dressing fade (rebalance effective-date mechanics, not manager marking). Source vs target: source is US equity index additions; target US100.cash CFD 5-minute bars (Nasdaq-100 quarterly rebalance, same third-Friday calendar). What differs: session (CFD 23/5 vs RTH), costs (1 bp round trip), microstructure (index-level CFD, not the added names themselves — the net-flow sign is proxied by the positive session, which is the main weakness; sample is only 4 days/year).

# Entry
5-minute bars, ET clock. On a quarterly rebalance Friday (third Friday of March, June, September, December), LONG at the 14:00 ET bar close if close is above the 09:30 ET close (positive session). Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = unconditional 14:00 ET entry on rebalance Fridays; entry_mode 2 = enter 15:00 ET with the same positive-session condition.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 24 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
atr_window: 14
stretch_mult: 0.0
aux_mult: 0.0
sl_mult: 2.0
tp_mult: 3.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 840
entry_end_et: 840
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
