# Strategy name
Intraday London-NY Continuation Short

# Source
Elaut, Frömmel & Lampaert (2018), "Intraday Momentum in FX Markets: Disentangling Informed Trading from Liquidity Provision", Journal of Financial Markets 37, 35-51. https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2694985 . Supporting: Andersen & Bollerslev (1998) / Baillie & Bollerslev (1990) intraday volatility spikes at each major centre's open; Admati & Pfleiderer concentrated-trading logic. Honesty flag: no single peer-reviewed paper tests exactly "London return predicts the NY-overlap return" on USOIL/XAUUSD; Elaut establishes that trading hours and market concentration matter for intraday momentum. Stage 4 must test the sign-conditioned session return rather than assume it.

# Hypothesis
1. On days when the London session (07:00-12:00 UTC) closes materially lower, the NY-overlap session (13:00-17:00 UTC) continues lower more often than not, so a short entered on the first overlap close below the London low has a positive mean net move over the next 6-24 five-minute bars.
2. The continuation is strongest early in the overlap and decays late in the NY session as London books square up, so a short early-overlap hold (time exit 17:00 UTC) captures the edge.
3. The effect is a session/clock effect, not a first-30-minutes rule, not an opening range, not an overnight move, and not an extreme-move reversal: it follows the current day's London session, so it should appear on USOIL and the other momentum-class instruments.

# Mechanism
Clock/session effect, momentum family. Each centre's desks arrive with accumulated information and positioning to price in: London (07:00-12:00 UTC) sets the day's direction, and when NY desks arrive into the overlap (13:00-17:00 UTC), the deepest liquidity window, they extend the established London move rather than fading it, because new participation, US data flow and cross-market hedging all arrive in the same direction. The edge decays late in NY as London books square up, hence a short early-overlap hold only. Source instrument: RUB-USD on MICEX, explicit trading hours, 2005-2014, liquidity-provider overnight-risk aversion. Target instrument: USOIL.cash (WTI CFD). What differs: oil is a near-24h commodity future/CFD with Brent/WTI London pricing, NYMEX open and 08:30 ET US data prints (13:30 UTC) inside the overlap window, a news-shock risk the FX source does not have; no MICEX-style hard open/close; inventory/weekly EIA regime and contract roll add noise absent in FX. Transfer is a hypothesis to test in the sandbox, not an assumption.

# Entry
Short only. London session 07:00-12:00 UTC on 5-minute bars: London open is the open of the candle evaluated at 07:00 UTC, London close is the close of the candle evaluated at 11:55 UTC; London high/low are the highest high / lowest low over the candles evaluated 07:00-11:55 UTC inclusive (60 candles). London return is London close minus London open. The session counts as materially negative when London return is below minus 0.5 times the 20-day median absolute London-session return (the median over the prior 20 trading days' London returns, computed from the same session definition). In the overlap window 13:00-16:00 UTC, short on the first 5-minute close below the London session low (the previous bar's close must still be at or above the London low, so a break that already happened cannot re-trigger). No entry after 16:00 UTC. No entry on days with a positive London return, and no entry on days that are not materially negative. Maximum 1 trade per day.

# Exits
Stop loss at the London session midpoint, (London high + London low) / 2, fixed at entry. Take profit at entry price minus 1.5 times R, where R is stop loss minus entry price. Time exit: market exit immediately if the position is open at 17:00 UTC. Labels SL / TP / TIME_EXIT.

# Sizing
Risk 1.0% of portfolio equity per trade. Cash risk budget is equity x 0.01. Dollar risk per unit is R x point value (point value from instruments.json for the instrument). Size is max(1, floor(budget / dollar risk per unit)), capped at 0.99 x leveraged buying power / entry close, floored to the lot step (engine plumbing, as in the ORB-30 baseline). Leverage 10 in Stage 5 broker settings.

# Parameters
- london_start_utc: 420 (07:00 UTC)
- london_end_utc: 720 (12:00 UTC)
- entry_start_utc: 780 (13:00 UTC)
- entry_end_utc: 960 (16:00 UTC)
- time_exit_utc: 1020 (17:00 UTC)
- london_thresh_mult: 0.5 (threshold is 0.5 x the 20-day median absolute London-session return)
- median_days: 20 (trading days in the London-return median)
- tp_mult: 1.5 (take profit is 1.5 x R below entry)
- risk_pct: 0.01 (1.0% of equity per trade)
- bar_minutes: 5
- max_trades_daily: 1
- point_val: from instruments.json per instrument (USOIL.cash 100.0, XAUUSD 100.0, BTCUSD 1.0, US100.cash 1.0)
- lot_step: from instruments.json per instrument (0.01 for all 6 active instruments)
- leverage: 10.0 (Stage 5 broker setting)
- bars_per_day: implementation parameter, modal 5-minute bars per UTC day measured from the data, used only to recover prior UTC days inside the JIT kernel (which carries OHLC only, no timestamps): USOIL.cash 264, XAUUSD 264, BTCUSD 276, US100.cash 255. Not a trading-rule parameter.

# Instruments
USOIL.cash (spec instrument, target). Momentum class for Stage 4: USOIL.cash, XAUUSD, BTCUSD, US100.cash. Source instrument RUB-USD on MICEX (Elaut et al. 2018); target USOIL.cash (WTI CFD, proxy for WTI futures CL / USO). What differs is recorded in Mechanism.

# Timeframes
5-minute bars aggregated from M1 data. Sessions in UTC: London 07:00-12:00, overlap entry window 13:00-16:00, time exit 17:00. History 2018-01-01 to 2026-12-03, split sandbox 2018-01-01 to 2020-03-25, validation 2020-03-26 to 2024-03-30, holdout 2024-03-31 to 2026-12-03.
