<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-japanese-holiday-illiquidity-fade -->
<!-- family_id: mean-reversion-holiday-illiquidity-price-pressur-2e9c65ae -->
<!-- spec_version: baseline -->
<!-- content_sha256: 9b41280fd43fe630b053527e314fc1989ccacdb829e00bcdd02e8819e4bdf5d0 -->
# Strategy name
Intraday Japanese Holiday Illiquidity Fade

# Source
Documented FX holiday-liquidity microstructure: on Japanese national holidays (Golden Week cluster especially) Tokyo banks and institutions are closed, yen-pair liquidity thins, spreads widen several-fold and modest orders move price disproportionately with weak follow-through. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument.
2. The Japanese-holiday calendar condition carries any edge: a smaller move threshold or a later entry should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, holiday illiquidity price-pressure fade. When Tokyo is closed for a national holiday, the Asian session in USDJPY runs on a thin book with the main yen liquidity providers absent; a large Tokyo-session move that day is disproportionately temporary price pressure from whoever happened to trade, not information, and it reverts as London liquidity returns and the full book re-forms. Fading the Tokyo-session move at the London open trades that normalisation. Family boundary: not rollover illiquidity spike fade (dated national-holiday absence of a whole centre, Tokyo session, not the daily 17:00 ET value-date thin hour); not gotobi importer flow fade (no settlement demand or fixing; the driver is absence of liquidity, opposite flow sign logic); not Asian equilibrium anchor fade (holiday calendar gate, fade of the session move itself, not deviation from a balance midpoint on normal days). Source vs target: spot USDJPY interbank vs USDJPY 5m CFD; differs in costs (1bp round trip assumed; real holiday spreads are wider - recorded caveat), microstructure (dealer CFD). Calendar approximation recorded: fixed-date holidays plus Happy Monday rules and approximate equinox dates; substitute-holiday shifts are approximated, not exact.

# Entry
5-minute bars, UTC clock. Japanese national holidays only (approximate calendar in the kernel). At the 07:00 UTC bar close: move = close minus 00:00 UTC close. If move >= +1.5 x ATR(14), SHORT; if move <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 1.0 x ATR(14); entry_mode 2 = enter 08:00 UTC.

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
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
