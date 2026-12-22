<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-buyback-bid-reclaim-long -->
<!-- family_id: momentum-corporate-buyback-bid-absorption-reclai-4ac24755 -->
<!-- spec_version: baseline -->
<!-- content_sha256: a2e632ee88c2ff6edafd889eef9fcf51a0cfebd06d2741d617625a447ee687ae -->
# Strategy name
Intraday Buyback Bid Reclaim Long

# Source
Open-market repurchase price-support literature: McNally, Smith & Barnes (2006) intraday price impact of repurchase trades; Brown & Pinder on daily entry/exit triggers — firms enter to repurchase after price downturns, stay while returns are negative, and provide price support below VWAP. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 59-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with US100.cash the mechanism's home instrument.
2. The down-day plus reclaim sequence carries any edge: a weaker down-day threshold (entry_mode 1) or a later 13:00 ET entry (entry_mode 2) should not beat the baseline if the corporate buyback bid is what absorbs the selling.

# Mechanism
Momentum, corporate buyback-bid absorption reclaim. US corporates are the largest structural buyer of US equities; buyback desks execute VWAP-style through the session, step in more aggressively after down days (price support motive, 10b-18 safe harbour), and keep bidding while the price is below their reference levels. After a down day, a morning reclaim back above the prior close is the observable footprint of that bid absorbing supply: sellers who pressed the down day are now wrong-footed, shorts cover into the reclaim, and the buyback bid remains underneath into the close. Family boundary: not RSI momentum regime pullback (no oscillator; the trigger is the prior-close reclaim after a down day, a flow-absorption level); not prior-day level bounce (that fades into the level; this enters only after the level is reclaimed upward, with the move); not broken-level retest failure (long reclaim of prior close, not short retest rejection of broken support). Source vs target: source is US single-stock repurchase programmes; target US100.cash CFD 5-minute bars, where mega-cap buybacks dominate index flow. What differs: session (CFD 23/5 vs RTH), costs (1 bp round trip), microstructure (no repurchase disclosure in OHLC — down-day-plus-reclaim is a proxy that also captures generic dip-buying, which is the main weakness; buyback blackout windows around earnings are not modelled).

# Entry
5-minute bars, ET clock. At the 11:00 ET bar close: if the prior session fell at least 0.5% (prior close vs close before it) and close is back above the prior close, LONG. Prior close is approximated by the close bars_per_day - 59 bars back (the 15:55 ET bar of the prior session under modal bars-per-day). Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = weaker down day, threshold 0.25%; entry_mode 2 = enter 13:00 ET with the same conditions.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 59 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
atr_window: 14
stretch_mult: 0.005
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

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
