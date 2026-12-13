<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-ou-half-life-zscore-fade -->
<!-- family_id: mean-reversion-speed-conditioned-equilibrium-dev-3edd2f86 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 1d91ae983512cf6ade4cef466f16b16af48a439731eae6f1bb8373516ea6d151 -->
# Strategy name
Intraday Ou Half Life Zscore Fade

# Source
Ornstein-Uhlenbeck process modelling of mean reversion; AR(1) half-life estimation as used in statistical arbitrage (Avellaneda & Lee style stat arb). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger is what carries any edge: Stage 4 iteration entries that weaken or delay the trigger should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, speed-conditioned equilibrium deviation fade. A deviation only reverts tradeably if the series is currently in a mean-reverting regime with a half-life short relative to the holding horizon; the AR(1)/OU fit estimates both the equilibrium mean and the reversion speed from the recent window, and the trade is taken only when the estimated half-life is between about 3 and 36 bars and price is at least 2 equilibrium standard deviations from the fitted mean. Family boundary: not Bollinger band fade (entry is gated on estimated reversion speed and the band is the OU equilibrium std, not a rolling sigma band); not Kalman fade (equilibrium and speed are regression estimates over a window, not a recursive latent state); not RSI2/TD9 exhaustion (no oscillator/count trigger). Source instrument vs target: daily equity pairs/spreads vs USDJPY 5m CFD single instrument; differs in timeframe (intraday, half-life in bars), costs (1bp round trip), microstructure (no cointegrating partner; regime condition substitutes for it).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. AR(1) regression of close changes on lagged close over the last 96 closes; require slope b between -0.21 and -0.019 (half-life about 3-36 bars); mu = -a/b; sigma_eq from residual std. First bar with z = (close-mu)/sigma_eq at least 2.0 SHORT; first bar with z at most -2.0 LONG (crossing bar only). Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = 48-bar estimation window; entry_mode 2 = z threshold 1.5.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 24
atr_window: 14
stretch_mult: 2.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
aux_mult: 1.5
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
