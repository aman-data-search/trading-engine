<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-platts-moc-window-fade -->
<!-- family_id: mean-reversion-platts-moc-assessment-window-flow-b787d5c7 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 97d67e0669bd435fa74a9751d499c4c04556d7170e1e28a0836da65d77ddb0e7 -->
# Strategy name
Intraday Platts MOC Window Fade

# Source
S&P Global Platts Market-on-Close assessment methodology: Dubai/Oman and Singapore product assessments from firm bids/offers/trades in the 16:00-16:30 Singapore window (08:00-08:30 UTC). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, Platts MOC assessment-window flow fade. Physical cargo participants must show firm, tradable interest inside the half-hour Singapore MOC window because assessments settling large physical/derivative volumes are struck from it; hedging and assessment-related positioning concentrates one-sided pressure into the window close, and the window-driven component unwinds after 08:30 UTC when the assessment is done. Family boundary: not COMEX settlement window fade (physical assessment window in Singapore, not futures settlement); not Shanghai session flow fade (Platts assessment clock, not session flow); not EIA spike fade (daily assessment window, not inventory news). Source vs target: Dubai/Oman physical crude and Singapore products vs USOIL.cash (WTI) 5m CFD; transfer rests on crude-complex arbitrage linkage, weaker than the assessed grades; differs in grade, session, microstructure, costs (1bp round trip).

# Entry
5-minute bars, UTC clock. At the 08:30 UTC bar close only: move = close minus 07:30 UTC close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 09:00 UTC on the 07:30-08:30 UTC move; entry_mode 2 = move since 08:00 UTC only at 08:30 UTC entry.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 8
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
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
