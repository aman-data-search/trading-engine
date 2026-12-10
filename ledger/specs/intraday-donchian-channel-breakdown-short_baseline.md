# Strategy name
Intraday Donchian Channel Breakdown Short

# Source
Szakmary, Shen & Sharma (2010), "Trend-following trading strategies in commodity futures: A re-examination", Journal of Banking & Finance 34(2), 409-426. https://ideas.repec.org/a/eee/jbfina/v34y2010i2p409-426.html — NOTE: the paper tests both dual-MA crossover and channel strategies; ONLY the channel-breakout parameterisation is used here. The dual-MA parameterisation is excluded (Brock) and is not carried forward. The entry, exit and sizing below are Aman's own, inspired by the paper's mechanism, not a copy of the paper's rule (plan Section 3.15, Aman's idea rule).

# Hypothesis
1. When USOIL closes below the lowest low of the prior 20 five-minute bars during liquid New York hours, the subsequent 0.5-2 hours move further down on average, net of costs.
2. The move persists long enough that a 2R take profit is reached more often than the stop loss, so the rule has positive expectancy and a profit factor above 1.0 on validation.
3. The edge is a continuation edge, not a reversal: the breakdown is the start of the move, not its end.

# Mechanism
Rolling channel-breakout trend following (momentum family). Information diffuses slowly and large funds build positions over hours, not seconds, so once price makes a new low over a rolling window, systematic trend-following selling piles in and the move persists. Szakmary et al. find channel-breakout rules earned significant positive returns net of costs in at least 22 of 28 commodity futures markets. This is NOT an opening range (no fixed opening-range window), NOT a noise band (the band is not a time-of-day average move from the open), NOT a VWAP pullback, NOT time-series momentum (a level breakout, not the sign of a past return), NOT a dual-MA crossover (highs/lows, not averages), NOT overnight drift/fade or morning-to-close (no overnight or morning return), NOT gamma hedging, NOT an extreme-move reversal (continuation, not reversal), NOT abnormal-day continuation (an intraday rolling-window breakout, not next-day after a large day), and NOT same-slot periodicity. Source instrument: 28 commodity futures markets (daily/monthly data). Target instrument: USOIL.cash (WTI CFD). Why it should transfer: the mechanism is cross-market trend-following crowding, which Szakmary et al. find in 22 of 28 commodity markets, and crude oil is one of the most trend-followed commodity markets. What differs: single-market intraday (M5) adaptation of a daily/monthly rule — the paper never tests it intraday; the diversification benefit across 28 markets is lost; oil has scheduled inventory-report spikes (EIA, Wednesday 10:30 ET) and a near-24h session, so the trading window is restricted to liquid New York hours (09:30-14:00 ET) with the EIA exclusion in the Entry section.

# Entry
SHORT ONLY. Rolling lowest low of the prior 20 M5 bars (100 minutes, excluding the current bar). Short on the FIRST M5 close below that low, where "first" means the previous bar's close was still at or above its own 20-bar lowest low (a fresh break, not a bar that was already below its rolling low). Entry window 09:30-14:00 ET only (570-840 ET minutes). One trigger per session (max 1 trade per day). No entry within 30 minutes either side of the weekly EIA release (Wednesday 10:30 ET, so no entry 10:00-11:00 ET on Wednesdays; a timestamp-known exclusion).

# Exits
Stop loss = above the 20-bar channel midpoint at entry (highest high + lowest low of the prior 20 M5 bars, divided by 2), or above the recent swing high at entry (highest high of the prior 10 M5 bars, excluding the entry bar), whichever is nearer (lower) to the entry close. Both levels sit above the entry close by construction (the entry close is below the 20-bar lowest low, which is below both candidate levels), so the risk distance R = stop loss minus entry close is always positive. Take profit = entry close minus 2R (tp_mult 2.0). Early exit (Turtle-style channel exit): a close above the 10-bar high (highest high of the prior 10 M5 bars, excluding the current bar) exits the trade and is labelled TIME_EXIT. Time exit: flat after 24 M5 bars held (2 hours) or flat at 16:00 ET, whichever comes first, labelled TIME_EXIT. Label set: SL / TP / TIME_EXIT — the early channel exit is counted as TIME_EXIT, as defined here.

# Sizing
Risk 1.0% of equity per trade. Position size = floor(1% x equity / (R x point value)), minimum 1 unit, capped at the leverage-10 purchasing power (0.99 x leveraged equity / entry price, floored to the lot step). Point value and lot step come from instruments.json for the traded instrument. Leverage 10 in Stage 5 broker settings.

# Parameters
channel_bars: 20
exit_high_bars: 10
tp_mult: 2.0
time_exit_bars: 24
entry_start_et: 570 (09:30 ET)
entry_end_et: 840 (14:00 ET)
time_exit_et: 960 (16:00 ET)
eia_exclusion: Wednesday, 600-660 ET minutes (10:00-11:00 ET)
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
point_val: from instruments.json (USOIL.cash 100.0)
lot_step: from instruments.json (0.01)
leverage: 10.0

# Instruments
Target instrument: USOIL.cash (WTI CFD). Source instrument: 28 commodity futures markets (daily/monthly data). Why it should transfer: the mechanism is cross-market trend-following crowding, which Szakmary et al. find in 22 of 28 commodity markets, and crude oil is one of the most trend-followed commodity markets. What differs: single-market intraday (M5) adaptation of a daily/monthly rule — the paper never tests it intraday; the diversification benefit across 28 markets is lost; oil has scheduled inventory-report spikes (EIA, Wednesday 10:30 ET) and a near-24h session, so the trading window is restricted to liquid New York hours (09:30-14:00 ET) with the EIA exclusion. Stage 4 tests the baseline entry on the momentum class (USOIL.cash, XAUUSD, BTCUSD, US100.cash) and carries forward one instrument.

# Timeframes
5-minute bars. Session 09:30-16:00 ET (entry 09:30-14:00 ET). History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03.
