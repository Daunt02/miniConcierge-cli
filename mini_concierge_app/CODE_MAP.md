# miniConcierge code map

mini_concierge/
├─ __init__.py          # package version export
├─ config.py            # global configuration (Pydantic + tomllib)
├─ utils.py             # Rich console, simple logger wrapper
├─ core/
│   └─ orchestrator.py  # placeholder for LLM/agent orchestration
├─ models/
│   └─ governance.py    # dataclasses for FSIS, EDFT, FLRT
├─ services/
│   ├─ ledger.py        # WORM‑ledger event writer
│   └─ crypto.py        # hashing/signing utilities
└─ commands/
    ├─ __init__.py      # exposes sub‑apps for Typer
    ├─ vault.py         # vault‑related CLI group
    ├─ pack.py          # prompt‑pack lifecycle commands
    ├─ worker.py        # background‑worker ops
    ├─ system.py        # backup/restore/health
    ├─ ui.py            # UI‑sync commands
    └─ audit.py         # compliance / zero‑drift checks
