# Strategy name
Intraday Stop-Loss Cascade Breakdown Short

# Source
Osler, Carol L. (2005), "Stop-loss orders and price cascades in currency markets", Journal of International Money and Finance 24(2), 219-241. https://ideas.repec.org/a/eee/jimfin/v24y2005i2p219-241.html — free full text (FRBNY Staff Report 150, 2002 version): https://fraser.stlouisfed.org/files/docs/publications/frbnysr/frbny_sr150.pdf

# Hypothesis
1. When price breaks below the prior UTC calendar day's low with a confirming second close below the level, the subsequent move continues downward over the next 0.5-3 hours, because the breach triggers clustered stop-loss sell orders that execute as market orders.
2. The continuation is stronger when the breaking bar's range exceeds the median range of the prior 20 M5 bars (an unusually rapid move at the level, matching Osler's finding that trends are unusually rapid at stop-cluster levels).
3. The effect lasts hours, not days, so a 3-hour time exit captures it without overnight exposure.

# Mechanism
Stop-loss cascade / support-level breakdown (momentum family). Stop-loss orders cluster just beyond salient levels; when price breaches such a level, forced selling executes as market orders, triggering further stops in waves — a self-reinforcing cascade. Osler finds trends are unusually rapid at stop-cluster levels, the stop-loss response is larger and longer-lasting than the take-profit response, and significant for hours, not days. The edge exists because the selling is forced (liquidity demanders, not informed traders), so price must fall further to find willing buyers. Source instrument: FX majors USD/JPY, GBP/USD, EUR/USD from dealer order-book data. Target instrument: BTCUSD. What differs: crypto is 24/7 with no session close, so "prior day" is a UTC calendar day; leveraged perpetual longs make liquidation cascades structurally stronger than in spot FX, but volatility is far higher so stops must be wider; salient levels are round numbers ($1,000 steps) as well as the prior-day low. This is NOT an opening range (the level is yesterday's low, not the 09:30-09:45 range), noise-band (no time-of-day average-move band from the open), VWAP pullback, MA cross, time-series momentum (no past-return sign), overnight drift/fade or morning-to-close (no overnight or morning return), gamma hedging, extreme-move reversal (continuation, not reversal), abnormal-day continuation (intraday level breach, not next-day continuation after a large day), or same-slot periodicity.

# Entry
SHORT ONLY. First M5 close below the prior UTC calendar day's low, with a confirmation bar also closing below the level (entry fires on the confirmation bar's close; avoids a single-bar sweep). Require the breaking bar's range to exceed the median range of the prior 20 M5 bars (price-derived acceleration). One trigger per UTC day; no entry in the first 30 min after UTC midnight (the level is still forming). No entry after a trigger has already fired that day.

# Exits
Stop loss = above the broken prior-day low plus a buffer of 0.5 x the breaking bar's range. Take profit = 1.5R (R = stop loss minus entry price). Time exit after 36 M5 bars (3 hours) or flat at UTC midnight, whichever comes first. Labels: SL / TP / TIME_EXIT.

# Sizing
Risk 1.0% of equity per trade. Position size = floor(1% x equity / (R x point value)), capped at leverage-10 purchasing power (0.99 x equity x leverage / entry price, floored to lot_step). Leverage 10 in Stage 5 broker settings.

# Parameters
- prior-day low: minimum low of the prior UTC calendar day (level)
- confirm_bars: 2 (breaking bar + 1 confirmation bar, both closing below the level)
- range_mult: 1.0 (breaking bar range must exceed 1.0 x median range of prior 20 M5 bars)
- median_range_bars: 20
- sl_buffer_mult: 0.5 (stop loss = prior-day low + 0.5 x breaking bar range)
- tp_mult: 1.5
- time_exit_bars: 36 (3 hours)
- entry_start_utc: 30 (no entry before 00:30 UTC)
- risk_pct: 0.01
- bar_minutes: 5
- max_trades_daily: 1
- point_val: from instruments.json per instrument (BTCUSD 1.0, XAUUSD 100.0, US100.cash 1.0, USOIL.cash 100.0)
- lot_step: from instruments.json per instrument (0.01)
- leverage: 10.0 (Stage 5 broker settings)
- bars_per_day: modal 5-minute bars per UTC day, measured from the data (JIT day recovery, not a trading-rule parameter): BTCUSD 276, XAUUSD 264, US100.cash 255, USOIL.cash 264

# Instruments
BTCUSD (spec instrument; momentum class for Stage 4: BTCUSD, XAUUSD, US100.cash, USOIL.cash). Source instrument: FX majors USD/JPY, GBP/USD, EUR/USD (dealer order-book data). Target instrument: BTCUSD. What differs: crypto is 24/7 with no session close, so "prior day" is a UTC calendar day; leveraged perpetual longs make liquidation cascades structurally stronger than in spot FX, but volatility is far higher so stops must be wider; salient levels are round numbers ($1,000 steps) as well as the prior-day low.

# Timeframes
5-minute bars. Intraday only: flat by UTC midnight at the latest. History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03. Trading costs 1 bp round trip (0.5 bps/side) everywhere.
