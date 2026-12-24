<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-wti-settlement-hedging-demand-continuation-long -->
<!-- family_id: momentum-forced-structural-flow-wti-futures-sett-0eff2923 -->
<!-- spec_version: baseline -->
<!-- content_sha256: d3260e62b53211f3ba0e70c68273e6c0a6eee4c834ec862ffd4ac671b62fcfb6 -->
# Strategy name
Intraday WTI Settlement Hedging Demand Continuation Long

# Source
CME NYMEX WTI daily settlement procedure (front month VWAP 14:28-14:30 ET) and Baltussen, Da, Lammers & Martens (2021, Journal of Financial Economics) hedging-demand intraday momentum. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The long entry below has positive expectancy net of 1 bp round-trip costs on USOIL.cash in sandbox and validation.
2. The settlement clock carries any edge: entries away from the 14:30 ET print should not beat the baseline if settlement hedging flow is real.

# Mechanism
Momentum, forced/structural flow. WTI futures settle daily to the 14:28-14:30 ET VWAP; Trade-at-Settlement users and short-gamma/leveraged-ETF hedgers must transact into that print, and hedging demand trades in the direction of the day's move (Baltussen et al. 2021: rest-of-day return predicts last-30-minutes return across 60+ futures, reversing afterwards). Signature: timing clock 14:28-14:30 ET is observed (CME rule); directional continuation into the print is inferred from hedging-demand evidence. Generic null: a 14:00 long after an up day is generic intraday momentum; the signature adds entry only in the final 30 minutes before a mandated settlement print, exit at the print rather than the close, and a rest-of-day predictor measured from the prior day's 14:00. Family boundary: not COMEX settlement fade (gold 13:30 squaring unwind, both directions; this is oil 14:30 hedging continuation, long only); not gamma-squeeze impulse (no impulse bar, settlement clock); not leveraged-ETF close rebalance fade (exit at settlement, not equity close, and continuation not fade). Source vs target: NYMEX CL futures vs USOIL.cash CFD; differs in session, costs (1 bp round trip), microstructure (CFD spot feed vs futures settlement VWAP, TAS flow unobserved).

# Entry
5-minute bars, ET clock, weekdays. At the 14:00 ET bar close, rest-of-day return = close / close one trading day earlier at 14:00 ET - 1; if return > 0.30% LONG at that close. Max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 13:30 ET same trigger; entry_mode 2 = threshold 0.00% at 14:00 ET.

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.5 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit at 14:30 ET (6 bars); flatten new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10. point_val 1.0.

# Parameters
mechanism: 26
atr_window: 14
stretch_mult: 0.003
aux_mult: 0.0
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 6
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 840
entry_end_et: 840
time_exit_et: 870
leverage: 10.0
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: USOIL.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target recorded in Mechanism.

# Timeframes
5-minute bars, ET session, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
