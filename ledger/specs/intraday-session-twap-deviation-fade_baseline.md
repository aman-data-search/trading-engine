<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-session-twap-deviation-fade -->
<!-- family_id: mean-reversion-session-benchmark-anchor-deviatio-24c53ba0 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 192d3baaef59dde7b9f15fb5813037a872f1618203b8d84367c0bcf8653d25ce -->
# Strategy name
Intraday Session TWAP Deviation Fade

# Source
Berkowitz, Logue & Noser (1988), The Total Cost of Transactions on the NYSE, Journal of Finance — VWAP as institutional execution benchmark; mechanism only, entry/exit/sizing are Aman's own. No volume in our data, so session TWAP (mean typical price) is the declared proxy anchor.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (not a generic stretch) is what carries any edge: the Stage 4 iteration entries that weaken the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, session benchmark-anchor deviation fade. Institutions are graded against the session average price, creating two-sided flow that buys below and sells above the anchor; a stretch of 2x ATR(14) from the session TWAP is therefore partly temporary price pressure, not information, and reverts toward the anchor. Family boundary: not Bollinger fade (anchor is the cumulative session mean, not a rolling 20-bar band; no sigma band); not VWAP pullback momentum (that entered with trend on a pullback to VWAP, short-only; this fades a stretch away from the anchor, long and short); not prior-day bounce or round-number fade (no calendar/round level). Source instrument vs target: NYSE equities VWAP vs EURUSD 5m CFD session TWAP; differs in volume weighting (absent here, typical-price mean instead), session (23/5 CFD, UTC day anchor vs cash session), costs (1bp round trip), microstructure (FX dealer flow vs equity execution desks).

# Entry
5-minute bars, UTC clock. Anchor = mean typical price (H+L+C)/3 of today's bars so far (bars_today = minute//5+1 slice), at least 49 bars today. LONG when (close-anchor)/ATR(14) <= -2.0; SHORT when >= +2.0. Both directions, max 1 trade per UTC day. Stage 4 iterations: entry_mode 1 = same stretch plus a reversal bar (close moving back toward anchor vs prior close); entry_mode 2 = rolling 96-bar TWAP anchor instead of session anchor.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x risk toward/past the anchor, frozen at entry; time exit 24 bars; flatten at first bar of a new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
atr_window: 14
stretch_mult: 2.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 0.25
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01
time_exit cutoff: time_exit_bars bars after entry

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
