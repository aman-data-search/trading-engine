<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-tse-close-hedging-fade -->
<!-- family_id: mean-reversion-tse-close-hedging-fade-into-the-t-9b57bf0b -->
<!-- spec_version: baseline -->
<!-- content_sha256: 72f73c5231397d4bdf6eb8e81af1b3e6a4076518d8f748b055310b7074a994f3 -->
# Strategy name
Intraday TSE Close Hedging Fade

# Source
Japan Exchange Group / TSE trading hours: cash equities closed 15:00 JST until 4 Nov 2024, extended to 15:30 JST with a closing auction from 5 Nov 2024 (arrowhead 4.0); mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, TSE close hedging fade. Into the Tokyo cash close, foreign-investor equity flow is FX-hedged by custodian and dealer desks (yen sold against foreign buying of Japanese equities, bought against selling), and domestic institutions benchmarked to the close concentrate orders in the final hour; that mechanical hedge flow pushes USDJPY in thin late-Tokyo liquidity beyond its information content, and once the close print is set the hedging stops and the pressure component partially unwinds into the London morning. Family boundary: not closing-auction pressure fade (FX hedge flow from a Tokyo equity close into USDJPY, not US equity closing-auction flow into gold); not Tokyo nakane fix fade (afternoon equity-close hedging, not the 09:55 JST bank fixing); not gotobi importer-flow fade (daily equity close, not settlement-day importer flow). Source vs target: TSE cash equities / Nikkei close flow vs USDJPY 5m CFD; transfer rests on custodian FX hedging of equity flow; differs in market, session, costs (1bp round trip), microstructure (CFD feed); Japanese holidays traded as weekdays - recorded noise; close time encoded 15:00 JST before 5 Nov 2024 and 15:30 JST from then.

# Entry
5-minute bars, UTC clock, weekdays. At the TSE close bar (06:00 UTC before 5 Nov 2024, 06:30 UTC from then): move = close minus the close 12 bars earlier. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 30 minutes after the close on the move since 18 bars earlier; entry_mode 2 = threshold 0.5 x ATR(14) at the close.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 10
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
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
