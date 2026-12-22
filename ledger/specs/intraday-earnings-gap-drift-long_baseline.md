<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-earnings-gap-drift-long -->
<!-- family_id: momentum-slow-diffusion-of-overnight-earnings-ne-ad68577e -->
<!-- spec_version: baseline -->
<!-- content_sha256: 2d7cba8c15b199cc2253e7cc5222f6cc2ba6e8e4e9b71a3a175d626ca0ab5749 -->
# Strategy name
Intraday Earnings Gap Drift Long

# Source
Ball & Brown (1968) and Bernard & Thomas (1989, 1990) post-earnings-announcement drift (PEAD): prices keep drifting in the direction of an earnings surprise because investors under-react to its implications for future earnings. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 66-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with US100.cash the mechanism's home instrument.
2. The large positive 24-hour repricing carries any edge: a weaker threshold (entry_mode 1) or a single fixed entry bar (entry_mode 2) should not beat the baseline if slow diffusion of overnight news is what continues the move.

# Mechanism
Momentum, slow diffusion of overnight earnings/news surprises (PEAD). Mega-cap earnings and guidance are released outside regular hours; the index gaps at the open, but the first repricing systematically undershoots because holders anchor on the pre-announcement picture and update slowly, and because index/ETF and options-hedging flows tied to the new price level build through the session. A large positive 24-hour move that is still holding above the morning level by 10:00-11:00 ET is the observable footprint of a positive surprise being absorbed, not rejected; the unfinished adjustment should continue into the close. Family boundary: not abnormal-day continuation (that enters intraday on a running daily-return threshold in crypto, both directions; this requires the overnight repricing to survive the first half hour of the cash session and holds only to the close); not overnight drift conditional (no unconditional overnight-return sign rule; a large magnitude threshold plus morning acceptance); not ORB-30 (no opening-range break; the trigger is the 24-hour repricing magnitude). Source vs target: source is US single-stock earnings events; target is US100.cash CFD on 5-minute bars, where mega-cap earnings dominate index moves. What differs: session (CFD 23/5 vs RTH), costs (1 bp round trip), microstructure (no earnings calendar or surprise data in OHLC — the 24-hour move is a proxy that also captures macro news days, which is the main weakness).

# Entry
5-minute bars, ET clock, 10:00-11:00 ET. LONG at the first bar close where close / close one trading day ago (bars_per_day bars back) - 1 >= 0.01 and close is above the close 6 bars back (above the ~09:30 ET level, morning acceptance). Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = weaker repricing, threshold 0.005; entry_mode 2 = enter only on the 10:00 ET bar if the condition holds there.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 66 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
atr_window: 14
stretch_mult: 0.01
aux_mult: 0.0
sl_mult: 2.0
tp_mult: 3.0
time_exit_bars: 66
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 600
entry_end_et: 660
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
