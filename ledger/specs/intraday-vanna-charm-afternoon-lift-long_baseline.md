<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-vanna-charm-afternoon-lift-long -->
<!-- family_id: momentum-vanna-charm-dealer-hedge-buyback-under-9c5b1cab -->
<!-- spec_version: baseline -->
<!-- content_sha256: e56c9b6d8204d354970ac9d52898c645e2663f347b3d95b79afac5ea153c0407 -->
# Strategy name
Intraday Vanna Charm Afternoon Lift Long

# Source
Second-order Greeks hedging mechanics (vanna = dDelta/dIV, charm = dDelta/dt; Black-Scholes): dealers short out-of-the-money puts must buy back futures hedges as IV falls and as expiry approaches. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. On a day already up strongly by 14:00 ET and holding near its intraday high (IV-compression footprint), long US100.cash into the close earns the mechanical dealer hedge-buyback lift, positive mean net move at the 24-bar horizon net of 1 bp round-trip costs on at least one momentum-class instrument, US100.cash the home instrument.
2. The near-high acceptance carries the edge: a strong morning that has already rolled over by 14:00 should not beat the baseline.

# Mechanism
Momentum, vanna/charm dealer hedge buyback. Under usual index positioning dealers are short OTM puts bought for protection and hedge with short futures. When the market rises and IV compresses through the afternoon, those puts' deltas shrink toward zero (vanna), and time decay shrinks them further (charm, strongest near expiry/0DTE); dealers must buy back part of the short hedge — forced, price-insensitive buying that firms the market into the close even without new bullish flow. OHLC proxy: by 14:00 ET price is up at least 3.0 x ATR(14) from the 09:30 open and within 1.0 x ATR(14) of the intraday high (rising market, fear premium bleeding out). Family boundary: not gamma-squeeze dealer hedging (gamma flow is delta change from price movement through strikes on an impulse bar; vanna/charm flow is delta change from IV and time at a fixed afternoon clock — different Greek, different trigger); not leveraged-ETF close rebalance fade (different forced buyer, and this goes with the lift); not closing-auction pressure fade (entry is 14:00, mechanism is hedge buyback, not auction imbalance). Source vs target: source is US index options (SPX/NDX); target US100.cash CFD 5-minute bars. What differs: session (CFD 23/5 vs RTH), costs (1 bp round trip), microstructure (no IV or positioning data in OHLC — the up-and-near-high day is a proxy, and if dealer positioning flips the flow flips; main weakness).

# Entry
5-minute bars, ET clock. At the 14:00 ET bar: close minus 09:30 ET open at least 3.0 x ATR(14), and intraday high since 09:30 minus close at most 1.0 x ATR(14) — LONG at that close. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = enter at 15:00 ET instead; entry_mode 2 = weaker day, up at least 1.5 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.5 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 24 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 3.0
aux_mult: 1.0
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 840
entry_end_et: 845
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
