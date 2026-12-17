<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-fibonacci-deep-retracement-cluster-fade -->
<!-- family_id: mean-reversion-coordinated-deep-retracement-leve-7299a558 -->
<!-- spec_version: baseline -->
<!-- content_sha256: a47542a9493b8474ba7a5aeeb6838d6a1c1eb194de70c15e37b81f3fa17ac349 -->
# Strategy name
Intraday Fibonacci Deep Retracement Cluster Fade

# Source
Coordinated-level / crowd-consensus literature on Fibonacci retracements (Tsinaslanidis, Guijarro & Voukelatos 2022 find bounce rates no better than random levels on equities - the honest prior is weak; the test is whether deep-retracement coordination works intraday on gold). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, coordinated deep-retracement level fade. The 61.8% retracement of the prior day's range is computed identically by a large crowd, so limit orders and profit-taking coordinate there; a touch that is rejected (close back on the near side) marks that coordinated flow absorbing the probe, rotating price back toward the range midpoint. Family boundary: not floor-pivot fade (levels are retracement fractions of the prior range, not pivot formulas S2/R2); not prior-day level bounce (levels sit inside the prior range, not at its extremes); not round-number fade (levels are range-relative, not round figures). Source vs target: daily equity Fibonacci tests vs XAUUSD 5m CFD with UTC-day prior range; differs in timeframe, session (near-24h), costs (1bp), microstructure (dealer CFD).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Prior UTC day high/low by bars_per_day slice; require prior range >= 4.0 x ATR(14). LONG when bar low touches H - 0.618*(H-L) within 0.25 x ATR(14), closes above that level, and prior bar low was above the touch zone. SHORT mirror at L + 0.618*(H-L). Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = 0.786 retracement; entry_mode 2 = zero touch tolerance.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 0.618
aux_mult: 0.25
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_utc: 420
entry_end_utc: 1200
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
