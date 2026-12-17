<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-close-location-pressure-climax-fade -->
<!-- family_id: mean-reversion-aggressive-flow-pressure-climax-f-aa4d5d7a -->
<!-- spec_version: baseline -->
<!-- content_sha256: a5fe99d8e5da7959f5945d276560a4b573cdb2384b2b20501b3060cf2e0ec5ca -->
# Strategy name
Intraday Close Location Pressure Climax Fade

# Source
Lee & Ready (1991) trade-classification logic (bars closing near their high are buyer-dominated, near their low seller-dominated) as used in OHLC order-flow proxies; inventory/price-pressure models (Stoll; Ho & Stoll) where one-sided aggressive flow pushes price away from value until liquidity providers are compensated. Mechanism only; entry/exit/sizing are Aman's own. No volume is used.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The close-location pressure condition carries any edge: weakening the pressure threshold or requiring a larger stretch should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, aggressive-flow pressure climax fade. Where each 5-minute bar closes inside its range is a volume-free proxy for which side was aggressive: a run of bars all closing near their highs means buyers repeatedly paid up through the range, and when that one-sided pressure has already stretched price well away from its recent mean, the marginal buyer is exhausted and dealers who absorbed the flow reprice back toward value. The trigger is the joint condition - extreme average close-location over the last 6 bars plus a large stretch from the 48-bar mean - freshly crossed. Family boundary: not wick absorption effort-result fade (sustained close-location pressure over 6 bars, not a single bar's wick/range geometry); not momentum-divergence exhaustion fade (no oscillator, no pivot divergence; direct pressure proxy plus stretch); not bid-ask bounce inventory fade (no autocorrelation regime; aggressive-flow climax at a stretch); not Bollinger band fade (anchor is a 48-bar mean gated by the pressure condition, not a sigma band touch). Source vs target: equity tick-rule/order-flow studies vs USOIL.cash 5m CFD OHLC proxy; differs in that close-location is an approximation of signed flow without volume or quotes, costs (1bp round trip), microstructure (CFD dealer feed).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Pressure = mean close-location value (2*close-high-low)/(high-low) over the last 6 bars. Stretch = (close - mean close of last 48 bars) / ATR(14). Fresh trigger (condition false on prior bar): SHORT when pressure >= +0.55 and stretch >= +1.5; LONG when pressure <= -0.55 and stretch <= -1.5. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = pressure threshold 0.45; entry_mode 2 = stretch threshold 2.0.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 1.5
aux_mult: 0.55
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
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
