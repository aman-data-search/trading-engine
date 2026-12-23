<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-teapot-quota-expiry-buying-long -->
<!-- family_id: momentum-teapot-quota-expiry-buying-independent-61808cbe -->
<!-- spec_version: baseline -->
<!-- content_sha256: a9b23dc691e704c4330196f74d1a12c510a9fdf1b0bb67adbe246204337a9ff6 -->
# Strategy name
Intraday Teapot Quota Expiry Buying Long

# Source
AInvest/Reuters Dec 2026: Chinese independent (teapot) refiners operate on annual use-it-or-lose-it crude import quotas; unused volume does not roll over and future allocations depend on past use, lifting Nov-Dec runs/imports ~1m bpd (Vortexa). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The long entry below has positive mean net move at 59-bar horizon, net 1bp round trip, on at least one momentum-class instrument, home USOIL.cash.
2. Weaker threshold (entry_mode 1) or 13:00 ET entry (entry_mode 2) should not beat baseline if the named flow is real.

# Mechanism
Momentum, teapot quota-expiry buying. Independent Chinese refiners must use annual crude import quotas before year-end expiry or lose them (and future allocation), creating price-insensitive Nov-Dec crude buying. Proxy: month Nov-Dec + prior session up >=0.5% (quota buying footprint) + close above prior close at 11:00 ET. Family boundary: not SPR refill (US government stockpiling); not refinery restart (US refinery demand returning); not winter heating (seasonal demand). Source vs target: source Chinese physical crude imports (mostly sanctioned grades); target USOIL.cash CFD 5m. Differs: quota use unobserved in OHLC, teapots buy discounted non-WTI grades so WTI transmission is indirect, CFD 23/5, 1bp costs. Weakness: only Nov-Dec, thin sample by design.

# Entry
5-minute bars, ET clock. At 11:00 ET bar close, LONG if month Nov-Dec, prior session up >=0.5% (stretch_mult), close above prior session close (prior close approximated bars_per_day back from 15:55 ET bar). Maximum 1 trade per day, long only. Stage 4 iterations: entry_mode 1 weaker threshold, entry_mode 2 enter 13:00 ET.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above (RR 1.5), frozen at entry; time exit 59 bars; flatten 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped 0.99 x equity / price. Leverage 10. point_val 1.0.

# Parameters
mechanism: 25
atr_window: 14
stretch_mult: 0.005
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
