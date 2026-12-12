<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-rollover-illiquidity-spike-fade -->
<!-- family_id: mean-reversion-illiquidity-price-pressure-fade-a-7e73a3de -->
<!-- spec_version: baseline -->
<!-- content_sha256: a9c18ccaa9e376e7a89357240edf7a1882f0c43980ac2f789d93d7fc2cb187c7 -->
# Strategy name
Intraday Rollover Illiquidity Spike Fade

# Source
Documented FX microstructure: 17:00 ET value-date rollover is the thinnest hour of the FX day — liquidity providers pull quotes, CME FX futures pause 17:00-18:00 ET, spreads widen an order of magnitude (tick studies Oct 2026: EURUSD median spread 0.2 to 4.6 pips, USDJPY 0.3 to 7.3 pips). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (the rollover window) is what carries any edge: Stage 4 iteration entries that move/weaken the window should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, illiquidity price-pressure fade. Around the 17:00 ET rollover the book is thin, so small orders move price disproportionately; a spike through the rollover is mostly temporary liquidity pressure, not information, and reverts as Tokyo liquidity returns. Family boundary: not London-fix fade (no benchmark hedging flow; the driver is absence of liquidity, not mandated flow); not end-of-day reversal (anchor is the rollover clock, not the US cash close or rest-of-day move); not extreme-move reversal (trigger is clock-specific). Caveat recorded: real spreads at rollover are far wider than the 1bp cost assumption, so a pass here needs a cost reality check before any holdout. Source instrument vs target: spot FX rollover vs USDJPY 5m CFD; differs in costs (above), microstructure (broker feed during the pause), session (CFD pause 23:00 UTC).

# Entry
5-minute bars, America/New_York clock. Spike = close at 17:15 ET minus close at 16:55 ET. If spike >= 1.5 x ATR(14), SHORT; if spike <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 17:30 ET on the 16:55-17:30 move; entry_mode 2 = threshold 0.75 x stretch at 17:15.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x risk (RR 1.0), frozen at entry; time exit 8 bars; flatten at 17:55 ET. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 8
atr_window: 14
stretch_mult: 1.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 8
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 0.75
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h session (ET rollover window, UTC day), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
