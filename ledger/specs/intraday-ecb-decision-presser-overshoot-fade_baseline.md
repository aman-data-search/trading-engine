<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-ecb-decision-presser-overshoot-fade -->
<!-- family_id: mean-reversion-ecb-two-stage-announcement-oversh-a391b9ef -->
<!-- spec_version: baseline -->
<!-- content_sha256: ef423fdbbd4c4212c0c6b2f695a188d236ff48f45056cfcc4e99d3ccf533933c -->
# Strategy name
Intraday ECB Decision Presser Overshoot Fade

# Source
ECB monetary policy announcement literature: two-stage announcement (press statement, then press conference 30-45 minutes later) with separate statement and press-conference surprises (Ampudia & Van den Heuvel, FEDS 2019-064; ECB announcement timing change 27 June 2022: decision 13:45 to 14:15 CET from 21 July 2022, press conference 14:30 to 14:45 CET). The press conference regularly reverses or unwinds the first reaction to the statement. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, ECB two-stage announcement overshoot fade. The ECB decision is largely priced in; the statement move is driven by headline algos and stop runs on the rate line alone, before the press conference reveals the guidance that actually sets the policy path. When the cumulative move from just before the statement to 30 minutes into the press conference is outsized, part of it is positioning overshoot on incomplete information, and it partially unwinds as the Q&A clarifies guidance and statement-driven flow exits. Family boundary: not FOMC statement overshoot (different central bank, single-stage statement-plus-presser with projections, USD instruments; here the two-stage statement/presser gap is the mechanism); not BoJ decision overshoot (no fixed announcement time, JPY); not ECB reference-rate concertation fade (that is the 14:10 CET daily fixing flow, not a policy decision); not Euribor fixing fade (money-market fixing, no guidance). Source vs target: ECB announcement studies on EUR spot/swaps vs EURUSD 5m CFD; differs in session (Frankfurt afternoon), costs (1bp round trip), microstructure (dealer FX, no central order book).

# Entry
5-minute bars, UTC clock derived from CET/CEST. ECB monetary policy decision days only (8 per year, dates frozen in code). Decision at 13:45 CET before 21 July 2022, 14:15 CET from 21 July 2022; press conference 45 minutes after the decision before that date, 30 minutes after from that date. Baseline entry 30 minutes after the press conference starts: if the close has moved at least 2.5 x ATR(14) from the close 5 minutes before the decision, fade it - SHORT after an up-move, LONG after a down-move - at that bar's close. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 15 minutes after the press conference starts instead; entry_mode 2 = lower threshold 1.5 x ATR(14) at the baseline entry time.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 6
atr_window: 14
stretch_mult: 2.5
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
