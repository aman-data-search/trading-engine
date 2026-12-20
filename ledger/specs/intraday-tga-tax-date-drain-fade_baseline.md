<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-tga-tax-date-drain-fade -->
<!-- family_id: mean-reversion-treasury-general-account-tax-date-e84ff17b -->
<!-- spec_version: baseline -->
<!-- content_sha256: d0e54c00e4400a7ab50be93ffa956cdc975a86249e6cabb63e0e166efb174f0e -->
# Strategy name
Intraday TGA Tax Date Drain Fade

# Source
US Treasury General Account cash management: quarterly corporate tax dates (15 Apr, 15 Jun, 15 Sep, 15 Dec) pull large cash balances from commercial bank reserves into the TGA, tightening dollar funding intraday (repo rates spike on tax/settlement dates) without changing monetary policy. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, Treasury General Account tax-date reserve-drain fade. On quarterly corporate tax dates, tax payments and coupon settlements drain bank reserves into the TGA in size; banks and dealers bid for dollar funding and square balance sheets into the afternoon, producing a temporary dollar-funding premium in FX that is plumbing, not policy or growth information. An outsized tax-date daytime move therefore contains a funding-flow component that partially unwinds once the day's payments settle. Family boundary: not Treasury auction concession fade (tax/settlement cash drain on four known dates a year, not dealer warehousing of auction supply); not quarter-end window dressing (mid-month tax dates, not quarter-end reporting); not month-end rebalancing (no portfolio rebalance). Source vs target: US reserve/repo plumbing and spot EURUSD vs EURUSD 5m CFD; differs in session (US-afternoon entry), costs (1bp round trip), microstructure (CFD feed vs interbank). Tax dates falling on weekends are taken as the next Monday; April dates shifted by Emancipation Day observance are a known noise source recorded not hidden.

# Entry
5-minute bars, ET clock. Quarterly corporate tax dates only (15 Apr, 15 Jun, 15 Sep, 15 Dec; next Monday if the 15th is a weekend). At the 15:00 ET bar close: move = close minus 09:30 ET close. If move >= +1.5 x ATR(14), SHORT; if move <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 16:00 ET on the move since 09:30 ET; entry_mode 2 = threshold 1.0 x ATR(14) at 15:00 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 3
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
