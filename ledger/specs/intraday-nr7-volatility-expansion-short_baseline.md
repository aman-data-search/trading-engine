<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-nr7-volatility-expansion-short -->
<!-- family_id: volatility-clustering-mean-reversion-of-volatili-0a6e8148 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 1f34e753c698070bf75bbba05814a0f8a2f8d72bbad51399d129bb8d863e7587 -->
# Strategy name
Intraday NR7 Volatility Expansion Short

# Source
Crabel, Toby (1990), "Day Trading with Short Term Price Patterns and Opening Range Breakout" — the NR7 pattern: a day whose high-low range is the narrowest of the last 7 sessions; volatility contraction precedes expansion. Documented mechanism pages: https://positioned.app/traders-glossary/nr7-pattern and https://kruegeralgorithms.com/en/research/market-wizards-intraday-rules-tested . Honesty flag: this is a classic practitioner book, not a peer-reviewed paper; Krueger's backtest of the NR7 bright spot flipped sign in its 2023 to June 2026 holdout. Treat NR7 here as a mechanism to test, not a proven edge.

# Hypothesis
1. A UTC day whose high-low range is the narrowest of the last 7 sessions (an NR7 day) is followed by a volatility expansion day: the next day's range breaks out of the NR7 day's range violently in the break direction.
2. On a downside break of the NR7 day's low, the move continues far enough the same day to reach 1.5R (R = distance from entry to the NR7 day's high) before the stop above the NR7 day's high is hit.
3. The effect is a short-only intraday volatility-expansion effect: it does not predict upside, and it does not persist beyond the day.

# Mechanism
Volatility clustering / mean-reversion of volatility: after extreme range contraction, trapped stops and liquidity build on both sides of the tight range, so the eventual break expands violently in the break direction as stops trigger and sidelined flow chases. Direction is revealed by the break itself; the short leg only trades a downside break. This is NOT an opening range, noise-band (no time-of-day average-deviation funnel, no VWAP), VWAP pullback, moving-average crossover, time-series momentum, first-half-hour to last-half-hour, overnight, extreme-move reversal (NR7 is an abnormally SMALL day, the opposite trigger), abnormal-day continuation, or same-slot mechanism: the trigger is the prior day's abnormally narrow range, and the entry is the break of that day's low.
Source vs target: the source was mainly US futures, daily bars, 1990s. The target is BTCUSD (CFD). What differs: BTC trades on the engine's uniform 23/5 CFD cycle (Monday 00:00 to Friday 22:59 UTC), so the "day" is a UTC calendar day built from 5-minute bars, with no exchange open/close and no overnight gap; BTC volatility is far larger and more jump-prone than 1990s futures, so the NR7 range and the stop distance are wider in R terms; costs and spreads differ; weekend and holiday effects in the source do not map cleanly. The transfer is a hypothesis to test in the sandbox, not an assumption.

# Entry
Short only. The prior UTC day must be NR7: its high-low range is strictly less than each of the previous 6 UTC days' high-low ranges. The next UTC day, in the window 00:00 to 18:00 UTC, short on the first 5-minute bar close below the NR7 day's low minus a buffer of 0.1 times the NR7 range. No entry if price is already below the trigger at the window open (the break must occur inside the window: the previous 5-minute bar's close must be at or above the trigger). Maximum 1 trade per day. The prior NR7 day must have at least 200 five-minute bars in the data (a partial day with a spuriously narrow range does not count as NR7).

# Exits
Stop loss: above the NR7 day's high, at NR7 high plus sl_buffer_mult times the NR7 range (baseline sl_buffer_mult 0.0, so the stop is the NR7 day's high); the level is fixed at entry and never moves. Take profit: entry minus 1.5 times R, where R is the stop distance (stop loss minus entry price). Time exit: flat at 23:55 UTC the same day if neither the stop loss nor the take profit has been hit. Labels are exactly SL / TP / TIME_EXIT.

# Sizing
Risk 1.0% of equity per trade. Position size = floor(1.0% x equity / (R x point value)), minimum 1 unit, capped at the leverage-10 purchasing power (0.99 x leveraged equity / entry price, floored to the lot step). Leverage 10 in Stage 5 broker settings. Point value and lot step come from instruments.json for the traded instrument.

# Parameters
entry_start_utc: 0 (00:00 UTC, entry window start)
entry_end_utc: 1080 (18:00 UTC, entry window end)
nr7_days: 7 (prior day's range narrowest of the last 7 sessions: itself vs the previous 6)
buffer_mult: 0.1 (entry trigger is NR7 low minus buffer_mult x NR7 range)
sl_buffer_mult: 0.0 (stop loss is NR7 high plus sl_buffer_mult x NR7 range)
tp_mult: 1.5 (take-profit distance, x R where R = stop loss minus entry price)
time_exit_utc: 1435 (23:55 UTC, the time cutoff; flat the same day)
risk_pct: 0.01 (1.0% risk per trade)
bar_minutes: 5
max_trades_daily: 1
point_val: from instruments.json for the traded instrument (BTCUSD 1.0)
lot_step: from instruments.json for the traded instrument (0.01)
leverage: 10.0

# Instruments
Target instrument: BTCUSD. Momentum class for Stage 4 entry search: BTCUSD, XAUUSD, US100.cash, USOIL.cash (spec instrument first). Source instrument in the book: US futures (mainly); target instrument BTCUSD (BTC spot / futures proxy). What differs is recorded in Mechanism.

# Timeframes
5-minute bars. Session window 00:00-18:00 UTC for entries; positions exit by time at 23:55 UTC the same day. History 2018-01-01 to 2026-12-03, split sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03.
