<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-treasury-auction-concession-fade -->
<!-- family_id: mean-reversion-treasury-auction-concession-fade-53e622d4 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 39a364866eda5f35c114a751c5f110bf839e1602af37de20ee3060dc8274a0bb -->
# Strategy name
Intraday Treasury Auction Concession Fade

# Source
Lou, Yan & Zhang (2013), Anticipated and Repeated Shocks in Liquid Markets; Fleming, Liu & Nguyen (NY Fed) intraday auction price pressure. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, Treasury-auction concession fade. Dealers obliged to absorb scheduled Treasury supply cheapen prices (yields rise) into the 13:00 ET auction deadline to compensate for warehousing risk; once the supply is absorbed the concession reverses. The rates move spills into rate-sensitive FX/metals intraday. Family boundary: not COMEX settlement fade (Treasury supply calendar and dealer balance-sheet concession, not futures settlement squaring); not NFP spike fade (scheduled supply, not a data release). Auction days are proxied by Tue-Thu weekdays (most coupon auctions), which dilutes the effect with non-auction days. Source instrument vs target: on-the-run US Treasury notes vs USDJPY 5m CFD; differs in instrument (rates spillover, not the auctioned security), session (13:00 ET deadline), costs (1bp round trip), microstructure.

# Entry
5-minute bars, ET clock, Tuesday-Thursday only (auction-weekday proxy). At the 13:05 ET bar close, move = close minus 11:05 ET close; if move >= 1.5 x ATR(14) SHORT, if move <= -1.5 x ATR(14) LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 13:30 ET; entry_mode 2 = threshold 1.0 x ATR at 13:05 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 19
atr_window: 14
stretch_mult: 1.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 1.0
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
