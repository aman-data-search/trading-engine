<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-lbma-auction-flow-fade -->
<!-- family_id: mean-reversion-benchmark-auction-hedging-flow-fa-70f97375 -->
<!-- spec_version: baseline -->
<!-- content_sha256: b837e1cdd42e3948a68b9e08e57913f2a8a162467f9c951897bd0dd64a014338 -->
# Strategy name
Intraday LBMA Auction Flow Fade

# Source
LBMA Gold Price PM auction (15:00 London, ICE Benchmark Administration): accredited bullion banks clear benchmark orders in 30-second rounds; participants hedge fix exposure in spot around the auction. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The auction clock carries any edge: weakening the move threshold (entry_mode 1) or delaying entry 30 minutes (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, benchmark-auction hedging-flow fade. Orders benchmarked to the LBMA PM price are price-insensitive at the auction; banks pre-hedge and hedge residual imbalance in spot into 15:00 London, so an unusually large move in the hour before the auction contains a temporary hedging component that unwinds once the benchmark is struck and the flow stops. Family boundary: not COMEX settlement window fade (London physical benchmark auction at 15:00 London, not the 13:30 ET futures settlement); not London fix fade (that is the 16:00 WM/Reuters FX benchmark, different market and flow); not month-end rebalancing (daily auction clock). Source instrument vs target: loco London spot gold vs XAUUSD 5m CFD; differs in costs (1bp round trip), microstructure (dealer CFD vs bullion-bank auction/spot), UK bank holidays not modelled (weekdays only).

# Entry
5-minute bars, UTC clock with London DST (BST last Sunday March to last Sunday October approximated). Weekdays only. At the 15:00 London bar close (14:00 UTC in BST, 15:00 UTC in GMT), move = close minus close 12 bars earlier; if move >= 1.0 x ATR(14) SHORT, if move <= -1.0 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 0.5 x ATR; entry_mode 2 = enter 30 minutes after the auction bar on the same 12-bar move.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 6
atr_window: 14
stretch_mult: 1.0
aux_mult: 1.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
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
