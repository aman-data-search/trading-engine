<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-rsi2-oversold-overbought-fade -->
<!-- family_id: mean-reversion-short-term-oscillator-extreme-fad-560c7deb -->
<!-- spec_version: baseline -->
<!-- content_sha256: e4f40cd2d0dc6147c77060153bd4ff854a9aaedbef5b91d05b6df7025e6bef73 -->
# Strategy name
Intraday RSI2 Oversold Overbought Fade

# Source
Wilder (1978), New Concepts in Technical Trading Systems (RSI origin); Connors & Alvarez (2008), Short Term Trading Strategies That Work — RSI(2) < 5 buy / > 95 sell, ~65-72% win rates, fast exit on the first bounce; short-term overreaction/reversal framing per Jegadeesh (1990) and Lehmann (1990). Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. On 5-minute bars, a 2-period RSI reading below 10 (oversold) or above 90 (overbought) marks short-term exhaustion: the last two closes moved so far in one direction that the price reverts in the fade direction within the next 24 bars (2 hours) more often than it continues.
2. The fade direction (long below RSI(2) 10, short above RSI(2) 90) has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument.
3. The effect is an oscillator-extreme effect, not a move-size effect: the trigger is the RSI(2) reading itself, computed only from closes, not the size of the preceding price move.

# Mechanism
Mean reversion, short-term oscillator-extreme fade. A 2-period RSI reacts almost entirely to the last two closes, so an extreme reading means the last two bars were near-unidirectional and large relative to the smoothed history — a short-term overshoot. Overshoots attract counter-trend flow (profit-taking on the extended leg, mean-reversion algos fading the move) and the price reverts within a few bars. Connors & Alvarez (2008) found RSI(2) extremes on daily bars reverted fast, with the edge partly in the fast exit (RSI crossing back) and in the SMA200 trend filter that kept trades with the trend. The family is the RSI(2)-extreme fade mechanism itself: fading a 2-period RSI extreme.
Family boundary: NOT stochastic/CCI/%R fade (different oscillator construction — RSI(2) uses only closes with Wilder smoothing, n=2); NOT Bollinger fade (oscillator extreme, not volatility band); NOT extreme-move reversal (trigger is oscillator extreme, not price-move size); NOT dual-MA (no crossover).
Source instrument vs target instrument: Connors tested daily bars on US equities, long-only, with an SMA200 trend filter. The target is 5-minute intraday bars on USDJPY (FX, the mean-reverting class), long/short, no trend filter. What differs: timeframe (daily bars to 5-minute intraday bars, so the reversion horizon compresses from days to a few bars); session (daily closes to a near-24h UTC 23/5 CFD cycle with a daily 1-trade cap); costs (1 bp round trip on the CFD vs the paper's frictionless daily closes); microstructure (intraday noise and spread are large relative to 5-minute moves, so a 2-period oscillator is very reactive); direction (both directions instead of long-only, because an intraday fade must trade both directions — the trend filter and daily horizon are dropped as the IDEA RULE adaptation). Honest note: Connors' edge partly lives in his fast exit (RSI crossing back toward 50) and his trend filter; both are adapted here — the exit is TP/time-exit based (TP 1.5R, 24-bar time exit), and the cross-back entry is tested as a Stage 4 iteration entry, not in the baseline.

# Entry
5-minute bars. RSI(2) computed on 5-minute closes with Wilder smoothing, n=2: gains and losses from consecutive closes; the first two one-bar changes in a 31-bar window ending at the bar seed the average gain and average loss (simple means), then each subsequent change updates the averages as avg = (avg*(n-1) + change)/n with n=2; RSI = 100 - 100/(1 + avg_gain/avg_loss), RSI = 100 when avg_loss is 0, RSI = 0 when avg_gain is 0. Entry at the close of a bar with RSI(2) < 10 enters LONG; RSI(2) > 90 enters SHORT. Both directions. Maximum 1 trade per UTC day. No session filter; entries may fire on any bar of the UTC day once the 31-bar RSI seed window is formed.

# Exits
Stop loss: 1.0 x ATR(14, 5-minute) beyond the entry price (below the entry for a long, above the entry for a short), set at entry. Take profit: 1.5 x the stop distance (tp_mult 1.5) in the fade direction from the entry price, set at entry. Time exit: 24 bars (2 hours) after the entry bar. Intraday flatten: a position still open at the first bar of a new UTC day is flattened as a time exit. Labels are exactly SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at the engine's purchasing-power cap (0.99 x allocated equity / entry price, floored to the lot step). Leverage 10.

# Parameters
rsi_period: 2
rsi_lo: 10
rsi_hi: 90
entry_mode: 0
atr_window: 14
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 24
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
bars_per_day: 276
point_val: 100000.0
lot_step: 0.01
leverage: 10.0

# Instruments
Spec instrument: USDJPY. Stage 4 class (mean-reverting class for this batch): USDJPY, EURUSD, XAUUSD, USOIL.cash. Source instrument: daily bars on US equities (Connors & Alvarez 2008). Target instrument: USDJPY 5-minute CFD bars. What differs: timeframe (daily to 5-minute intraday), session (daily closes to the 23/5 CFD cycle), costs (1 bp round trip), microstructure (intraday noise and spread large relative to 5-minute moves; RSI(2) is very reactive on 5-minute bars and may fire on most bars — if the sandbox shows the trigger fires on nearly every bar with no selectivity, that diagnostic is recorded honestly and no filter is silently added to the baseline; selectivity fixes belong in Stage 4 entry iterations or frozen variations).

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
