<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-stablecoin-inflow-buying-long -->
<!-- family_id: momentum-stablecoin-inflow-deployment-fresh-fiat-535d4f9e -->
<!-- spec_version: baseline -->
<!-- content_sha256: 0a869b1ebd7b199f24ce360616eec50ddf9183eb8c3a43343bb2d3f5e6d6302c -->
# Strategy name
Intraday Stablecoin Inflow Buying Long

# Source
Stablecoin exchange-inflow literature (CryptoQuant via CoinSpot): stablecoins on exchanges are standby buying capital, inflows preceded rallies; Goodman Macro correlation study noted as weakness (next-week predictive power ~0.09 corr). Mechanism only.

# Hypothesis
1. The long entry below has positive mean net move at 59-bar horizon, net 1bp round trip, on at least one momentum-class instrument, home BTCUSD.
2. Weaker threshold (entry_mode 1) or 13:00 ET entry (entry_mode 2) should not beat baseline if the named flow is real.

# Mechanism
Momentum, stablecoin inflow deployment. Fresh fiat minted into stablecoins and deposited to exchanges is capital that must buy spot crypto to deploy; deployment is sliced over hours-days, so a strong up session (inflow footprint) continues next morning. Family boundary: not fund-flow chasing (equity fund flows), not BTC basis arbitrage, not short squeeze. Source vs target: source BTC spot exchanges; target BTCUSD CFD 5m. Differs: mint/inflow unobserved in OHLC, price strength is proxy and may be generic momentum — main weakness.

# Entry
5-minute bars, ET clock. At 11:00 ET bar close, LONG if mechanism condition holds (see Parameters stretch_mult; prior close approximated bars_per_day back from 15:55 ET bar). Maximum 1 trade per day, long only. Stage 4 iterations: entry_mode 1 weaker threshold, entry_mode 2 enter 13:00 ET.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above (RR 1.5), frozen at entry; time exit 59 bars; flatten 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped 0.99 x equity / price. Leverage 10. point_val 1.0.

# Parameters
mechanism: 17
atr_window: 14
stretch_mult: 0.015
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
