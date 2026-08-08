import sys
from pathlib import Path
from mini_concierge.cli.core.hdc import ChronologicalLedger

def main():
    ledger_path = ".miniconcierge/hdc_ledger.json"
    if len(sys.argv) > 1:
        ledger_path = sys.argv[1]
        
    p = Path(ledger_path)
    if not p.exists():
        print(f"Error: Ledger file {ledger_path} not found.")
        sys.exit(1)
        
    print(f"Migrating legacy ledger file: {ledger_path}")
    ledger = ChronologicalLedger(ledger_path=ledger_path)
    ledger._migrate_legacy_to_federated()
    print("[OK] Migration complete. Blocks stored under federated storage.")

if __name__ == "__main__":
    main()
