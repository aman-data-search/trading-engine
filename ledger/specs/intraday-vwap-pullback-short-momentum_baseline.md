<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-vwap-pullback-short-momentum -->
<!-- family_id: intraday-pullback-continuation-to-a-session-anch-9db4bcc4 -->
<!-- spec_version: baseline -->
<!-- content_sha256: a7f053375a85cfff7b00d8e9e5332d8d6f4798e25f3137d47a2fdfe8793cdf45 -->
# Strategy name
Intraday VWAP Pullback Short Momentum

# Source
Matteo Conti (MatFinOg) VWAP pullback system, as summarised in CopyOrders Research, "Why a weak payoff can still pass prop challenges" (2026-08-07), restating his interview: Nasdaq 100 futures, 5-minute execution with 15-minute trend, VWAP anchored at the 09:30 ET cash open. Short leg only, adapted (see Entry). Conti's own caveat, recorded honestly: he built this to pass prop challenges (high win rate, poor payoff) and does not think it makes money on a private account — the workflow's Stage 5 gate (expectancy > 0, profit factor > 1.0 net of costs) will judge it on our data.

# Hypothesis
1. On US100.cash, a 5-minute close below a falling session-anchored mean, with the index down at least 0.1% over the past hour, followed by a first green pullback candle toward the anchor, is followed on average by further downside over the next bars, net of 1 bp round-trip costs, greater than 0.05R.
2. The fixed payoff (risk 4 x ATR(14), target 2.5 x ATR(14)) produces a win rate high enough that expectancy is positive net of costs.
3. The edge is short-side specific: it does not depend on the long side, so a short-only version carries it.

# Mechanism
Intraday pullback continuation to a session-anchored mean. Institutional execution flow is worked by VWAP algorithms (Conti: 90-95% of bank/broker orders), which target the volume-weighted average price since the cash open; because so many algorithms must finish near that level, a pullback toward it is where their activity intensifies, and in a downtrend the flow that resumes there is selling — so the pullback continues down rather than reversing. Three conditions define the setup: level (price below the anchor), direction (the anchor falling), and speed (the hour down). Momentum / institutional execution clustering. This is NOT a breakout mechanism (no band exit) and NOT an overnight mechanism (no overnight range): the signal is a pullback INTO the session mean, in the direction of the established intraday trend. Source instrument: NQ futures (Nasdaq 100). Target instrument: US100.cash (QQQ proxy). Why it should transfer: same US cash session, same 09:30 open, same institutional intraday flow; the CFD tracks the same underlying index. What differs: our data is OHLC + timestamp only with no volume, so the true volume-weighted VWAP cannot be computed — the anchor used here is the simple mean of 5-minute closes since the 09:30 open (a documented proxy, not VWAP); CFD spreads/slippage differ from futures; our costs are 1 bp round trip.

# Entry
SHORT ONLY — no long side, no mirror. Session 09:30-16:00 ET, 5-minute bars. The setup is evaluated on every 5-minute bar close from 10:30 ET (the first hour 09:30-10:30 is not traded: the anchor needs an hour to form). A short entry fires when ALL of the following are true at a bar close, and the trigger candle is the first green candle (close above open) pulling toward the anchor after the three conditions became true: (1) price (close) is BELOW the session-anchored mean (mean of 5-minute closes since the 09:30 open); (2) the anchored mean is FALLING over the past 15 minutes (mean now below mean 3 bars ago); (3) the index is down at least 0.1% over the past hour (close below close 12 bars ago by at least 0.1%). The fill is at the next bar's open (engine convention). Maximum 4 trades per day; maximum 1 position at a time; no new entry after 2 consecutive losing trades in the same day; no new entry after 15:30 ET. ASSUMPTIONS (documented): the anchored mean of closes stands in for VWAP (no volume data); the 15-minute anchor slope and the 1-hour momentum are computed from 5-minute bars (3 and 12 bars); the pullback candle does not have to tag the anchor closely (per Conti).

# Exits
Stop loss: 4 x ATR(14) above the entry (ATR(14) on 5-minute bars). Take profit: 2.5 x ATR(14) below the entry. Time exit: flat at 15:55 ET no matter what; any position still open at the next ET day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. The stop/target are ATR-scaled equivalents of Conti's fixed 80-point risk / 50-point target on NQ (5-minute ATR(14) on US100 is about 20 points, so 4 x ATR is about 80 points and 2.5 x ATR about 50 points); the payoff ratio 50/80 = 0.625 is preserved. ATR scaling keeps the rule portable across the momentum class for the entry search.

# Sizing
Risk 1.0% of equity per trade (volatility targeting). Cash risk budget = equity x 0.01. Dollar risk per unit = 4 x ATR(14) in points x point value (US100.cash point value 1.0 from instruments.json). Position size = cash risk budget / dollar risk per unit, floored to the lot step, capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as idea 3 and ORB-30). Size moves inversely with ATR so dollar risk stays 1% of equity. Standard engine sizing applies. No leverage beyond the engine's purchasing-power cap.

# Parameters
- anchor: session-anchored mean of 5-minute closes since the 09:30 ET open (proxy for VWAP; no volume data)
- anchor_slope_bars: 3 (15 minutes; anchor falling means mean now below mean 3 bars ago)
- hour_momentum_bars: 12 (60 minutes)
- hour_threshold: 0.001 (0.1% down over the past hour)
- entry_start_et: 630 (10:30 ET, entry window open; first hour not traded)
- entry_end_et: 930 (15:30 ET, entry window close; no new trade after 15:30)
- time_exit_et: 955 (15:55 ET, time exit cutoff)
- session_start_et: 570 (09:30 ET, cash open; anchor starts here)
- atr_window: 14 (ATR(14) for the stop and target, 5-minute bars)
- sl_mult: 4.0 (stop loss = sl_mult x ATR(14))
- tp_mult: 2.5 (take profit = tp_mult x ATR(14))
- risk_pct: 0.01 (1% of equity per trade)
- bar_minutes: 5
- max_trades_daily: 4
- max_consecutive_losses: 2 (stop entering for the day after 2 consecutive losing trades)
- point_val: 1.0
- lot_step: 0.01
- leverage: 10.0

# Instruments
Momentum class: US100.cash (spec instrument; source NQ futures), BTCUSD, XAUUSD, USOIL.cash. The entry search tests the baseline entry on the spec instrument first, then the other momentum instruments, and carries forward ONE instrument (best edge, or if no edge best performer by exploration diagnostics with spec instrument as tiebreak; when diagnostics are close, prefer a non-US100 instrument per Aman's instruction). Source instrument NQ futures, target US100.cash (QQQ proxy). What differs: CFD vs futures (spreads/slippage), no volume data (anchored mean proxy for VWAP), same US cash session 09:30-16:00 ET.

# Timeframes
5-minute bars; trend quantities from 5-minute bars (15 minutes = 3 bars, 1 hour = 12 bars). Session 09:30-16:00 ET. History 2018-01-01 to 2026-12-03 (data starts 2018-01-01; splits built from real data in Stage 2).
