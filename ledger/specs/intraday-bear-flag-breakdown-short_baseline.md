<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-bear-flag-breakdown-short -->
<!-- family_id: intraday-trend-continuation-after-a-bear-flag-co-da445898 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 22904ab71b6fcd2db09ec513a98fe98fb6601fe93990a1285c7b33c5987b31b1 -->
# Strategy name
Intraday Bear Flag Breakdown Short

# Source
Lo, Mamaysky & Wang (2000), "Foundations of Technical Analysis: Computational Algorithms, Statistical Inference, and Empirical Implementation", Journal of Finance 55(4), 1705-1765; free PDF https://www.mit.edu/~wangj/pap/LoMamayskyWang00.pdf. The paper tests whether technical patterns (including flags) carry incremental information beyond a random walk, using kernel-regression smoothing on US equities. Flags are continuation patterns: a sharp impulsive move (the pole), a shallow consolidation against the move (the flag), then a breakout in the original direction. Entry, exit and sizing below are Aman's own, per the IDEA RULE (never copy the paper as it is); the paper gives the mechanism only, no tradeable entry/exit/sizing. Reported numbers from the paper (NOT our data, daily US equities 1962-1996): several technical patterns, flags among them, show statistically significant incremental information over a random walk, but the paper reports informativeness, not profitability — no return, win rate or profit factor is claimed here.

# Hypothesis
1. On BTCUSD, a 5-minute close below a bear-flag low (after a sharp down pole and a shallow flag consolidation) is followed on average by further downside over the next 12 bars (60 minutes), net of 1 bp round-trip costs: mean net move > 0.
2. Continuation is stronger when the pole is larger relative to ATR(14): entries after larger poles (pole size / ATR) show a larger mean net move at 12 bars than entries after barely-qualifying poles.

# Mechanism
Intraday trend continuation after a bear-flag consolidation. After a sharp impulsive down move, sellers pause (profit-taking and short-covering) and price consolidates in a narrow, shallow range — but no real demand appears: the flag stays within the lower half of the pole's range and its total range stays small relative to the pole. A close below the flag low means the pause is over and the impulsive flow resumes; the sellers who waited out the flag re-enter and the late shorts' stops sit just above the flag high. Momentum / slow information diffusion and incomplete profit-taking: the impulse is too fast for all interested sellers to participate, so the flag is where the remaining supply queues, and the breakdown is the release. Family boundary: this is NOT a Donchian channel breakdown (no pole requirement, fixed-lookback channel, entry on a channel-low break); NOT an NR7 volatility expansion (compression without a directional pole); NOT a stop-loss cascade breakdown (entry is on the consolidation-low break after a pole, not on a stop-cluster level break); NOT a noise-band breakout (no time-of-day band, no anchor). Source instrument vs target instrument: the paper tested daily patterns on US equities (NYSE/AMEX/NASDAQ stocks); the target is BTCUSD on 5-minute bars. What differs: session (BTCUSD trades near-24h with no open/close auction, versus the US equity session); timeframe (the paper's flags form over days, ours over minutes — the mechanism is scale-free only if the pause-and-resume flow exists intraday, which is the hypothesis being tested); microstructure (crypto has no specialist/market-maker open, higher volatility, and weekend trading); costs (1 bp round trip assumed here, versus equity commissions/spreads in the paper's era). Why it should transfer: the pause-and-resume flow is a market-microstructure behaviour (impulse, pause, resumption), not an equity-specific one, and BTCUSD's high volatility makes impulsive poles frequent.

# Entry
Short only. 5-minute bars, any time of day (BTCUSD trades near-24h; no session window). At each 5-minute bar close, scan for a bear flag: pole = over the last at most 12 bars, the close-to-close drop is at least 2.0 x ATR(14) of 5-minute bars (ATR(14) ending at the current bar); pole low = lowest low over the pole span; pole size = the close-to-close drop. Flag = the at most 12 bars immediately following the pole: every flag bar stays within [pole low, pole low + 0.5 x pole size] (low at or above pole low, high at or below pole low + 0.5 x pole size) and the flag range (highest high minus lowest low over the flag bars) is at most 0.6 x pole size. Entry on the first 5-minute close below the flag low (lowest low of the flag bars). Scan order (documented choice): flag length from 12 bars down to 1 (longest consolidation first), pole intervals from 12 down to 1; the first valid (flag length, pole length) pair defines the setup. Maximum 1 trade per UTC day, no re-entry after an exit, no reversal on an opposite signal. The entry signal is evaluated on the bar's close; the fill is at the next minute bar's open (engine convention).

# Exits
Stop loss: flag high + 0.1 x ATR(14) (ATR(14) on 5-minute bars, ending at the entry bar); R = stop loss minus entry close. Take profit: entry close minus 1.5 x R. Time exit: flat 24 bars after entry, or at 22:55 UTC, whichever comes first; any position still open at the next UTC day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. Exits are decided on 5-minute bar closes (engine convention); the stop loss and take profit are locked at entry and never move.

# Sizing
Risk 1.0% of equity per trade. Cash risk budget = equity x 0.01. Dollar risk per unit = R in points x point value (BTCUSD point value 1.0 from instruments.json). Position size = floor(cash risk budget / dollar risk per unit), at least 1 unit, floored to the lot step (0.01), capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and the noise-band strategy). Size moves inversely with R so dollar risk stays 1% of equity.

# Parameters
- pole_bars: 12 (maximum pole span, bars)
- pole_mult: 2.0 (pole close-to-close drop must be at least this many x ATR(14))
- atr_window: 14 (ATR window, 5-minute bars)
- flag_bars: 12 (maximum flag length, bars)
- retrace_max: 0.5 (flag bars must stay within pole low + this fraction of pole size)
- flag_range_max: 0.6 (flag range must be at most this fraction of pole size)
- sl_buffer_mult: 0.1 (stop loss = flag high + this x ATR(14))
- tp_mult: 1.5 (take profit = entry - this x R)
- time_exit_bars: 24 (time exit, bars after entry)
- time_exit_utc: 1375 (22:55 UTC, time exit cutoff, minutes from midnight UTC)
- risk_pct: 0.01 (1.0% equity risk per trade)
- bar_minutes: 5 (5-minute bars)
- max_trades_daily: 1 (one trade per UTC day)
- bars_per_day: 276 (modal 5-minute bars per UTC day on BTCUSD; XAUUSD 264, US100.cash 255, USOIL.cash 264 — the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong; day logic uses the UTC day id, and bars_per_day is recorded as the modal day length)
- point_val: 1.0 (BTCUSD contract size from instruments.json; overridden by the registry when a symbol is given)
- lot_step: 0.01 (from instruments.json)
- leverage: 1.0 (broker leverage is set to 10.0 by the config/drivers at run time)

# Instruments
Spec instrument: BTCUSD. Momentum class for Stage 4: BTCUSD, US100.cash, XAUUSD, USOIL.cash. Source instrument (paper): US equities, daily bars. Target instrument: BTCUSD, 5-minute bars. What differs is recorded in Mechanism. All thresholds are instrument-relative (ATR multiples, fractions of pole size, R), never absolute points of another instrument.

# Timeframes
Timeframe 5m. Session: near-24h UTC (BTCUSD; no session window — entries may fire at any UTC hour, capped at 1 per UTC day). History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (25/45/30, 1-day embargo). Engine clock note: the engine's JIT kernels normally run on ET minutes; this strategy runs on UTC minutes (the dispatcher passes minute_utc/day_utc to this strategy type, and generate_signal computes UTC minutes from the bar timestamp), because the spec's day and cutoff are UTC. A half-day concept does not apply to BTCUSD.
