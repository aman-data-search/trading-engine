<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-cls-settlement-window-fade -->
<!-- family_id: mean-reversion-settlement-funding-flow-exhaustio-70f70409 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 9c6f5796b131eaf6281ec585f7362c28170e515328fe73d5b93698e48434e20b -->
# Strategy name
Intraday Cls Settlement Window Fade

# Source
CLS Group / BIS documentation of CLSSettlement: a single daily settlement cycle 07:00-12:00 CET, settlement normally completed by 09:00 CET, members funding net pay-ins on a fixed schedule through the European morning; over USD 7 trillion average daily value, netted down by about 96-99%. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The CLS funding-window clock carries any edge: a smaller move threshold or entry at the 09:00 CET settlement completion should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, settlement-funding flow exhaustion fade. Every morning, CLS members must fund net currency pay-ins on a fixed schedule inside the 07:00-12:00 CET window; treasuries short a currency buy it price-insensitively against hard deadlines, and dealers pre-position for the predictable funding demand. That mandated flow leans on EURUSD through the European morning beyond any information content - the underlying trades settled were executed two days earlier - and the pressure component unwinds once the funding window closes at noon CET. An unusually large move across the window therefore contains a temporary settlement-flow component to fade at its close. Family boundary: not London fix fade (settlement funding deadlines, not a benchmark print; morning window, not 16:00 London); not ECB reference concertation fade (CLS pay-in flow, not valuation-rate concertation); not rollover illiquidity spike fade (a funded-flow window in liquid hours, not the thin 17:00 ET rollover). Source vs target: interbank spot EURUSD settlement flow vs EURUSD 5m CFD; differs in microstructure (interbank/RTGS plumbing vs dealer CFD), costs (1bp round trip); TARGET/CLS holidays are not modelled.

# Entry
5-minute bars, CET clock derived from UTC with EU DST rules. At the 12:00 CET bar close only (funding window close): move = close minus 07:00 CET close (window open). If move >= +1.5 x ATR(14), SHORT; if move <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 1.125 x ATR(14); entry_mode 2 = enter 09:00 CET (settlement completion) on the move since 07:00 CET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 8
atr_window: 14
stretch_mult: 1.5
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
