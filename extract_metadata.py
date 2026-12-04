import json
import os
import MetaTrader5 as mt5

# The registry in instruments.json is the only source of truth for the
# instrument list (master plan v2.4, Step 19, Section 3.10). This file does
# NOT define its own instrument list: it reads the registry, asks MT5 for
# each instrument's volume / contract metadata, and writes the refreshed
# metadata back into the same registry file. Adding an instrument to
# instruments.json alone is enough for this file to see it.
#
# Per instrument the registry supplies: the MT5 ticker (the registry key),
# db_symbol, table_name, asset_class, index_column. Only the metadata block
# (volume_min / volume_max / volume_step / contract_size) is refreshed from
# MT5. Everything else is preserved exactly as the registry has it, so this
# file can never generate a registry that disagrees with instruments.json.
# An instrument MT5 does not know is kept in the registry with its existing
# metadata, and reported — never dropped.

DEFAULT_REGISTRY = "configs/instruments.json"

# Hardcoded default terminal path for initial verification sweep
DEFAULT_TERMINAL_PATH = "C:\\Program Files\\FTMO Global Markets MT5 Terminal\\terminal64.exe"


def _read_registry(registry_path):
    """Load instruments.json; returns (full_data, {instrument_id: entry})."""
    with open(registry_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    instruments = data.get("instruments", {})
    if not isinstance(instruments, dict) or not instruments:
        raise ValueError("Registry %r has no instruments" % registry_path)
    return data, instruments


def generate_instruments_config(registry_path=DEFAULT_REGISTRY,
                                 terminal_path=DEFAULT_TERMINAL_PATH):
    print("==================================================")
    print("   INITIALIZING MT5 ASSET METADATA EXTRACTOR       ")
    print("==================================================")

    registry_data, instruments = _read_registry(registry_path)
    print(f"[INIT] Reading instrument list from registry: {registry_path}")
    print(f"[INIT] {len(instruments)} instrument(s): "
          f"{', '.join(sorted(instruments))}")

    print(f"[INIT] Establishing handshake with terminal at: {terminal_path}")
    if not mt5.initialize(path=terminal_path):
        print(f"[CRITICAL ERROR] MT5 Initialization failed: {mt5.last_error()}")
        return

    refreshed = []
    kept = []
    for instrument_id in sorted(instruments):
        entry = instruments[instrument_id]
        print(f"[SCANNING] Querying server specifications for {instrument_id}... ", end="")

        mt5.symbol_select(instrument_id, True)
        info = mt5.symbol_info(instrument_id)

        if info is None:
            # Kept as-is: this file never drops a registry entry.
            kept.append(instrument_id)
            print("FAILED (Symbol not found on broker server) — entry kept unchanged")
            continue

        entry["metadata"] = {
            "volume_min": float(info.volume_min),
            "volume_max": float(info.volume_max),
            "volume_step": float(info.volume_step),
            "contract_size": float(info.trade_contract_size),
        }
        refreshed.append(instrument_id)
        print(f"SUCCESS (Min: {info.volume_min} | Max: {info.volume_max} | "
              f"Step: {info.volume_step} | Contract: {info.trade_contract_size})")

    mt5.shutdown()

    with open(registry_path, "w", encoding="utf-8") as f:
        json.dump(registry_data, f, indent=4)
        f.write("\n")

    print("--------------------------------------------------")
    print(f"[SUCCESS] Metadata refreshed for {len(refreshed)} instrument(s), "
          f"kept unchanged: {len(kept)}")
    if kept:
        print(f"[NOTE] Not found on broker server (kept as-is): {', '.join(kept)}")
    print(f"[SUCCESS] Registry written to: {registry_path}")
    print("==================================================")


if __name__ == "__main__":
    generate_instruments_config()
