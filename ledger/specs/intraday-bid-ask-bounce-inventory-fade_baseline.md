<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-bid-ask-bounce-inventory-fade -->
<!-- family_id: mean-reversion-bid-ask-bounce-dealer-inventory-f-abb75c8e -->
<!-- spec_version: baseline -->
<!-- content_sha256: dfb7c26be858ee55ed9d75732f2f6deb425145dafb6e0b2971b0d54144449cc2 -->
# Strategy name
Intraday Bid Ask Bounce Inventory Fade

# Source
Roll (1984, Journal of Finance): trading costs / dealer inventory induce negative serial dependence in observed price changes, Cov = -s^2/4. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, bid-ask bounce / dealer-inventory fade. When the rolling lag-1 autocorrelation of 5-minute close changes is materially negative, observed moves are dominated by bounce between bid and ask and by dealers shading quotes to shed inventory, not by efficient-price movement; a large last-bar move in that regime is mostly the bounce leg and partly reverses next bars. Family boundary: not variance-ratio anti-persistence fade (condition is lag-1 autocorrelation sign/magnitude plus a single-bar bounce leg, not a multi-horizon variance ratio); not spread-spike fade (no spread estimator; the regime is serial dependence); not extreme-move reversal (one-bar move in a measured bounce regime, not a 60-minute shock). Source vs target: US equity transaction prices vs EURUSD 5m CFD closes; differs in that CFD closes are dealer quotes not trade prints, session (near-24h), costs (1bp round trip, which may exceed the bounce itself - that is the test).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Regime: lag-1 autocorrelation of the last 48 close changes <= -0.15. Trigger: last-bar move |close[i]-close[i-1]| >= 1.0 x ATR(14) with prior bar move < 1.0 x ATR(14) (fresh bounce leg). SHORT after an up leg, LONG after a down leg. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = autocorrelation <= -0.25; entry_mode 2 = move >= 1.5 x ATR.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
atr_window: 14
stretch_mult: 1.0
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
