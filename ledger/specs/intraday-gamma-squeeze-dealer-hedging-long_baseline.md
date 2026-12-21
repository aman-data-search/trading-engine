<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-gamma-squeeze-dealer-hedging-long -->
<!-- family_id: momentum-short-gamma-dealer-hedging-chase-when-c-fed3357e -->
<!-- spec_version: baseline -->
<!-- content_sha256: 8a092791da5b0255fe35fba8e69bd082515d8a9f0614404df22139be14914f82 -->
# Strategy name
Intraday Gamma Squeeze Dealer Hedging Long

# Source
Options dealer delta-hedging mechanics (SqueezeMetrics gamma exposure white paper; SEC staff report on GameStop, Oct 2021, gamma squeeze definition): dealers who have sold calls are short gamma and must buy the underlying as price rises, in size proportional to gamma. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with US100.cash the mechanism's home instrument.
2. The acceptance bar carries any edge: entering on the impulse bar itself, or on weaker impulses, should not beat the baseline if forced hedge buying is what continues the move.

# Mechanism
Momentum, short-gamma dealer hedging chase. When customers buy short-dated calls aggressively, dealers who sold them are short delta and short gamma: they buy underlying to hedge, and every uptick raises the calls' delta so the hedge must grow — forced, price-insensitive buying in the direction of the move, fastest near concentrated strikes and near expiry. An impulse bar that closes near its high is the observable footprint of that call-buying/hedging burst; if the next bar accepts above the impulse midpoint instead of rejecting it, the hedge chase is still on and should continue while delta keeps climbing. Family boundary: not range-expansion bar continuation (that pattern enters on the expansion bar itself as a statistical pattern; this requires the acceptance bar as evidence the forced flow, not a one-bar repricing, is driving price); not stop-loss cascade breakdown mirrored (no level break and no trapped-stop trigger; the forced buyer is the dealer hedging short calls, not shorts covering); not options-expiry pressure fade (no expiry calendar; the trigger is the intraday impulse-acceptance sequence). Source vs target: source evidence is US single-stock and index options; target is US100.cash CFD on 5-minute bars. What differs: session (CFD 23/5 vs options RTH), costs (1 bp round trip), microstructure (no observable call flow or open interest in OHLC data — the impulse bar is a proxy, which is the main weakness).

# Entry
5-minute bars, ET clock, 10:00-14:30 ET. Impulse bar: range above 2.0 x ATR(14) measured before it, close in the top 20% of its range, close above the prior bar's high. Acceptance bar (next bar): close at or above the impulse midpoint and above the impulse open — LONG at the acceptance close. Maximum 2 trades per day. Stage 4 iterations: entry_mode 1 = weaker impulse, range above 1.5 x ATR(14); entry_mode 2 = enter on the impulse bar itself, no acceptance.

# Exits
Stop loss 1.0 x ATR(14) below entry close; take profit 1.5 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 24 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
atr_window: 14
stretch_mult: 2.0
aux_mult: 0.8
sl_mult: 1.0
tp_mult: 1.5
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
entry_start_et: 600
entry_end_et: 870
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
