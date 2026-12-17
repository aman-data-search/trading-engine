<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-closing-auction-pressure-fade -->
<!-- family_id: mean-reversion-closing-auction-uninformed-price-b23fbb54 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 80fbda94599845f8bc2f52ce7fa26924b476a9934c57c55ee04a09aaad786184 -->
# Strategy name
Intraday Closing Auction Pressure Fade

# Source
Bogousslavsky & Muravyev, "Who Trades at the Close? Implications for Price Discovery and Liquidity" (2021/2023, free SSRN/AEA versions): the US equity closing auction is dominated by passive/index and ETF flow benchmarked to closing prices; closing price deviations from pre-close midpoints are mostly uninformed price pressure and revert quickly and almost completely. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument (GLD/passive hedging spillover into gold at the equity close).
2. The 16:00 ET equity-close clock carries any edge: a longer build window or a delayed post-close entry should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, closing-auction uninformed price-pressure fade. Passive funds and ETFs benchmarked to closing prices concentrate price-insensitive flow into the final minutes before the 16:00 ET US equity close; dealers hedging that flow (index futures, GLD creation/redemption baskets, FX hedges) lean on correlated instruments into the close beyond any information content, and the pressure component unwinds once the auction print is done. An unusually large move into the close therefore contains a temporary auction-pressure component to fade at 16:00 ET. Family boundary: not US equity-open auction hedge fade (closing auction, not the open); not leveraged-ETF close rebalance fade (passive closing-auction flow generally, not leveraged-ETF daily reset hedging); not end-of-day reversal (the trigger is the move into the 16:00 ET auction clock, not a generic last-hour move); not London fix fade (US equity close, not a benchmark fixing print). Source vs target: US equities closing auction vs XAUUSD 5m CFD as passive-hedging spillover proxy; differs in microstructure (exchange auction vs dealer CFD), costs (1bp round trip), and the transfer rests on cross-asset hedging spillover, which is weaker than the source market.

# Entry
5-minute bars, ET clock derived from UTC with US DST rules. At the 16:00 ET bar close only: move = close minus 15:30 ET close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = move since 15:00 ET close at the 16:00 ET entry; entry_mode 2 = enter at 16:30 ET on the 15:30-16:00 ET move.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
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
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
