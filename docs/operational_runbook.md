# Trading Engine — Operational Runbook

How to run the engine, stage by stage, after development is complete.
This is the day-to-day companion to `README.md` and to
`trading-engine-master-development-plan.md`, which is the single source
of truth. If this runbook and the master plan disagree, the master plan wins.

## Before you start anything

- Work in the `Trading_Engine` folder on Windows.
- Do not run backtests or trials on your own. Wait for Aman's go-ahead
  each time. Analysis only, until he moves the phase.
- After each stage, stop and get Aman's approval before the next stage.
- Never edit a frozen spec or a frozen baseline in place. A change is a
  new variant, counted, and it goes through the stage again.
- Never run the holdout more than once for a family. Never re-tune a
  strategy after seeing validation or holdout results.

## 0. Data ingestion — `duckdb_ingest.py`

**When:** Whenever new M1 data arrives, or an instrument is added / restored.

**Steps:**
1. Place one `.parquet` file per instrument in `data/`, named by symbol,
   e.g. `data/US100.cash.parquet`. Each file must contain only
   `timestamp, open, high, low, close`.
2. Check the instrument has an entry in `instruments.json` with
   `db_symbol`, `table_name`, asset class, contract size, and volume limits.
   If it has no registry entry, ingestion will skip it and report why.
3. Run:
   ```bash
   python duckdb_ingest.py
   ```
4. The script scans `data/`, validates each file's schema, and creates or
   replaces one DuckDB table per instrument in `quant_vault.duckdb`,
   ordered by timestamp.
5. When loading finishes, it writes a `.txt` metadata report, e.g.
   `data/ingest_report.txt`, with per instrument: table name, columns and
   types, row count, min / max timestamp, date coverage, gaps, and
   instruments loaded / skipped / failed with reasons.
6. Open the report and check: every active instrument is listed, row counts
   look right, and no instrument is short on history. A short-history
   instrument will fail the Stage 2 split gate later — catch it here.

**If ingestion fails for one instrument:** Fix that file, re-run ingestion.
The other instruments are not affected. Do not delete the old table until
the new one is verified.

## 1. Register a strategy — Stage 1

**When:** A new strategy idea, with a written spec.

**Steps:**
1. Write the spec `.md`: hypothesis, mechanism, entry, exits, sizing,
   parameters, instruments, timeframes. Use `templates/strategy_spec_template.md`.
2. Run:
   ```bash
   python stage1_intake.py <spec>.md
   ```
3. The script checks completeness and internal consistency, proposes a
   family by mechanism only, freezes the spec as the baseline version,
   and writes a Trial Ledger entry. Trial count: 0.
4. If it fails, fix the spec. Do not proceed with an incomplete spec.

## 2. Split the data — Stage 2

**When:** After Stage 1 approval, before any test.

**Steps:**
1. Run:
   ```bash
   python data_split.py
   ```
2. Check the split manifest it writes: sandbox 25% (earliest), validation
   45% (middle), holdout 30% (latest, locked). Same dates across all
   instruments. Boundaries purged with an embargo.
3. Aman confirms the split dates and approves the split. No testing
   starts until he does.
4. If a part is too thin for the strategy's timeframe, the script flags it.
   Adjust the split or the data — do not proceed and hope the leak
   doesn't matter.

## 3. Implement the strategy — Stage 3

**When:** After Stage 2 approval.

**Steps:**
1. Add the strategy class to `strategy.py`, following the existing
   blueprint, exactly as specced. Parameters are the spec values, exactly.
   Return real SL / TP levels, never `None`.
2. Run the smoke test only: a short run on a small slice of sandbox data.
   ```bash
   python main.py configs/config_backtest.json validation
   ```
   Check: the code runs without error, signals trigger when the spec says
   they should, and both logs are written — the original trade log and
   the separate labelled log, one row per closed trade, with a label.
3. Aman reviews the code against the `.md` and approves implementation.
4. The implementation is now frozen as the baseline version. Never edit
   it in place.

**If the smoke test fails:** Fix the code to match the spec. Do not change
the spec to match the code. If the spec needs a value that can't be computed
without look-ahead, stop and send the spec back to Stage 1.

## 4. Explore and diagnose — Stage 4

**When:** After Stage 3 approval. Sandbox only.

**Steps:**
1. Run:
   ```bash
   python exploration.py
   ```
2. Read the exploration report: entry isolation at fixed horizons,
   MFE / MAE, recall (with its independently defined opportunity set),
   the strategy's exploratory distributions, and gross versus net.
3. Entry search: run the baseline entry on the spec instrument, then on
   the other instruments in its class (momentum: US100, BTCUSD, XAUUSD,
   USOIL; mean-reverting: EURUSD, USDJPY), and carry forward ONE
   instrument (best edge; if no edge anywhere, the instrument where it
   performed best, spec instrument as tiebreak). If the baseline entry
   has an edge on the chosen instrument, proceed to step 4. If not,
   Iteration 1 (3–5 new entries, from the paper's observations and
   domain knowledge of the instrument, on that instrument only), then
   Iteration 2 (3–5 new entries) if needed. If more than one entry in
   an iteration shows an edge, select the best. If no entry shows an
   edge after Iteration 2, kill the idea, record it in the ledger, stop.
4. Write down 3–5 variations in `variations.py`, each with a reason tied
   to a diagnostic. Variations are only: parameter value change, filter
   added to an entry. Max 3–5 per mechanism. Only after an entry passes.
5. Aman reviews the report and approves the frozen variations list.
   No validation test starts until he does.

## 5. Validate — Stage 5

**When:** After Stage 4 approval. Validation only.

**Steps:**
1. Check the split manifest: validation dates come from it, not the config,
   baseline name, and the variation list in order.
2. Run:
   ```bash
   python validation.py
   ```
3. It runs the passing entry (the baseline) first, as a single backtest,
   count 0, then each variation once, in order, as a single backtest.
4. Gate per variation: positive expectancy **and** profit factor > 1.0,
   net of costs, without a sharp drop in recall.
5. If a variation passes, it goes to Stage 6. If it fails, record it and
   move to the next variation. Do not invent a new variation.
6. If all variations fail, the strategy is done for this round. Stop.

## 6. Stress test — Stage 6

**When:** Only after a variation passes Stage 5.

**Steps:**
1. Run:
   ```bash
   python sensitivity.py
   python monte_carlo.py
   ```
   Or the combined stress-test entry point, if one is added in development.
2. Sensitivity: vary each parameter a small amount around the selected
   value. Pass = a plateau, not a single peak. Do not pick a new value
   from the sensitivity results — that would be tuning.
3. Monte Carlo: reshuffle the variation's validation trades (500 sims).
   Pass = the result survives reshuffling and is not carried by a handful
   of trades.
4. If either test fails, go back to Stage 5 and test the next variation.
   Trial count does **not** increase. If all remaining variations fail,
   the strategy is done for this round.

## 7. Holdout — Stage 7

**When:** Only after a variation passes Stage 6. Everything frozen.

**Steps:**
1. Confirm the strategy is frozen. No last-minute change.
2. Run:
   ```bash
   python holdout.py
   ```
3. It unlocks the holdout once, runs the frozen strategy exactly once,
   writes both logs, and reports holdout side by side with validation.
4. Aman reviews the report and decides manually whether it held up.
5. If it passed, the strategy goes forward to classifier work later,
   using the labelled log. The holdout is marked as used and can never
   be used as a holdout again for this family.
6. If it failed, the strategy is done for this round. **Do not re-run
   the holdout.** Do not tweak and re-run.

## Routine checks

- **After any backtest:** Run `python run_analysis.py` to generate the
  tearsheet from the original trade log. Check the equity curve and the
  report in `logs/`. The labelled log is for the classifier, not for
  `run_analysis.py`.
- **After any run:** Check the Trial Ledger. The count should match the
  variations actually tested, and the holdout-used flag should match
  reality.
- **If a run produces no signals:** Check the smoke test first, then the
  split dates, then the instrument list in `instruments.json` and
  `target_assets`. Do not change a parameter to "fix" no signals.

## Adding or deleting an instrument

**Add:**
1. Ingest its M1 data as `data/<symbol>.parquet` (OHLC + timestamp only).
2. Add its entry to `instruments.json` — `db_symbol`, table, asset class,
   contract size, volume limits, session.
3. Add it to `target_assets` in `configs/config_backtest.json`.
4. Re-run `duckdb_ingest.py` and check the metadata report. It needs
   enough history for the Stage 2 split gate.

**Delete (from the codebase files — do not archive):**
1. Remove it from `target_assets`.
2. Delete its entry from `"instruments"` in `instruments.json` entirely — no `"archived_instruments"` section, no preserved metadata.
3. Delete its `.parquet` file in `data/` and drop its DuckDB table. That is a table-level operation inside the database — do not move or delete the database file itself; Aman moves it himself.
4. Leave its old backtest logs, split manifest entries, and Trial Ledger
   entries alone — they are the audit trail.

**Never:** Hardcode an instrument name, `db_symbol`, contract size, or
point value in a `.py` file. All of it comes from `instruments.json`
plus `configs/config_backtest.json`.

## Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| `run_analysis.py` says the trade log is missing | Backtest did not run, or the file prefix changed | Re-run `main.py configs/config_backtest.json validation` and check `logs/` |
| Strategy returns no trades | Split dates wrong, instrument not in `target_assets`, or entry never triggers on that data | Check the split manifest, `instruments.json`, and the smoke test |
| Label is empty on a closed trade | An exit fired that is not in the spec's exit set, or the close was a forced flatten | Check the exit set in the spec and the flatten logic in `trading_engine.py` |
| Holdout refuses to run | Holdout already used for this family, or strategy not frozen | Check the Trial Ledger. Do not force a second run. |
| Sensitivity shows a single peak | Selected parameter was fitted to validation noise | Go back to the remaining variations. Do not pick a nearby value. |
| Ingestion skips an instrument | No registry entry, or schema missing `timestamp, open, high, low, close` | Fix `instruments.json` or the `.parquet` file, re-run ingestion |
