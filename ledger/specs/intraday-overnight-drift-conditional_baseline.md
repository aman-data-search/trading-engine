<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-overnight-drift-conditional -->
<!-- family_id: dealer-inventory-risk-with-time-varying-risk-bea-7c05a6a7 -->
<!-- spec_version: baseline -->
<!-- content_sha256: 5c9da1eea53c06174e7a887f2b0da690009ab0b3a8a7b72aa994f19f3be5a44a -->
# Strategy name
Intraday Overnight Drift Conditional

# Source
Boyarchenko, Larsen & Whelan (2020, rev. 2022), "The Overnight Drift", NY Fed Staff Report 917, https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr917.pdf (verified open, free). The paper documents large positive U.S. equity returns during the opening hours of European markets, 2:00-3:00 ET, averaging 1.48 basis points per day (3.7% annualised), and attributes them to overnight resolution of end-of-day order imbalances: market makers absorb selling, bear inventory risk overnight, and are compensated when new participants arrive at the European open.

# Hypothesis
1. On the carried momentum-class instrument, the 02:00-03:00 ET long entry taken only after a down prior day shows a positive average move net of 1 bp round-trip costs at the 60-bar (03:00 ET) horizon greater than 0.05R, where R is 0.10% of the entry price.
2. The fixed payoff (risk 1R, time exit 03:00 ET, no take profit) produces positive expectancy and profit factor greater than 1.0 net of costs on validation.
3. Recall: the entry catches a material share of the upward >=R opportunities in the 02:00-03:00 ET window (opportunities defined from price alone, Section 3.7), recognising that the down-day filter caps recall near the share of down days.

# Mechanism
Dealer inventory risk with time-varying risk-bearing capacity (Grossman & Miller 1988; Danielsson, Shin & Zigrand 2004; Adrian & Shin 2010, 2014a, as in the paper). Selling pressure during the U.S. day leaves market makers net long (they bought the imbalance) and bearing inventory risk overnight; they demand compensation, so prices drift up when new participants arrive at the European open (02:00-03:00 ET). The reaction is asymmetric: sell-offs produce robust positive overnight reversals, while reversals following rallies are much more modest, because dealer VaR constraints bind harder after sell-offs (negative end-of-day imbalances are associated with positive changes in return variance — the leverage effect). That asymmetry is why the baseline is the CONDITIONAL version (long only after a down day), not the unconditional long. This is a mean-reversion of the prior day's order imbalance resolved in one hour — NOT lagged same-slot autocorrelation: Heston et al. (2010) same-slot periodicity is a return in a slot predicting the return in the SAME slot on later days; here a prior-day RETURN predicts a NEXT-DAY drift in a fixed clock window, with the mechanism (inventory resolution) rather than the slot itself doing the work. Distinct from ORB-30 (opening range), noise-band / noise-area breakout (band exit), morning-to-close momentum (Gao 2018), rest-of-day gamma hedging (Baltussen 2021), abnormal-day continuation (Caporale & Plastun 2020), VWAP pullback, turn-of-the-month, time-series momentum (multi-session return sign), and dual MA crossover (two averages of the same series). One mechanism = one family: dealer-inventory overnight reversal after down days. Source instrument: S&P 500 e-mini futures. Target instrument: US100.cash (NQ / QQQ proxy). Why it should transfer: same U.S. equity index futures microstructure, same European-open participant arrival, same dealer inventory mechanism; Nasdaq-100 is more volatile than the S&P 500, so the drift and the risk should both scale up, not disappear. What differs: index (Nasdaq-100 vs S&P 500), CFD vs futures, 1 bp round-trip costs, and the prior-day close is defined from our M1 bars (last bar of the ET calendar day) rather than the futures daily close. DST nuance (paper Section 5): in the ~3 weeks a year when U.S.-Europe DST is asynchronous, the drift shifts to 04:00-05:00 ET; that is a VARIANT (a filter / window shift), not the baseline — the baseline window is fixed at 02:00-03:00 ET all year. CAVEAT (spec): the paper's unconditional long 02:00-03:00 earns Sharpe 1.1 pre-cost but Sharpe -0.5 after bid-ask spreads; the idea lives or dies on the conditional (down-day) filter and on 1 bp costs. A quick pre-spec scale check on the US100 sandbox (not a test, only a scale sanity check for the risk unit): the 02:00-03:00 move averages +0.29 bp unconditional with SD 21.5 bp, and the median M1 ATR(14) at 02:00 ET is 1.76 bp — so an ATR(14)-M1 stop (~2 bp) would be stopped out by noise constantly, and the risk unit is set at 0.10% of entry price (10 bp), about half the hour's SD, so the stop is a catastrophic stop and the time exit does the work.

# Entry
LONG only. 1-minute bars. The signal is computed once per ET day, on the first M1 bar whose ET minute lies in [02:00, 03:00) — normally the bar closing at 02:00 ET (minute_et 120). Let C(d) be the close of the last M1 bar of ET calendar day d. The prior-day return is ret = C(d-1) / C(d-2) - 1, where d is the current ET day. If ret < 0, enter LONG; if ret >= 0, no trade. The fill is at the next bar's open (engine convention). Maximum 1 trade per day; maximum 1 position at a time. ASSUMPTIONS (documented): the ET calendar day is the kernel's ET day (curr_day_id); C(d) is the last M1 bar before ET midnight, whatever time that bar carries — on Mondays d-1 is Sunday (a partial session, 17:00-24:00 ET) and d-2 is Friday, so Monday's filter compares the Sunday-partial close with the Friday close; on a spring-forward day there is no 02:00 bar, so no trade fires that day; on a fall-back day the first 02:00 bar fires. The kernel locates C(d-1) and C(d-2) by counting M1 bars since the last ET-day boundaries (a bar-count register, exact once two full day boundaries have been seen after the run starts); the Python mirror replicates that register bar for bar.

# Exits
Stop loss: entry close x (1 - 0.001), i.e. entry minus R where R = 0.10% of the entry close (sl_pct 0.001). Checked on the bar close only (engine convention). Take profit: none — there is no take-profit level in this strategy; the kernel returns take_profit = entry + 10 x R as a plumbing sentinel required by register_baseline (which rejects tp = 0), the kernel never checks it, and EXIT_TP is never returned. The labelled log's Take_Profit column therefore carries this sentinel, not a traded level. Time exit: flat at 03:00 ET (first bar with minute_et >= 180, checked before the stop loss on that bar, engine convention); any position still open at the next ET day boundary is flattened as a time exit. Labels are exactly SL and TIME_EXIT. R = sl_pct x entry close.

# Sizing
Risk 1.0% of equity per trade (volatility targeting). Cash risk budget = equity x 0.01. Dollar risk per unit = R x point value (from instruments.json for the traded instrument), where R = sl_pct x entry close. Position size = cash risk budget / dollar risk per unit, floored, minimum 1.0 unit, capped at 0.99 x allocated equity / entry close floored to the lot step (purchasing-power cap, same convention as ORB-30 and ideas 1-2). Size moves inversely with price so dollar risk stays 1% of equity. Standard engine sizing applies. No leverage beyond the engine's purchasing-power cap.

# Parameters
- entry_start_et: 120 (02:00 ET, entry window opens; entry bar)
- entry_end_et: 180 (03:00 ET, entry window closes, exclusive)
- time_exit_et: 180 (03:00 ET, time exit cutoff)
- sl_pct: 0.001 (stop loss = 0.10% below entry close; R = sl_pct x entry close)
- tp_sentinel_mult: 10.0 (plumbing only: take_profit returned = entry + tp_sentinel_mult x R; no traded take profit, kernel never checks it)
- risk_pct: 0.01 (1% of equity per trade)
- bar_minutes: 1
- lookback_bars: 3000 (kernel OHLC window; covers ~2 ET days of M1 bars plus margin, so the bar-count register can locate the prior two day closes)
- max_trades_daily: 1
- point_val: 1.0 (US100.cash; resolved from instruments.json per instrument at runtime)
- lot_step: 0.01
- leverage: 10.0

# Instruments
Momentum class: US100.cash (spec instrument; source S&P 500 e-mini futures, target NQ proxy), BTCUSD, XAUUSD, USOIL.cash. The entry search tests the baseline entry on the spec instrument first, then the other momentum instruments, and carries forward ONE instrument (best edge, or if no edge best performer by exploration diagnostics with spec instrument as tiebreak). Source instrument: S&P 500 e-mini futures in the paper; target US100.cash (NQ/QQQ proxy). What differs: CFD vs futures, Nasdaq-100 vs S&P 500, 1 bp round-trip costs, prior-day close from M1 bars.

# Timeframes
1-minute bars; entry once per ET day in the 02:00-03:00 ET window; time exit 03:00 ET. History 2018-01-01 to 2026-12-03 (data starts 2018-01-01; splits built from real data in Stage 2).
