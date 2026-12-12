<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-round-number-magnet-fade -->
<!-- family_id: mean-reversion-round-number-order-clustering-fad-2b58d6c9 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 761ed9eec534525021fd705a68be53bf3b5fd6250cbc25ab2b5b97d29591ffdc -->
# Strategy name
Intraday Round Number Magnet Fade

# Source
Osler (2003), "Currency orders and exchange rate dynamics: an explanation for the predictive success of technical analysis", Journal of Finance 58(5):1791-1819. Mechanism only; entry, exit and sizing are Aman's own.

# Hypothesis
1. On 5-minute bars, a bar that touches a big figure (within 0.25 x ATR(14)) and closes back across it (a rejection) is followed by a move in the fade direction within the next 24 bars (2 hours) more often than continuation through the level.
2. The fade direction (long at a big figure touched from above, short at a big figure touched from below) has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument.
3. The rejection matters: touches that close back across the level revert better than touches that close through the level (tested in Stage 4 as the touch-without-rejection iteration entry).

# Mechanism
Mean reversion, round-number order-clustering fade. Take-profit orders cluster at round numbers: Osler (2003) found 9.3% of take-profit orders sit at rates ending in 00, against only 4.4% of stop-loss orders, so the resting order flow at a round number is dominated by flow against the trend — trends reverse at round numbers, and the bounce frequency at round numbers is 4.6 percentage points higher than at non-round rates. The same clustering also draws price toward the level (the magnet face of the same mechanism: orders accumulate at the figure, so price is pulled to it before it reverses). The family is the round-number fade itself: fading a rejected touch of a big figure, with the magnet entry (entering toward the figure when price is stretched away from it) as the same mechanism's other face.
Family boundary: NOT prior-day bounce (levels are round figures from order clustering, not calendar extremes — different level definition, different causal story: resting take-profit orders at 00 endings vs trapped positions at prior-day extremes); NOT broken-level retest failure (no break + retest; enter on the touch/rejection itself); NOT ORB (not the opening range); NOT Donchian breakdown (levels are fixed round figures, not a rolling channel).
Source instrument vs target instrument: Osler's data is FX spot order books (including dollar-yen). The target is the 5-minute USDJPY CFD. What differs: instrument (USDJPY CFD vs FX spot); level source (computed big figures from our own bars vs observed order-book clustering); session (23/5 CFD cycle vs continuous FX spot); costs (1 bp round trip on the CFD vs the paper's frictionless closes); microstructure (CFD spread and 5-minute noise are large relative to the touch tolerance, so a 0.25 x ATR tolerance is needed to define a touch at all).

# Entry
5-minute bars. Round numbers ("big figures") are prices ending in 00 at the instrument's grid scale, resolved from the symbol (see Parameters): USDJPY grid 1.00 (e.g. 150.00), EURUSD grid 0.01 (e.g. 1.0800), XAUUSD grid 10.0 (e.g. 1800), USOIL grid 1.0. Baseline (entry_mode 0): LONG when a bar's low touches a big figure from above (low <= round + 0.25 x ATR(14)) and the bar closes back above the round number (rejection); SHORT symmetrically (high >= round - 0.25 x ATR(14) and the bar closes back below the round number). Both directions. Maximum 1 trade per UTC day. If a single bar satisfies both the long and the short touch (two adjacent big figures), the long entry takes precedence. No session filter.
Stage 4 iteration entries (same mechanism, same exits, same 1/day cap): entry_mode 1, touch-without-rejection — enter on the touch bar close regardless of whether the bar closed back across the round number; entry_mode 2, magnet — enter TOWARD the round number when price is stretched at least 0.5 x ATR(14) away from it (long when the round number above is >= 0.5 x ATR above the close, short symmetrically), with take profit at the round number itself.

# Exits
Baseline and touch-without-rejection (entry_mode 0 and 1): stop loss 0.5 x ATR(14, 5-minute) beyond the round number (below the round for a long, above the round for a short), set at entry. Take profit 1.5 x the stop-loss distance from the entry close (tp_mult 1.5), frozen at entry. Magnet entry (entry_mode 2): take profit is the round number itself, frozen at entry; stop loss 0.5 x ATR(14) beyond the entry close away from the round number (below the entry for a long, above the entry for a short). Time exit: 24 bars (2 hours) after the entry bar, all modes. Intraday flatten: a position still open at the first bar of a new UTC day is flattened as a time exit. Labels are exactly SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade. Position size = floor(1% x equity / leverage / (risk distance x point value)), minimum 1 unit, capped at the engine's purchasing-power cap (0.99 x allocated equity / entry price, floored to the lot step). Leverage 10.

# Parameters
atr_window: 14
touch_mult: 0.25
magnet_mult: 0.5
sl_buffer_mult: 0.5
tp_mult: 1.5
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
bars_per_day: 276
point_val: 100000.0
lot_step: 0.01
leverage: 10.0
round_grid: 1.0

# Instruments
Spec instrument: USDJPY. Stage 4 class (mean-reverting class for this batch): USDJPY, EURUSD, XAUUSD, USOIL.cash. Round-number grid per instrument (resolved from the symbol in the class): USDJPY 1.00, EURUSD 0.01, XAUUSD 10.0, USOIL.cash 1.0. Source instrument: FX spot order books, including dollar-yen (Osler 2003). Target instrument: USDJPY 5-minute CFD bars. What differs: instrument (USDJPY CFD vs FX spot), level source (computed big figures vs observed order-book clustering), session (23/5 CFD cycle vs continuous FX spot), costs (1 bp round trip), microstructure (CFD spread and 5-minute noise are large relative to the 0.25 x ATR touch tolerance).

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
