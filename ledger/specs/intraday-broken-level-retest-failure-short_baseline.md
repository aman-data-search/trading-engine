<!-- FROZEN SPEC — ARCHIVED AS V1 (accepted configuration). Do not edit in place. -->
<!-- strategy_id: intraday-broken-level-retest-failure-short -->
<!-- family_id: intraday-role-reversal-after-a-broken-support-le-169558d4 -->
<!-- spec_version: V1 (accepted) — tp_mult 2.0; baseline was tp_mult 1.5 -->
<!-- baseline content_sha256 (frozen baseline file): 775f26cd0b4f13d8af577281b819b2b51c9823cf7414136a0a624d47192df5ca -->
<!-- ACCEPTED CONFIGURATION: V1 only. tp_mult 1.5 -> 2.0 (take profit = entry - 2.0 x R). All other parameters are the baseline's. -->
<!-- Traded instrument: BTCUSD (carried forward in Stage 4; spec instrument was XAUUSD, which had no Stage 4 edge). -->
<!-- Archived 2026-12-10 as strategy 3 (Master Ledger, family intraday-role-reversal-after-a-broken-support-le-169558d4, status passed). -->
<!-- Validation V1 (BTCUSD, 2020-03-26–2024-03-30): 280 trades, expectancy +$249.23 (+0.245R), PF 1.253, recall 0.372. -->
<!-- Holdout V1 (BTCUSD, 2024-03-31–2026-12-03): 242 trades, expectancy +$169.67 (+0.171R), PF 1.221, recall 0.359 — held up. -->
# Strategy name
Intraday Broken Level Retest Failure Short

# Source
Osler, Carol L. (2000), "Support for Resistance: Technical Analysis and Intraday Exchange Rates", Federal Reserve Bank of New York Staff Report No. 125; free PDF https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf. Osler, Carol L. (2003), "Currency Orders and Exchange-Rate Dynamics: An Explanation for the Predictive Success of Technical Analysis", Journal of Finance 58(5), 1791-1819. Osler finds that trends gain momentum once predictable support and resistance levels are crossed, and that stop-loss and take-profit order clusters at those levels explain why: once a level breaks, the orders queued there execute and push price further. Entry, exit and sizing below are Aman's own, per the IDEA RULE (never copy the paper as it is); the paper gives the mechanism only, no tradeable entry/exit/sizing. Reported numbers from the paper (NOT our data, intraday FX 1996-1999): exchange rates trend after crossing support/resistance more often than a random walk would predict, and the effect is strongest at round-number and prior-extreme levels — no return, win rate or profit factor is claimed here.

# Hypothesis
1. On XAUUSD, a 5-minute close back below the prior UTC day's low, after the level was broken and then retested from below and rejected, is followed on average by further downside over the next 12 bars (60 minutes), net of 1 bp round-trip costs: mean net move > 0.
2. Rejection predicts continuation better than the break alone: entries after a rejected retest show a larger mean net move at 12 bars than entries taken on the break itself without waiting for a retest.

# Mechanism
Intraday role reversal after a broken support level (breakeven supply). A prior day's low is a visible support level where buyers clustered. Once a 5-minute close breaks below it, those buyers are trapped long at a loss; when price drifts back up toward their entry, they sell to exit at breakeven, so the broken level becomes resistance supplied by trapped longs, not by new shorts. A retest that reaches the level and is rejected (price turns back down through it) confirms the flip: the breakeven supply is real and the sellers who waited for the retest are now in control, so the resumption down should continue. Momentum / slow information diffusion: the break alone is noisy (a level can break on a volatility spike with no trapped flow behind it), but the retest filters for breaks where the trapped-long supply actually shows up. Family boundary: this is NOT a stop-loss cascade breakdown (the cascade enters ON the break through the level on forced stop-selling; this enters ONLY on the retest rejection, after the break — different trigger, different causal story: breakeven supply from trapped longs, not stop cascade); NOT a Donchian channel breakdown (the level is the prior UTC calendar day's low, a calendar level, not a rolling N-bar channel low); NOT an ORB (not the opening range, no session-open anchor); NOT a bear-flag breakdown (no impulsive pole and no consolidation flag — the setup is a level break plus a retest, not a pause-and-resume pattern). Source instrument vs target instrument: Osler tested intraday exchange rates (FX spot, e.g. USD/JPY, USD/DEM) on 5-minute bars; the target is XAUUSD on 5-minute bars. What differs: instrument (gold CFD versus FX spot — gold is also a 24-hour market with London/New York sessions, but its daily range is driven by real rates and risk flows rather than FX order books); session (gold trades near-24h with a daily pause, versus FX's continuous session); microstructure (gold has a wider spread in points and a different tick structure, and its support/resistance levels are prior-day extremes rather than Osler's round numbers); costs (1 bp round trip assumed here, versus interbank FX spreads in the paper's era). Why it should transfer: the mechanism is about trapped positions at a visible level, which is a market-microstructure behaviour (buyers cluster at yesterday's low in every market), not an FX-specific one, and gold's prior-day low is one of the most-watched levels in the metal.

# Entry
Short only. 5-minute bars, UTC clock. Level = the lowest low of the prior UTC calendar day's 5-minute bars, located operationally by modal bar count: at a bar whose UTC minute is m, the bars of the current UTC day so far number m // 5 + 1, and the level is the lowest low of the bars_per_day (264 for XAUUSD) 5-minute bars immediately before the current day's first bar; the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong and this modal-count slice is the operational definition used identically by the strategy class and the Stage 4 scan. Qualifying break = a 5-minute close below the level where the previous 5-minute close was at or above the level (a crossing break, not merely being below it). Retest = after the break, on a later bar, price rises back to within 0.25 x ATR(14) of the level (the bar's high reaches level - 0.25 x ATR(14) or higher). Entry on the first 5-minute close back below the level after the retest touch (the touch bar itself counts if it also closes below the level). The retest touch and the entry must both occur within 48 bars (4 hours) of the break bar; if 48 bars pass without an entry, the setup expires and a new crossing break is needed to re-arm. Maximum 1 trade per UTC day, no entry after 20:00 UTC (entry_cutoff_utc 1200), no re-entry after an exit. The entry signal is evaluated on the bar's close; the fill is at the next minute bar's open (engine convention).

# Exits
Stop loss: level + 0.5 x ATR(14) (ATR(14) on 5-minute bars, ending at the entry bar); R = stop loss minus entry close. Take profit: entry close minus 2.0 x R (V1; baseline was 1.5 x R). Time exit: flat 24 bars after entry, or at 22:55 UTC, whichever comes first; any position still open at the next UTC day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. Exits are decided on 5-minute bar closes (engine convention); the stop loss and take profit are locked at entry and never move.

# Sizing
Risk 1.0% of equity per trade. Cash risk budget = equity x 0.01. Dollar risk per unit = R in points x point value (XAUUSD point value 100.0 from instruments.json). Position size = floor(cash risk budget / dollar risk per unit), at least 1 unit, floored to the lot step (0.01), capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and the noise-band strategy). Size moves inversely with R so dollar risk stays 1% of equity.

# Parameters
- atr_window: 14 (ATR window, 5-minute bars)
- touch_mult: 0.25 (retest touch = bar high reaches level - this x ATR(14))
- retest_window_bars: 48 (retest touch and entry must occur within this many bars of the break bar)
- sl_buffer_mult: 0.5 (stop loss = level + this x ATR(14))
- tp_mult: 2.0 (take profit = entry - this x R; V1 — baseline was 1.5)
- time_exit_bars: 24 (time exit, bars after entry)
- time_exit_utc: 1375 (22:55 UTC, time exit cutoff, minutes from midnight UTC)
- entry_cutoff_utc: 1200 (20:00 UTC, no entry after this minute)
- risk_pct: 0.01 (1.0% equity risk per trade)
- bar_minutes: 5 (5-minute bars)
- max_trades_daily: 1 (one trade per UTC day)
- bars_per_day: 264 (modal 5-minute bars per UTC day on XAUUSD; BTCUSD 276, US100.cash 255, USOIL.cash 264 — the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong; day logic uses the UTC day id, and bars_per_day is recorded as the modal day length)
- point_val: 100.0 (XAUUSD contract size from instruments.json; overridden by the registry when a symbol is given)
- lot_step: 0.01 (from instruments.json)
- leverage: 1.0 (broker leverage is set to 10.0 by the config/drivers at run time)

# Instruments
Spec instrument: XAUUSD. Momentum class for Stage 4: BTCUSD, US100.cash, XAUUSD, USOIL.cash. Source instrument (paper): intraday FX spot (USD/JPY, USD/DEM), 5-minute bars. Target instrument: XAUUSD, 5-minute bars. What differs is recorded in Mechanism. All thresholds are instrument-relative (ATR multiples, fractions of the level distance, R), never absolute points of another instrument.

# Timeframes
Timeframe 5m. Session: near-24h UTC (XAUUSD; entries may fire at any UTC hour up to the 20:00 UTC cutoff, capped at 1 per UTC day). History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (25/45/30, 1-day embargo). Engine clock note: the engine's JIT kernels normally run on ET minutes; this strategy runs on UTC minutes (the dispatcher passes minute_utc/day_utc to this strategy type, and generate_signal computes UTC minutes from the bar timestamp), because the spec's day and cutoff are UTC.
