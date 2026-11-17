from __future__ import annotations

from .cli.main import app as cli_app

app = cli_app

if __name__ == "__main__":
    app()
