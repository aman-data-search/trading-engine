<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-euribor-fixing-hedging-fade -->
<!-- family_id: mean-reversion-euribor-fixing-hedging-fade-the-1-9be2326a -->
<!-- spec_version: baseline -->
<!-- content_sha256: c2030b588575f1c8c665b0b50bba8975e16afb3468c41abf73bac4d0071b5481 -->
# Strategy name
Intraday Euribor Fixing Hedging Fade

# Source
EMMI Euribor methodology/FAQ: rates published every TARGET2 day at or shortly after 11:00 CET for 1w/1m/3m/6m/12m tenors, referencing swaps, FRAs, futures and loans; mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, Euribor fixing hedging fade. The 11:00 CET Euribor print fixes the floating leg of euro swaps, FRAs and Euribor futures resetting that day; dealers who must hedge the fixing exposure (and panel/treasury desks squaring money-market books against the print) concentrate price-insensitive euro rates and FX-hedge flow into the hour around the fixing, and once the rate is published that flow stops, so the fixing-driven component of the late-morning EURUSD move partially unwinds. Family boundary: not ECB reference concertation fade (money-market rates fixing with derivatives-reset hedging at 11:00 CET, not the 14:10 CET FX reference rate); not London WMR fix fade (euro rates benchmark, not an FX spot fixing); not CLS settlement fade (benchmark publication, not settlement funding). Source vs target: euro money-market/swap fixing flow vs EURUSD 5m CFD; transfer rests on dealer FX hedging of euro rates exposure; differs in market (rates vs spot FX), session, costs (1bp round trip), microstructure (CFD feed vs interbank); TARGET holidays traded as weekdays - recorded noise.

# Entry
5-minute bars, CET clock, weekdays. At the 11:15 CET bar close only: move = close minus 10:15 CET close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 11:45 CET on the move since 10:15 CET; entry_mode 2 = threshold 0.5 x ATR(14) at 11:15 CET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 6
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
