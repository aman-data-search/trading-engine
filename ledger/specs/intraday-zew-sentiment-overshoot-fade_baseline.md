<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-zew-sentiment-overshoot-fade -->
<!-- family_id: mean-reversion-zew-analyst-sentiment-overshoot-f-5ede662e -->
<!-- spec_version: baseline -->
<!-- content_sha256: 2b8cf7045f326349a3d23a0b00eb562df265276ace53ce7f19f48114f60ae093 -->
# Strategy name
Intraday ZEW Sentiment Overshoot Fade

# Source
ZEW Economic Sentiment for Germany, third Tuesday 11:00 CET; documented EURUSD reaction (median absolute one-hour move about 5 pips, big-release about 11 pips in measured archives). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations delaying or weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, ZEW analyst-sentiment overshoot fade. ZEW surveys financial-market analysts, not firms or households: the expectations index is a sentiment gauge that swings far more than German hard data and is well known to be a noisy, often contrary, predictor. Headline algos still trade a large surprise as an ECB-path signal in the first minutes, pushing EURUSD beyond what a sentiment print can justify; as desks discount the survey's track record the move partially retraces toward the pre-release price. Family boundary: not ECB reference concertation fade (a fixing flow, not a data surprise); not euribor fixing hedging fade (money-market fixing hedge); not ISM or consumer-confidence overshoot fades (US surveys, different channel and session). Source vs target: spot EURUSD reaction archives vs EURUSD 5m CFD; differs in session (near-24h CFD), costs (1 bp round trip), microstructure (CFD feed vs interbank spot). Release day is rule-approximated as the third Tuesday; occasional calendar shifts are a known noise source recorded not hidden.

# Entry
5-minute bars, CET clock (EU DST applied). Release day: third Tuesday of the month. At 11:30 CET, measure the move from the 11:00 CET bar close (pre-release) to the 11:30 CET bar close. SHORT if the move is at least +1.5 x ATR(14); LONG if at most -1.5 x ATR(14). Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = entry delayed to 12:00 CET (anchor still 11:00 CET); entry_mode 2 = threshold weakened to 1.0 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 7
atr_window: 14
stretch_mult: 1.5
aux_mult: 0.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_utc: 0
entry_end_utc: 1439
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
