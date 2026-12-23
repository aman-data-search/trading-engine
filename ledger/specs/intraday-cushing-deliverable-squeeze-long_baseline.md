<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-cushing-deliverable-squeeze-long -->
<!-- family_id: momentum-cushing-deliverable-stock-squeeze-wti-s-9f113c31 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 516b3049e204bcca048dbdbb0ff48bf10ec961e570b63bb9cdd4d944706ac50f -->
# Strategy name
Intraday Cushing Deliverable Squeeze Long

# Source
Ares Trading Lab 'Cushing: the hub behind every WTI spread' (operational minimum ~20m bbl; low stocks steepen prompt spreads, shorts into expiry cannot be sure barrels are there; squeeze in spread then flat price); EIA weekly Cushing stocks. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The long entry below has positive mean net move at 59-bar horizon, net 1bp round trip, on at least one momentum-class instrument, home USOIL.cash.
2. Weaker threshold (entry_mode 1) or 13:00 ET entry (entry_mode 2) should not beat baseline if the named flow is real.

# Mechanism
Momentum, Cushing deliverable-stock squeeze. WTI settles by delivery at Cushing; when deliverable stocks approach operational minimum, prompt barrels are scarce, backwardation steepens and shorts must buy back or source physical. Proxy: prior session up >=1.5% (tightness repricing) + close above prior session high at 11:00 ET (breakout footprint of forced prompt buying). Family boundary: not SPR refill (government stockpiling bid); not refinery restart/hurricane/winter heating (demand/disruption); not commodity roll (index roll flow); not WTI expiry liquidation fade (opposite direction/mechanism). Source vs target: source NYMEX WTI physical delivery; target USOIL.cash CFD 5m. Differs: Cushing stocks/curve unobserved in OHLC, CFD has no delivery, 1bp costs. Weakness: breakout proxy may be generic momentum.

# Entry
5-minute bars, ET clock. At 11:00 ET bar close, LONG if prior session up >=1.5% (stretch_mult), close above prior session high (prior close approximated bars_per_day back from 15:55 ET bar). Maximum 1 trade per day, long only. Stage 4 iterations: entry_mode 1 weaker threshold, entry_mode 2 enter 13:00 ET.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above (RR 1.5), frozen at entry; time exit 59 bars; flatten 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped 0.99 x equity / price. Leverage 10. point_val 1.0.

# Parameters
mechanism: 23
atr_window: 14
stretch_mult: 0.015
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
