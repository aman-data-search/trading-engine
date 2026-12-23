<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-btc-exchange-outflow-lockup-long -->
<!-- family_id: momentum-exchange-outflow-supply-lockup-coins-wi-c3cc0fc1 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 873357241163fba29cd4f5f54f3c3b22f544965465e6a3c0b3bfb59f50481e33 -->
# Strategy name
Intraday BTC Exchange Outflow Lockup Long

# Source
CryptoQuant via BlockchainAcademics/XShorts Dec 2026: net exchange outflows 46,601 BTC in week to 15 Dec 2026 (1-year high) during price weakness; coins in private custody remove sellable supply without a buy order. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The long entry below has positive mean net move at 59-bar horizon, net 1bp round trip, on at least one momentum-class instrument, home BTCUSD.
2. Weaker threshold (entry_mode 1) or 13:00 ET entry (entry_mode 2) should not beat baseline if the named flow is real.

# Mechanism
Momentum, exchange-outflow supply lockup. Coins withdrawn to cold custody during drawdowns shrink the float available to sell; when price reclaims, thin sell-side supply lets continuation run. Proxy: prior 5 sessions down >=3% (withdrawal/absorption window) + prior session up + close above prior close at 11:00 ET. Family boundary: not stablecoin inflow (fresh fiat buy-side capital; this is sell-side supply removal); not miner capitulation (forced-seller exhaustion); not short squeeze (derivatives covering); not basis arbitrage. Source vs target: source BTC spot exchange flows; target BTCUSD CFD 5m. Differs: on-chain flows unobserved in OHLC, CFD 23/5 vs 24/7 spot, 1bp costs. Weakness: outflows create no buy order and recently coincided with falling price; proxy may capture generic reversal-reclaim.

# Entry
5-minute bars, ET clock. At 11:00 ET bar close, LONG if prior 5 sessions net down >=3% (stretch_mult), prior session up, close above prior session close (prior close approximated bars_per_day back from 15:55 ET bar). Maximum 1 trade per day, long only. Stage 4 iterations: entry_mode 1 weaker threshold, entry_mode 2 enter 13:00 ET.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above (RR 1.5), frozen at entry; time exit 59 bars; flatten 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped 0.99 x equity / price. Leverage 10. point_val 1.0.

# Parameters
mechanism: 24
atr_window: 14
stretch_mult: 0.03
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
Spec instrument: BTCUSD. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target in Mechanism.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
