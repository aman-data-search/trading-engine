<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-order-imbalance-pressure-continuation -->
<!-- family_id: momentum-slow-information-diffusion-and-institut-4abb8525 -->
<!-- spec_version: baseline -->
<!-- content_sha256: e579da54f8ac63b1bae605b651cffbc81c17c152b3f7b8ae14931bc9d250fb0f -->
# Strategy name
Intraday Order Imbalance Pressure Continuation

# Source
Chordia & Subrahmanyam (2004), "Order Imbalance and Individual Stock Returns: Theory and Evidence", Journal of Financial Economics 72, 485-518. https://papers.ssrn.com/sol3/papers.cfm?abstract_id=354122

# Hypothesis
1. A burst of persistent sell pressure inside the day — a large down move over the last 30 minutes with most bars closing down — predicts further downside over the next 6-18 five-minute bars.
2. The continuation is strongest when the latest bar's range is wide relative to its recent median range, i.e. the pressure is being expressed through active trading rather than a quiet drift.
3. The effect is a short-only intraday momentum effect: it does not predict upside, and it does not persist beyond the session.

# Mechanism
Momentum / slow information diffusion and institutional execution slicing: within-day persistence of signed sell pressure. Large traders split orders over time rather than executing at once, so signed order flow is autocorrelated; market makers accommodating a persistent imbalance push the price the same way while they work the flow off. A lagged sell imbalance therefore predicts further downside in the near term. This is NOT an opening-range, noise-band, VWAP, moving-average-crossover, time-series-momentum, overnight, fade, or same-slot mechanism: the signal is the recent within-day price pressure itself, measured over the last 30 minutes, with no reference to the open, the prior day, or any average.
Source vs target: the paper tested NYSE stocks; the target is XAUUSD (gold CFD). The engine holds OHLC and timestamp only, so there is no volume or trade-sign data and the imbalance is proxied from OHLC only (downward price move with a majority of down bars). What differs: gold is an OTC, near-24-hour market with a London fixing and dealer flow rather than an equity open/close auction; spreads and session liquidity differ from NYSE stocks; the transfer is a hypothesis to test in the sandbox, not an assumption.

# Entry
Short only. Entry window 08:00-15:00 ET, evaluated on every 5-minute bar close in the window. All three conditions must hold at the bar close:
1. The cumulative price move over the last 6 five-minute bars (30 minutes) is below -0.5 x ATR(14, M5): close of the latest bar minus close 6 bars earlier is less than -0.5 times the trailing 14-bar mean true range (ATR is a price-points distance, so the comparison is in points).
2. At least 4 of those 6 bars close down (each bar's close below the previous bar's close).
3. The latest bar's range (high minus low) is above the median range of the last 20 five-minute bars (including the latest bar).
Short at the next M5 open (the engine fills at the next M1 open after the signal bar). Maximum 1 trade per day.

# Exits
Stop loss: entry + 0.75 x ATR(14, M5), where entry is the signal-bar close (the decision price) and the ATR is the trailing 14-bar mean true range at the signal bar; the level is fixed at entry and never moves. Take profit: entry - 1.5 x R, where R = 0.75 x ATR(14, M5) is the risk distance, so the take-profit distance is 1.5R below entry. Time exit: after 12 five-minute bars (60 minutes) if neither the stop loss nor the take profit has been hit. Labels are exactly SL / TP / TIME_EXIT.

# Sizing
Risk 1.0% of equity per trade. Position size = floor(1.0% x equity / (R x point value)), minimum 1 unit, capped at the leverage-10 purchasing power (0.99 x leveraged equity / entry price, floored to the lot step). Leverage 10 in Stage 5 broker settings. Point value and lot step come from instruments.json for the traded instrument.

# Parameters
entry_start_et: 480 (08:00 ET, entry window start)
entry_end_et: 900 (15:00 ET, entry window end)
lookback_bars: 6 (bars for the cumulative move and the down-bar count)
drop_mult: 0.5 (cumulative 6-bar move must be below -drop_mult x ATR(14))
min_down_bars: 4 (minimum down bars among the last 6)
range_med_window: 20 (bars for the median range filter)
atr_window: 14 (bars for ATR(14, M5))
sl_mult: 0.75 (stop distance, x ATR(14))
tp_mult: 1.5 (take-profit distance, x R where R = sl_mult x ATR(14))
time_exit_bars: 12 (time exit after 12 five-minute bars; the time cutoff)
risk_pct: 0.01 (1.0% risk per trade)
bar_minutes: 5
max_trades_daily: 1
point_val: from instruments.json for the traded instrument (XAUUSD 100.0)
lot_step: from instruments.json for the traded instrument (0.01)
leverage: 10.0

# Instruments
Target instrument: XAUUSD. Momentum class for Stage 4 entry search: XAUUSD, BTCUSD, US100.cash, USOIL.cash (spec instrument first). Source instrument in the paper: NYSE individual stocks; target instrument XAUUSD (gold CFD, proxy for gold futures GC / GLD). What differs is recorded in Mechanism.

# Timeframes
5-minute bars. Session window 08:00-15:00 ET for entries; positions exit by time at most 60 minutes after entry. History 2018-01-01 to 2026-12-03, split sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03.
