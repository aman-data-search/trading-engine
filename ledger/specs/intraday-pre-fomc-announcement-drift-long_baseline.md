<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-pre-fomc-announcement-drift-long -->
<!-- family_id: momentum-pre-announcement-risk-premium-drift-us-815fb7f9 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 5948823240a5afb803806e71df02095b7be67029b5da8b179b86f45bb5bea03e -->
# Strategy name
Intraday Pre FOMC Announcement Drift Long

# Source
Lucca & Moench (2011, rev. 2013), "The Pre-FOMC Announcement Drift", FRBNY Staff Report 512; J. Finance 2015. Mechanism only; entry, exit and sizing are Aman's own. FOMC announcement dates from the Federal Reserve meeting calendar (scheduled meetings only).

# Hypothesis
1. Long US100.cash on the morning of a scheduled FOMC announcement day, exited before the 14:00 ET statement, has positive mean net move net of 1 bp round-trip costs on at least one momentum-class instrument, US100.cash the home instrument.
2. The drift is a pre-announcement phenomenon: entering later in the morning should not beat the baseline if the risk-premium accrual is what pays.

# Mechanism
Momentum, pre-announcement risk-premium drift. US equities earn large average excess returns in the 24 hours before scheduled FOMC announcements, accruing through the prior afternoon and the announcement-day morning, unrelated to the announcement content — compensation demanded for bearing scheduled policy-event risk, paid before the event resolves. Family boundary: not FOMC statement overshoot fade (that enters after the statement against the spike; this enters hours before the statement, with the drift, and is flat before it); not same-slot periodicity (the trigger is the published FOMC calendar, not a clock slot); not overnight drift (no overnight hold). Source vs target: source is S&P 500 cash/futures; target US100.cash CFD 5-minute bars. What differs: session (CFD 23/5 vs RTH), costs (1 bp round trip), microstructure (index CFD tracks NQ; no auction). Weakness: post-2011 evidence is weaker and concentrated in press-conference meetings; sample is only 8 events/year, so validation n is small by construction.

# Entry
5-minute bars, ET clock. On a scheduled FOMC announcement day (hardcoded published calendar, 2018-2026), LONG at the 09:30 ET bar close, unconditional. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 11:00 ET; entry_mode 2 = enter 08:00 ET (premarket accrual).

# Exits
Stop loss 2.5 x ATR(14) below entry close; take profit 3.75 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 54 bars and flatten at 13:55 ET (before the statement) / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 1
atr_window: 14
stretch_mult: 0.0
aux_mult: 0.0
sl_mult: 2.5
tp_mult: 3.75
time_exit_bars: 54
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 570
entry_end_et: 575
leverage: 10.0
time_exit_et: 835
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
