<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-january-tax-loss-reversal-long -->
<!-- family_id: momentum-january-tax-loss-selling-reversal-taxab-67e3da13 -->
<!-- spec_version: baseline -->
<!-- content_sha256: fe7b98af703a45a96f74d4d2cefd03b19c8d9ec6b41b50512d04eca465609a48 -->
# Strategy name
Intraday January Tax Loss Reversal Long

# Source
Chen & Singal, What drives the January effect (tax-related selling is the primary driver; highest tax-loss-potential stocks earn about 5.2% in the first five trading days of January); Keim (1983) and Reinganum (1983) January effect concentrated in the first trading days. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. The long entry below has a positive mean net move at the 71-bar holding horizon, net of 1 bp round-trip costs, on at least one momentum-class instrument (US100.cash, BTCUSD, XAUUSD, USOIL.cash), with US100.cash the mechanism's home instrument.
2. The early-January window plus morning-strength confirmation carries any edge: an unconditional entry in the window (entry_mode 1) or a wider 2-15 January window (entry_mode 2) should not beat the baseline if the tax-loss reversal flow is what is being ridden.

# Mechanism
Momentum, January tax-loss-selling reversal. Taxable holders sell losers in December to realise capital losses before the tax year ends; that deadline-driven selling depresses prices below fundamental value, and when the deadline passes the selling stops, some sellers buy back (delayed and spread by the wash-sale rule), and fresh January allocations arrive. The rebound concentrates in the first five trading days of January. On early-January days when the morning session already turns up, part of that bid is the reversal flow working through US hours, and it should persist into the close rather than reverse. Family boundary: not turn-of-month inflow (that is monthly salary/pension deployment on days 1-3 of every month, unconditional; this is the annual tax-deadline reversal in the first January sessions only, with morning-strength confirmation — the January overlap with turn-of-month is a stated weakness); not pre-holiday drift (no holiday eve; the driver is the tax calendar); not quarter-end window dressing fade (no reporting-date marking, no fade). Source vs target: source is US equities, strongest in small caps and prior losers; target US100.cash CFD 5-minute bars. What differs: instrument (large-cap index, where the January effect is weakest and much diminished since publication — the main weakness), session (CFD 23/5 vs RTH; 10:00 ET entry), costs (1 bp round trip), microstructure (no tax-loss-potential measure in OHLC — the calendar window plus morning strength is a crude proxy; the window 2-8 January approximates the first five trading days without a holiday calendar).

# Entry
5-minute bars, ET clock. On 2-8 January inclusive, at the 10:00 ET bar close: if close is at least +0.1% above the 09:30 ET close (6 bars back), LONG. Maximum 1 trade per day. Stage 4 iterations: entry_mode 1 = unconditional long at 10:00 ET on 2-8 January; entry_mode 2 = window widened to 2-15 January with the same morning-strength condition.

# Exits
Stop loss 2.0 x ATR(14) below entry close; take profit 3.0 x ATR(14) above entry close (RR 1.5), frozen at entry; time exit 71 bars; flatten at 15:55 ET / new ET day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 8
atr_window: 14
stretch_mult: 0.001
aux_mult: 0.0
sl_mult: 2.0
tp_mult: 3.0
time_exit_bars: 71
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
entry_start_et: 600
entry_end_et: 600
leverage: 10.0
time_exit_et: 955
bars_per_day: resolved per symbol (US100.cash 255, BTCUSD 276, XAUUSD/USOIL.cash 264)
point_val: 1.0
lot_step: 0.01

# Instruments
Spec instrument: US100.cash. Stage 4 class: US100.cash, BTCUSD, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, ET session clock, history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
