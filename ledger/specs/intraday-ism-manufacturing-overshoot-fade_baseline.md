<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-ism-manufacturing-overshoot-fade -->
<!-- family_id: mean-reversion-ism-manufacturing-survey-overshoo-eaf8417f -->
<!-- spec_version: baseline -->
<!-- content_sha256: 036590bfa1936ea9bf63185968c8dd67a6d1c7738d7d34db024f8d31467861f2 -->
# Strategy name
Intraday ISM Manufacturing Overshoot Fade

# Source
ISM Manufacturing PMI release, first business day of the month 10:00 ET; documented gold/dollar reaction to the surprise via yields and the dollar (release-hour gold range roughly 2.4x an ordinary quarter hour in measured samples). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations delaying or weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, ISM manufacturing survey overshoot fade. The ISM headline and prices-paid subindex are traded by headline algos in the first minutes as a Fed-path signal, but the survey is a soft diffusion index whose surprise is partly sampling noise and is routinely contradicted by its own subcomponents; the initial yield/dollar impulse therefore overshoots the information content and partially retraces once desks read the full report. Fading a large first-half-hour move back toward the pre-release price harvests that overshoot. Family boundary: not NFP spike fade or jobless-claims spike fade (hard labour data, different release and channel); not FOMC statement overshoot fade (policy decision, not a survey); not consumer-confidence overshoot fade (household survey, last Tuesday, jobs-sensitive present-situation channel, not purchasing managers). Source vs target: COMEX gold futures / spot FX reaction studies vs XAUUSD 5m CFD; differs in session (near-24h CFD vs COMEX pit hours), costs (1 bp round trip), microstructure (CFD feed vs futures order book). Release day is rule-approximated as the first business day; US holidays (New Year, Independence Day, Labor Day) shift some releases by a day, a known noise source recorded not hidden.

# Entry
5-minute bars, ET clock. Release day: first business day of the month (day 1 if Mon-Fri, else the Monday on day 2-3). At 10:30 ET, measure the move from the 10:00 ET bar close (pre-release) to the 10:30 ET bar close. SHORT if the move is at least +1.5 x ATR(14); LONG if at most -1.5 x ATR(14). Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = entry delayed to 11:00 ET (anchor still 10:00 ET); entry_mode 2 = threshold weakened to 1.0 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 6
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
