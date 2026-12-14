<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-rv-term-structure-spike-fade -->
<!-- family_id: mean-reversion-realized-volatility-term-structur-c49e19fd -->
<!-- spec_version: baseline -->
<!-- content_sha256: 0151fc58c53207071603ab6b58390d82c36ce399e1f95ffbeb2f5a1b87c2e1d4 -->
# Strategy name
Intraday RV Term Structure Spike Fade

# Source
Realized-volatility dynamics: volatility spikes decay (power-law decay of volatility/volume after intraday price shocks, Zawadowski, Andor & Kertesz 2006); rough-volatility / vol mean reversion (Gatheral, Jaisson & Rosenbaum 2018). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The vol-spike condition carries any edge: a stricter spike ratio (entry_mode 1) or shorter spike window (entry_mode 2) should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, realized-volatility term-structure spike fade. When one-hour realized volatility jumps to at least twice the prior seven-hour level, the market is in a transient high-volatility state: spreads widen, depth thins, and the directional move that produced the spike contains an overshoot component from trading in a thin book. Volatility mean-reverts quickly from spikes, liquidity returns, and that overshoot partially retraces; fading the spike direction trades the joint vol/price normalization. Family boundary: not climax range exhaustion (trigger is the ratio of short to long realized variance over 8 hours, not a single bar's range or wick); not jump-share bipower fade (no jump/diffusive decomposition; total RV term structure only); not spread-spike fade (no spread estimator; realized variance ratio); not extreme-move reversal (move alone is not the trigger; it must coincide with a vol term-structure inversion). Source instrument vs target: US equities intraday shocks / index RV vs EURUSD 5m CFD; differs in costs (1bp round trip, understated during vol spikes - recorded caveat), microstructure (dealer CFD), session (near-24h).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. Short RV = root mean squared log return of last 12 bars; long RV = same over the prior 84 bars. First bar with short/long RV ratio at least 2.0 and the 12-bar move at least +1.0 x ATR(14) SHORT; first such bar with the 12-bar move at most -1.0 x ATR(14) LONG. Crossing bar only, both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = ratio 2.5; entry_mode 2 = 6-bar short window.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 10
atr_window: 14
stretch_mult: 2.0
aux_mult: 1.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
leverage: 10.0
entry_start_utc: 420
entry_end_utc: 1200
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
