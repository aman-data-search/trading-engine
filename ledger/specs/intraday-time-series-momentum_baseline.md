<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-time-series-momentum -->
<!-- family_id: time-series-momentum-an-asset-s-own-past-return-64c08973 -->
<!-- spec_version: baseline -->
<!-- content_sha256: fe79a9dff7e7e0ae8a67e5559a8b73267b928b4bf0a1d8d50cd6271c38851dc5 -->
# Strategy name
Intraday Time-Series Momentum

# Source
Moskowitz, Ooi & Pedersen (2012), "Time Series Momentum", Journal of Financial Economics 104(2), 228-250, https://fairmodel.econ.yale.edu/ec439/jpde.pdf (verified open, free). The paper documents that an asset's own past return positively predicts its future return across 58 futures/forwards (equity indices, commodities, bonds, currencies), with persistence at 1-12 month horizons.

# Hypothesis
1. On the carried momentum-class instrument, the sign of the past 6 sessions' close-to-close return predicts the direction of the next session's close-to-close move: entries in that direction show a positive average move net of 1 bp round-trip costs at the 77-bar (session-close) horizon greater than 0.05R.
2. The fixed payoff (risk 1 x ATR(14), target 1.5 x ATR(14), time exit 15:55 ET) produces positive expectancy and profit factor greater than 1.0 net of costs on validation.
3. The edge is direction-symmetric (works long and short), since the mechanism (slow news diffusion, under-reaction then herding) does not depend on direction.

# Mechanism
Time-series momentum: an asset's own past return positively predicts its future return because news diffuses slowly and investors under-react at first and then herd, so a return that has already happened keeps going in the same direction. The signal is the SIGN of the past multi-session return, not a level, not a range, not a band exit. This is NOT an opening-range mechanism (no overnight range, no 09:30-10:00 range breakout — distinct from ORB-30), NOT a band breakout (no noise area to exit — distinct from the noise-band family), NOT a morning-to-close mechanism (no first-half-hour return predicting the last half-hour — distinct from Gao 2018), NOT a pullback into a session mean (distinct from the VWAP pullback family), NOT an abnormal-day continuation (no single-day abnormal move), NOT same-slot periodicity, NOT turn-of-the-month, NOT rest-of-day gamma hedging. One mechanism = one family: the past-return sign rule. Source instrument: 58 futures/forwards (equity indices, commodities). Target instrument: US100.cash (NQ / QQQ proxy). Why it should transfer: same underlying index, same US cash session 09:30-16:00 ET, same slow-diffusion investor behaviour. What differs: our data is CFD OHLC + timestamp only on 5-minute bars (the paper is monthly, 12-month lookback); our costs are 1 bp round trip; our session is the RTH cash session only.

# Entry
BOTH directions (long and short). Session 09:30-16:00 ET, 5-minute bars. The signal is computed once per session, at the close of the first 5-minute bar of the session (09:30 ET, minute 570). Let C(t-1) be the close of the prior session (the 15:55 ET bar) and C(t-7) the close 6 sessions before that (the 15:55 ET bar of the session 6 sessions ago). The past return is ret6 = C(t-1) / C(t-7) - 1. If ret6 > 0, enter LONG; if ret6 < 0, enter SHORT; if ret6 == 0, no trade. The fill is at the next bar's open (engine convention). Maximum 1 trade per day; maximum 1 position at a time; no new entry after the 09:30 bar. The session closes are located by counting bars between 15:55 ET bars on the 5-minute grid (the engine kernel has no per-bar timestamps, so closes are located positionally from the inter-close bar gaps, which the kernel measures as it goes — this is exact on this data, not an approximation). Filters (baseline values, see Parameters): ret_threshold 0.0 means no minimum |ret6| is required; confirm_1d 0 means no prior-session confirmation is required. ASSUMPTIONS (documented): the session close is the close of the 15:55 ET bar; on a half-day with no 15:55 bar, the gap to the next close spans the half-day and the lookback still lands on a real session close.

# Exits
Stop loss: 1 x ATR(14) against the entry (long: entry - 1 x ATR(14); short: entry + 1 x ATR(14)). Take profit: 1.5 x ATR(14) in favour of the entry (long: entry + 1.5 x ATR(14); short: entry - 1.5 x ATR(14)). Time exit: flat at 15:55 ET no matter what; any position still open at the next ET day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. ATR(14) is the trailing 14-bar ATR on 5-minute bars at the entry bar. R = 1 x ATR(14).

# Sizing
Risk 1.0% of equity per trade (volatility targeting). Cash risk budget = equity x 0.01. Dollar risk per unit = 1 x ATR(14) in points x point value (from instruments.json for the traded instrument). Position size = cash risk budget / dollar risk per unit, floored, minimum 1.0 unit, capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as idea 3 and ORB-30). Size moves inversely with ATR so dollar risk stays 1% of equity. Standard engine sizing applies. No leverage beyond the engine's purchasing-power cap.

# Parameters
- lookback_sessions: 6 (past 6 sessions' close-to-close return; see Caveat below for why 6 and not 10)
- lookback_bars: 2400 (kernel OHLC window; covers the 6-session span plus margin on the 5-minute grid)
- session_start_et: 570 (09:30 ET, cash open; entry bar)
- time_exit_et: 955 (15:55 ET, time exit cutoff)
- bar_minutes: 5
- atr_window: 14 (ATR(14) for the stop and target, 5-minute bars)
- sl_mult: 1.0 (stop loss = sl_mult x ATR(14))
- tp_mult: 1.5 (take profit = tp_mult x ATR(14))
- risk_pct: 0.01 (1% of equity per trade)
- ret_threshold: 0.0 (minimum |ret6| to trade; 0.0 = no threshold)
- confirm_1d: 0 (0 = no prior-session confirmation; 1 = require the prior session's return to agree in sign with ret6)
- max_trades_daily: 1
- point_val: 1.0 (US100.cash; resolved from instruments.json per instrument at runtime)
- lot_step: 0.01
- leverage: 10.0

# Instruments
Momentum class: US100.cash (spec instrument; source NQ futures / QQQ), BTCUSD, XAUUSD, USOIL.cash. The entry search tests the baseline entry on the spec instrument first, then the other momentum instruments, and carries forward ONE instrument (best edge, or if no edge best performer by exploration diagnostics with spec instrument as tiebreak). Source instrument: 58 futures/forwards in the paper; target US100.cash (NQ/QQQ proxy). What differs: CFD vs futures, 5-minute bars vs monthly data, 1 bp round-trip costs, RTH session only.

# Timeframes
5-minute bars; session 09:30-16:00 ET; signal once per session at the 09:30 bar. History 2018-01-01 to 2026-12-03 (data starts 2018-01-01; splits built from real data in Stage 2).

# Caveat
Documented persistence in the paper is 1-12 months; a 6-session lookback is an extrapolation to the multi-day/intraday scale, and the workflow's Stage 5 gate will judge it on our data. LOOKBACK NOTE (kernel constraint, measured): the paper's 12-month lookback is compressed to 6 sessions, not 10, because the engine kernel's position state is a single 64-bit integer and the 5-minute grid's inter-session gaps were measured at 77-692 bars (median about 255) — carrying the 9 gaps a 10-session lookback needs would take about 90 bits and cannot be located exactly from the OHLC window alone. A fixed bar-offset approximation of 10 sessions was measured (median 2,449 bars, standard deviation about 138 within a stable era, range 1,585-3,082) and rejected: its endpoint error would flip the signal's sign on a material share of days. The 6-session lookback is located exactly by the kernel's gap register, so the tested rule is exactly the specced rule.
