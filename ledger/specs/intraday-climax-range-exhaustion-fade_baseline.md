<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-climax-range-exhaustion-fade -->
<!-- family_id: mean-reversion-capitulation-exhaustion-fade-a-ba-f941b2fb -->
<!-- spec_version: baseline -->
<!-- content_sha256: 103377614ecbe0851259df19a55f7b933544551aee5fa18d1e6b1ef0befe8918 -->
# Strategy name
Intraday Climax Range Exhaustion Fade

# Source
Wyckoff selling/buying climax; Edwards & Magee, Technical Analysis of Stock Trends (1948) exhaustion; Zawadowski, Andor & Kertesz (2006) — volatility and spread spike at a price shock then decay, with significant intraday reversal after extreme changes. Mechanism only; entry/exit/sizing are Aman's own. Note: pin-bar/wick geometry alone tested weak in recent independent studies — this trigger requires climax range plus rejection, and the test decides.

# Hypothesis
1. The fade entry defined below has a positive mean net move at the 12-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash).
2. The mechanism-specific trigger (climax range with close rejected from the extreme) is what carries any edge: Stage 4 iteration entries that drop the rejection or lower the range bar should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, capitulation exhaustion fade. A bar whose range is a multiple of normal volatility marks forced, price-insensitive flow (stop cascades, margin liquidations, panic hedging); when the close is rejected from the extreme, that flow has been absorbed by counterparty liquidity and the marginal forced trader is done, so price reverts. Family boundary: not extreme-move reversal (trigger is intrabar range expansion plus rejection geometry, not a 60-minute close-to-close move); not range-expansion continuation (opposite sign); not engulfing/streak (single-bar climax, no body-engulf or sequence condition); not NR7 (abnormally large bar, opposite volatility state). Source vs target: liquid US stocks intraday shocks vs XAUUSD 5m CFD (gold climax bars are a classic capitulation venue); differs in session (near-24h), costs (1bp round trip), microstructure (CFD vs exchange, no volume available so range proxies climax volume).

# Entry
5-minute bars, UTC clock, 01:00-20:00 UTC. If bar range >= 2.5 x ATR(14) of prior bars and close > open with upper wick >= 0.35 of range, SHORT (buying climax); if range >= 2.5 x ATR(14) and close < open with lower wick >= 0.35 of range, LONG (selling climax). Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = no wick requirement; entry_mode 2 = range >= 2.0 x ATR with wick >= 0.50.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x risk (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 10
atr_window: 14
stretch_mult: 2.5
sl_mult: 1.0
tp_mult: 1.0
time_exit_bars: 24
entry_mode: 0
risk_pct: 0.01
bar_minutes: 5
max_trades_daily: 1
aux_mult: 0.35
leverage: 10.0
bars_per_day: resolved per symbol (EURUSD/USDJPY 276, XAUUSD/USOIL.cash 264)
point_val: resolved per symbol from instruments.json
lot_step: 0.01

# Instruments
Spec instrument: XAUUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h session (UTC day), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
