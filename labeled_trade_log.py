"""
Module: Labeled Trade Log Writer (Stage 3, Step 8)
File Name: labeled_trade_log.py
Role: Writes the separate labelled trade log, one row per closed trade, with
      the label of whichever exit fired first (SL, TP, or TIME_EXIT).
      This is the ONLY writer for logs/single_run_*_labeled_trade_log.csv.
      It never touches the original trade log (logs/single_run_*_trade_log.csv),
      which run_analysis.py keeps consuming unchanged.
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Strict Separation of Concerns
"""
import csv
import os
from typing import Any, Dict, List

# Exact column order for the labelled log (plan Step 8). One row per closed
# trade; no round-trip / open+close pair entries.
LABELED_LOG_COLUMNS = [
    "Trade_ID",
    "Strategy_ID",
    "Symbol",
    "direction",
    "Entry_Date",
    "Entry_Price",
    "Exit_Date",
    "Exit_Price",
    "Stop_Loss",
    "Take_Profit",
    "Label",
    "Realized_PnL",
    "duration",
]

VALID_LABELS = ("SL", "TP", "TIME_EXIT")


def labeled_trade_log_path(logs_dir, file_prefix):
    """logs/single_run_<file_prefix>_labeled_trade_log.csv for this run."""
    return os.path.join(str(logs_dir), "single_run_%s_labeled_trade_log.csv" % file_prefix)


def _format_date(value):
    """Dates are stored as str(timestamp), matching the original trade log."""
    if value is None:
        return ""
    return str(value)


def write_labeled_trade_log(records, file_prefix, logs_dir="logs"):
    """Write the separate labelled log for one backtest run.

    records: the engine's labelled_trades — one dict per closed trade, with
        Trade_ID, Strategy_ID, Symbol, direction, Entry_Date, Entry_Price,
        Exit_Date, Exit_Price, Stop_Loss, Take_Profit, Label, Realized_PnL,
        duration (Step 7 schema). Entry_Date / Exit_Date may be datetimes or
        strings; prices are rounded to 5 decimals and Realized_PnL to 2,
        matching the original log's rounding.
    file_prefix: the run tag shared with the original trade log
        (logs/single_run_<file_prefix>_trade_log.csv).
    logs_dir: directory the log is written to (created if missing).
    Returns the path written. Raises ValueError on an unknown label or a
    record missing a required key, so a bad log is never written silently.
    An empty records list writes a header-only file (zero closed trades).
    """
    path = labeled_trade_log_path(logs_dir, file_prefix)
    os.makedirs(str(logs_dir), exist_ok=True)

    rows = []
    for rec in records:
        for key in LABELED_LOG_COLUMNS:
            if key not in rec:
                raise ValueError("labelled record is missing required key %r: %r" % (key, rec))
        label = str(rec["Label"])
        if label not in VALID_LABELS:
            raise ValueError("unknown label %r (expected one of %s)" % (label, VALID_LABELS))
        rows.append({
            "Trade_ID": int(rec["Trade_ID"]),
            "Strategy_ID": str(rec["Strategy_ID"]),
            "Symbol": str(rec["Symbol"]),
            "direction": str(rec["direction"]),
            "Entry_Date": _format_date(rec["Entry_Date"]),
            "Entry_Price": round(float(rec["Entry_Price"]), 5),
            "Exit_Date": _format_date(rec["Exit_Date"]),
            "Exit_Price": round(float(rec["Exit_Price"]), 5),
            "Stop_Loss": round(float(rec["Stop_Loss"]), 5),
            "Take_Profit": round(float(rec["Take_Profit"]), 5),
            "Label": label,
            "Realized_PnL": round(float(rec["Realized_PnL"]), 2),
            "duration": int(rec["duration"]),
        })

    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=LABELED_LOG_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    return path
