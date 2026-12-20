<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-consumer-confidence-overshoot-fade -->
<!-- family_id: mean-reversion-household-confidence-overshoot-fa-22c579a9 -->
<!-- spec_version: baseline -->
<!-- content_sha256: ab5b225d1e262bd9e95017692b6a94c2c426a9e3a65864197706d01c2a96990d -->
# Strategy name
Intraday Consumer Confidence Overshoot Fade

# Source
Conference Board Consumer Confidence Index, last Tuesday of the month 10:00 ET; documented dollar/yield/gold reaction to large surprises through the Fed-path channel. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations delaying or weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, household-confidence overshoot fade. The Conference Board index is a household survey whose present-situation component is jobs-sensitive and whose headline can jump double digits on survey noise; it arrives late in the month after most hard data is known, so a large surprise mostly re-prices sentiment that fresher data will not confirm. Headline flow trades it as a hawkish/dovish Fed signal in the first minutes and overshoots; the move partially retraces toward the pre-release price as the print is weighed against the month's hard data. Family boundary: not ISM manufacturing overshoot fade (purchasing-manager survey, first business day, production channel); not NFP or jobless-claims spike fades (hard labour counts, not survey sentiment); not ZEW overshoot fade (German analyst sentiment, European session). Source vs target: spot FX / COMEX gold reaction commentary vs EURUSD 5m CFD; differs in session (near-24h CFD), costs (1 bp round trip), microstructure (CFD feed vs interbank spot). Release day is rule-approximated as the last Tuesday; holiday shifts (e.g. late December) are a known noise source recorded not hidden.

# Entry
5-minute bars, ET clock. Release day: last Tuesday of the month. At 10:30 ET, measure the move from the 10:00 ET bar close (pre-release) to the 10:30 ET bar close. SHORT if the move is at least +1.5 x ATR(14); LONG if at most -1.5 x ATR(14). Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = entry delayed to 11:00 ET (anchor still 10:00 ET); entry_mode 2 = threshold weakened to 1.0 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 8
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
