<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-imm-fx-expiry-flow-fade -->
<!-- family_id: mean-reversion-imm-fx-futures-expiry-hedging-flo-f6653854 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 9f2956cba1ab0a60b3339f7dc06bbad6f25ddce397ec6789a22745c9eb0d9615 -->
# Strategy name
Intraday IMM FX Expiry Flow Fade

# Source
CME IMM-dated FX futures (6E, 6J): quarterly delivery third Wednesday of Mar/Jun/Sep/Dec, last trading day the Monday before at 09:16 CT, physical delivery against spot (CME contract specifications). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations delaying or weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, IMM FX futures expiry hedging-flow fade. Into the quarterly IMM date, futures holders who do not want physical delivery must roll or close by the Monday 09:16 CT last-trading deadline, and dealers hedging the residual delivery exposure trade spot in the same direction; this is forced, price-insensitive flow concentrated in the London morning of expiry Monday. Once the deadline passes the flow stops, so a large expiry-morning spot move is partly flow pressure rather than information and retraces during the rest of the day. Family boundary: not index roll window flow fade (equity index futures roll, different contract and calendar); not FX option cut pinning fade (OTC option expiry hedging at the 10:00 NY cut, daily); not WTI/Brent expiry liquidation fades (energy futures delivery, different market); not options expiry pressure fade (equity options). Source vs target: CME 6E futures / OTC spot EURUSD vs EURUSD 5m CFD; differs in session (near-24h CFD vs CME Globex hours), costs (1 bp round trip), microstructure (CFD feed vs futures/spot order books). Monthly serial expiries also exist since 2017 but the quarterly IMM contract holds the concentrated open interest, so only quarterlies are traded.

# Entry
5-minute bars, UTC clock. Expiry Monday: the Monday two days before the third Wednesday of Mar/Jun/Sep/Dec. At 16:00 UTC (after the 09:16 CT last-trading deadline), measure the move from the 07:00 UTC bar close to the 16:00 UTC bar close. SHORT if the move is at least +1.5 x ATR(14); LONG if at most -1.5 x ATR(14). Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = entry delayed to 17:00 UTC (anchor still 07:00 UTC); entry_mode 2 = threshold weakened to 1.0 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 9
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
