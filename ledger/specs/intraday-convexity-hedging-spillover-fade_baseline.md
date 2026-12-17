<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-convexity-hedging-spillover-fade -->
<!-- family_id: mean-reversion-mortgage-convexity-hedging-amplif-f4da8133 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 1a1df3d58736fb1d5c10e01022e9e0739581ea0d970fd5dc8a886939b4985488 -->
# Strategy name
Intraday Convexity Hedging Spillover Fade

# Source
Negative convexity of mortgage-backed securities: when yields rise, prepayments slow, MBS duration extends, and holders managing to a duration target must sell Treasuries / pay fixed in swaps, amplifying the yield move; the reverse in a rally. Documented in e.g. "Mortgage Risk and the Yield Curve" (AEA 2015, free) and practitioner literature on convexity hedging amplification (1994/2003 episodes). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument (gold as the liquid yield-move proxy).
2. The directional-efficiency (persistent drift) condition carries the edge: removing it, or entering later at 15:30 ET, should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, mortgage convexity hedging amplification fade. A large intraday yield move changes MBS duration mechanically: holders who target a duration must trade with the move (sell duration into a sell-off, buy into a rally), so part of the observed move is forced hedging flow rather than information, and it overshoots. Gold, as the liquid intraday proxy for real yields, inherits that overshoot: a large, persistent (high directional-efficiency, not two-way noise) US-morning move in gold contains a convexity-hedging amplification component that relaxes once the day's hedging is executed by early afternoon. Fading it at 13:30 ET trades the unwind. Family boundary: not treasury auction concession fade (convexity hedging flow, not auction supply concession); not vol-target deleveraging overshoot fade (MBS duration mechanics, not volatility targeting); not momentum divergence exhaustion fade (no oscillator; the efficiency condition identifies persistent hedging drift); not extreme-move reversal (move alone is not the trigger; it must be persistent and timed to the hedging window). Source vs target: US Treasury/MBS market hedging flow vs XAUUSD 5m CFD as yield proxy; differs in instrument (gold, not rates), microstructure (dealer CFD), costs (1bp round trip), and the spillover link is a hypothesis tested in the sandbox.

# Entry
5-minute bars, ET clock derived from UTC with US DST rules. At the 13:30 ET bar close only: move = close minus 09:30 ET close; efficiency = |move| divided by the sum of absolute 5-minute close changes since 09:30 ET. If move >= +1.5 x ATR(14) and efficiency >= 0.5, SHORT; if move <= -1.5 x ATR(14) and efficiency >= 0.5, LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 15:30 ET (move/efficiency since 09:30 ET); entry_mode 2 = no efficiency condition at 13:30 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 5
atr_window: 14
stretch_mult: 1.5
aux_mult: 0.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_utc: 0
entry_end_utc: 1439
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
