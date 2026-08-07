# Reproduction Guide

To reproduce the environment and verify the Typer CLI:

1. Clone or copy the scaffold directory.
2. Ensure you have Python 3.11+ installed.
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Run the test suite using `pytest`:
   ```bash
   pytest tests/
   ```
5. Verify the ledger logs are being generated correctly when commands are executed:
   ```bash
   python scripts/mini_concierge_cli.py system health
   cat ledger.json
   ```
