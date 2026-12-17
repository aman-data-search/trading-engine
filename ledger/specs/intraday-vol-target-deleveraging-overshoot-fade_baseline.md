<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-vol-target-deleveraging-overshoot-fade -->
<!-- family_id: mean-reversion-mechanical-deleveraging-overshoot-7db35bb3 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 65ef9d8c8d212070cca1f09c48c7cf62bebbe0e7820cef0abc815d4213b98734 -->
# Strategy name
Intraday Vol Target Deleveraging Overshoot Fade

# Source
Moreira & Muir (2017, Journal of Finance) volatility-managed portfolios and risk-parity / vol-target fund mechanics: exposure is cut mechanically when realized volatility jumps, regardless of price level. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, mechanical deleveraging overshoot fade. Vol-target and risk-parity books size inversely to realized volatility; when short-window realized vol jumps versus its prior baseline, many books cut exposure at the same time for non-informational reasons, pushing price past fair value in the direction of the displacement. Once the mechanical cut is done, that flow stops and price partly retraces. Family boundary: not RV term-structure spike fade (trigger is the ratio of short to prior realized vol plus directional displacement, not a term-structure slope); not extreme-move reversal (a vol-regime jump is required, not just a large move); not spread-spike fade (no spread estimator); not climax exhaustion (no single-bar wick condition). Source vs target: US equity / multi-asset vol-managed portfolios vs XAUUSD 5m CFD (gold is held in risk-parity and vol-target books via GC futures/GLD); differs in session (near-24h UTC), costs (1bp round trip), microstructure (dealer CFD, no volume, intraday rather than monthly rebalancing - the hypothesis is the intraday analogue).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Realized vol ratio = RMS of last 12 close changes / RMS of prior 48 close changes. Trigger (fresh: prior bar ratio below threshold): ratio >= 1.8 AND 12-bar displacement |close[i]-close[i-12]| >= 2.0 x ATR(14). SHORT after an up displacement, LONG after a down displacement. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = ratio >= 1.5; entry_mode 2 = displacement >= 3.0 x ATR.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 6
atr_window: 14
stretch_mult: 2.0
aux_mult: 1.8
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
