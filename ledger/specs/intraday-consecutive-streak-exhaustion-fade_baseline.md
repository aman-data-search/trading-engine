<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-consecutive-streak-exhaustion-fade -->
<!-- family_id: mean-reversion-streak-exhaustion-fade-six-consec-65b6f578 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 79d64b852ac89fb9513c5b4b8add91a4c7b862adddb0f9c16d8355a0e88894a4 -->
# Strategy name
Intraday Consecutive Streak Exhaustion Fade

# Source
Short-term reversal / overreaction literature (Jegadeesh 1990; Lehmann 1990) and streak-belief research (Barberis-Shleifer-Vishny 1998; Rabin 2002): after a run of same-sign outcomes, late flow is herding/overreaction rather than information. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 20-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism condition carries any edge: the Stage 4 entry iterations should not beat the baseline if the mechanism is real as specified.

# Mechanism
Mean reversion, streak-exhaustion fade. Six consecutive same-direction 5-minute closes with a cumulative move of at least 2x ATR means the marginal buyer/seller has been chasing for half an hour; with no pause for two-way auction, positioning is one-sided and profit-taking plus late-chaser exhaustion rotate price back. Family boundary: not consecutive-down-bar streak short momentum (opposite sign, both directions, and a cumulative-stretch condition); not extreme-move reversal (trigger is the unbroken close sequence, not a 60-minute return multiple); not RSI2 fade (no oscillator); not TD9 exhaustion (close-sequence count with stretch, no TD setup/comparison rule). Source vs target: daily equity reversal vs EURUSD 5m CFD; differs in timeframe (days to 30 minutes), session (London/NY FX), costs (1bp), microstructure (dealer FX).

# Entry
5-minute bars, UTC clock, 07:00-20:00 UTC. SHORT on the bar completing exactly 6 consecutive up closes (close > prior close each) with cumulative move close[i]-close[i-6] >= 2.0 x ATR(14). LONG mirror for 6 consecutive down closes with cumulative fall >= 2.0 x ATR(14). Both directions, max 2 trades per day. Stage 4 iterations: entry_mode 1 = 5-close streak; entry_mode 2 = 8-close streak.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 2
atr_window: 14
stretch_mult: 2.0
aux_mult: 6.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 2
entry_start_utc: 420
entry_end_utc: 1200
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
