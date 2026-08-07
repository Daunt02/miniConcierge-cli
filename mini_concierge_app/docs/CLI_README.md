# miniConcierge CLI README

This is the canonical Typed CLI for the miniConcierge AI orchestration ecosystem.
It allows developers and operators to invoke typed commands for hashing prompt packs, managing background workers, and executing governance protocols.

## Quick Start
1. Install requirements: `pip install -r requirements.txt`
2. Run the CLI: `python scripts/mini_concierge_cli.py --help`

## Key Workflows
* **Hash a prompt pack**: `python scripts/mini_concierge_cli.py pack hash ./my_pack`
* **Publish a pack**: `python scripts/mini_concierge_cli.py pack publish ./my_pack`
* **Build vault**: `python scripts/mini_concierge_cli.py vault build`
