<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-extreme-move-reversal -->
<!-- family_id: intraday-extreme-move-reversal-mean-reversion-af-8191ff1d -->
<!-- spec_version: baseline -->
<!-- content_sha256: 708fa2a4072a0b4404d8dc083927da1b282183ddeae05cbfe211b1e288812c92 -->
# Strategy name
Intraday Extreme-Move Reversal

# Source
Zawadowski, Andor & Kertesz (2006), "Short-term market reaction after extreme price changes of liquid stocks", Physica A 371, pp. 243-250, https://arxiv.org/pdf/cond-mat/0406696 (verified open, free). The paper documents that large intraday price changes in liquid stocks are followed by a significant reversal: the rebound scales with the size of the shock and is mostly realised within 30-60 minutes. The mechanism is an overreaction component in the shock (chartist trend-push plus uncertainty from uninformed order flow), which then corrects.

# Hypothesis
1. On the carried mean-reverting-class instrument, a 60-minute move that is extreme relative to trailing normal volatility (see Entry) is followed on average by a reversal in the opposite direction over the next 60 minutes, so fading the move shows a positive average move net of 1 bp round-trip costs at the 12-bar (60-minute) horizon greater than 0.05R.
2. The fixed payoff (risk 1 x ATR(14), target 1.5 x ATR(14), time exit 60 minutes after entry) produces positive expectancy and profit factor greater than 1.0 net of costs on validation.
3. The edge is direction-symmetric (works long and short), since the mechanism (overreaction then correction) does not depend on the direction of the shock.

# Mechanism
Intraday extreme-move reversal (mean reversion after an overreaction shock): a large intraday move contains an overreaction component — momentum/chartist traders push price past value and uninformed order flow adds uncertainty — and the price then corrects back toward its pre-shock level, mostly within 30-60 minutes, with the rebound scaling with the shock size. The signal is a 60-minute move that is EXTREME RELATIVE TO TRAILING NORMAL VOLATILITY, faded in the opposite direction. This is NOT an opening-range mechanism (no overnight or opening range — distinct from ORB-30), NOT a band breakout (no noise area to exit — distinct from the noise-band family), NOT a morning-to-close mechanism (no first-half-hour return predicting the last half-hour — distinct from Gao 2018), NOT a pullback into a session mean (no session-anchored mean is traded — distinct from the VWAP pullback family), NOT an abnormal-day continuation (the trade is a REVERSAL of the day's extreme move, not a continuation of it), NOT same-slot periodicity, NOT turn-of-the-month, NOT rest-of-day gamma hedging, NOT time-series momentum (the trade is AGAINST the past return, not with it), NOT a moving-average crossover, NOT overnight drift. One mechanism = one family: fading a 60-minute move that is extreme relative to trailing normal volatility. Source instrument: liquid NYSE/NASDAQ stocks. Target instrument: EURUSD (EUR futures 6E / spot FX proxy), the deepest-liquidity, tightest-spread FX pair — the NASDAQ-like case for this mechanism. What differs: our data is CFD OHLC + timestamp only on 5-minute bars (the paper is 1-minute stock data); the paper's absolute 4% shock filter is dropped (a 4% 60-minute move is routine for a stock and a tail event in EURUSD) and replaced by the relative filter below; our costs are 1 bp round trip; our session is the London/New York trading day.

# Entry
BOTH directions (long and short). 5-minute bars, entry window 03:00-16:00 ET. Let ret60 be the 60-minute close-to-close return ending at the current bar (close[i] / close[i-12] - 1, 12 bars of 5 minutes). Let ATR_pre be ATR(14) ending at the bar 12 bars ago (the bar before the shock window starts), i.e. the trailing volatility BEFORE the shock — the shock's own bars never enter the scale, so a shock cannot mask itself. The shock condition is |ret60| > shock_mult x sqrt(12) x ATR_pre / close AND |ret60| > ret_min, where shock_mult 2.0 and ret_min 0.0004 (4 bps). The sqrt(12) scales the 5-minute ATR to a 60-minute move scale (random-walk scaling); dividing by the close expresses the ATR as a return, so the comparison is dimensionless and the same rule works on EURUSD and on USDJPY (whose price is ~100x higher). An entry fires only on the FIRST bar the condition holds (fresh cross: the condition did not hold on the previous bar), so there is one fade per shock episode. Direction is the FADE: if ret60 > 0 (shock up), enter SHORT; if ret60 < 0 (shock down), enter LONG. The fill is at the next bar's open (engine convention). Maximum 2 trades per day; maximum 1 position at a time; no new entry on a bar where a trade just exited. NORMAL-VOLATILITY SCALE NOTE (kernel constraint, measured): the paper's relative filter is a 60-minute move exceeding k x normal volatility for that time of day. The ideal scale is a trailing cross-day same-hour profile (median |60-minute return| at the same hour over the past 20 days), but the engine's JIT kernel cannot locate it: its position state is a single 64-bit integer, and locating same-hour bars on prior days needs one day-length register per lag day (20 days x 9 bits = 180 bits), which does not fit. A 4-day same-hour profile does fit, but its median-of-4 was measured against the 20-day profile on the EURUSD sandbox and is too noisy to use (10th-90th percentile ratio 0.44-1.98). The baseline therefore uses the trailing pre-shock ATR as the normal-volatility scale: it adapts to the time of day through the preceding hour's bars (the EURUSD intraday volatility pattern is smooth, so the previous hour's volatility is a close proxy for this hour's), it is stable (14-bar mean), and it is exactly locatable from the kernel's OHLC window with zero state. The relative filter itself — extreme move versus trailing normal volatility — is unchanged; only the estimator of normal volatility differs from the ideal cross-day profile.

# Exits
Stop loss: 1 x ATR(14) against the entry (long: entry - 1 x ATR(14); short: entry + 1 x ATR(14)). Take profit: 1.5 x ATR(14) in favour of the entry (long: entry + 1.5 x ATR(14); short: entry - 1.5 x ATR(14)). Time exit: flat 12 bars (60 minutes) after the entry bar; also flat at 17:00 ET (time_exit_et 1020) no matter what, and flat on any overnight bar (minute < 03:00 ET) if a position is somehow still open. Labels are exactly SL, TP and TIME_EXIT. ATR(14) is the trailing 14-bar ATR on 5-minute bars ending at the entry bar. R = 1 x ATR(14). Exits are checked on the bar close only (never the high/low — a wick through a level that closes back does NOT exit), exactly as the engine kernel does.

# Sizing
Risk 1.0% of equity per trade (volatility targeting). Cash risk budget = equity x 0.01. Dollar risk per unit = 1 x ATR(14) in points x point value. Position size = cash risk budget / dollar risk per unit, floored, minimum 1.0 unit, capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as idea 3 and ORB-30). Size moves inversely with ATR so dollar risk stays 1% of equity. Standard engine sizing applies. No leverage beyond the engine's purchasing-power cap. ENGINE POINT-VALUE NOTE: the engine broker settles PnL at $1 per point per unit for every instrument (realised PnL = price move x units, no contract multiplier), so one engine unit is one currency unit of notional and the kernel sizes with point value 1.0. The registry contract_size for EURUSD (100000) is the live MT5 contract size and does not enter the engine backtest; sizing with it would size as if units were standard lots while the broker settles them as single currency units, understating risk by 100000x. point_val 1.0 is the correct engine convention for EURUSD.

# Parameters
- shock_bars: 12 (60-minute shock window on 5-minute bars)
- atr_window: 14 (ATR(14) for the pre-shock scale and for the stop/target)
- shock_mult: 2.0 (shock threshold = shock_mult x sqrt(12) x ATR_pre; about the 98th percentile of hourly moves relative to pre-shock volatility on the EURUSD sandbox)
- ret_min: 0.0004 (minimum absolute 60-minute move, 4 bps; guards the filter at quiet hours where the ATR scale is tiny)
- hold_bars: 12 (time exit 12 bars / 60 minutes after entry)
- sl_mult: 1.0 (stop loss = sl_mult x ATR(14))
- tp_mult: 1.5 (take profit = tp_mult x ATR(14))
- entry_start_et: 180 (03:00 ET, entry window open)
- entry_end_et: 960 (16:00 ET, entry window close)
- time_exit_et: 1020 (17:00 ET, hard flat)
- bar_minutes: 5
- lookback_bars: 150 (kernel OHLC window; covers the shock window, the pre-shock ATR and the entry-bar ATR with wide margin)
- max_trades_daily: 2
- risk_pct: 0.01 (1% of equity per trade)
- point_val: 1.0 (EURUSD engine convention; see Sizing note)
- lot_step: 0.01
- leverage: 10.0

# Instruments
Mean-reverting class: EURUSD (spec instrument; source liquid NYSE/NASDAQ stocks, target EURUSD as the deepest-liquidity FX proxy), USDJPY (class alternate). The entry search tests the baseline entry on the spec instrument first, then on USDJPY, and carries forward ONE instrument (best edge, or if no edge best performer by exploration diagnostics with spec instrument as tiebreak). Source instrument: liquid NYSE/NASDAQ stocks in the paper; target EURUSD (EUR futures 6E / spot FX proxy). What differs: CFD vs stocks, 5-minute bars, 1 bp round-trip costs, London/New York session 03:00-17:00 ET (the paper is the NYSE session).

# Timeframes
5-minute bars; entry window 03:00-16:00 ET, hard flat 17:00 ET; signal on every 5-minute bar close in the window (fresh cross only). History 2018-01-01 to 2026-12-03 (data starts 2018-01-01; splits built from real data in Stage 2).
