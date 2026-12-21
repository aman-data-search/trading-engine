<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-rsi-momentum-regime-pullback-long -->
<!-- family_id: momentum-rsi-range-shift-regime-persistence-rsi-9839e272 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 7dfc2eb0c1324e8323dbd022155253209000f0c4f9990991fb5a7b02a68d9e17 -->
# Strategy name
Intraday Rsi Momentum Regime Pullback Long

# Source
Andrew Cardwell RSI range rules, popularised by Constance Brown (Technical Analysis for the Trading Professional, 1999): in a bull trend RSI oscillates roughly 40-80 with the 40-50 zone as pullback support; a reading above 60 is momentum strength, not exhaustion. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 36-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with BTCUSD the mechanism's home instrument.
2. The regime-plus-pullback structure carries any edge: crossing back above 50 instead of 55, or requiring a stronger prior regime peak, should not beat the baseline if the range-shift story is real.

# Mechanism
Momentum, RSI range-shift regime persistence. RSI is a smoothed rate of change; its operating range shifts with the trend regime because in a genuine uptrend demand absorbs pullbacks before momentum can reach oversold. Once RSI has printed above 60 the market is in the bullish range (40-80): pullbacks die in the 40-55 zone as trend followers and systematic momentum books re-add, and RSI turning back up through 55 marks that re-acceleration. Buying that resumption trades with the regime instead of fading strength. Family boundary: not RSI-2 oversold/overbought fade (opposite sign, 2-period RSI at extremes fading the move; this is 14-period RSI regime identification buying continuation); not momentum-divergence exhaustion fade (no divergence condition; high RSI is treated as strength); not dual-MA crossover trend (no moving averages; the regime is read from the oscillator's range, and entry is the pullback resumption, not a cross of price averages). Source vs target: source is daily equity/futures trend trading; target is BTCUSD CFD on 5-minute bars. What differs: timeframe (days to 5 minutes — the regime is intraday, far noisier), session (BTC trades near-24h; entries restricted to 10:00-15:00 ET liquid hours), costs (1 bp round trip), microstructure (fragmented crypto venues vs listed futures).

# Entry
5-minute bars, ET clock, 10:00-15:00 ET. LONG at the close when all hold: (a) regime — RSI(14) printed above 60 within the last 36 bars; (b) pullback — RSI(14) dipped into the 35-55 zone within the last 12 bars; (c) resumption — RSI(14) crosses back above 55 on this bar; (d) price above its close 36 bars earlier. Maximum 2 trades per day. Stage 4 iterations: entry_mode 1 = resumption cross above 50 instead of 55; entry_mode 2 = regime peak above 70 required instead of 60.

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.5 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 36 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
atr_window: 14
stretch_mult: 60.0
aux_mult: 55.0
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 36
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
entry_start_et: 600
entry_end_et: 900
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: BTCUSD. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
