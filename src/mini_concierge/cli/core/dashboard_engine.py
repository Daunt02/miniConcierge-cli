"""Interactive Live TUI Dashboard engine for miniConcierge."""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from rich.align import Align
from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from mini_concierge.cli.core.matrix_engine import run_global_diagnostics
from mini_concierge.cli.core.rewind_engine import get_ledger_status
from mini_concierge.cli.core.worker_engine import execute_spectral_introspection

STATUS_COLORS = {
    "ONLINE": "bold green",
    "NOMINAL": "bold green",
    "WARNING": "bold yellow",
    "OFFLINE": "bold red",
    "CRITICAL": "bold red",
    "DEGRADED": "bold red",
    "FULLY OPERATIONAL": "bold green",
    "NOMINAL WITH WARNINGS": "bold yellow",
}

STATUS_ICONS = {
    "ONLINE": "[green]✔[/green]",
    "NOMINAL": "[green]✔[/green]",
    "WARNING": "[yellow]⚠[/yellow]",
    "OFFLINE": "[red]✘[/red]",
    "CRITICAL": "[red]✘[/red]",
}


def generate_dashboard_layout() -> Layout:
    """
    Generates a structured Rich Layout representing the current state of miniConcierge.
    """
    # 1. Fetch current status from engines
    diag = run_global_diagnostics()
    matrix_state = diag["matrix_state"]
    checks = diag["checks"]
    timestamp = diag["timestamp"]

    runs = get_ledger_status()
    recent_runs = list(reversed(runs))[:5]

    gaps = execute_spectral_introspection()
    gap_count = len(gaps)

    # 2. Build header
    header_content = Align.center(
        "[bold cyan]miniConcierge Live Dashboard[/bold cyan] [dim]— Real-Time Orchestration Grid[/dim]"
    )
    header_panel = Panel(header_content, border_style="cyan")

    # 3. Build left panel (Matrix Status)
    status_text = Text()
    for check in checks:
        icon = STATUS_ICONS.get(check["status"], " ")
        status_color = STATUS_COLORS.get(check["status"], "white")
        status_text.append(f"{icon} {check['subsystem']:<28} ")
        status_text.append(f"{check['status']}\n", style=status_color)

    state_color = STATUS_COLORS.get(matrix_state, "white")
    status_text.append("\nMATRIX STATE: ", style="bold")
    status_text.append(f"{matrix_state}\n", style=state_color)
    status_text.append(f"Last Sync: {timestamp}\n", style="dim")

    status_panel = Panel(status_text, title="[bold]Matrix Status[/bold]", border_style="cyan")

    # 4. Build top-right panel (Recent Executions)
    if not recent_runs:
        executions_content: Any = Align.center("[dim]No recent executions in ledger.[/dim]")
    else:
        table = Table(box=None, header_style="bold magenta", padding=(0, 1), expand=True)
        table.add_column("Run ID", style="cyan")
        table.add_column("Target", style="white")
        table.add_column("Status")
        table.add_column("Temporal State")

        for run in recent_runs:
            status = run["base_status"]
            temp_state = run["temporal_state"]
            status_color = (
                "green" if status == "COMPLETED" else "red" if status in ("FAILED", "ERROR") else "yellow"
            )
            temp_color = "red" if temp_state == "REVERTED" else "green"

            table.add_row(
                run["run_id"],
                run["target"],
                f"[{status_color}]{status}[/{status_color}]",
                f"[{temp_color}]{temp_state}[/{temp_color}]",
            )
        executions_content = table

    executions_panel = Panel(executions_content, title="[bold]Recent Executions (last 5)[/bold]", border_style="cyan")

    # 5. Build bottom-right panel (Worker Pool)
    max_workers = "UNSET"
    for check in checks:
        if check["subsystem"] == "Worker Pool Config":
            max_workers = check["detail"]
            break

    worker_text = Text()
    worker_text.append("Concurrency Limit: ", style="bold")
    worker_text.append(f"{max_workers}\n")
    worker_text.append("Spectral Gaps: ", style="bold")
    gap_color = "green" if gap_count == 0 else "red"
    worker_text.append(f"{gap_count}\n", style=gap_color)

    if gaps:
        worker_text.append("\nDetected Gaps:\n", style="bold red")
        for gap in gaps[:2]:
            worker_text.append(f"  - {gap['run_id']}: {gap['issue']}\n", style="red")
        if len(gaps) > 2:
            worker_text.append(f"  - and {len(gaps) - 2} more...\n", style="dim red")

    worker_panel = Panel(worker_text, title="[bold]Worker Pool[/bold]", border_style="cyan")

    # 6. Build footer
    footer_content = Align.center("[dim]Press Ctrl+C to exit[/dim]")
    footer_panel = Panel(footer_content, border_style="dim")

    # 7. Assemble layout
    layout = Layout()
    layout.split(
        Layout(name="header", size=3),
        Layout(name="body"),
        Layout(name="footer", size=3),
    )
    layout["body"].split_row(
        Layout(name="left", ratio=1),
        Layout(name="right", ratio=2),
    )
    layout["right"].split(
        Layout(name="right_top", ratio=1),
        Layout(name="right_bottom", ratio=1),
    )

    layout["header"].update(header_panel)
    layout["left"].update(status_panel)
    layout["right_top"].update(executions_panel)
    layout["right_bottom"].update(worker_panel)
    layout["footer"].update(footer_panel)

    return layout


def start_dashboard_loop(refresh_interval: float = 2.0) -> None:
    """
    Launches a self-refreshing terminal UI using rich.live.
    """
    console = Console()
    try:
        with Live(generate_dashboard_layout(), console=console, screen=True, refresh_per_second=1 / refresh_interval) as live:
            while True:
                time.sleep(refresh_interval)
                live.update(generate_dashboard_layout())
    except KeyboardInterrupt:
        # Exit cleanly without traceback
        pass
