<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-jobless-claims-spike-fade -->
<!-- family_id: mean-reversion-weekly-jobless-claims-spike-fade-2f3e05f1 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 91c745bdadfbf82ea312704635d60e75ece79e2f51e8c6ce17d5386d4edab3db -->
# Strategy name
Intraday Jobless Claims Spike Fade

# Source
US Department of Labor weekly initial jobless claims release, Thursdays 08:30 ET (advance figure, with continuing claims and revisions); mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, weekly jobless-claims spike fade. The advance initial-claims headline is a noisy weekly series traded in the first minutes by headline algorithms before the four-week average, continuing claims and revisions are weighed; a large first-15-minute gold move on a single noisy weekly print therefore contains an overreaction component that partially retraces within the hour as the full release is digested. Family boundary: not NFP spike fade (weekly noisy advance claims print, not the monthly payrolls report; the noise-to-signal ratio that drives the overshoot is far higher); not EIA inventory spike fade (labour release, gold/real-yield channel, not oil inventories); not extreme-move reversal (trigger is the named scheduled release window, Thursdays only). Source vs target: US rates/FX announcement reaction vs XAUUSD 5m CFD; differs in session (release-time entry), costs (1bp round trip assumed; release spreads wider - recorded caveat), microstructure (CFD feed); holiday-shifted release weeks are traded as Thursdays anyway - recorded noise.

# Entry
5-minute bars, ET clock, Thursdays only. At the 08:45 ET bar close: move = close minus 08:25 ET close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 09:00 ET on the move since 08:25 ET; entry_mode 2 = threshold 0.5 x ATR(14) at 08:45 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 1.0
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
