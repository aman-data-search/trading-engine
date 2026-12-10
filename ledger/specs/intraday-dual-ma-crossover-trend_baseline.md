<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-dual-ma-crossover-trend -->
<!-- family_id: dual-moving-average-crossover-a-fast-moving-aver-c3e6e88a -->
<!-- spec_version: baseline -->
<!-- content_sha256: ebf69f2ad7d8f76ef39edeb94b09061671055faf2e20ddc0a545161c07d4a64c -->
# Strategy name
Intraday Dual MA Crossover Trend

# Source
Brock, Lakonishok & LeBaron (1992), "Simple Technical Trading Rules and the Stochastic Properties of Stock Returns", Journal of Finance 47(5), 1731-1764, http://www.technicalanalysis.org.uk/support-and-resistance/BrockLakonishokLeBaron1992.pdf (verified open, free). The paper documents that moving-average crossover rules (a fast average crossing a slow average, with a 1% band) earned statistically and economically significant returns on the Dow Jones 1897-1986.

# Hypothesis
1. On the carried momentum-class instrument, a fast 5-minute moving average crossing above (below) a slow 5-minute moving average by more than a 1% band predicts continuation in that direction: entries in the crossover direction show a positive average move net of 1 bp round-trip costs at the 20-bar (100-minute) horizon greater than 0.05R.
2. The fixed payoff (risk 1 x ATR(14), target 1.5 x ATR(14), time exit 15:55 ET) produces positive expectancy and profit factor greater than 1.0 net of costs on validation.
3. The edge is direction-symmetric (works long and short), since the mechanism (a shift in the supply/demand balance that persists) does not depend on direction.

# Mechanism
Dual moving-average crossover: a fast moving average crossing above a slow moving average signals a shift in the supply/demand balance that persists via slow information diffusion and trend-following flows — the fast average reacts to the new balance first, the slow average lags, and the gap between them measures the trend's strength while it lasts. A 1% band around the slow average suppresses whipsaw from crossings that are mere noise. This is NOT time-series momentum (idea 1 of this batch: the sign of a multi-session past return, not the relative position of two averages of the same price series), NOT an opening-range mechanism (no overnight range, no 09:30-10:00 range breakout — distinct from ORB-30), NOT a band breakout (no noise area to exit — distinct from the noise-band family), NOT a morning-to-close mechanism (no first-half-hour return predicting the last half-hour — distinct from Gao 2018), NOT a pullback into a session mean (distinct from the VWAP pullback family), NOT an abnormal-day continuation (no single-day abnormal move), NOT same-slot periodicity, NOT turn-of-the-month, NOT rest-of-day gamma hedging. One mechanism = one family: the fast-over-slow moving-average crossover with a band. Source instrument: Dow Jones Industrial Average, daily data 1897-1986. Target instrument: US100.cash (NQ / QQQ proxy). Why it should transfer: same underlying index-futures market structure, same slow-diffusion investor behaviour, same trend-following flows. What differs: our data is CFD OHLC + timestamp only on 5-minute bars (the paper is daily); our costs are 1 bp round trip; our session is the RTH cash session only.

# Entry
BOTH directions (long and short). Session 09:30-16:00 ET, 5-minute bars. Let FAST be the simple moving average of the last 20 closes (5-minute bars) and SLOW the simple moving average of the last 100 closes, both ending at the current bar. Long zone: FAST > SLOW x 1.01. Short zone: FAST < SLOW x 0.99. Otherwise neutral. A LONG entry fires at the close of the first bar inside the entry window 09:30-15:30 ET on which the market enters the long zone (previous bar not in the long zone, current bar in the long zone). A SHORT entry fires symmetrically on entering the short zone. The fill is at the next bar's open (engine convention). Maximum 1 trade per day; maximum 1 position at a time; no new entry while a position is open. ASSUMPTIONS (documented): the moving averages are simple (unweighted) averages of closes; the crossover is evaluated on the bar close only, never intrabar; a crossover that occurs outside the entry window (including overnight) does not fire — the zone state is still tracked, so the next in-window bar in the same zone is not a fresh crossover.

# Exits
Stop loss: 1 x ATR(14) against the entry (long: entry - 1 x ATR(14); short: entry + 1 x ATR(14)). Take profit: 1.5 x ATR(14) in favour of the entry (long: entry + 1.5 x ATR(14); short: entry - 1.5 x ATR(14)). Time exit: flat at 15:55 ET no matter what; any position still open at the next ET day boundary is flattened as a time exit. Labels are exactly SL, TP and TIME_EXIT. ATR(14) is the trailing 14-bar ATR on 5-minute bars at the entry bar. R = 1 x ATR(14).

# Sizing
Risk 1.0% of equity per trade (volatility targeting). Cash risk budget = equity x 0.01. Dollar risk per unit = 1 x ATR(14) in points x point value (from instruments.json for the traded instrument). Position size = cash risk budget / dollar risk per unit, floored, minimum 1.0 unit, capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as idea 1 and ORB-30). Size moves inversely with ATR so dollar risk stays 1% of equity. Standard engine sizing applies. No leverage beyond the engine's purchasing-power cap.

# Parameters
- session_start_et: 570 (09:30 ET, cash open; entry window opens)
- entry_start_et: 570 (09:30 ET, entry window opens)
- entry_end_et: 930 (15:30 ET, entry window closes)
- time_exit_et: 955 (15:55 ET, time exit cutoff)
- risk_pct: 0.01 (1% of equity per trade)
- fast_window: 20 (fast moving average, 5-minute closes)
- slow_window: 100 (slow moving average, 5-minute closes)
- band_pct: 0.01 (1% band around the slow average; long needs FAST > SLOW x 1.01, short needs FAST < SLOW x 0.99)
- lookback_bars: 150 (kernel OHLC window; covers the slow 100-bar average plus the ATR window plus margin)
- atr_window: 14 (ATR(14) for the stop and target, 5-minute bars)
- sl_mult: 1.0 (stop loss = sl_mult x ATR(14))
- tp_mult: 1.5 (take profit = tp_mult x ATR(14))
- bar_minutes: 5
- max_trades_daily: 1
- point_val: 1.0 (US100.cash; resolved from instruments.json per instrument at runtime)
- lot_step: 0.01
- leverage: 10.0

# Instruments
Momentum class: US100.cash (spec instrument; source NQ futures / QQQ), BTCUSD, XAUUSD, USOIL.cash. The entry search tests the baseline entry on the spec instrument first, then the other momentum instruments, and carries forward ONE instrument (best edge, or if no edge best performer by exploration diagnostics with spec instrument as tiebreak). Source instrument: Dow Jones Industrial Average (daily, 1897-1986); target US100.cash (NQ/QQQ proxy). What differs: CFD vs index, 5-minute bars vs daily data, 1 bp round-trip costs, RTH session only.

# Timeframes
5-minute bars; session 09:30-16:00 ET; entry window 09:30-15:30 ET; time exit 15:55 ET. History 2018-01-01 to 2026-12-03 (data starts 2018-01-01; splits built from real data in Stage 2).

# Caveat
Post-1993 re-tests of Brock, Lakonishok & LeBaron find the moving-average edge decayed substantially out of sample (the paper's own sub-periods show weaker results after the 1960s, and later studies find the rules largely unprofitable after transaction costs on modern data). This is a documented decay warning, not a verdict: the workflow's Stage 5 gate will judge the rule on our data and costs.
