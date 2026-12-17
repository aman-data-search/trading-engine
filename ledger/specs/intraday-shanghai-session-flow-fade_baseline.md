<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-shanghai-session-flow-fade -->
<!-- family_id: mean-reversion-shanghai-physical-session-flow-ex-b8979fdc -->
<!-- spec_version: baseline -->
<!-- content_sha256: 17fa546c6f5260abf2208872a430e61d0e11844dd083c52638472c0fd9e4b3d2 -->
# Strategy name
Intraday Shanghai Session Flow Fade

# Source
Shanghai Gold Exchange session structure (day session 09:00-15:30 Beijing time, morning 09:00-11:30 and afternoon 13:30-15:30, night session 20:00-02:30; China does not observe DST) and World Gold Council reporting on SGE withdrawals/premium as the gauge of Chinese physical demand. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The SGE morning-session clock carries any edge: a smaller move threshold or the afternoon-session-close entry should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, Shanghai physical-session flow exhaustion fade. The SGE is the wholesale gateway for Chinese physical gold demand; during its morning session, price-insensitive physical and premium-driven flow is concentrated in a market segmented by import controls, pushing the global price away from the London/New York equilibrium. When the morning session closes for the two-hour lunch break, that one-sided flow stops and the temporary component unwinds into the thinner Asian afternoon. An unusually large SGE-morning move therefore contains a flow component to fade at the session close. Family boundary: not Asian equilibrium anchor fade (anchor is the SGE session clock and its close, not an Asian range midpoint); not LBMA auction flow fade (Chinese physical session flow, not the London benchmark auction); not Japanese holiday illiquidity fade (a daily session flow, not a holiday calendar). Source vs target: SGE yuan physical contracts / Shanghai premium vs XAUUSD 5m CFD; differs in currency (CNY/gram vs USD/oz), session (SGE lunch break inside a near-24h CFD), microstructure (segmented physical exchange vs dealer CFD), costs (1bp round trip); Chinese public holidays are not modelled, so holiday weekdays are included as noise.

# Entry
5-minute bars, UTC clock (Beijing = UTC+8 year-round). At the 03:30 UTC bar close only (11:30 Beijing, SGE morning close): move = close minus 01:00 UTC close (09:00 Beijing open). If move >= +1.5 x ATR(14), SHORT; if move <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = threshold 1.125 x ATR(14); entry_mode 2 = enter 07:30 UTC (15:30 Beijing day-session close) on the move since 05:30 UTC.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 6
atr_window: 14
stretch_mult: 1.5
aux_mult: 0.0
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
