<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-us-equity-open-auction-hedge-fade -->
<!-- family_id: mean-reversion-cash-open-auction-hedge-flow-spil-abc7937e -->
<!-- spec_version: baseline -->
<!-- content_sha256: a0e4fdb340f8eece57ce8efdd652cbfbb0748279377c8184d75a85aaa51f78b4 -->
# Strategy name
Intraday Us Equity Open Auction Hedge Fade

# Source
Barclay, Hendershott & Jones (2008) on order consolidation and extreme liquidity shocks at the open: large, mostly informationless order imbalances strike at the US cash open and temporarily distort prices; opening-auction flow (index funds, rebalancing desks, hedgers, ETF flows sending market-on-open orders) is price-insensitive by construction. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The 09:30 ET cash-open clock carries any edge: a smaller move threshold or a later 11:00 ET entry should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, cash-open auction hedge-flow spillover fade. The US equity opening auction forces a day's accumulated market-on-open and hedge flow through one print; dealers and cross-asset desks hedge the resulting equity/dollar exposure in FX in the first hour, leaning on EURUSD with flow that carries little information about the euro itself. Once the auction imbalance is absorbed and hedges are on, that temporary dollar pressure partially unwinds into the late morning. An unusually large EURUSD move in the first hour after the cash open therefore contains a hedge-flow component to fade. Family boundary: not initial-balance failed auction fade (no initial-balance range or close-back-inside trigger; an unconditional first-hour stretch fade on the FX leg, not the auctioned instrument); not half-hour rebalancing reversal (opening auction flow, not closing rebalancing); not London-NY continuation (opposite direction and an auction-flow mechanism, not session momentum). Source vs target: US cash equity opening auction and its FX hedge spillover vs EURUSD 5m CFD; differs in instrument (equity auction flow observed through its dollar hedge leg), session (09:30 ET anchor inside a near-24h CFD), microstructure (dealer CFD), costs (1bp round trip); US equity holidays are not modelled.

# Entry
5-minute bars, ET clock derived from UTC with US DST rules. At the 10:30 ET bar close only: move = close minus 09:30 ET close (cash open). If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 0.75 x ATR(14); entry_mode 2 = enter 11:00 ET on the move since 09:30 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 10
atr_window: 14
stretch_mult: 1.0
aux_mult: 0.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_utc: 0
entry_end_utc: 1439
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
