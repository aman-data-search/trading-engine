<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-failed-upside-breakout-2b-short -->
<!-- family_id: trapped-long-unwind-after-a-failed-upside-breako-d18d98a1 -->
<!-- spec_version: baseline -->
<!-- content_sha256: d2ae10bf21dbe81c1822e13e3efb8dba274edef168a1e630d55d9e17fa6ad0d4 -->
# Strategy name
Intraday Failed Upside Breakout 2B Short

# Source
Victor Sperandeo ("Trader Vic"), Methods of a Wall Street Master — the 2B rule: when price breaks out to a new high and then immediately closes back below that previous high, every trader who bought the new high is trapped, and their rush to exit fuels a violent move in the opposite direction. Supporting mechanism literature: Osler (2000), "Support for Resistance: Technical Analysis and Intraday Exchange Rates", Federal Reserve Bank of New York Staff Report No. 125 (free PDF https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf); Osler (2003), "Currency Orders and Exchange-Rate Dynamics: An Explanation for the Predictive Success of Technical Analysis", Journal of Finance 58(5), 1791-1819 — stop-loss order clustering at salient levels and the price cascades that follow when those orders trigger. Free access only; nothing bought or signed in to. Entry, exit and sizing below are Aman's own, per the IDEA RULE (never copy a source as-is); the sources give the mechanism only, no tradeable entry/exit/sizing.

# Hypothesis
1. On US100.cash, a 5-minute close back below the prior UTC calendar day's high, within 4 bars after a 5-minute close above that high (a failed upside breakout), is followed on average by further downside over the next 12 bars (60 minutes), net of 1 bp round-trip costs: mean net move > 0.
2. Immediacy matters: failures that close back below the level 1 bar after the breakout bar continue better over 12 bars than late failures (3-4 bars after the breakout bar), because the trapped longs have had no time to exit gracefully and must all rush the same door at once.

# Mechanism
Trapped-long unwind after a failed upside breakout (2B / false breakout). The prior UTC day's high is a salient, visible level where breakout buyers cluster: when a 5-minute bar closes above it, momentum buyers pile in, buying the new high and placing their stops just inside (below) the level. When price then fails to hold and closes back below the level within a few bars, every one of those buyers is trapped long at a loss with the same exit in mind — their stops sit just below the level, and their rush to exit (forced selling) accelerates the move down in the direction of the short. Momentum / slow information diffusion: the breakout alone is noisy (a level can break on a volatility spike with no trapped flow behind it), but the failure close filters for breaks where real trapped-long flow exists behind the level. Short-only leg. Family boundary: this is NOT broken-level retest failure (that idea: a level is broken DOWN, retested from below, and the retest fails, so the short rides the continuation of a down move; this idea: the initial break is UP, it fails, and the short rides the trapped longs' unwind — opposite break direction, opposite trapped party); NOT stop-loss cascade breakdown (that breaks a level downward and rides the cascade; this needs an upside breakout first and the close back through the level — no downside break is ever the trigger); NOT double-top breakdown (that needs two peaks; this needs one breakout plus one failure close); NOT Donchian channel breakdown (the level is the prior UTC calendar day's high, a calendar level, not a rolling N-bar channel high, and the entry needs the failure condition, not just a close below a channel). Source instrument vs target instrument: Sperandeo traded US equities / futures (S&P, Dow) on daily and intraday bars; Osler tested intraday exchange rates (FX spot) on 5-minute bars. The target is US100.cash (Nasdaq-100 CFD) on 5-minute bars. What differs: instrument (a tech-heavy equity-index CFD versus Sperandeo's broad US equities and Osler's FX spot — the Nasdaq is more momentum-prone and gap-prone than either, so upside breakouts and their failures are more frequent and sharper); session (the CFD trades near-24h, so entries are restricted to 07:00-16:00 UTC to avoid thin overnight hours, versus Sperandeo's US-session focus); costs (1 bp round trip assumed here, versus futures commissions/spreads in the sources' eras); microstructure (a CFD tracks the Nasdaq-100 futures price with its own spread and no order-book depth; the prior-day high is the visible level, not Sperandeo's multi-day highs). Why it should transfer: the mechanism is about trapped positions at a visible level, which is a market-microstructure behaviour (breakout buyers cluster at yesterday's high in every market), not an instrument-specific one, and the Nasdaq's momentum character should, if anything, make the trapped-long unwind stronger.

# Entry
Short only. 5-minute bars, UTC clock. Level = the highest high of the prior UTC calendar day's 5-minute bars, located operationally by modal bar count: at a bar whose UTC minute is m, the bars of the current UTC day so far number m // 5 + 1, and the level is the highest high of the bars_per_day (255 for US100.cash) 5-minute bars immediately before the current day's first bar; the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong and this modal-count slice is the operational definition used identically by the strategy class and the Stage 4 scan. Breakout = a 5-minute close above the level (while flat and unarmed). Failure = a later 5-minute close back below the level, within the next 4 bars after the breakout bar (failure lag 1-4 bars). Entry short on the failure bar's close: the signal is evaluated on the bar's close and the fill is at the next minute bar's open (engine convention). If a fresh 5-minute close above the level occurs while armed, the breakout bar updates to that bar and the 4-bar window restarts (the latest breakout governs). If 4 bars pass after the breakout bar without a failure close, the setup expires and a new close above the level is needed to re-arm. Entries only during 07:00-16:00 UTC (entry_start_utc 420 to entry_end_utc 960); a failure close outside the window does not enter and the setup expires. Maximum 1 trade per UTC day, no re-entry after an exit.

# Exits
Stop loss: entry close + 1.0 x the breakout bar's range (high - low of the bar that first closed above the level); R = stop loss minus entry close (R = the breakout bar's range). Take profit: entry close minus 1.5 x R. Time exit: flat 24 bars (2 hours) after entry, or at 22:00 UTC, whichever comes first; any position still open at the next UTC day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. Exits are decided on 5-minute bar closes (engine convention); the stop loss and take profit are locked at entry and never move.

# Sizing
Risk 1.0% of equity per trade. Cash risk budget = equity x 0.01. Dollar risk per unit = R in points x point value (US100.cash point value 1.0 from instruments.json). Position size = floor(cash risk budget / dollar risk per unit), at least 1 unit, floored to the lot step (0.01), capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and the noise-band strategy). Size moves inversely with R so dollar risk stays 1% of equity.

# Parameters
- failure_window_bars: 4 (failure close must occur within this many bars after the breakout bar)
- require_failure_down: 0 (0 = no extra condition; 1 = the failure bar must also have closed down, close < open — an entry-iteration flag, off in the baseline)
- entry_start_utc: 420 (07:00 UTC, entry window start, minutes from midnight UTC)
- entry_end_utc: 960 (16:00 UTC, entry window end)
- sl_range_mult: 1.0 (stop loss = entry close + this x the breakout bar's range)
- tp_mult: 1.5 (take profit = entry close - this x R)
- time_exit_bars: 24 (time exit, bars after entry)
- time_exit_utc: 1320 (22:00 UTC, time exit cutoff, minutes from midnight UTC)
- risk_pct: 0.01 (1.0% equity risk per trade)
- bar_minutes: 5 (5-minute bars)
- max_trades_daily: 1 (one trade per UTC day)
- bars_per_day: 255 (modal 5-minute bars per UTC day on US100.cash; BTCUSD 276, XAUUSD 264, USOIL.cash 264 — the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong; day logic uses the UTC day id, and bars_per_day is recorded as the modal day length)
- point_val: 1.0 (US100.cash contract size from instruments.json; overridden by the registry when a symbol is given)
- lot_step: 0.01 (from instruments.json)
- leverage: 1.0 (broker leverage is set to 10.0 by the config/drivers at run time)

# Instruments
Spec instrument: US100.cash. Momentum class for Stage 4: BTCUSD, US100.cash, XAUUSD, USOIL.cash. Source instrument (papers): US equities / futures intraday and daily bars (Sperandeo); intraday FX spot (Osler). Target instrument: US100.cash, 5-minute bars. What differs is recorded in Mechanism. All thresholds are instrument-relative (the breakout bar's own range, R), never absolute points of another instrument.

# Timeframes
Timeframe 5m. Session: entries 07:00-16:00 UTC only; positions flat by 22:00 UTC. History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (25/45/30, 1-day embargo). Engine clock note: the engine's JIT kernels normally run on ET minutes; this strategy runs on UTC minutes (the dispatcher passes minute_utc/day_utc to this strategy type, and generate_signal computes UTC minutes from the bar timestamp), because the spec's day, entry window and cutoff are UTC.
