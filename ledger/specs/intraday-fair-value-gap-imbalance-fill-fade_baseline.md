<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-fair-value-gap-imbalance-fill-fade -->
<!-- family_id: mean-reversion-imbalance-fill-fade-a-displacemen-bb2f9f03 -->
<!-- spec_version: baseline -->
<!-- content_sha256: a841a70340da46043d8c4893923a2b4be7e91a04c1d0b9c006f4224942375331 -->
# Strategy name
Intraday Fair Value Gap Imbalance Fill Fade

# Source
Auction-market-theory / ICT fair-value-gap literature: a three-candle displacement leaves a band with no two-way trade, which price tends to revisit to rebalance (free-access measured studies of gap fill rates). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, imbalance-fill fade. A displacement bar so one-sided that candle 1 and candle 3 wicks do not overlap leaves an untraded price band: one side never got filled there, so resting interest remains in the band and price is drawn back into it once the displacement flow pauses. Fading the displacement toward the band is fading an extreme back toward the untraded anchor. Family boundary: not liquidity-sweep reclaim (no prior-range extreme is swept; the anchor is the three-candle untraded band); not climax-range exhaustion (trigger is wick non-overlap geometry, not a single bar's range multiple plus rejection wick); not extreme-move reversal (anchor is a specific untraded band, not the pre-shock level); not weekend/overnight gap fade (intraday three-candle imbalance, not a session gap). Source vs target: equity/crypto ICT gap studies vs XAUUSD 5m CFD; differs in session (near-24h UTC), costs (1bp round trip), microstructure (dealer CFD, no volume).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. SHORT when low[i] - high[i-2] >= 0.5 x ATR(14), middle bar range >= 1.5 x ATR(14) and middle bar closes up (bullish displacement leaving a band below). LONG mirror: low[i-2] - high[i] >= 0.5 x ATR(14), middle range >= 1.5 x ATR(14), middle closes down. Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = gap >= 0.25 x ATR; entry_mode 2 = middle range >= 2.0 x ATR.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
atr_window: 14
stretch_mult: 0.5
aux_mult: 1.5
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
