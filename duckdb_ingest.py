"""Module: DuckDB Parquet Ingestion — one table per instrument + metadata report
File Name: duckdb_ingest.py
Role: Scans data/ for single-instrument .parquet files (OHLC + timestamp only),
loads each into its own DuckDB table, and writes a .txt metadata report.

Design (master plan v2.4, Step 18, Section 3.11):
- One .parquet file per instrument in data/, e.g. data/US100.cash.parquet.
- The filename maps to an instrument via instruments.json (registry key first,
  then db_symbol as a fallback).
- Each instrument gets its own DuckDB table, named from the instrument's
  table_name in instruments.json. The registry is the only source of truth
  for table names.
- Legacy registry rows all share table_name "master_cfds_M1" (the old single
  table). A shared name cannot give one table per instrument, so when a
  table_name is used by more than one instrument the script derives a
  distinct name from the instrument id (<sanitized-id>_m1, e.g. US100.cash
  -> us100_cash_m1) and writes the derived names back into instruments.json,
  so the registry stays the single source of truth and data_handler.py /
  main.py read the same tables this script created. Already-distinct names
  are left untouched and the registry is not rewritten.
- Schema is validated before load: timestamp, open, high, low, close must
  all be present (extra columns are ignored — only the five are selected).
  A file with no registry entry or a missing/invalid column is skipped and
  reported; it does not stop the other instruments loading.
- The old master_data table is kept until row counts are verified against
  the new per-instrument tables, then dropped. If verification fails or
  master_data cannot be compared, it is kept and the report says why.
- No .parquet file in the project root is read. Only data/ is scanned.
- Pure DuckDB + standard library. No pandas / PyArrow dependency.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

import duckdb

REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close")
NUMERIC_TYPES = (
    "DOUBLE", "FLOAT", "REAL", "INTEGER", "BIGINT", "SMALLINT",
    "TINYINT", "HUGEINT", "DECIMAL", "NUMERIC",
)
LEGACY_TABLE = "master_data"
DEFAULT_DB = "quant_vault.duckdb"
DEFAULT_DATA_DIR = "data"
DEFAULT_REGISTRY = os.path.join("configs", "instruments.json")
DEFAULT_REPORT = os.path.join("data", "ingest_report.txt")


def _quote_ident(name):
    """Quote a DuckDB identifier with double quotes."""
    return '"' + str(name).replace('"', '""') + '"'


def _quote_literal(value):
    """Quote a string literal for DuckDB SQL (single quotes doubled)."""
    return "'" + str(value).replace("'", "''") + "'"


def _sanitize_table_name(instrument_id):
    """Derive a distinct per-instrument table name from the instrument id.

    Lowercase, non-alphanumeric runs become a single underscore, then a
    "_m1" suffix: "US100.cash" -> "us100_cash_m1", "XAUUSD" -> "xauusd_m1".
    """
    base = re.sub(r"[^a-z0-9]+", "_", str(instrument_id).lower()).strip("_")
    return base + "_m1"


def _load_registry(registry_path):
    """Load instruments.json; returns the {instrument_id: entry} dict."""
    with open(registry_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    instruments = data.get("instruments", {})
    if not isinstance(instruments, dict) or not instruments:
        raise ValueError("Registry %r has no instruments" % registry_path)
    return data, instruments


def _resolve_table_names(instruments):
    """Return (table_names, derived) for every instrument in the registry.

    A registry table_name used by exactly one instrument is used as-is.
    A table_name shared by more than one instrument (the legacy
    "master_cfds_M1" case) is replaced by a distinct name derived from the
    instrument id. ``derived`` lists the instrument ids whose name was
    derived, so the caller can persist the fix back into the registry.
    """
    counts = {}
    for entry in instruments.values():
        name = entry.get("table_name") or ""
        counts[name] = counts.get(name, 0) + 1
    table_names = {}
    derived = []
    for instrument_id, entry in instruments.items():
        name = entry.get("table_name") or ""
        if name and counts[name] == 1:
            table_names[instrument_id] = name
        else:
            table_names[instrument_id] = _sanitize_table_name(instrument_id)
            derived.append(instrument_id)
    return table_names, derived


def _persist_registry(registry_path, registry_data, instruments, table_names, derived):
    """Write derived table names back into instruments.json (only if any).

    Returns True when the file was rewritten. Already-distinct names are
    untouched. Formatting is kept at 4-space indent, matching the file.
    """
    if not derived:
        return False
    for instrument_id in derived:
        instruments[instrument_id]["table_name"] = table_names[instrument_id]
    with open(registry_path, "w", encoding="utf-8") as f:
        json.dump(registry_data, f, indent=4, ensure_ascii=False)
        f.write("\n")
    return True


def _map_file_to_instrument(filename, instruments):
    """Map a .parquet filename to an instrument id, or None.

    The stem is tried as a registry key first, then as a db_symbol.
    """
    stem = filename[:-len(".parquet")] if filename.endswith(".parquet") else filename
    if stem in instruments:
        return stem
    for instrument_id, entry in instruments.items():
        if entry.get("db_symbol") == stem:
            return instrument_id
    return None


def _read_parquet_columns(conn, parquet_path):
    """Return {column_name: column_type} for a parquet file, via LIMIT 0."""
    cursor = conn.execute(
        "SELECT * FROM read_parquet(%s) LIMIT 0" % _quote_literal(parquet_path)
    )
    return {d[0]: d[1] for d in cursor.description}


def _validate_schema(columns):
    """Check the required OHLC + timestamp schema. Returns an error or None."""
    for col in REQUIRED_COLUMNS:
        if col not in columns:
            return "missing required column %r" % col
    ts_type = str(columns["timestamp"]).upper()
    if "TIMESTAMP" not in ts_type:
        return "timestamp column has type %r, not TIMESTAMP" % columns["timestamp"]
    for col in ("open", "high", "low", "close"):
        col_type = str(columns[col]).upper()
        if not any(t in col_type for t in NUMERIC_TYPES):
            return "%s column has non-numeric type %r" % (col, columns[col])
    return None


def _table_stats(conn, table_name):
    """Row count, min/max timestamp, distinct dates, duplicates, gaps."""
    q = _quote_ident(table_name)
    rows, distinct_ts = conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT timestamp) FROM %s" % q
    ).fetchone()
    min_ts, max_ts = conn.execute(
        "SELECT MIN(timestamp), MAX(timestamp) FROM %s" % q
    ).fetchone()
    distinct_dates = conn.execute(
        "SELECT COUNT(DISTINCT CAST(timestamp AS DATE)) FROM %s" % q
    ).fetchone()[0]
    gap_rows = conn.execute(
        "SELECT date_diff('minute', prev_ts, timestamp) AS gap_min, prev_ts, timestamp "
        "FROM (SELECT timestamp, LAG(timestamp) OVER (ORDER BY timestamp) AS prev_ts "
        "FROM %s) WHERE prev_ts IS NOT NULL ORDER BY gap_min DESC LIMIT 1" % q
    ).fetchall()
    gaps_over_60 = conn.execute(
        "SELECT COUNT(*) FROM (SELECT date_diff('minute', LAG(timestamp) "
        "OVER (ORDER BY timestamp), timestamp) AS gap_min FROM %s) "
        "WHERE gap_min > 60" % q
    ).fetchone()[0]
    if gap_rows and gap_rows[0][0] is not None:
        max_gap_min, gap_from, gap_to = gap_rows[0]
    else:
        max_gap_min, gap_from, gap_to = 0, None, None
    span_days = None
    if min_ts is not None and max_ts is not None:
        span_days = (max_ts - min_ts).total_seconds() / 86400.0
    return {
        "rows": rows,
        "duplicates": rows - distinct_ts,
        "min_ts": min_ts,
        "max_ts": max_ts,
        "span_days": span_days,
        "distinct_dates": distinct_dates,
        "max_gap_min": max_gap_min,
        "gap_from": gap_from,
        "gap_to": gap_to,
        "gaps_over_60": gaps_over_60,
    }


def _describe_table(conn, table_name):
    """Return [(column_name, column_type)] for an existing table."""
    return [
        (row[0], row[1])
        for row in conn.execute("DESCRIBE %s" % _quote_ident(table_name)).fetchall()
    ]


def _legacy_master_data_check(conn, table_names, instruments, loaded_ids):
    """Verify the old master_data table against the new tables, then drop it.

    Returns a one-line status string. master_data is dropped only when every
    instrument's new-table row count equals its row count in master_data
    (matched on the Symbol column against db_symbol) AND every instrument
    was loaded. Otherwise it is kept and the reason is reported. If
    master_data does not exist, nothing is dropped. Instruments that were
    not loaded are never queried — their tables do not exist.
    """
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main'"
        ).fetchall()
    }
    if LEGACY_TABLE not in tables:
        return "absent (no legacy table present, nothing to drop)"
    legacy_cols = {name for name, _ in _describe_table(conn, LEGACY_TABLE)}
    symbol_col = (
        "Symbol" if "Symbol" in legacy_cols
        else ("symbol" if "symbol" in legacy_cols else None)
    )
    if symbol_col is None:
        return "kept (no Symbol column in master_data, cannot compare row counts)"
    mismatches = []
    compared = 0
    for instrument_id in sorted(loaded_ids):
        table_name = table_names[instrument_id]
        entry = instruments[instrument_id]
        db_symbol = entry.get("db_symbol", instrument_id)
        new_count = conn.execute(
            "SELECT COUNT(*) FROM %s" % _quote_ident(table_name)
        ).fetchone()[0]
        old_count = conn.execute(
            "SELECT COUNT(*) FROM %s WHERE %s = ?"
            % (_quote_ident(LEGACY_TABLE), _quote_ident(symbol_col)),
            [db_symbol],
        ).fetchone()[0]
        compared += 1
        if new_count != old_count:
            mismatches.append(
                "%s: new=%d legacy=%d" % (instrument_id, new_count, old_count)
            )
    if mismatches:
        return "kept (row counts differ: %s)" % "; ".join(mismatches)
    missing = sorted(set(table_names) - set(loaded_ids))
    if missing:
        return ("kept (%d instrument(s) verified, but not loaded so not "
                "verifiable: %s)" % (compared, ", ".join(missing)))
    conn.execute("DROP TABLE %s" % _quote_ident(LEGACY_TABLE))
    return "dropped (all %d instruments verified against it)" % compared


def run_duckdb_ingest(data_dir=DEFAULT_DATA_DIR, db_path=DEFAULT_DB,
                       registry_path=DEFAULT_REGISTRY, report_path=DEFAULT_REPORT):
    """Ingest every .parquet file in data/ into its own DuckDB table.

    Returns 0 when at least one instrument loaded, 1 otherwise. A .txt
    metadata report is written in all cases where the run started.
    """
    run_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    print("======================================================================")
    print("          DUCKDB PER-INSTRUMENT PARQUET INGESTION                     ")
    print("======================================================================")
    print("[INGEST] Run: %s" % run_ts)
    print("[INGEST] Data directory: %s" % data_dir)
    print("[INGEST] Database: %s" % db_path)
    print("[INGEST] Registry: %s" % registry_path)

    if not os.path.isdir(data_dir):
        print("[CRITICAL ERROR] Data directory %r not found." % data_dir)
        return 1

    try:
        registry_data, instruments = _load_registry(registry_path)
    except (OSError, ValueError, KeyError) as exc:
        print("[CRITICAL ERROR] Cannot load registry: %s" % exc)
        return 1

    table_names, derived = _resolve_table_names(instruments)
    if derived:
        print("[INGEST] Registry table_name shared by several instruments; "
              "deriving distinct names: %s"
              % ", ".join("%s -> %s" % (i, table_names[i]) for i in derived))

    files = sorted(f for f in os.listdir(data_dir) if f.endswith(".parquet"))
    print("[INGEST] Source files found: %d" % len(files))

    loaded = []    # (instrument_id, table_name, stats, columns)
    skipped = []   # (filename, reason)
    failed = []    # (filename, reason)
    total_rows = 0

    conn = duckdb.connect(db_path)
    try:
        conn.execute("SET TimeZone = 'UTC';")
        for filename in files:
            parquet_path = os.path.join(data_dir, filename)
            instrument_id = _map_file_to_instrument(filename, instruments)
            if instrument_id is None:
                skipped.append((filename, "no registry entry for this file"))
                print("[SKIP] %s: no registry entry" % filename)
                continue
            table_name = table_names[instrument_id]
            try:
                columns = _read_parquet_columns(conn, parquet_path)
            except Exception as exc:
                failed.append((filename, "cannot read parquet: %s" % exc))
                print("[FAIL] %s: cannot read parquet: %s" % (filename, exc))
                continue
            error = _validate_schema(columns)
            if error is not None:
                skipped.append((filename, error))
                print("[SKIP] %s: %s" % (filename, error))
                continue
            try:
                conn.execute(
                    "CREATE OR REPLACE TABLE %s AS SELECT timestamp, open, high, "
                    "low, close FROM read_parquet(%s) ORDER BY timestamp"
                    % (_quote_ident(table_name), _quote_literal(parquet_path))
                )
            except Exception as exc:
                failed.append((filename, "load failed: %s" % exc))
                print("[FAIL] %s: load failed: %s" % (filename, exc))
                continue
            stats = _table_stats(conn, table_name)
            cols = _describe_table(conn, table_name)
            loaded.append((instrument_id, table_name, stats, cols))
            total_rows += stats["rows"]
            print("[LOAD] %s -> %s (%d rows)" % (filename, table_name, stats["rows"]))

        try:
            legacy_status = _legacy_master_data_check(
                conn, table_names, instruments,
                {instrument_id for instrument_id, _, _, _ in loaded})
        except Exception as exc:
            legacy_status = "kept (legacy check failed: %s)" % exc
            print("[LEGACY] check failed, keeping master_data: %s" % exc)
        print("[LEGACY] master_data: %s" % legacy_status)
    finally:
        conn.close()

    registry_status = "unchanged"
    if derived and loaded:
        if _persist_registry(registry_path, registry_data, instruments,
                              table_names, derived):
            registry_status = (
                "normalized: distinct table names written back for %s"
                % ", ".join("%s -> %s" % (i, table_names[i]) for i in derived)
            )
            print("[REGISTRY] %s" % registry_status)

    # ---- .txt metadata report ----
    lines = []
    lines.append("Trading Engine — DuckDB ingest report")
    lines.append("Run: %s" % run_ts)
    lines.append("Database: %s" % db_path)
    lines.append("Data directory: %s" % data_dir)
    lines.append("Registry: %s" % registry_path)
    lines.append("Source files found: %d" % len(files))
    lines.append("Registry: %s" % registry_status)
    lines.append("")
    lines.append("Loaded (%d):" % len(loaded))
    for instrument_id, table_name, stats, cols in loaded:
        lines.append("  %s -> table %s" % (instrument_id, table_name))
        lines.append("    columns: %s"
                     % ", ".join("%s %s" % (n, t) for n, t in cols))
        lines.append("    rows: %d (duplicate timestamps: %d)"
                     % (stats["rows"], stats["duplicates"]))
        lines.append("    min timestamp: %s" % stats["min_ts"])
        lines.append("    max timestamp: %s" % stats["max_ts"])
        if stats["span_days"] is not None:
            lines.append("    coverage: %.2f days, %d distinct dates"
                         % (stats["span_days"], stats["distinct_dates"]))
        lines.append("    largest gap: %s minutes (%s -> %s); gaps over 60 min: %d"
                     % (stats["max_gap_min"], stats["gap_from"],
                        stats["gap_to"], stats["gaps_over_60"]))
    lines.append("")
    lines.append("Skipped (%d):" % len(skipped))
    for filename, reason in skipped:
        lines.append("  %s: %s" % (filename, reason))
    lines.append("")
    lines.append("Failed (%d):" % len(failed))
    for filename, reason in failed:
        lines.append("  %s: %s" % (filename, reason))
    lines.append("")
    lines.append("Legacy master_data: %s" % legacy_status)
    lines.append("Totals: loaded %d, skipped %d, failed %d, total rows %d"
                 % (len(loaded), len(skipped), len(failed), total_rows))
    lines.append("Note: daily 23:00-23:59 breaks and weekends are expected on "
                 "the 23/5 cycle; they appear as gaps and are not data errors.")
    report_text = "\n".join(lines) + "\n"

    report_dir = os.path.dirname(os.path.abspath(report_path))
    os.makedirs(report_dir, exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_text)
    print("[REPORT] Wrote %s" % report_path)

    print("======================================================================")
    print("[SUCCESS] Ingestion complete: loaded %d, skipped %d, failed %d, "
          "%d rows total." % (len(loaded), len(skipped), len(failed), total_rows))
    print("======================================================================")
    return 0 if loaded else 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Ingest per-instrument .parquet files from data/ into "
                    "DuckDB, one table per instrument, and write a .txt "
                    "metadata report.")
    parser.add_argument("--data-dir", default=DEFAULT_DATA_DIR,
                        help="Directory holding one .parquet file per instrument "
                             "(default: %(default)s)")
    parser.add_argument("--db", default=DEFAULT_DB,
                        help="DuckDB database file (default: %(default)s)")
    parser.add_argument("--registry", default=DEFAULT_REGISTRY,
                        help="instruments.json registry file (default: %(default)s)")
    parser.add_argument("--report", default=DEFAULT_REPORT,
                        help="Metadata report path (default: %(default)s)")
    args = parser.parse_args(argv)
    return run_duckdb_ingest(data_dir=args.data_dir, db_path=args.db,
                              registry_path=args.registry,
                              report_path=args.report)


if __name__ == "__main__":
    sys.exit(main())
