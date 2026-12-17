<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-comex-first-notice-delivery-flow-fade -->
<!-- family_id: mean-reversion-futures-delivery-deadline-forced-2fcc0062 -->
<!-- spec_version: baseline -->
<!-- content_sha256: be4ecfcde3e3877adcacc5627331620c31268e451493799d929d8bbc0ca005de -->
# Strategy name
Intraday Comex First Notice Delivery Flow Fade

# Source
CME COMEX gold futures delivery rules: first notice day is the last business day of the month before a delivery month (Feb, Apr, Jun, Aug, Oct, Dec); holders who do not want delivery must roll or close before it, and brokers force-liquidate remaining retail longs. Futures delivery/roll flow literature generally. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The first-notice calendar condition carries any edge: a smaller move threshold or a later entry should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, futures delivery-deadline forced-flow fade. On first notice day, every remaining long in the expiring COMEX gold contract who cannot take delivery of 100-ounce bars must sell or roll that day, and brokers liquidate stragglers at market; shorts who will not deliver must buy back. That deadline flow is price-insensitive and one-sided intraday in whichever direction the residual positioning leans, so an unusually large morning move on that specific day contains a temporary forced-flow component that unwinds once the deadline passes. Fading the morning move in the afternoon trades the unwind. Family boundary: not WTI expiry liquidation fade (gold delivery notice, bimonthly, long-side delivery assignment, not crude expiry into a physical bottleneck); not index roll window flow fade (single delivery deadline day, not a published multi-day index roll schedule); not options-expiry pressure (physical delivery assignment, not delta hedging). Source vs target: COMEX GC futures vs XAUUSD 5m CFD spot proxy; differs in that spot has no delivery date (transfer rests on futures flow spilling into spot via arbitrage), costs (1bp round trip), microstructure (CFD dealer feed). Calendar approximation recorded: last weekday of Jan/Mar/May/Jul/Sep/Nov, exchange holidays not modelled.

# Entry
5-minute bars, ET clock derived from UTC with US DST rules. First-notice days only (last weekday of Jan, Mar, May, Jul, Sep, Nov). At the 14:00 ET bar close: move = close minus 09:30 ET close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 0.75 x ATR(14); entry_mode 2 = enter 15:00 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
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
