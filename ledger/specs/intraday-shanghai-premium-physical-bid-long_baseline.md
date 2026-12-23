<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-shanghai-premium-physical-bid-long -->
<!-- family_id: momentum-shanghai-premium-physical-bid-chinese-w-5e504d31 -->
<!-- spec_version: baseline -->
<!-- content_sha256: d8c9c40a1bf84c50956060b8e986424859d310c02ff2b2643215cea1fd211cd2 -->
# Strategy name
Intraday Shanghai Premium Physical Bid Long

# Source
World Gold Council via FXStreet/BullionTree Dec 2026: SGE withdrawals 144t Nov 2026 (+71% y/y, 5-year seasonal high) as price fell; Shanghai premium = onshore physical demand/import-quota tightness signal, positive premium incentivises bank imports. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The long entry below has positive mean net move at 59-bar horizon, net 1bp round trip, on at least one momentum-class instrument, home XAUUSD.
2. Weaker threshold (entry_mode 1) or 13:00 ET entry (entry_mode 2) should not beat baseline if the named flow is real.

# Mechanism
Momentum, Shanghai-premium physical bid. Chinese wholesale/bar-and-coin buyers are price-insensitive dip buyers: weakness lifts SGE withdrawals and the onshore premium, pulling imports and supporting world price. Proxy: prior 5 sessions down >=1% (dip attracting physical) + close back above prior close at 11:00 ET (bid absorbing supply, with-move entry). Family boundary: not festival-season demand (calendar jewellery demand); not sovereign gold bid (central-bank reserve buying); not gold-ETF creation (Western fund flow); not gold lease squeeze (lease/backwardation tightness). Source vs target: source SGE physical gold; target XAUUSD CFD 5m. Differs: premium/withdrawals unobserved in OHLC, Asian session already closed by 11:00 ET entry so footprint must persist, CFD 23/5, 1bp costs. Weakness: proxy captures generic dip-reclaim.

# Entry
5-minute bars, ET clock. At 11:00 ET bar close, LONG if prior 5 sessions net down >=1% (stretch_mult), close above prior session close (prior close approximated bars_per_day back from 15:55 ET bar). Maximum 1 trade per day, long only. Stage 4 iterations: entry_mode 1 weaker threshold, entry_mode 2 enter 13:00 ET.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above (RR 1.5), frozen at entry; time exit 59 bars; flatten 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped 0.99 x equity / price. Leverage 10. point_val 1.0.

# Parameters
mechanism: 22
atr_window: 14
stretch_mult: 0.01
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
Spec instrument: XAUUSD. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target in Mechanism.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
