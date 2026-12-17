<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-fx-option-cut-pinning-fade -->
<!-- family_id: mean-reversion-fx-option-cut-pinning-fade-most-v-6b2a51cb -->
<!-- spec_version: baseline -->
<!-- content_sha256: 7baa61b6b039806325177225f5dde211a872d3ca39ac238b9c7df8b32cc9d48e -->
# Strategy name
Intraday FX Option-Cut Pinning Fade

# Source
FX vanilla option expiry convention (10:00 ET New York cut) and dealer delta-hedging/pinning literature around large expiring strikes (Ni, Pearson & Poteshman pinning mechanism transferred to OTC FX; daily expiry-board reporting). Mechanism only; entry/exit/sizing are Aman's own. No strike/notional data is used (OHLC + time only), so this tests the clock-time pinning pressure unconditionally, a weaker form recorded honestly.

# Hypothesis
1. The fade entry below has a positive mean net move at the 24-bar holding horizon, net of 1 bp round-trip costs, on at least one mean-reverting-class instrument (EURUSD, USDJPY, XAUUSD, USOIL.cash), with EURUSD the mechanism's home instrument.
2. The mechanism-specific trigger carries any edge: Stage 4 iterations weakening or delaying it should not beat the baseline if the mechanism is real.

# Mechanism
Mean reversion, FX option-cut pinning fade. Most vanilla FX options expire at the 10:00 ET New York cut; dealers hedging expiring books trade against spot moves near large strikes into the cut, dampening/pulling spot toward pinned levels. A large morning stretch away from the 07:00 ET reference therefore contains a component the hedging flow resists into the cut, so fading it at 09:00 ET trades the pinning gravity. Family boundary: not monthly equity options-expiry pressure fade (daily OTC FX cut, pinning into expiry not post-expiry unwind, EURUSD home); not London fix fade (option expiry hedging, not benchmark fixing delivery); not round-number magnet fade (no level condition, cut clock only). Source vs target: OTC EURUSD spot option hedging vs EURUSD 5m CFD; differs in microstructure (dealer CFD vs interbank), costs (1bp round trip), and absence of strike data.

# Entry
5-minute bars, ET clock derived from UTC with US DST rules. At the 09:00 ET bar close only: move = close minus 07:00 ET close. If move >= +1.0 x ATR(14), SHORT; if move <= -1.0 x ATR(14), LONG. Both directions, max 1 trade per day. Stage 4 iterations: entry_mode 1 = enter 09:30 ET on move since 07:00 ET; entry_mode 2 = 09:00 ET entry on move since 08:00 ET.

# Exits
Stop loss 1.0 x ATR(14) beyond entry close; take profit 1.0 x ATR(14) in the trade direction (RR 1.0), frozen at entry; time exit 24 bars; flatten at 22:55 UTC / new UTC day. Labels SL, TP, TIME_EXIT.

# Sizing
Risk 1% of equity per trade, size floored to lot step, minimum 1 unit, capped at 0.99 x allocated equity / entry price floored to lot step. Leverage 10.

# Parameters
mechanism: 6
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
Spec instrument: EURUSD. Stage 4 class: EURUSD, USDJPY, XAUUSD, USOIL.cash. Source vs target instrument and differences are recorded in Mechanism above.

# Timeframes
5-minute bars, near-24h UTC session (23/5 CFD cycle), history 2018-01-01 to 2026-12-03. Splits: sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03 (holdout never run by this batch).
