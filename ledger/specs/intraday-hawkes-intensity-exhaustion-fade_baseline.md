<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-hawkes-intensity-exhaustion-fade -->
<!-- family_id: mean-reversion-self-exciting-burst-exhaustion-fa-ab21a755 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 67a23b230d43f4f30f9cd800d57cb0ef5a38f87d3594a7d9f21f0f6831e7b3d3 -->
# Strategy name
Intraday Hawkes Intensity Exhaustion Fade

# Source
Bacry & Muzy, "Hawkes model for price and trades high-frequency dynamics" (arXiv:1301.1135, free): market-order arrivals and price changes are self-exciting point processes with exponential decay kernels; the model includes an explicit price-change mean-reversion kernel alongside trade-arrival self-excitation. Also Xu & Zhou (2018) bivariate marked Hawkes for aggressive order arrivals. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument.
2. The intensity (clustering) condition carries the edge: a faster decay kernel or a stricter large-bar event definition should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, self-exciting burst exhaustion fade. Order flow arrives in self-exciting bursts: each aggressive trade raises the conditional intensity of further same-direction trades (meta-order splitting, stop cascades, market-maker repricing), so large bars cluster in time rather than arriving as a homogeneous Poisson process. The endogenous component of a burst is finite: when the decayed intensity of large same-sign bars is extreme and the cumulative move is already stretched, the marginal forced trader is done and the price-impact component relaxes back. Fading that state trades the exhaustion of the burst, not the size of the move alone. Family boundary: not consecutive-streak exhaustion fade (trigger is decayed intensity of large bars weighted by recency, not a run of same-sign closes); not climax range exhaustion fade (cluster of large bodies over 36 bars, not a single climax bar); not jump-share bipower fade (event intensity, not jump variation share); not extreme-move reversal (move alone is not the trigger; it must coincide with extreme intensity). Source vs target: high-frequency futures/equity order flow vs USDJPY 5m CFD; differs in timeframe (5m bar bodies proxy aggressive flow; no tick/order data), microstructure (dealer CFD vs exchange), costs (1bp round trip).

# Entry
5-minute bars, window 07:00-20:00 UTC. Move = close minus close 36 bars ago. Events: bars in the last 36 whose body (close-open) is at least 0.8 x ATR(14) in the direction of the move, weighted exp(-age/12). If |move| >= 2.0 x ATR(14) and intensity lambda >= 2.5, fade the move (SHORT after an up move, LONG after a down move). First trigger only, max 1 trade per day. Stage 4 iterations: entry_mode 1 = decay tau 6, lambda threshold 2.0; entry_mode 2 = event threshold 1.2 x ATR(14).

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 4
atr_window: 14
stretch_mult: 2.0
aux_mult: 2.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_utc: 420
entry_end_utc: 1200
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
