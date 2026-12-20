<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-boj-decision-overshoot-fade -->
<!-- family_id: mean-reversion-boj-decision-overshoot-fade-the-b-5bc2e3c7 -->
<!-- spec_version: baseline -->
<!-- content_sha256: efa10c38011361eb12b85f12f2d311326ba4891876443aa49526fd9004652d74 -->
# Strategy name
Intraday BoJ Decision Overshoot Fade

# Source
Bank of Japan Monetary Policy Meeting calendar (8 meetings/year, statement released late morning Tokyo time with no fixed minute, governor press conference 15:30 JST) and announcement-overshoot literature. Event studies find USDJPY first-hour range after BoJ decisions roughly 2-3x normal, with the largest moves often on unchanged-rate meetings where guidance wording, not the rate, is traded first. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, BoJ decision overshoot fade. The BoJ statement has no fixed release minute (usually 11:30-13:30 JST) and is traded first on headline wording - yield-curve-control tweaks, guidance phrases, vote splits - in Tokyo-afternoon liquidity before the governor's 15:30 JST press conference clarifies intent. An outsized USDJPY move across the statement window therefore contains an overshooting component (positioning unwind plus headline repricing of the policy path) that partially retraces into the London session as the press conference and full statement are digested. Family boundary: not FOMC statement overshoot fade (BoJ statement with unfixed release time and a later press conference, USDJPY home instrument, not a fixed-time Fed statement); not Tokyo nakane fix fade (policy decision window, not the 09:55 JST fixing flow); not Japanese holiday illiquidity fade (scheduled decision day, not a holiday liquidity effect). Source vs target: spot USDJPY announcement studies vs USDJPY 5m CFD; differs in session (Tokyo statement window into London), costs (1bp round trip assumed; release spreads wider in reality - recorded caveat), microstructure (CFD feed). Scheduled decision days 2018-2025 are encoded from the BoJ calendar; the moved 2020-03-16 and extra 2020-05-22 meetings are excluded as unscheduled.

# Entry
5-minute bars, UTC clock. Scheduled BoJ decision days only (encoded calendar). At the 05:00 UTC bar close (14:00 JST, after the statement window): move = close minus the 02:00 UTC bar close (located by candle counter, 36 bars back). If move >= +3.0 x ATR(14), SHORT; if move <= -3.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 06:45 UTC (after the press conference starts) on the move since the 02:00 UTC close (57 bars back); entry_mode 2 = threshold 2.0 x ATR(14) at 05:00 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
atr_window: 14
stretch_mult: 3.0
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
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
