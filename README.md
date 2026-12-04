# Trading Engine — README

## What this is

A Python backtesting engine (V3.9) for developing systematic trading strategies
without overfitting them. It backtests strategies on historical M1 CFD data,
records true trade labels for a Supervised Classifier to use later, and tests
each strategy through a disciplined 7-stage workflow before it is ever trusted.

It does **not** train the classifier, run incubation, or trade live. Those are
separate work, out of scope for this project.

## The two problems it solves

1. **No true labels.** Strategies used to return `stop_loss` and `take_profit`
   as `None`, so the trade log only had realised PnL. A classifier had to guess
   the label from PnL sign and exit time — wrong about 1 in 10 times. The engine
   now records the actual stop / take-profit levels at entry, and constructs the
   label after the trade closes, from whichever exit hit first.
2. **No disciplined optimisation.** The engine now has entry-isolation diagnosis,
   pre-registered variations, trial counting, sensitivity and Monte Carlo gates,
   and a locked holdout — so a strategy cannot be tuned until its backtest
   looks good.

## The 7-stage workflow

1. **Intake and Registration** — write the spec, register it by mechanism,
   freeze it as the baseline version. Trial count: 0.
2. **Data Split and Protection** — chronological split, 25% sandbox /
   45% validation / 30% locked holdout. Sandbox is diagnosis only, validation
   is single backtests only, holdout is run once, at the end.
3. **Implementation** — translate the spec into code, exactly as written.
   Smoke test only. Labels are recorded here.
4. **Exploration and Diagnosis** — on the sandbox only: entry isolation,
   MFE / MAE, recall, and the strategy's exploratory distributions. Then write
   down 3–5 variations, with a reason for each.
5. **Validation** — baseline first (count 0), then each variation once, in
   order. Gate: positive expectancy and profit factor > 1.0, net of costs,
   without a sharp drop in recall.
6. **Stress Tests** — `sensitivity.py` (is it a plateau or a single peak?)
   and `monte_carlo.py` (is it skill or luck?). A failure sends you back to
   the remaining variations, with the trial count unchanged.
7. **Holdout** — the frozen strategy is run exactly once on locked data.
   You decide manually whether it held up. No re-run.

Full detail, standing rules, and the step-by-step development plan are in
`trading-engine-master-development-plan.md`. That document is the single
source of truth. This README is a summary, not a replacement for it.

## Standing rules (short version)

- A family is the same underlying **mechanism only**. Same market or same
  data does not make a family; a different market does not make a new one.
- Only trying a variation counts as a trial. A run is not a trial.
  Baseline validation run: count 0. A variation failing a stress test:
  count unchanged.
- Variations are only three things: parameter value change, filter added
  to an entry, or entry change / tweak. Max 3–5 per mechanism.
- No parameter tuning on validation. No walk-forward testing.
- Labels are built **after** the trade closes, from whichever exit hit
  first. 2 exits = 2 possible labels, 3 exits = 3 possible labels.
- The labelled trade log is a **separate** file, one row per closed trade,
  no round-trip entries. `run_analysis.py` keeps using the original log.
- Success is decided by Aman manually, not written into the spec.

## Instruments and data

- Active universe is defined in `configs/instruments.json` and `target_assets` in
  `configs/config_backtest.json`. `configs/instruments.json` is the registry — `db_symbol`,
  table, asset class, contract size, volume limits. No instrument name,
  `db_symbol`, contract size, or point value should be hardcoded in a `.py`
  file; all of it comes from config.
- Data is M1 OHLC + timestamp, per instrument. Baseline strategies use
  OHLC + time only. Spread, volume, and fundamentals belong only as
  features for the classifier or regime clustering models, and spread is
  still a cost in PnL.
- Data layout: one `.parquet` file per instrument in `data/`, loaded by
  `duckdb_ingest.py` into its own DuckDB table. The registry
  (`configs/instruments.json`) is the only source of truth for which table belongs
  to which instrument. See `docs/operational_runbook.md` for the operational steps.

## File structure

| File | Role |
|---|---|
| `main.py` | Entry point. Runs backtests, exports trade log and equity curve. |
| `trading_engine.py` | JIT backtest kernels + Python fallback, broker, trade ledger. |
| `strategy.py` | Strategy classes. Must return real SL / TP levels, not `None`. |
| `data_handler.py` | Split-aware data loading. Refuses holdout until unlocked. |
| `data_split.py` | Chronological 25 / 45 / 30 split, purge / embargo, holdout lock. |
| `duckdb_ingest.py` | Loads per-instrument `.parquet` files from `data/` into DuckDB. |
| `extract_metadata.py` | Refreshes contract / volume metadata in the registry from MT5. |
| `stage1_intake.py` | Parses / validates a spec, proposes a family, freezes it. |
| `templates/strategy_spec_template.md` | The 10-field spec template Stage 1 intake validates against. |
| `trial_ledger.py` | Trial Ledger writer / reader (writes `trial_ledger.json` in `runs/orb30/state/`). Family by mechanism, trial count. |
| `exploration.py` | Sandbox diagnostics: entry isolation, MFE / MAE, recall. |
| `variations.py` | Frozen list of 3–5 variations, each with a reason. |
| `validation.py` | Baseline first, then variations once each, gate check. |
| `sensitivity.py` | Parameter stability around the selected values. |
| `monte_carlo.py` | Trade reshuffling, 500 simulations. |
| `holdout.py` | Unlocks holdout once, runs the frozen strategy once. |
| `labeled_trade_log.py` | Writes the separate labelled trade log. |
| `run_analysis.py` | Analysis entry point. **Do not modify.** |
| `tearsheet.py` | Tearsheet. **Do not modify.** |
| `m2m_generator.py` | M2M equity reconstruction. **Do not delete.** |
| `configs/config_backtest.json` | Backtest config, `target_assets`. Dates come from the split manifest, not the config. |
| `configs/config_live.json` | Live config. No change needed for the 7 stages. |
| `configs/instruments.json` | Instrument registry. The only source of truth for instruments. |
| `core_interfaces.py` | Shared interfaces / base classes for the engine. |
| `regime.py` | Regime clustering support for later classifier work; not used by the 7 stages. |
| `execution_handler.py` | Execution handling for forward / live runs. |
| `mt5_shadow_broker.py` | MT5 broker interface (shadow / paper). |
| `portfolio_allocator.py` | Portfolio allocation across strategies. |
| `docs/ORB_baseline_strategy.md` | The ORB baseline strategy spec (the worked example). |
| `framework/edge_extraction_framework_v1.md` | Edge extraction framework notes (research background). |
| `framework/edge_extraction_workflow.md` | Edge extraction workflow notes (research background). |
| `requirements-a3918435.txt` | Pinned Python dependencies. |
| `configs/risk_mandates.json` | Investor risk mandates. |
| `env.example` | Environment variable template. |
| `trading-engine-master-development-plan.md` | Master development plan (in the workspace, alongside this folder). |
| `docs/operational_runbook.md` | How to run each stage, day to day. |

## Quick start

```bash
# 0. Set up the environment (once)
python -m venv venv
venv\Scripts\activate
pip install -r requirements-a3918435.txt

# 1. Ingest data (per-instrument .parquet files in data/)
python duckdb_ingest.py

# 2. Register a strategy spec
python stage1_intake.py docs/ORB_baseline_strategy.md

# 3. Split the data
python data_split.py

# 4. Run a backtest (baseline)
python main.py configs/config_backtest.json validation

# 5. Analyse the run (original trade log, unchanged)
python run_analysis.py
```

See `docs/operational_runbook.md` for the full stage-by-stage runbook, including
what to do when a stage fails.

## Outputs

- `logs/single_run_*_trade_log.csv` — original trade log, open / close rows,
  used by `run_analysis.py`.
- `logs/single_run_*_labeled_trade_log.csv` — separate labelled log, one row
  per closed trade, with `Label` built at close from whichever exit hit first.
- `logs/single_run_*_equity_curve.csv` — equity curve.
- Split manifest, exploration report, validation report, stress test report,
  holdout report — one per stage, as described in the master plan.
