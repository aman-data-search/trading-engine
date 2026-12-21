<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-weekly-high-anchor-breakout-long -->
<!-- family_id: momentum-reference-price-anchoring-release-a-sal-ff3d684d -->
<!-- spec_version: baseline -->
<!-- content_sha256: 36bf33ed96a4aad120519f3a8b587fcfcf0ac086b2c4041a44b46e0ee30e492f -->
# Strategy name
Intraday Weekly High Anchor Breakout Long

# Source
George & Hwang (2004, Journal of Finance), "The 52-Week High and Momentum Investing": nearness to the 52-week high explains momentum profits, consistent with traders anchoring on the salient reference price and underreacting to good news that would push price through it. Mechanism only; entry, exit and sizing are Aman's own intraday adaptation.

# Hypothesis
1. The long entry below has a positive mean net move at the 48-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with US100.cash the mechanism's home instrument.
2. The fresh anchor break carries any edge: two-close acceptance above the anchor, or buying proximity below it, should not beat the baseline if capitulation buying at the break is the driver.

# Mechanism
Momentum, reference-price anchoring release. A salient prior high acts as an anchor: holders and waiters treat it as the price the market already accepted, so good news is underpriced while price sits under the anchor and sellers supply stock there. When price finally closes through the anchor, the anchor is broken — waiters who wanted a pullback capitulate and buy higher, breakout systems trigger, and shorts anchored to the level cover — so the break itself releases a burst of forced and semi-forced buying that carries price further before a new anchor forms. The intraday adaptation uses the prior week's high (highest high of the four sessions before yesterday, located by modal bars-per-day offsets) as the salient anchor for a 5-minute trader. Family boundary: not Donchian channel breakdown/breakout (a rolling N-bar channel traded as a trend system in both directions with channel exits; this is a one-sided long entry on a fixed prior-week anchor with ATR exits, driven by anchoring capitulation, not channel trend following); not stop-loss cascade (no clustered-stop level break trigger beyond the anchor itself; the buyer is the capitulating waiter, not covering shorts alone); not opening-range drift (anchor is a weekly reference price, not a session range). Source vs target: source is monthly US stock portfolios ranked by price/52-week-high; target is US100.cash CFD on 5-minute bars with a weekly anchor. What differs: horizon (months to hours), instrument (index CFD vs single stocks — anchor salience may be weaker in an index), session (CFD 23/5), costs (1 bp round trip), microstructure (no observable waiter flow; the fresh close through the anchor is the proxy).

# Entry
5-minute bars, ET clock, 10:00-15:00 ET. Anchor = highest high over the bars from 5 modal days ago to 1 modal day ago (the four sessions before yesterday). LONG at the close on a fresh break: close above the anchor, previous close at or below the anchor, and close in the top half of the bar's range. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = acceptance, two consecutive closes above the anchor with the second rising; entry_mode 2 = proximity, close within 0.2% below the anchor and rising for two bars.

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.5 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 48 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 5.0
aux_mult: 0.002
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 48
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 600
entry_end_et: 900
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
