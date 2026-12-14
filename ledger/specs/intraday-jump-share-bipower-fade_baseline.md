<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-jump-share-bipower-fade -->
<!-- family_id: mean-reversion-discontinuous-jump-overshoot-fade-8a1be468 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 05449ad6d9e1a3592eb64f7c8c770916c34ba20605c154834497fcae16b397dc -->
# Strategy name
Intraday Jump Share Bipower Fade

# Source
Andersen, Bollerslev & Diebold (2007) and Barndorff-Nielsen & Shephard bipower variation: realized variance minus bipower variation isolates the jump component, which is distinctly less persistent than the continuous component. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The jump-share condition carries any edge: a stricter jump-share threshold (entry_mode 1) or shorter window (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, discontinuous-jump overshoot fade. A move that arrives as a jump — a large share of recent realized variance is jump variance rather than diffusive variance — is a discrete repricing under thin, discontinuous liquidity; part of it is temporary price pressure that reverts as continuous two-sided trade resumes, whereas a diffusive move of the same size reflects sustained order flow and persists. Family boundary: not extreme-move reversal (a large diffusive move does not trigger; the trigger is the RV-minus-BV jump share plus a jump-sized last return); not climax range exhaustion (close-to-close returns, no intrabar range/rejection geometry); not spread-spike liquidity fade (no spread estimator). Source instrument vs target: 5-minute DM/USD, S&P 500 and Treasury returns in the source vs EURUSD 5m CFD; differs in costs (1bp round trip) and microstructure (dealer CFD vs interbank/exchange).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Over the last 36 five-minute log returns, jump share = (RV - BV) / RV with BV = (pi/2) x sum of adjacent absolute-return products. First bar with jump share above 0.35 and last return beyond 2.5 x diffusive sigma (sqrt(BV/36)): fade the jump — SHORT after an up-jump, LONG after a down-jump. Crossing bar only, both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = jump-share threshold 0.50; entry_mode 2 = 24-bar window.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
atr_window: 14
stretch_mult: 0.35
aux_mult: 2.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
leverage: 10.0
entry_start_utc: 420
entry_end_utc: 1200
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
