<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-api-petroleum-report-fade -->
<!-- family_id: mean-reversion-api-petroleum-report-fade-the-tue-ee729ef1 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 2fe597014999f7f515a392dea46593f3d71abea64de2323b367f3cd2dfcca72f -->
# Strategy name
Intraday API Petroleum Report Fade

# Source
American Petroleum Institute Weekly Statistical Bulletin: voluntary industry survey of US crude/product stocks released Tuesdays at about 16:30 ET, roughly 18 hours before the official EIA report; mechanism only, entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with USOIL.cash the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, API petroleum report fade. The Tuesday 16:30 ET API bulletin is a subscription, voluntary-survey estimate traded in the last half hour before the 17:00 ET Globex halt, when liquidity is thinning; headline algorithms react to the crude stock change alone, but the figure is an early estimate the official EIA report next morning routinely revises in size (and sometimes sign), so an outsized first-15-minute WTI move contains an overreaction-to-an-estimate component that partially retraces as product detail is digested. Family boundary: not EIA inventory spike fade (private voluntary-survey estimate in the thin pre-halt window, traded precisely because it is revisable, not the official Wednesday federal report in liquid hours); not Baker Hughes rig-count fade (weekly stock estimate, not rig supply signal); not extreme-move reversal (trigger is the named Tuesday release window). Source vs target: WTI futures reaction to API vs USOIL.cash 5m CFD; differs in session (pre-halt entry, hold truncated by the 22:55 UTC flatten in winter), costs (1bp round trip; release spreads wider - recorded caveat), microstructure (CFD feed); Monday-holiday weeks when API shifts to Wednesday are traded as Tuesdays - recorded noise.

# Entry
5-minute bars, ET clock, Tuesdays only. At the 16:45 ET bar close: move = close minus 16:25 ET close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 16:55 ET on the move since 16:25 ET; entry_mode 2 = threshold 0.5 x ATR(14) at 16:45 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 8
atr_window: 14
stretch_mult: 1.0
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
Spec instrument: USOIL.cash. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
