<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-garch-standardized-shock-fade -->
<!-- family_id: mean-reversion-conditional-volatility-standardiz-adc3f7ca -->
<!-- spec_version: baseline -->
<!-- content_sha256: 89b95551efeaf8b8b4dd3c0ae597d17231bae04513ca40073c9dfeb54c7d8ea1 -->
# Strategy name
Intraday Garch Standardized Shock Fade

# Source
Engle (1982) ARCH and Bollerslev (1986) GARCH conditional-variance literature: returns are a standardized innovation scaled by time-varying conditional volatility; an extreme standardized innovation is a shock relative to the current vol regime, not merely a large raw move. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, conditional-volatility standardized-shock fade. A raw large bar in an already-volatile regime is mostly regime, but a bar that is extreme relative to the EWMA conditional volatility forecast made before it (z >= 3) contains a disproportionate transitory/overreaction component - positioning and stop flow triggered by the surprise itself - which partly retraces once the shock is absorbed. Family boundary: not extreme-move reversal (single-bar standardized innovation vs conditional vol, not a 60-minute move vs pre-shock ATR); not jump-share bipower fade (no bipower variation decomposition); not bid-ask bounce fade (no autocorrelation regime); not climax exhaustion (no wick/range geometry). Source vs target: daily equity/FX GARCH estimation vs EURUSD 5m CFD with fixed EWMA weights (alpha 0.06, beta 0.94, omega omitted as scale-free); differs in timeframe, session (London/NY FX), costs (1bp round trip), microstructure (dealer quotes).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Conditional variance forecast for bar i: EWMA recursion var = 0.94*var + 0.06*d^2 over close changes d in the 96 bars before i (initialised at the first squared change in that window). z = (close[i]-close[i-1]) / sqrt(var). Trigger fresh (|z| on prior bar below threshold): |z| >= 3.0 AND |close change| >= 0.8 x ATR(14). SHORT after a positive shock, LONG after a negative shock. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = z >= 2.5; entry_mode 2 = z >= 3.5.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 7
atr_window: 14
stretch_mult: 3.0
aux_mult: 0.8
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
