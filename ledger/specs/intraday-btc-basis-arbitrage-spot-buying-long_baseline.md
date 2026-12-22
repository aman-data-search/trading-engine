<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-btc-basis-arbitrage-spot-buying-long -->
<!-- family_id: momentum-cash-and-carry-basis-arbitrage-spot-buy-56a367eb -->
<!-- spec_version: baseline -->
<!-- content_sha256: ae01dfafdcf0bc8dadf7ca3112ac2c0c9af740b029c2b439c2e382db4a1f2361 -->
# Strategy name
Intraday Btc Basis Arbitrage Spot Buying Long

# Source
Schmeling, Schrimpf & Todorov, Crypto carry (BIS Working Paper 1087, 2023): crypto futures basis is large and volatile, driven by trend-chasing leveraged-long demand against scarce cash-and-carry arbitrage capital; CF Benchmarks research on the CME Bitcoin basis as momentum- and sentiment-driven. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 35-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with BTCUSD the mechanism's home instrument.
2. The strong US-session rise that proxies basis widening carries any edge: a weaker +0.4% threshold (entry_mode 1) or an earlier 10:00 ET entry (entry_mode 2) should not beat the baseline if cash-and-carry spot buying is the flow being ridden.

# Mechanism
Momentum, cash-and-carry basis-arbitrage spot buying. Bitcoin futures persistently trade at a premium to spot because leveraged traders pay up for upside exposure without holding the coin; when US-session buying pushes price up fast, that premium widens, and cash-and-carry desks respond mechanically: buy spot bitcoin, short the futures, lock in the basis as yield. The spot leg is real, price-insensitive buying that must be executed while the premium is wide, and arbitrage capital is scarce relative to leveraged demand, so the spot bid works through the session rather than completing instantly. Entering long after a strong US-session rise rides that arbitrage spot bid into the afternoon. Family boundary: not BTC short-squeeze covering (no crowded-short capitulation or liquidation trigger; the buyer is the basis desk, not the covering short); not gamma-squeeze dealer hedging (no options delta hedging); not order-imbalance continuation (the causal buyer is identified — cash-and-carry arbitrage — not generic book imbalance). Source vs target: source is CME/perpetual Bitcoin futures basis versus spot; target BTCUSD CFD 5-minute bars. What differs: session (CFD 23/5 vs CME US hours; 13:00 ET is mid-US-session), costs (1 bp round trip), microstructure (no basis, funding or futures data in OHLC — a strong 4-hour rise is a crude proxy for basis widening that also captures plain momentum, the main weakness; the ETF-era basis trade postdates most of the sample, though offshore perpetual basis existed throughout).

# Entry
5-minute bars, ET clock. At the 13:00 ET bar close: if the last-4-hour return (close vs close 48 bars back) is at least +0.8%, LONG. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = weaker threshold +0.4%; entry_mode 2 = enter 10:00 ET with the same +0.8% last-4-hour condition.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 35 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 10
atr_window: 14
stretch_mult: 0.008
aux_mult: 0.0
sl_mult: 2.0
tp_mult: 3.0
time_exit_bars: 35
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 780
entry_end_et: 780
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: BTCUSD. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
