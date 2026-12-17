<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-quarter-end-window-dressing-fade -->
<!-- family_id: mean-reversion-quarter-end-dealer-balance-sheet-7e2acbf3 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 320b5c280acb45f9e6a909b1b8eacbc7fff087b779db338f49d94e46869049e4 -->
# Strategy name
Intraday Quarter End Window Dressing Fade

# Source
Du, Tepper & Verdelhan (2018), "Deviations from Covered Interest Rate Parity", Journal of Finance: CIP deviations spike at quarter-ends when banks report balance sheets, because post-crisis leverage regulation makes dealer balance sheet costly and banks shrink it into reporting snapshots (window dressing). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument (largest documented cross-currency basis / Japanese bank balance-sheet effects).
2. The quarter-end calendar carries any edge: restricting to the last business day only, or moving the entry to the New York afternoon, should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, quarter-end dealer balance-sheet window-dressing fade. Into quarter-end reporting snapshots, dealer banks shrink balance sheet to flatter leverage ratios: FX swap and forward books are cut, dollar funding via swaps becomes expensive, and spot is leaned on by balance-sheet-driven flow that has no information content. The pressure builds over the last business days of the quarter and unwinds once the snapshot passes. A large move across the European day on those days therefore contains a temporary window-dressing component to fade into the London close. Family boundary: not month-end rebalancing fade (quarter-end regulatory balance-sheet snapshots, not monthly portfolio rebalancing; only Mar/Jun/Sep/Dec); not CLS settlement window fade (quarterly reporting calendar, not a daily settlement clock); not gotobi importer flow fade (dealer balance sheet, not importer payment dates). Source vs target: interbank FX swaps/forwards and spot USDJPY vs USDJPY 5m CFD; differs in microstructure (interbank vs dealer CFD), costs (1bp round trip), holidays are not modelled (weekday calendar only), and the documented effect is in forward basis, so the spot-pressure transfer is a hypothesis tested in the sandbox.

# Entry
5-minute bars, UTC clock. Last 2 business days (weekdays) of March, June, September, December only. At the 15:00 UTC bar close: move = close minus 08:00 UTC close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = last business day only; entry_mode 2 = enter 20:00 UTC on the 13:00-20:00 UTC move.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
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
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
