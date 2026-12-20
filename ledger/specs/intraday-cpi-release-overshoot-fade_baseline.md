<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-cpi-release-overshoot-fade -->
<!-- family_id: mean-reversion-us-cpi-release-overshoot-fade-cpi-97a143f6 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 11766634f50106280e75fe28c85cafe3432d5ded30fef1ba92cf62001219ec70 -->
# Strategy name
Intraday CPI Release Overshoot Fade

# Source
BLS Consumer Price Index release (monthly, 08:30 ET) and announcement-overshoot literature (Dornbusch overshooting; high-frequency event studies showing the first-15-minute gold move after CPI frequently trades back through the release price while headline algorithms trade the print before core/shelter detail is digested). Mechanism only; entry/exit/sizing are Aman's own.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with XAUUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, US CPI release overshoot fade. CPI is the single most traded US inflation print: in the first minutes headline algorithms reprice the Fed path off the headline/core surprise alone, in thin post-release liquidity with stops clustered either side, before the shelter/services detail that determines the true policy read is digested. An outsized first-15-minute gold move therefore contains an overshooting component (real-yield repricing overshoot plus liquidation flow) that partially retraces over the following two hours as detail-driven flow replaces headline flow. Family boundary: not FOMC statement overshoot fade (monthly data release at 08:30 ET with no press conference to come, not a policy statement); not NFP spike fade (inflation print repricing the rate path, not labour data); not extreme-move reversal (trigger is the named scheduled release window). Source vs target: COMEX gold futures announcement studies vs XAUUSD 5m CFD; differs in session (release-time entry), costs (1bp round trip assumed; release spreads are wider in reality - recorded caveat), microstructure (CFD feed); scheduled CPI release dates 2018-2026 are encoded from the BLS calendar (including 2020-04-10, released on Good Friday).

# Entry
5-minute bars, ET clock derived from UTC with US DST rules. Scheduled CPI release days only (encoded 2018-2026 calendar). At the 08:45 ET bar close: move = close minus the 08:25 ET bar close (located by candle counter, 4 bars back). If move >= +1.5 x ATR(14), SHORT; if move <= -1.5 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 09:00 ET on the move since the 08:25 ET close (7 bars back); entry_mode 2 = threshold 1.0 x ATR(14) at 08:45 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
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
