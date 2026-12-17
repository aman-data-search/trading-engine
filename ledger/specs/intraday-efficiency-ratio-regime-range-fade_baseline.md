<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-efficiency-ratio-regime-range-fade -->
<!-- family_id: mean-reversion-efficiency-regime-range-fade-when-2a9d96d4 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 0d9a18c67f526617fb02d0ca489edc78c8bb596bab36e1ae1ceb45868d123b52 -->
# Strategy name
Intraday Efficiency Ratio Regime Range Fade

# Source
Kaufman efficiency ratio (Trading Systems and Methods): net change divided by total path length measures directional efficiency; near zero the market is chopping in a range, near one it is trending. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, efficiency-regime range fade. When the 48-bar efficiency ratio is near zero, price has travelled a long path for almost no net progress: two-way auction inside a range, where range extremes are defended by the same flow that created the chop. Fading a fresh touch of the range extreme in that regime - and only in that regime - is fading noise, not fighting a trend. Family boundary: not variance-ratio anti-persistence fade (path-efficiency regime plus range-extreme location, not a multi-horizon variance ratio); not bid-ask bounce fade (no autocorrelation condition); not Bollinger fade (range extremes gated by efficiency regime, not sigma bands); not liquidity-sweep reclaim (close at the extreme inside the range, no sweep beyond it). Source vs target: Kaufman's daily futures systems vs EURUSD 5m CFD (the natural ranging FX pair in London hours); differs in timeframe, session (07:00-20:00 UTC), costs (1bp round trip), microstructure (dealer FX).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. ER = |close[i]-close[i-48]| / sum of |close changes| over last 48 bars. Regime: ER <= 0.15 and 48-bar range (max high - min low) >= 3.0 x ATR(14). SHORT when close is within 0.25 x ATR(14) of the 48-bar max high and prior close was not; LONG mirror at the 48-bar min low. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = ER <= 0.10; entry_mode 2 = 96-bar window.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 9
atr_window: 14
stretch_mult: 3.0
aux_mult: 0.15
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
entry_start_utc: 420
entry_end_utc: 1200
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
