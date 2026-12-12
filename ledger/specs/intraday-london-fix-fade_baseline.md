<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-london-fix-fade -->
<!-- family_id: mean-reversion-london-fix-microstructure-fade-de-04a9ef57 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 09a7398ce8d0392aa4e77d3ed67e841a3e15680d3634968b40112a504edbce8b -->
# Strategy name
Intraday London Fix Fade

# Source
Krohn, Mueller & Whelan (2024), "Foreign Exchange Fixings and Returns Around the Clock", Journal of Finance. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. On 5-minute bars, the EURUSD close drifts in the direction of dollar strength into the 16:00 London WMR fix (dealers hedging fix-related dollar delivery), and after the fix the flow stops and price reverses — so fading the 14:00 to 16:00 London pre-fix drift, entered at the first 5-minute close after 16:00 London, has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs.
2. The reversal reaches at least a 50% retracement of the pre-fix drift within 24 bars (2 hours) after the fix on a substantial share of qualifying days (days where the absolute pre-fix drift is at least 0.05%).
3. The effect is a fix-microstructure fade, not a session drift: it is tied to the 16:00 London fix clock time and the sign of the pre-fix drift, so it should not appear at other times of day with the same rule.

# Mechanism
Mean reversion, London-fix microstructure fade. Dealers who must deliver dollars at the 16:00 London WMR fix hedge their fix exposure in the hours before the fix, pushing the dollar up (EURUSD down) into the fix; once the fix is struck the hedging flow stops, the pressure releases, and the move reverses — a V-shaped intraday reversal around the fix, present every day over 20 years in the paper. The family is the fix fade itself: fading the pre-fix drift after the fix is struck.
Family boundary: NOT Asian range / London-open (no range breakout; the trigger is fix microstructure, entry after 16:00 London); NOT overnight drift (intraday fix window, not overnight); NOT time-series momentum (fade, opposite sign); NOT first-hour momentum (different session, opposite direction logic).
RECENCY FLAG: an independent replication found the effect faded post-2020 (+0.95 bp/day, t=1.12) — the edge may no longer exist. This is recorded prominently here precisely so the test decides; do not assume the effect persists.
Source instrument vs target instrument: the paper is FX spot, G9 pairs, daily fix pattern; the target is the 5-minute EURUSD CFD. What differs: instrument (EURUSD CFD vs FX spot); execution (one timed entry per day just after the fix vs the paper's documented intraday pattern); session (23/5 CFD cycle vs continuous FX spot); costs (1 bp round trip on the CFD vs the paper's frictionless closes); microstructure (CFD spread and 5-minute noise are large relative to the ~2.5 bp-each-way drift scale, so a 0.05% minimum-drift threshold is needed to avoid noise trades).
Transfer reasoning for the other class instruments: the fix mechanism is FX-specific (dollar delivery at the fix). For XAUUSD and USOIL the "fix" is the same 16:00 London clock time but the causal story is weaker — gold and oil have no WMR fix delivery flow, so any result there is a clock-time artefact, not the mechanism; they are tested anyway per the class rule and the transfer reasoning is recorded honestly here.

# Entry
5-minute bars. London time = Europe/London local time (DST handled via zoneinfo; a fixed UTC window would misalign across DST and is not used). Pre-fix drift = close of the 5-minute bar ending 16:00 London minus close of the 5-minute bar ending 14:00 London. Entry: at the first 5-minute close after 16:00 London (the 16:05 London bar), IF the absolute drift is at least 0.05% of the 14:00 close: fade the drift — LONG if drift < 0 (EURUSD fell into the fix, dollar up), SHORT if drift > 0. Maximum 1 trade per day (only one fix per day). The 0.05% threshold is a starting threshold from the paper's ~2.5 bp-each-way drift scale; if the sandbox shows it fires on nearly every day or almost never, that diagnostic is recorded honestly — the baseline threshold is not silently changed (threshold changes belong in Stage 4 entry iterations or frozen variations, not in a re-written baseline).

# Exits
Stop loss: 1.0 x the drift magnitude beyond the fix close (fix close + 1.0 x drift for a short, fix close - 1.0 x |drift| for a long), set at entry; risk from the fix close is exactly |drift|. Take profit: 50% retracement of the drift — price level = fix close minus 0.5 x drift (halfway back toward the 14:00 level), frozen at entry. Time exit: 24 bars (2 hours) after the entry bar. Intraday flatten: a position still open at the first bar of a new London day is flattened as a time exit. Labels are exactly SL, TP, TIME_EXIT. Note: R for the trade is |entry close - stop loss|, which equals |drift| plus/minus the 16:00 to 16:05 London 5-minute move — the spec's "risk = |drift|" holds exactly from the fix close and approximately from the entry close.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at the engine's purchasing-power cap (0.99 x allocated equity / entry price, floored to the lot step). Leverage 10.

# Parameters
fix_minute_lon: 960
drift_minutes: 120
drift_threshold: 0.0005
tp_retrace_mult: 0.5
sl_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
bars_per_day: 276
point_val: 100000.0
lot_step: 0.01
leverage: 10.0

# Instruments
Spec instrument: EURUSD. Stage 4 class (mean-reverting class for this batch): EURUSD, USDJPY, XAUUSD, USOIL.cash. Source instrument: FX spot, G9 pairs (Krohn, Mueller & Whelan 2024). Target instrument: EURUSD 5-minute CFD bars. What differs: instrument (EURUSD CFD vs FX spot), execution (one timed entry per day just after the fix vs the paper's documented pattern), session (23/5 CFD cycle vs continuous FX spot), costs (1 bp round trip), microstructure (CFD spread and 5-minute noise vs spot closes; the fix mechanism is FX-specific, so for XAUUSD/USOIL the same 16:00 London clock time is tested without the causal fix-delivery story).

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), 16:00 London fix window (14:00 to 16:00 London pre-fix drift, entry 16:05 London, 24-bar hold), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
