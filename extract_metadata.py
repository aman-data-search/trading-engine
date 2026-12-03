import json
import os
import MetaTrader5 as mt5

def generate_instruments_config():
    print("==================================================")
    print("   INITIALIZING MT5 ASSET METADATA EXTRACTOR       ")
    print("==================================================")
    
    # Define your locked 13-asset CFD universe mapping profile
    # Format: { MT5_Ticker: (PostgreSQL_Symbol_String, Asset_Class, Index_Column_Name) }
    target_universe = {
        "BTCUSD": ("BTCUSD", "CRYPTO", "timestamp"),
        "ETHUSD": ("ETHUSD", "CRYPTO", "timestamp"),
        "EURUSD": ("EURUSD", "FOREX", "timestamp"),
        "USDJPY": ("USDJPY", "FOREX", "timestamp"),
        "AUDUSD": ("AUDUSD", "FOREX", "timestamp"),
        "GBPUSD": ("GBPUSD", "FOREX", "timestamp"),
        "XAUUSD": ("XAUUSD", "METAL", "timestamp"),
        "USOIL.cash": ("WTI_Crude", "COMMODITY", "timestamp"),
        "NATGAS.cash": ("NatGas", "COMMODITY", "timestamp"),
        "US500.cash": ("SP500", "INDEX", "timestamp"),
        "US100.cash": ("NAS100", "INDEX", "timestamp"),
        "GER40.cash": ("DE40", "INDEX", "timestamp"),
        "DXY.cash": ("DXY", "INDEX", "timestamp")
    }
    
    # Hardcoded default terminal path for initial verification sweep
    terminal_path = "C:\\Program Files\\FTMO Global Markets MT5 Terminal\\terminal64.exe"
    
    print(f"[INIT] Establishing handshake with terminal at: {terminal_path}")
    if not mt5.initialize(path=terminal_path):
        print(f"[CRITICAL ERROR] MT5 Initialization failed: {mt5.last_error()}")
        return

    instruments_schema = {"instruments": {}}

    for mt5_ticker, (db_symbol, asset_class, index_col) in target_universe.items():
        print(f"[SCANNING] Querying server specifications for {mt5_ticker}... ", end="")
        
        mt5.symbol_select(mt5_ticker, True)
        info = mt5.symbol_info(mt5_ticker)
        
        if info is None:
            print("FAILED (Symbol not found on broker server)")
            continue
            
        volume_min = float(info.volume_min)
        volume_max = float(info.volume_max)
        volume_step = float(info.volume_step)
        contract_size = float(info.trade_contract_size)
        
        instruments_schema["instruments"][mt5_ticker] = {
            "db_symbol": db_symbol,
            "table_name": "master_cfds_M1",
            "asset_class": asset_class,
            "index_column": index_col,
            "metadata": {
                "volume_min": volume_min,
                "volume_max": volume_max,
                "volume_step": volume_step,
                "contract_size": contract_size
            }
        }
        print(f"SUCCESS (Min: {volume_min} | Max: {volume_max} | Step: {volume_step} | Contract: {contract_size})")

    mt5.shutdown()
    
    output_filename = "instruments.json"
    with open(output_filename, "w") as f:
        json.dump(instruments_schema, f, indent=4)
        
    print("--------------------------------------------------")
    print(f"[SUCCESS] Decoupled master architecture configuration written to: {output_filename}")
    print("==================================================")

if __name__ == "__main__":
    generate_instruments_config()