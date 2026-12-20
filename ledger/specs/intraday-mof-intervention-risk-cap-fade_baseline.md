<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-mof-intervention-risk-cap-fade -->
<!-- family_id: mean-reversion-official-intervention-risk-cap-fa-c87eaf86 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 4f1a860d634636dd7c2ee0a46175b07db381b1b9e1b1e2f79d7e0afe4ef4cf81 -->
# Strategy name
Intraday MoF Intervention Risk Cap Fade

# Source
Japanese official intervention literature: Fatum (2009, Monetary and Economic Studies) on intervention effectiveness and rumor/speculation days; Fatum & Hutchison on short-run systematic effects of sterilized intervention; Park & Song (2008) on vocal intervention (jawboning) and USDJPY. MoF officials repeatedly state excessive, speculative moves will be corrected, escalating verbal warnings as USDJPY rises fast into new territory, with actual yen-buying intervention in Sep-Oct 2022 and Apr-Jul 2024 after rapid rises. Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USDJPY the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, official-intervention-risk cap fade. Japan's Ministry of Finance reacts to the speed of yen moves, not only the level: rapid USDJPY rises into fresh territory draw escalating jawboning and a rising probability of actual yen-buying intervention, which truncates the right tail of further yen weakness. Leveraged yen shorts therefore take profit and stops tighten as a fast move extends, so the move partially retraces even on days with no intervention. The mirror side is the same excessive-volatility doctrine plus carry-unwind exhaustion: officials also protest disorderly yen strength, and forced carry exits overshoot. Family boundary: not BoJ decision overshoot (no scheduled announcement; the trigger is move speed into new territory at any hour); not Tokyo nakane fix fade (no fixing window); not extreme-move reversal (that fades any large bar unconditionally; here the causal filter is speed over 3 hours plus breaking the prior day's extreme, the conditions officials themselves cite); not round-number magnet (no level). Source vs target: intervention studies on USDJPY spot vs USDJPY 5m CFD; differs in costs (1bp round trip) and microstructure (CFD dealer feed vs interbank spot), session near-24h both.

# Entry
5-minute bars, UTC clock, 00:00-19:00 UTC. Baseline: the close has moved at least 8.0 x ATR(14) over the last 36 bars (3 hours) AND is beyond the prior UTC day's high (up-move) or below the prior UTC day's low (down-move); fade it - SHORT after an up-move, LONG after a down-move - at that bar's close. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = drop the prior-day-extreme requirement (pure 3-hour speed); entry_mode 2 = 1-hour speed window (12 bars) at 0.6 x the threshold, keeping the prior-day-extreme requirement.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 7
atr_window: 14
stretch_mult: 8.0
aux_mult: 0.0
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_utc: 0
entry_end_utc: 1140
leverage: 10.0
time cutoff: 22:55 UTC flatten
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: USDJPY. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
