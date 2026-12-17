<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-baker-hughes-rig-count-fade -->
<!-- family_id: mean-reversion-scheduled-low-information-supply-9845f14a -->
<!-- spec_version: baseline -->
<!-- content_sha256: bedde1d7304e7bb04b0757073d06737a86af8af77875ce070c528f28514f77f8 -->
# Strategy name
Intraday Baker Hughes Rig Count Fade

# Source
Baker Hughes North American rig count, released at noon Central Time (13:00 ET) on the last working day of the week, usually Friday; the count is a slow gauge of future US supply (rigs drilling today produce months later), widely quoted by oil traders despite its low information content for spot balances. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The Friday 13:00 ET release clock carries any edge: a smaller move threshold or an earlier 13:30 ET entry should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, scheduled low-information supply-gauge overreaction fade. The rig count says almost nothing about this week's crude balance - it moves future supply at a lag of months and is largely anticipated from prices - yet its fixed Friday release concentrates headline-driven and algorithmic order flow into one hour, in a thinning Friday-afternoon book. An unusually large move in the hour after the release is therefore mostly temporary headline pressure rather than repriced fundamentals, and partially unwinds into the settlement. Family boundary: not EIA inventory spike fade (a drilling-activity gauge with months-lagged supply effect, not a measured stock change; Friday clock, not Wednesday); not WTI expiry liquidation fade (weekly release flow, not contract expiry); not index roll window flow fade (information-release flow, not scheduled index rolling). Source vs target: NYMEX WTI futures reaction to the release vs USOIL.cash 5m CFD; differs in microstructure (exchange futures vs dealer CFD), costs (1bp round trip); holiday weeks when the release shifts to Thursday are not modelled - Fridays only, so those weeks are missed, not mis-timed.

# Entry
5-minute bars, ET clock derived from UTC with US DST rules, Fridays only. At the 14:00 ET bar close only: move = close minus 13:00 ET close (release). If move >= +0.75 x ATR(14), SHORT; if move <= -0.75 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 0.5 x ATR(14); entry_mode 2 = enter 13:30 ET on the move since 13:00 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 7
atr_window: 14
stretch_mult: 0.75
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
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
