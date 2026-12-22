<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-gold-etf-creation-flow-long -->
<!-- family_id: momentum-gold-etf-creation-unit-authorised-parti-67d3c996 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 1af966b0d6c68ae49f01e48eccbb9d2a1e2d1c5578a384e3c75306bf39983fd4 -->
# Strategy name
Intraday Gold Etf Creation Flow Long

# Source
SPDR Gold Trust (GLD) trust-structure documentation (SEC filing): authorised participants create shares in 100,000-share baskets by buying bullion and delivering it to the trust's London vault; World Gold Council gold ETF flow reporting on creations as physical demand. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 59-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The strong US-morning move that proxies creation demand carries any edge: a weaker +0.15% threshold (entry_mode 1) or a later 13:00 ET entry (entry_mode 2) should not beat the baseline if authorised-participant bullion buying is the flow being ridden.

# Mechanism
Momentum, gold ETF creation-unit authorised-participant buying. When US investors buy physically backed gold ETFs hard enough to push shares to a premium, authorised participants arbitrage it by buying bullion in the London market, delivering it to the trust, and receiving newly created shares to sell. That bullion buying is mechanical and price-insensitive at the margin — the AP must source the metal the creation basket requires — and creation orders accumulate through the US session as ETF buying persists. On days when gold has already risen strongly through the US morning, part of that rise is ETF demand transmitting into physical buying, and the AP bid should keep working into the afternoon rather than reverse at midday. Family boundary: not sovereign reserve-accumulation reclaim (official-sector dip buying after a down day; this is US-session ETF creation flow after a strong up morning); not festival-season gold demand (no calendar window; the trigger is US-morning strength any day of the year); not leveraged ETF close rebalance fade (physically backed unleveraged trust creations in the morning, not leveraged-fund rebalancing at the close, and long continuation not a fade). Source vs target: source is GLD/IAU creations and London bullion; target XAUUSD CFD 5-minute bars. What differs: session (CFD 23/5 vs US ETF hours; 11:00 ET is mid-US-morning), costs (1 bp round trip), microstructure (no premium, flow or holdings data in OHLC — a strong US-morning rise is a crude proxy that also captures macro-driven gold momentum with no ETF flow behind it, the main weakness; APs may hedge in futures before buying bullion, blurring the timing).

# Entry
5-minute bars, ET clock. At the 11:00 ET bar close: if close is at least +0.3% above the 09:30 ET close (18 bars back), LONG. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = weaker threshold +0.15%; entry_mode 2 = enter 13:00 ET with the same +0.3% condition measured from the 09:30 ET close (42 bars back).

# Exits
Stop loss 1.5 x ATR(14) below entry close; take profit 2.25 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 59 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 9
atr_window: 14
stretch_mult: 0.003
aux_mult: 0.0
sl_mult: 1.5
tp_mult: 2.25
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

# Instruments
Spec instrument: XAUUSD. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
