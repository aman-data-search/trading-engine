<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-sovereign-gold-bid-reclaim-long -->
<!-- family_id: momentum-sovereign-reserve-accumulation-dip-abso-4b4c8860 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 6695e94d0e78527c19697d88f19b83f9d62d1f202d3bbb436f661a81dd898327 -->
# Strategy name
Intraday Sovereign Gold Bid Reclaim Long

# Source
World Gold Council central-bank demand reporting and reserve-manager accumulation mechanics: official-sector buying is large, persistent, price-insensitive in mandate but executed opportunistically into weakness through the London OTC market. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 48-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The down-day plus London-morning reclaim sequence carries any edge: a weaker down-day threshold (entry_mode 1) or a US-open entry (entry_mode 2) should not beat the baseline if reserve-manager dip accumulation is what absorbs the selling.

# Mechanism
Momentum, sovereign reserve-accumulation dip absorption. Central banks and sovereign reserve managers accumulate gold toward target reserve shares with multi-year mandates; execution is delegated to London bullion banks and worked opportunistically — heavier into price weakness, largely indifferent to intraday noise. After a down day in gold, a London-morning reclaim (price turning back up through the early session) is the observable footprint of that structural bid absorbing supply; leveraged shorts who pressed the down move cover into the reclaim, and the official bid remains underneath through the London/New York overlap. Family boundary: not LBMA auction flow fade (no auction clock and no fade; the trigger is the post-down-day reclaim); not Shanghai session flow fade (London accumulation window, long continuation, not fading Asian flow); not prior-day level bounce (enters only after upward reclaim momentum, not fading into support). Source vs target: source is London OTC spot gold and official-sector flow; target XAUUSD CFD 5-minute bars. What differs: session (CFD 23/5; London morning approximated on the ET clock, ignoring the 2-3 week DST mismatch windows), costs (1 bp round trip), microstructure (no official-flow data in OHLC — down-day-plus-reclaim is a proxy that also captures generic dip-buying, which is the main weakness; official buying was far smaller before 2022, so the sandbox may not contain the mechanism at strength).

# Entry
5-minute bars, ET clock. At the 05:00 ET bar close (London morning): if the 24-hour return (close vs close bars_per_day bars back) is at most -0.3% and the last-hour return (close vs close 12 bars back) is at least +0.1%, LONG. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = weaker down day, threshold -0.15%; entry_mode 2 = enter 08:30 ET with the same conditions.

# Exits
Stop loss 1.5 x ATR(14) below entry close; take profit 2.25 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 48 bars; flatten at 12:00 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 0.003
aux_mult: 0.001
sl_mult: 1.5
tp_mult: 2.25
time_exit_bars: 48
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
