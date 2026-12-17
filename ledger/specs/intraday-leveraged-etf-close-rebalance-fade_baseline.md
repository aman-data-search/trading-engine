<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-leveraged-etf-close-rebalance-fade -->
<!-- family_id: mean-reversion-leveraged-etf-closing-rebalance-f-bd81323b -->
<!-- spec_version: baseline -->
<!-- content_sha256: 8294be2591c0eb52781d052278cf9794c5f88bb302179f829c23f84b2b34de8b -->
# Strategy name
Intraday Leveraged Etf Close Rebalance Fade

# Source
Cheng & Madhavan (2009) on leveraged ETF daily rebalancing; Barbon (2021, Univ. of St. Gallen WP 2021/14) on leveraged-ETF/option-hedging end-of-day price pressure reverting at next open; Shum et al. (2016, Review of Finance) on end-of-day volatility from leveraged-ETF rebalancing. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The closing-window push conditioned on a large day move carries any edge: weakening the day-move threshold or delaying entry should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, leveraged-ETF closing-rebalance flow fade. Leveraged/inverse ETFs (e.g. 2x gold and crude products) must reset exposure to a fixed multiple of NAV every day; swap counterparties hedge that reset into the 16:00 ET close, buying after up days and selling after down days in size proportional to the day's return (delta = L(L-1)r x NAV). The last-half-hour push in the direction of a large day move therefore contains temporary, price-insensitive hedging pressure that unwinds once the reset is done and the cash close passes. Fading that closing push after the close trades the unwind. Family boundary: not end-of-day reversal (that fades the whole rest-of-day move at 15:30 ET on attention/short-covering logic; this enters after the close and fades only the 15:30-16:00 ET rebalance-window push, conditioned on the day move that sizes the rebalance); not half-hour rebalancing reversal (named leveraged-product reset flow at the cash close, not generic infrequent rebalancing); not options-expiry pressure (daily reset, not expiry calendar). Source vs target: US equity/index leveraged ETFs vs XAUUSD 5m CFD (2x gold products hedge in futures/spot); differs in product size relative to market, session (CFD trades past the cash close), costs (1bp round trip), microstructure (dealer CFD vs exchange close auction).

# Entry
5-minute bars, ET clock derived from UTC with US DST rules. At the 16:05 ET bar close only: day move = close minus 09:30 ET close; closing push = close minus 15:30 ET close. If day move >= +2.0 x ATR(14) and push >= +0.5 x ATR(14), SHORT; if day move <= -2.0 x ATR(14) and push <= -0.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 16:30 ET (push measured 15:30-16:30 ET); entry_mode 2 = day-move threshold 1.5 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
atr_window: 14
stretch_mult: 2.0
aux_mult: 0.5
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
