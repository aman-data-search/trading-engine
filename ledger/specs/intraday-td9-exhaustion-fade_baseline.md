<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-td9-exhaustion-fade -->
<!-- family_id: mean-reversion-directional-exhaustion-count-nine-ec7526d2 -->
<!-- spec_version: baseline -->
<!-- content_sha256: d6796700ef19f5718375b7c765a4eb970a922ed62a60956b6dfe9ed529ed1289 -->
# Strategy name
Intraday TD9 Exhaustion Fade

# Source
DeMark TD Sequential setup (9 consecutive closes vs close 4 bars earlier) as exhaustion count; Kaabar (2025) event study of TD Setup (9,4) on G10 FX pairs. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, directional exhaustion count. Nine consecutive closes each beyond the close four bars earlier means one side has pressed persistently for 45 minutes with no pause; late chasers are crowded and the marginal buyer/seller is exhausted, so the next move is more likely a snap back toward the pre-sequence mean than continuation. Family boundary: not RSI2 fade (counting persistence, no oscillator level); not consecutive-down-bar streak short (that was short-only momentum continuation on down closes; this fades both directions on a 4-bar-lag comparison); not climax range exhaustion (no range-size condition). Source instrument vs target: G10 spot FX daily/intraday vs EURUSD 5m CFD; differs in timeframe (count applied intraday), session (07:00-20:00 UTC window), costs (1bp round trip), microstructure (CFD feed vs interbank spot).

# Entry
5-minute bars, UTC clock, entries 07:00-20:00 UTC. On completion of 9 consecutive closes above the close 4 bars earlier (and the bar before the sequence not satisfying it), SHORT at that close; mirror LONG after 9 consecutive closes below. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = 13-count; entry_mode 2 = 9-count with DeMark perfection (bar 8 or 9 extreme beyond bars 6 and 7).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 12
atr_window: 14
stretch_mult: 1.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
aux_mult: 0.75
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
