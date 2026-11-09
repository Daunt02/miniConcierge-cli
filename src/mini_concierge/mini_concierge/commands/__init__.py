"""Command groupings for miniConcierge Typer CLI."""

from .alpomega import alpomega_app
from .audit import audit_app
from .civ import civ_app
from .docs import docs_app
from .execution import execution_app
from .ledger import ledger_app
from .minibuild import minibuild_app
from .pack import pack_app
from .reports import reports_app
from .scrape import scrape_app
from .system import system_app
from .ui import ui_app
from .vault import vault_app
from .worker import worker_app

__all__ = [
    "vault_app",
    "pack_app",
    "worker_app",
    "system_app",
    "ui_app",
    "audit_app",
    "reports_app",
    "execution_app",
    "alpomega_app",
    "civ_app",
    "minibuild_app",
    "docs_app",
    "ledger_app",
    "scrape_app",
]
