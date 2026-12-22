<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-festival-season-gold-demand-long -->
<!-- family_id: momentum-festival-season-physical-gold-demand-in-9493d045 -->
<!-- spec_version: baseline -->
<!-- content_sha256: d5a4f290456cb82f9d106627fb4c06476a4dd8b1a3c97a45cee16d3de9d460bf -->
# Strategy name
Intraday Festival Season Gold Demand Long

# Source
World Gold Council India gold market updates and Gold Demand Trends: India demand peaks in the October-December festive and wedding quarter (Dhanteras, Diwali, winter wedding season), weddings generate about half of India's annual gold demand, and jewellers restock ahead of the season. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 84-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The festival window plus London-morning strength carries any edge: an unconditional entry in the window (entry_mode 1) or a US-open 08:30 ET entry (entry_mode 2) should not beat the baseline if seasonal physical demand is the bid being ridden.

# Mechanism
Momentum, festival-season physical gold demand. India's gold demand is strongly seasonal: Dhanteras and Diwali in October-November and the winter wedding season concentrate jewellery buying, and jewellers and importers restock physical metal ahead of and through the season, lifting imports and narrowing domestic discounts. That restocking bid is calendar-scheduled and comparatively price-insensitive — wedding dates do not move because gold rose 0.3% in the morning. On festival-season days when the London morning already turns up, part of the bid is physical restocking working through the London OTC market, and it should persist through the London/New York overlap rather than reverse. Family boundary: not sovereign reserve-accumulation reclaim (official-sector dip buying after a down day; this is jewellery restocking in a fixed season with morning strength, no down-day condition); not LBMA auction flow fade (no auction clock, no fade); not MCX close squaring fade (London morning long continuation, not fading the Indian close); not Shanghai session flow fade (Indian festival calendar, not Chinese session flow). Source vs target: source is Indian physical demand and London OTC spot gold; target XAUUSD CFD 5-minute bars. What differs: session (CFD 23/5; 05:00 ET approximates the London morning, ignoring DST mismatch weeks), costs (1 bp round trip), microstructure (no import or premium data in OHLC — the October-November window plus morning strength is a proxy that also captures generic autumn gold momentum; Diwali's exact date moves within the window, and the documented demand effect is quarterly, so the intraday slice may be too small).

# Entry
5-minute bars, ET clock. In the festival window 1 October to 30 November inclusive, at the 05:00 ET bar close: if the last-hour return (close vs close 12 bars back) is at least +0.1%, LONG. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = unconditional long at 05:00 ET in the window; entry_mode 2 = enter 08:30 ET with the same last-hour condition.

# Exits
Stop loss 1.5 x ATR(14) below entry close; take profit 2.25 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 84 bars; flatten at 12:00 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 7
atr_window: 14
stretch_mult: 0.001
aux_mult: 0.0
sl_mult: 1.5
tp_mult: 2.25
time_exit_bars: 84
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 300
entry_end_et: 300
leverage: 10.0
time_exit_et: 720
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
