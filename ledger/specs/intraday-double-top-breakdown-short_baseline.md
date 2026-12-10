<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-double-top-breakdown-short -->
<!-- family_id: two-failed-tests-of-the-same-resistance-supply-a-457bf4cf -->
<!-- spec_version: baseline -->
<!-- content_sha256: 70c473eb09a0485dd3651eff12880d6bb9011eac4e7df4222869dbc0fd8ba6da -->
# Strategy name
Intraday Double Top Breakdown Short

# Source
Lo, Mamaysky & Wang (2000), "Foundations of Technical Analysis: Computational Algorithms, Statistical Inference, and Empirical Implementation", Journal of Finance 55(4), 1705-1765 — the double-top pattern carries incremental information for future returns beyond a random walk; Edwards & Magee (1948), Technical Analysis of Stock Trends — the double top as a reversal pattern: two failed tests of the same resistance, breakdown below the intervening trough. Entry, exit and sizing below are Aman's own, per the IDEA RULE (never copy the paper as it is); the papers give the mechanism only, no tradeable entry/exit/sizing. Reported numbers from Lo et al. (NOT our data, US equities, daily bars, 1962-1996): the double-top pattern is informative for subsequent returns — no return, win rate or profit factor is claimed here.

# Hypothesis
1. On USOIL, a 5-minute close below the trough of a double top (peaks within 1.5%, at least 22 bars apart, trough at least 1.0% below the lower peak) is followed on average by further downside over the next 12 bars (60 minutes), net of 1 bp round-trip costs: mean net move > 0.
2. The trough-depth filter adds information: entries that require the trough to be at least 1.0% below the lower peak show a larger mean net move at 12 bars than entries that ignore trough depth.

# Mechanism
Two failed tests of the same resistance = supply at that level is real. Buyers pushed price to the level twice and twice could not hold above it; the second test's buyers are trapped long at the top, and the breakout buyers who bought the second test expecting a breakout are trapped too. When price breaks below the intervening trough, both groups sell — the second-test longs exit at a loss and the breakout buyers' stops trigger — so the breakdown level becomes the trigger for forced selling, and the short rides the ensuing down-move. Momentum / slow information diffusion: the first test alone is noise (any local high can be retested), but the second failed test at the same level within tolerance confirms the resistance is a real supply zone, and the trough break is the observable moment the trapped longs capitulate. Family boundary: this is NOT a bear-flag breakdown (no impulsive pole, no shallow consolidation — a reversal setup, not a continuation pause; the entry is a trough break after two matched peaks, not a flag-low break after a pole); NOT a Donchian channel breakdown (the trigger is the trough between two matched peaks, a pattern-defined level, not a rolling N-bar low); NOT a stop-loss cascade breakdown (the entry is on the trough break after two failed tests, not on a stop-cluster level break, and the causal story is trapped second-test longs capitulating, not a cascade of resting stops); NOT a broken-level retest failure (no prior-day level, no retest of a broken level — the setup is two peaks and a trough, all within the same day). Source instrument vs target instrument: Lo et al. tested US equities on daily bars; Edwards & Magee describes stock charts. The target is USOIL on 5-minute bars. What differs: timeframe (daily bars in the paper versus 5-minute intraday bars here — the pattern is compressed from weeks to hours); instrument (equities versus an oil CFD — oil is driven by inventory, OPEC and macro flows rather than single-stock earnings); session (exchange hours versus a near-24h CFD session with a daily pause); microstructure (oil has a different tick structure and its resistance levels are intraday swing highs rather than multi-week chart highs); costs (1 bp round trip assumed here, versus equity commissions in the paper's era). Why it should transfer: the mechanism is about trapped buyers at a twice-tested level, which is a market-microstructure behaviour (buyers cluster at a visible prior high in every market), not an equity-specific one, and a twice-tested intraday high in oil is one of the most-watched levels in the contract.

# Entry
Short only. 5-minute bars, UTC clock. A peak is a local high: bar j is a peak when its high is the highest high of the 7 bars j-3 through j+3 (3 bars either side); a peak is confirmed only on bar j+3, when the bars after it are known. Peak 1 is the first confirmed peak of the UTC day. Peak 2 is a later confirmed peak at least 22 bars after peak 1 whose high is within 1.5% of peak 1's high (|H2 - H1| / H1 <= 0.015). A confirmed peak more than 1.5% above peak 1 invalidates peak 1 and becomes the new peak 1. The trough is the lowest low of the bars from peak 1 through peak 2 inclusive; it must be at least 1.0% below the lower of the two peaks, otherwise peak 2 does not complete the pattern and peak 1 stays open for a later peak 2. Once peak 2 completes the pattern (peaks matched, trough deep enough), the setup is armed. Entry on the first 5-minute close below the trough low, on or after the bar that confirms peak 2. A confirmed peak more than 1.5% above the higher peak while armed invalidates the pattern and becomes the new peak 1. The full pattern (peak 1, trough, peak 2, entry) must complete within a single UTC day; the state resets at the UTC day boundary. Maximum 1 trade per UTC day, no re-entry after an exit. The entry signal is evaluated on the bar's close; the fill is at the next minute bar's open (engine convention).

# Exits
Stop loss: the higher of the two peaks plus 0.1 x ATR(14) (ATR(14) on 5-minute bars, ending at the entry bar); R = stop loss minus entry close. Take profit: entry close minus 1.5 x R. Time exit: flat 24 bars after entry, or at 22:55 UTC, whichever comes first; any position still open at the next UTC day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. Exits are decided on 5-minute bar closes (engine convention); the stop loss and take profit are locked at entry and never move.

# Sizing
Risk 1.0% of equity per trade. Cash risk budget = equity x 0.01. Dollar risk per unit = R in points x point value (USOIL point value 100.0 from instruments.json). Position size = floor(cash risk budget / dollar risk per unit), at least 1 unit, floored to the lot step (0.01), capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and the noise-band strategy). Size moves inversely with R so dollar risk stays 1% of equity.

# Parameters
- peak_tol_pct: 1.5 (peak 2 high within this % of peak 1 high; also the invalidation threshold above the higher peak)
- min_peak_gap_bars: 22 (peak 2 at least this many bars after peak 1)
- trough_min_pct: 1.0 (trough at least this % below the lower peak)
- peak_window_bars: 3 (a peak is the highest high of this many bars either side)
- atr_window: 14 (ATR window, 5-minute bars)
- sl_buffer_mult: 0.1 (stop loss = higher peak + this x ATR(14))
- tp_mult: 1.5 (take profit = entry - this x R)
- time_exit_bars: 24 (time exit, bars after entry)
- time_exit_utc: 1375 (22:55 UTC, time exit cutoff, minutes from midnight UTC)
- risk_pct: 0.01 (1.0% equity risk per trade)
- bar_minutes: 5 (5-minute bars)
- max_trades_daily: 1 (one trade per UTC day)
- bars_per_day: 264 (modal 5-minute bars per UTC day on USOIL; BTCUSD 276, XAUUSD 264, US100.cash 255 — the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong; day logic uses the UTC day id, and bars_per_day is recorded as the modal day length)
- point_val: 100.0 (USOIL contract size from instruments.json; overridden by the registry when a symbol is given)
- lot_step: 0.01 (from instruments.json)
- leverage: 1.0 (broker leverage is set to 10.0 by the config/drivers at run time)

# Instruments
Spec instrument: USOIL. Momentum class for Stage 4: BTCUSD, US100.cash, XAUUSD, USOIL.cash. Source instrument (paper): US equities, daily bars. Target instrument: USOIL, 5-minute bars. What differs is recorded in Mechanism. All thresholds are instrument-relative (percentages of price, ATR multiples, R), never absolute points of another instrument.

# Timeframes
Timeframe 5m. Session: near-24h UTC (USOIL; entries may fire at any UTC hour, capped at 1 per UTC day). History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (25/45/30, 1-day embargo). Engine clock note: the engine's JIT kernels normally run on ET minutes; this strategy runs on UTC minutes (the dispatcher passes minute_utc/day_utc to this strategy type, and generate_signal computes UTC minutes from the bar timestamp), because the spec's day and cutoff are UTC.
