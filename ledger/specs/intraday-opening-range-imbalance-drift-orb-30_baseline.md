<!-- FROZEN BASELINE SPEC — do not edit in place. -->
<!-- strategy_id: intraday-opening-range-imbalance-drift-orb-30 -->
<!-- family_id: large-overnight-order-backlogs-restricted-to-tra-d30a358e -->
<!-- spec_version: baseline -->
<!-- content_sha256: 8bd08ecfd6dfd70d1b4b7a7ee191b3abbfbee15b765a698680128cb287536c39 -->
<!-- baseline_strategy.md -->
# STRATEGY: Intraday Opening Range Imbalance Drift (ORB-30)
SOURCE: Matteo Conte / Chart Fanatics (YouTube) & Gao, Han, Li, Zhou (2018, JFE)[cite: 1]
CATEGORY: Momentum / Slow Information Diffusion & Institutional Execution Slicing[cite: 1]
HYPOTHESIS: Large overnight order backlogs restricted to trading at cash open create
            an inventory imbalance in the first 30 minutes that cannot be absorbed
            immediately, driving directional momentum into the remainder of the session[cite: 1].
PREDICTS: Directional persistence following an opening range breakout is significantly
          stronger on the long side than the short side, and scales positively with
          opening range volume and volatility[cite: 1].

DATA REQUIRED:
  - Instruments: CME NQ (E-mini Nasdaq 100) or ES (E-mini S&P 500)
  - Timeframe: 1-minute and 5-minute continuous futures (back-adjusted for rolls)
  - History: 2015-01-01 to 2026-06-30
  - Session: US Regular Trading Hours (09:30–16:00 ET)

SIGNAL GENERATION:
  - From 09:30:00 to 09:59:59 ET:
      OR_High = highest(High, 09:30–10:00)
      OR_Low  = lowest(Low, 09:30–10:00)
      OR_Width = OR_High - OR_Low

ENTRY:
  - Long Only: From 10:00:00 ET until 14:00:00 ET, enter LONG on the first bar CLOSE > OR_High.
  - Condition: Max 1 entry per trading day. No re-entries on the same day.

EXIT:
  - Stop Loss: Hard stop placed at OR_Low immediately upon fill[cite: 1].
  - Take Profit: Limit order placed at OR_High + (1.5 * OR_Width).
  - Time Stop: If position is open at 15:30:00 ET, market exit immediately[cite: 1].

POSITION SIZING:
  - Percentage Equity Volatility-Targeted Risk:
      Risk_Pct = 0.01  # 1.0% portfolio equity risk per trade
      Cash_Risk_Budget = Portfolio_Equity * Risk_Pct
      Dollar_Risk_Per_Contract = OR_Width * Point_Value  # OR_Width = OR_High - OR_Low
      Position_Size = max(1, floor(Cash_Risk_Budget / Dollar_Risk_Per_Contract))

PARAMETERS:
  - Opening Range Window:
      Tested value = 30 minutes (09:30–10:00 ET)
  - Risk Percentage per Trade:
      Tested value = 1.0%
  - Take-Profit Multiple:
      Tested value = 1.5x OR_Width
  - Time Exit Cutoff:
      Tested value = 15:30 ET
  - Entry Window Expiry:
      Tested value = 14:00 ET

VERDICT: [X] Promote to Stage 2[cite: 2]