<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-spr-refill-bid-long -->
<!-- family_id: momentum-strategic-petroleum-reserve-refill-bid-057151ae -->
<!-- spec_version: baseline -->
<!-- content_sha256: 239f72ad02b56f964a099e01a9a205029d4456b83ded0c1e3dadadb2cc0139de -->
# Strategy name
Intraday SPR Refill Bid Long

# Source
US Department of Energy SPR refill programme (energy.gov): >56m barrels purchased avg ~$76/bbl, refill at a good price; Standard Chartered strategic-stockpiling floor thesis via OilPrice. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The long entry below has positive mean net move at 59-bar horizon, net 1bp round trip, on at least one momentum-class instrument, home USOIL.cash.
2. Weaker threshold (entry_mode 1) or 13:00 ET entry (entry_mode 2) should not beat baseline if the named flow is real.

# Mechanism
Momentum, strategic petroleum reserve refill bid. A price-insensitive government stockpiler buys crude weakness to refill the SPR, putting a floor under price; when price reclaims the prior close after a multi-session decline, that floor bid is absorbing supply and shorts cover into the reclaim. Family boundary: not winter-heating/hurricane/refinery-restart (demand/disruption, not government stockpiling); not commodity-roll (index roll flow). Source vs target: source US physical crude purchases; target USOIL.cash CFD 5m. Differs: RFP/delivery episodic vs daily proxy, CFD 23/5, 1bp costs, no purchase disclosure in OHLC — main weakness, proxy captures generic dip-buying.

# Entry
5-minute bars, ET clock. At 11:00 ET bar close, LONG if mechanism condition holds (see Parameters stretch_mult; prior close approximated bars_per_day back from 15:55 ET bar). Maximum 1 trade per day, long only. Stage 4 iterations: entry_mode 1 weaker threshold, entry_mode 2 enter 13:00 ET.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above (RR 1.5), frozen at entry; time exit 59 bars; flatten 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped 0.99 x equity / price. Leverage 10. point_val 1.0.

# Parameters
mechanism: 16
atr_window: 14
stretch_mult: 0.02
aux_mult: 0.0
sl_mult: 2.0
tp_mult: 3.0
time_exit_bars: 59
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 660
entry_end_et: 660
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01
time_exit_et cutoff named for intake: 955

# Instruments
Spec instrument: USOIL.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target in Mechanism.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
