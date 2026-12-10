<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-consecutive-down-bar-streak-short -->
<!-- family_id: a-large-seller-does-not-dump-the-whole-order-at-c2dfdf48 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 566bb301f90a0f82b1f207df763af996de5742b1d3bb68b197d7efb5778d76b2 -->
# Strategy name
Intraday Consecutive Down Bar Streak Short

# Source
Lo & MacKinlay (1988), "Stock Market Prices Do Not Follow Random Walks: Evidence from a Simple Specification Test", Review of Financial Studies 1(1), 41-66 — short-horizon positive serial correlation in returns (variance ratios above 1 at short horizons); Kyle (1985), "Continuous Auctions and Insider Trading", Econometrica 53(6) — informed / large traders split orders over time to limit price impact; Bertsimas & Lo (1998), "Optimal control of execution costs", Journal of Financial Markets 1(1) — optimal execution works a large order over consecutive periods, creating persistent one-directional flow. Entry, exit and sizing below are Aman's own, per the IDEA RULE (never copy the paper as it is); the papers give the mechanism only, no tradeable entry/exit/sizing. Honest caveat, recorded here because Stage 4 must decide it: at very short horizons bid-ask bounce creates REVERSAL, not continuation — Heston, Korajczyk & Sadka (2010) document short-horizon half-hour reversals driven by bounce and liquidity; the hypothesis is that after a run of N consecutive down closes the order-splitting flow dominates the bounce. If Stage 4 finds the mean net move at 12 bars is not positive, the bounce dominates and the idea is dead on this instrument.

# Hypothesis
1. On US100, after 5 consecutive down 5-minute closes, the next 12 bars move down on average net of 1 bp round-trip costs: mean net move > 0.
2. Longer streaks predict larger continuation: entries requiring 7 consecutive down closes show a larger mean net move at 12 bars than entries requiring 5.

# Mechanism
A large seller does not dump the whole order at once — Kyle (1985) and Bertsimas & Lo (1998) show the optimal execution splits the order across consecutive periods to limit price impact, so the selling arrives as a sequence of same-direction prints rather than one jump. Each down close is one more slice of the same parent order hitting the tape, and the next slice is still coming. Herding and feedback trading reinforce it: trend-following flow piles in behind the visible down-run, and market makers who absorbed the earlier slices shade their quotes down. Momentum / slow information diffusion: the run of down closes is the observable footprint of a parent order still being worked. Family boundary: this is NOT time-series momentum (the trigger is a run of consecutive same-sign closes — a sequence statistic — not the sign of a past return over a lookback window); NOT an extreme-move reversal (this is continuation, not reversal, and the trigger is a sequence of closes, not a single extreme move); NOT order-imbalance pressure (no order-flow data is used anywhere — the trigger is consecutive closes only, from OHLC bars). Source instrument vs target instrument: Lo & MacKinlay tested US equities (weekly returns, 1962-1985); Kyle / Bertsimas & Lo model equity execution. The target is US100 on 5-minute bars. What differs: timeframe (weekly/daily bars in the papers versus 5-minute intraday bars here — the mechanism is compressed from days to minutes); instrument (single-name equities versus a US100 index CFD — the index aggregates many names, so a parent order in one name is diluted, but index-level flows, ETF creation/redemption and macro sellers work orders the same way); session (exchange hours versus a near-24h CFD session — the entry window is restricted to the US cash session 09:30-16:00 ET, when the order-splitting flow is actually present); microstructure (index CFDs have different tick structure and no single-stock earnings jumps; the 5-minute close sequence is the footprint, not the tick-level order book); costs (1 bp round trip assumed here, versus equity commissions in the papers' era). Why it should transfer: order splitting is a cost-minimisation behaviour of any large seller in any market, and a run of consecutive down closes on the most liquid US index is the most visible footprint of that behaviour.

# Entry
Short only. 5-minute bars. A streak is 5 consecutive 5-minute closes, each strictly below the prior bar's close (close[k] < close[k-1] for the 5 bars ending at the signal bar). Entry on the signal bar — the bar on which the 5th consecutive down close completes — with the fill at the next minute bar's open (engine convention). US cash session 09:30-16:00 ET: entries only when the signal bar's ET minute is between 09:30 (570) and 15:00 (900) inclusive; no entry after 15:00 ET. Maximum 2 trades per ET day; no re-entry within 12 bars of an exit (cooldown). The streak itself may start before 09:30 ET — only the entry is session-gated. The entry signal is evaluated on the bar's close; the fill is at the next minute bar's open (engine convention).

# Exits
Stop loss: the highest high of the 5 streak bars plus 0.1 x ATR(14) (ATR(14) on 5-minute bars, ending at the signal bar); R = stop loss minus entry close. Take profit: entry close minus 1.5 x R. Time exit: flat 12 bars after entry, or at 15:55 ET, whichever comes first; any position still open at the next ET day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. Exits are decided on 5-minute bar closes (engine convention); the stop loss and take profit are locked at entry and never move.

# Sizing
Risk 1.0% of equity per trade. Cash risk budget = equity x 0.01. Dollar risk per unit = R in points x point value (US100 point value 1.0 from instruments.json). Position size = floor(cash risk budget / dollar risk per unit), at least 1 unit, floored to the lot step (0.01), capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and the noise-band strategy). Size moves inversely with R so dollar risk stays 1% of equity.

# Parameters
- streak_bars: 5 (consecutive down closes required; each strictly below the prior close)
- atr_window: 14 (ATR window, 5-minute bars)
- sl_buffer_mult: 0.1 (stop loss = highest high of the 5 streak bars + this x ATR(14))
- tp_mult: 1.5 (take profit = entry - this x R)
- time_exit_bars: 12 (time exit, bars after entry)
- entry_start_et: 570 (09:30 ET, earliest entry minute)
- entry_end_et: 900 (15:00 ET, latest entry minute; no entry after 15:00 ET)
- time_exit_et: 955 (15:55 ET, time exit cutoff, minutes from midnight ET)
- reentry_cooldown_bars: 12 (no re-entry within this many bars of an exit)
- risk_pct: 0.01 (1.0% equity risk per trade)
- bar_minutes: 5 (5-minute bars)
- max_trades_daily: 2 (two trades per ET day)
- bars_per_day: 255 (modal 5-minute bars per UTC day on US100; BTCUSD 276, XAUUSD 264, USOIL 264 — the engine runs 23h days, so fixed 288-bars/day day arithmetic is wrong; day logic uses the ET day id, and bars_per_day is recorded as the modal day length)
- point_val: 1.0 (US100 contract size from instruments.json; overridden by the registry when a symbol is given)
- lot_step: 0.01 (from instruments.json)
- leverage: 1.0 (broker leverage is set to 10.0 by the config/drivers at run time)

# Instruments
Spec instrument: US100.cash. Momentum class for Stage 4: BTCUSD, US100.cash, XAUUSD, USOIL.cash. Source instrument (paper): US equities, weekly/daily bars. Target instrument: US100.cash, 5-minute bars. What differs is recorded in Mechanism. All thresholds are instrument-relative (consecutive closes, ATR multiples, R), never absolute points of another instrument.

# Timeframes
Timeframe 5m. Session: US cash session 09:30-16:00 ET; entries 09:30-15:00 ET, time exit 15:55 ET. History 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (25/45/30, 1-day embargo). Engine clock note: the engine's JIT kernels normally run on ET minutes; this strategy runs on the ET clock (the dispatcher passes minute_et / day_et to this strategy type, and generate_signal computes ET minutes from the bar timestamp), because the spec's session and cutoffs are ET.
