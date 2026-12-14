<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-wick-absorption-effort-result-fade -->
<!-- family_id: mean-reversion-absorption-effort-without-result-f4b6acc1 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 9f46f5c9ec4d6bf1a091dd5d7732ac676ceff523d92a0e97dcde26a4fef93c9a -->
# Strategy name
Intraday Wick Absorption Effort Result Fade

# Source
Wyckoff effort-versus-result / absorption: heavy aggressive effort that fails to move price means passive liquidity is absorbing it; order-flow literature on absorption vs exhaustion. No volume is available, so range effort and wick geometry proxy effort. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The absorption condition carries any edge: a stricter wick-imbalance bar (entry_mode 1) or shorter window (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, absorption (effort without result) fade. Over two hours the market spends heavy range effort probing one side (repeated upper wicks: buyers lift price intrabar and are pushed back to the close) yet net progress is near zero, because a passive seller keeps replenishing offers. The aggressive side is spending inventory for no result; when it pauses, price rotates away from the absorbed side. Mirror for lower-wick absorption of selling. Family boundary: not climax range exhaustion (no single climax bar; the trigger is cumulative two-hour effort/progress/wick imbalance); not liquidity sweep reclaim (no prior-range extreme sweep); not momentum divergence (no oscillator); not spread-spike fade (no spread estimator). Source instrument vs target: equity/futures order-flow absorption vs XAUUSD 5m CFD; differs in that true aggressive volume/delta is unobservable here (OHLC wick/range proxy only), costs (1bp round trip), microstructure (dealer CFD).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Over the last 24 bars: effort = sum of bar ranges at least 24 x ATR(14) (aux_mult 1.0), net progress |close - close 24 bars earlier| at most 0.5 x ATR(14), and upper-wick sum at least 1.5 x lower-wick sum and at least 25% of effort: SHORT on the first such bar. Mirror LONG for lower-wick dominance. Crossing bar only, both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = wick ratio 2.0; entry_mode 2 = 12-bar window.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 8
atr_window: 14
stretch_mult: 1.5
aux_mult: 1.0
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
