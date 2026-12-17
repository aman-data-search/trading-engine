<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-ecb-reference-concertation-fade -->
<!-- family_id: mean-reversion-central-bank-reference-rate-conce-1a251c34 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 44b42326cc1de1a2962783225c222e1644c459ef268cc585c9d57ec0710ffa42 -->
# Strategy name
Intraday Ecb Reference Concertation Fade

# Source
ECB euro foreign exchange reference rates framework: rates are determined daily around 14:10 CET by concertation between the ECB and national central banks, published around 16:00 CET, and are used for accounting/valuation across the euro area despite the ECB discouraging transactional use. Krohn, Mueller & Whelan (2024) on FX fixings and returns around the clock for the general fixing-flow mechanism. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The 14:10 CET concertation clock carries any edge: a smaller move threshold or a delayed entry should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, central-bank reference-rate concertation flow fade. The ECB reference rate is the valuation rate for euro-area corporates, funds and public bodies; orders and hedges benchmarked to that print are worked into the 14:10 CET concertation window price-insensitively, and dealers pre-position for the known daily flow. An unusually large move in the two hours into the concertation therefore contains a temporary benchmark-flow component that unwinds once the print is set and the flow stops, the same V-shape documented around other FX fixings but at the euro-area midday clock. Family boundary: not London fix fade (14:10 CET ECB concertation for euro valuation, not the 16:00 London WM/Reuters index benchmark; different flow, different clock, different currency leg); not gotobi importer flow fade (euro-area valuation flow daily, not Japanese settlement calendar); not month-end rebalancing fade (daily concertation, not month-end hedge resizing). Source vs target: spot EURUSD interbank vs EURUSD 5m CFD; differs in costs (1bp round trip), microstructure (dealer CFD vs interbank), TARGET holidays not modelled (weekdays only via the entry clock).

# Entry
5-minute bars, CET clock derived from UTC with EU DST rules. At the 14:15 CET bar close only: move = close minus 12:15 CET close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 0.75 x ATR(14); entry_mode 2 = enter 14:45 CET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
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
