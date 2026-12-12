<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-london-open-drive-reversal -->
<!-- family_id: mean-reversion-session-open-overreaction-reversa-083c22e2 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 0204849d0dc5b6800d9b04d48c2513b4773064048c735c5761a6e49831735549 -->
# Strategy name
Intraday London Open Drive Reversal

# Source
Fung, Mok & Lam (2000), "Intraday price reversals for index futures in the US and Hong Kong", Journal of Banking & Finance; Grant, Wolf & Yu (2005), intraday reversals after large opening moves in S&P 500 futures. Mechanism only; entry/exit/sizing are Aman's own. Later evidence is weaker after costs — recorded; the test decides.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (the London-open drive window) is what carries any edge: Stage 4 iteration entries that move/weaken the window should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, session-open overreaction reversal. The London open concentrates overnight order backlogs and inventory re-hedging into the first half hour; a large drive in that window contains temporary price pressure from one-sided opening flow that partially reverses once the opening imbalance is absorbed. Family boundary: not Asian-range breakdown (that trades continuation of a range break; this fades the opening drive itself, no range level); not first-hour momentum continuation (opposite sign, US session); not ORB-30 (no opening range, fade not breakout, London not NY cash open); not London-fix fade (08:00 open flow, not 16:00 fix hedging). Source instrument vs target: index futures cash open vs EURUSD 5m CFD at the London session transition; differs in session structure (continuous FX, liquidity shift rather than a hard open), costs (1bp round trip), microstructure (dealer FX vs futures auction).

# Entry
5-minute bars, Europe/London clock. Drive = close at 08:30 London minus close at 08:00 London. If drive >= 2.0 x ATR(14), SHORT; if drive <= -2.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 09:00 London on the 08:00-09:00 drive; entry_mode 2 = threshold 0.75 x stretch at 08:30.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x risk (RR 1.0), frozen at entry; time exit 24 bars; flatten at day change. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 7
atr_window: 14
stretch_mult: 2.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 0.75
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, London session transition, near-24h session (UTC day), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
