<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-curvature-deceleration-exhaustion-fade -->
<!-- family_id: mean-reversion-price-curvature-deceleration-exha-b9371e5e -->
<!-- spec_version: baseline -->
<!-- content_sha256: e91d7ffd8dacb63388b897d666431a5feee1f7be210fd7dd060b9553aebd04a1 -->
# Strategy name
Intraday Curvature Deceleration Exhaustion Fade

# Source
Kinematic/derivative exhaustion literature: price velocity (first derivative) must decelerate (second derivative opposing velocity) before a move can reverse; acceleration turning before price is documented in oscillator/derivative technical literature. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, price-curvature deceleration exhaustion fade. A stretched 36-bar move whose recent 6-bar velocity has collapsed to at most a quarter of its prior 12-bar velocity has strongly negative curvature in the move direction: marginal flow is braking while price is still extended, leaving late entrants exposed and price prone to rotate back toward the pre-move area. Family boundary: not momentum-divergence exhaustion (no RSI, no swing-extreme comparison; raw velocity ratio); not consecutive-streak exhaustion (no bar-count streak); not climax range exhaustion (no range-expansion condition). Source vs target: derivative-exhaustion studies on equities/FX vs XAUUSD 5m CFD; differs in timeframe, microstructure, costs (1bp round trip).

# Entry
5-minute bars, UTC 07:00-20:00. Move = close minus close 36 bars ago; v_recent = close minus close 6 bars ago; v_prior = close 6 bars ago minus close 18 bars ago. If move >= +2.0 x ATR(14), v_prior > 0 and v_recent <= 0.25 x v_prior, SHORT; mirror LONG for move <= -2.0 x ATR(14). Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = recent velocity must have flipped sign; entry_mode 2 = 12-bar recent vs 12-bar prior velocity.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 10
atr_window: 14
stretch_mult: 2.0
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
