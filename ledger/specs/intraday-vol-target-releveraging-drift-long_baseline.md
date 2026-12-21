<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-vol-target-releveraging-drift-long -->
<!-- family_id: momentum-volatility-target-re-leveraging-flow-vo-3183cbf8 -->
<!-- spec_version: baseline -->
<!-- content_sha256: a48a4d83866abfb003169eddafe63bf12fccc768476131a3593f61f1997f4c18 -->
# Strategy name
Intraday Vol Target Releveraging Drift Long

# Source
Moreira & Muir (2017) volatility-managed portfolios; Harvey et al. (2018) volatility targeting across assets; documented procyclical flow of vol-target / risk-parity / vol-control funds (exposure = target vol / realised vol, recalculated daily, executed in equity index futures). Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 60-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with US100.cash the mechanism's home instrument.
2. The calm-volatility condition carries any edge: entry iterations loosening it or moving the entry later should not beat the baseline if the re-leveraging flow story is real.

# Mechanism
Momentum, volatility-target re-leveraging flow. Vol-target, risk-parity and vol-control books size equity exposure as target volatility divided by realised volatility and recalculate on a daily cycle. When realised volatility falls, the rule mechanically commands more equity exposure, and that buying is executed through the trading day in index futures regardless of price opinion; when volatility rises the same rule forces selling. The flow is therefore a predictable, price-insensitive buyer precisely in calm, rising tapes, and it persists for as long as realised vol keeps falling or stays low. Family boundary: not NR7 volatility-expansion momentum (that enters with a range expansion after a single narrow bar; this enters in sustained calm, the opposite volatility state, on a flow timetable); not leveraged-ETF close rebalancing (that flow is a fixed multiple of the day's return executed at the close; this is a vol-level-driven exposure change executed through the day); not month-end rebalancing (no calendar anchor; the trigger is the realised-vol level). Source vs target: source evidence is US equity index futures and vol-control indices; target is US100.cash CFD on 5-minute bars. What differs: session (CFD 23/5 vs futures RTH), costs (1 bp round trip assumed), microstructure (CFD quote vs CME order book; the flow itself trades the futures, the CFD tracks it).

# Entry
5-minute bars, ET clock. At the 10:30 ET bar only, LONG at the close if both hold: (a) calm realised vol — ATR(14) / ATR(390) below 0.8, i.e. current 5-minute true range is at least 20% below its trailing ~1.5-day mean; (b) uptrend — close above the close 78 bars earlier. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = calm threshold loosened to 0.9; entry_mode 2 = entry moved to the 13:00 ET bar, same conditions.

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.5 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 60 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
atr_window: 14
stretch_mult: 0.8
aux_mult: 390.0
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 60
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 630
entry_end_et: 635
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
