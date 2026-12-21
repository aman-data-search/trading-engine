<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-btc-short-squeeze-covering-long -->
<!-- family_id: momentum-forced-short-covering-liquidation-casca-47d74fac -->
<!-- spec_version: baseline -->
<!-- content_sha256: 745d31412368ded942248bcc0849168edf14aa3a8822e0facd7ed3d7624d5a53 -->
# Strategy name
Intraday BTC Short Squeeze Covering Long

# Source
Perpetual-futures liquidation mechanics: leveraged shorts are force-closed by the exchange buying back the contract when collateral is exhausted; clustered short liquidations push price up into the next cluster (exchange liquidation documentation; CoinGlass liquidation reporting). Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. After a multi-day decline that crowds leveraged shorts, an impulsive up-move that reclaims the prior day's high range continues intraday as forced covering cascades, with positive mean net move at the 24-bar horizon net of 1 bp round-trip costs on at least one momentum-class instrument, BTCUSD the home instrument.
2. The crowded-short precondition carries the edge: the same impulse without a prior decline should not beat the baseline.

# Mechanism
Momentum, forced short covering / liquidation cascade. In BTC perpetuals, a sustained decline builds a large stock of leveraged shorts whose liquidation prices sit above the market. An up-impulse through recent highs starts liquidating them; each forced buy lifts price into the next liquidation cluster, so buying is price-insensitive and self-reinforcing until the crowded stock is cleared. OHLC proxy: prior 3-day return below -3% (crowding precondition) plus a 30-minute impulse above +1.5% closing above the highest high of the prior 24 bars (cascade ignition). Family boundary: not gamma-squeeze dealer hedging (forced buyer there is a dealer hedging short calls; here it is leveraged shorts being liquidated — different forced buyer, different precondition); not stop-loss cascade breakdown mirrored (no level-break stop trigger; the trigger is impulse-after-decline, and the flow is liquidation, not discretionary stops); not range-expansion continuation (requires the multi-day decline precondition). Source vs target: source is BTC perpetual futures; target BTCUSD CFD 5-minute bars. What differs: session (CFD 23/5 vs 24/7 perps), costs (1 bp round trip), microstructure (no funding/open-interest/liquidation data in OHLC — crowding is proxied by prior decline, the main weakness).

# Entry
5-minute bars, ET clock, 00:00-22:00 ET. Prior 3 trading days return (close vs close 3 x bars_per_day bars ago) below -3.0%, 6-bar return above +1.5%, and close above the highest high of the prior 24 bars — LONG at that close. Maximum 2 trades per day. Stage 4 iterations: entry_mode 1 = weaker crowding, prior decline below -1.5%; entry_mode 2 = stronger impulse, 6-bar return above +2.5%.

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.5 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 24 bars; flatten at 23:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
atr_window: 14
stretch_mult: 0.03
aux_mult: 0.015
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
entry_start_et: 0
entry_end_et: 1320
leverage: 10.0
time_exit_et: 1435
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: BTCUSD. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
