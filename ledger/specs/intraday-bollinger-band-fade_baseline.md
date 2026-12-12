<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-bollinger-band-fade -->
<!-- family_id: mean-reversion-volatility-adaptive-band-fade-a-b-7684e585 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 60cf5d59ab8c7165c6a3f3e8caf5d22842caae492e83170cb829cbf42e8f1d56 -->
# Strategy name
Intraday Bollinger Band Fade

# Source
Lento, Gradojevic & Wright (2007), "Investment information content in Bollinger Bands?", Applied Financial Economics Letters 3(4):263-267; Bollinger (2001), Bollinger on Bollinger Bands. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. On 5-minute bars, a close outside the 20-bar Bollinger Band (SMA +/- 2 sigma) is overextended relative to its own recent volatility and the price reverts toward the middle band (20-SMA) within the next 24 bars (2 hours) more often than it continues away from it.
2. The fade direction (long below the lower band, short above the upper band) has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument.
3. The effect is a band-position effect, not a move-size effect: a close outside the band reverts even when the preceding move is small.

# Mechanism
Mean reversion, volatility-adaptive band fade. A Bollinger Band widens and narrows with the instrument's own recent volatility, so a close outside the band is stretched relative to what that instrument has recently done, not relative to a fixed distance. Stretched prices attract counter-trend flow (profit-taking on the extended leg, mean-reversion algos, liquidity providers fading the move) and the price is pulled back toward the middle band, which is the local fair-value anchor. Lento, Gradojevic & Wright (2007) found the contrarian (fade-the-band) reading of Bollinger Bands beat the breakout reading, and that Bollinger Bands performed best in FX, the most mean-reverting asset class. The family is the band-fade mechanism itself: fading a volatility-adaptive band extreme.
Family boundary: NOT a Donchian/channel breakout (this fades band extremes, opposite sign to a breakout); NOT an RSI/stochastic fade (the trigger is band position, not an oscillator); NOT VWAP (no volume anywhere in the rule); NOT an extreme-move reversal (the trigger is band position, not the size of the preceding move).
Source instrument vs target instrument: the paper tested daily bars on equity indices and FX pairs. The target is 5-minute intraday bars on EURUSD (FX, the same mean-reverting class the paper found worked best). What differs: timeframe (daily bars to 5-minute intraday bars, so the reversion horizon compresses from days to hours); session (daily closes to a near-24h UTC 23/5 CFD cycle with a daily 1-trade cap); costs (1 bp round trip on the CFD vs the paper's frictionless daily closes); microstructure (intraday noise and spread are large relative to 5-minute moves, so the band must be wide enough that a touch is a real stretch, not noise).

# Entry
5-minute bars. Bollinger(20, 2) computed on closes, including the current bar's close. Entry at the close of a bar that closes outside a band: close below the lower band enters LONG; close above the upper band enters SHORT. Both directions. Maximum 1 trade per UTC day. No session filter; entries may fire on any bar of the UTC day once the 20-bar band is formed.

# Exits
Stop loss: 1.0 x ATR(14, 5-minute) beyond the entry price (below the entry for a long, above the entry for a short), set at entry. Take profit: the middle band (20-SMA) level frozen at entry (the take-profit distance is therefore at least 2 sigma by construction). Time exit: 24 bars (2 hours) after the entry bar. Intraday flatten: a position still open at the first bar of a new UTC day is flattened as a time exit. Labels are exactly SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at the engine's purchasing-power cap (0.99 x allocated equity / entry price, floored to the lot step). Leverage 10.

# Parameters
bb_window: 20
bb_mult: 2.0
atr_window: 14
sl_mult: 1.0
tp_band_mult: 0.0
time_exit_bars: 24
entry_mode: 0
min_stretch_atr: 0.0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
bars_per_day: 276
point_val: 100000.0
lot_step: 0.01
leverage: 10.0

# Instruments
Spec instrument: EURUSD. Stage 4 class (mean-reverting class for this batch): EURUSD, USDJPY, XAUUSD, USOIL.cash. Source instrument: daily bars on equity indices and FX pairs (Lento, Gradojevic & Wright 2007). Target instrument: EURUSD 5-minute CFD bars. What differs: timeframe (daily to 5-minute intraday), session (daily closes to the 23/5 CFD cycle), costs (1 bp round trip), microstructure (intraday noise and spread large relative to 5-minute moves).

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
