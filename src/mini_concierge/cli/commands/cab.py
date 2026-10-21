"""
cab.py — CabDriver CLI command group for miniConcierge.

Exposes the full CabDriver subsystem as an interactive CLI namespace:

  cab status      — Live portal config, route table, and effect ceiling
  cab route       — Route an intent string and show which gate path it takes
  cab help        — Natural-language help on any miniConcierge topic
  cab explain     — Parse an intent DSL and show compiled DAG + ΩΣ-CIV trace
  cab inspect     — Full PortalConfig dump with SHA-256 hash verification
  cab educate     — Force-show the CabDriverEducator onboarding panel
  cab translate   — Translate an intent string to MiniSLM plain-English
  cab create      — Interactive portal-boundary creation wizard
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from mini_concierge.cli.core.cab_driver import (
    CabDriverEducator,
    PortalConfig,
    PortalParser,
)
from mini_concierge.cli.core.mini_slm_translator import MiniSLMTranslator

app = typer.Typer(
    help=(
        "[bold #D0A9F5]CabDriver[/bold #D0A9F5] — Routing, education, "
        "and portal capability management"
    ),
    rich_markup_mode="rich",
)
console = Console()

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_DEFAULT_PORTAL = "miniConcierge v2.35 ChatOnly"


def _parse_portal(portal_name: str) -> PortalConfig:
    return PortalParser.parse(portal_name)


def _flags_str(config: PortalConfig) -> str:
    """Granted flags (effective authority)."""
    flags = []
    if config.chat_only:     flags.append("ChatOnly")
    if config.web_allowed:   flags.append("WebAllowed")
    if config.tools_allowed: flags.append("ToolsAllowed")
    if config.scrape_allowed: flags.append("ScrapeAllowed")
    return ", ".join(flags) if flags else "—"


def _requested_flags_str(config: PortalConfig) -> str:
    """Requested flags parsed from the portal name (declaration, not grant)."""
    flags = []
    if config.requested_chat_only:     flags.append("ChatOnly")
    if config.requested_web_allowed:   flags.append("WebAllowed")
    if config.requested_tools_allowed: flags.append("ToolsAllowed")
    if config.requested_scrape_allowed: flags.append("ScrapeAllowed")
    return ", ".join(flags) if flags else "—"


def _requested_adapters_str(config: PortalConfig) -> str:
    return ", ".join(config.requested_adapters) if config.requested_adapters else "—"


def _adapters_str(config: PortalConfig) -> str:
    return ", ".join(config.allowed_adapters) if config.allowed_adapters else "—"


def _route_intent(intent: str, config: PortalConfig) -> str:
    """
    Derive the CabDriver gate path from the GRANTED config flags and intent
    content. Mirrors the logic that CabDriver.route() would implement.

    Routing uses granted authority only: a portal name's requested flags
    never elevate the route. With no governance grant mechanism in this
    build, routes collapse to ChatOnly.
    """
    lowered = intent.lower()
    # SandboxExec: requires tools/scrape adapters AND dangerous operation keywords
    if (config.tools_allowed or config.scrape_allowed) and re.search(
        r"\b(hvm|exec|sandbox|run|deploy|transact)\b", lowered
    ):
        return "SandboxExec"
    # FullAgent: web or tools enabled
    if config.web_allowed or config.tools_allowed:
        return "FullAgent"
    # ChatOnly default
    return "ChatOnly"


def _ledger_block_count() -> int | None:
    """Attempt to read live ledger block count; return None on any failure.

    None (unknown) is distinct from 0: a ledger that cannot be read must
    not be displayed as a healthy "0 blocks sealed".
    """
    try:
        from mini_concierge.cli.core.hdc import ChronologicalLedger
        ledger = ChronologicalLedger()
        blocks = ledger.list_blocks()
        return len(blocks)
    except Exception:
        return None


def _format_block_count(count: int | None) -> str:
    if count is None:
        return "[bold yellow]unknown (ledger unreadable)[/bold yellow]"
    return f"[bold green]{count}[/bold green]"


# ---------------------------------------------------------------------------
# cab status
# ---------------------------------------------------------------------------

@app.command("status")
def cab_status(
    portal: str = typer.Option(
        _DEFAULT_PORTAL, "--portal", "-p",
        help="Portal naming string  e.g. 'miniConcierge v2.35 ChatOnly'"
    ),
):
    """Display live CabDriver portal config, route table, and ledger block count."""
    config = _parse_portal(portal)

    table = Table(
        title="CabDriver Status",
        show_header=True,
        header_style="bold #D0A9F5",
        border_style="#D0A9F5",
    )
    table.add_column("Property", style="bold cyan", no_wrap=True)
    table.add_column("Value")

    table.add_row("Portal Name",    config.name)
    table.add_row("Version",        config.version)
    table.add_row("Effect Ceiling (granted)", f"[magenta]{config.effect_ceiling}[/magenta]")
    table.add_row("Requested Ceiling (name)", f"[yellow]{config.requested_effect_ceiling}[/yellow]")
    table.add_row("Flags (granted)",          _flags_str(config))
    table.add_row("Flags (requested)",        _requested_flags_str(config))
    table.add_row("Adapters (granted)",       _adapters_str(config))
    table.add_row("Adapters (requested)",     _requested_adapters_str(config))
    table.add_row("Authority Basis",          config.authority_basis)
    table.add_row("Config SHA-256", f"[dim]{config.get_config_hash()[:40]}…[/dim]")

    # Route table (derived)
    table.add_row("Route › ChatOnly",   "text-only responses, no tool execution")
    table.add_row("Route › FullAgent",  "web + tools enabled agent loop")
    table.add_row("Route › SandboxExec","HVM sandboxed execution with forensic trace")

    console.print(table)

    block_count = _ledger_block_count()
    console.print(
        f"\n[dim]Ledger blocks sealed:[/dim] "
        f"{_format_block_count(block_count)}"
    )


# ---------------------------------------------------------------------------
# cab route
# ---------------------------------------------------------------------------

@app.command("route")
def cab_route(
    intent: str = typer.Argument(
        ..., help="Intent to route  e.g. 'pack_publish + hvm_execute'"
    ),
    portal: str = typer.Option(
        _DEFAULT_PORTAL, "--portal", "-p",
        help="Portal naming string"
    ),
):
    """Route an intent string through CabDriver and show the chosen gate path."""
    educator = CabDriverEducator()
    if educator.is_uneducated_or_incomplete(intent):
        console.print(educator.generate_guidance_panel(intent))
        return

    config = _parse_portal(portal)
    gate_path = _route_intent(intent, config)

    _gate_color = {
        "ChatOnly": "cyan",
        "FullAgent": "green",
        "SandboxExec": "yellow",
    }.get(gate_path, "white")

    console.print(Panel(
        f"Intent:            [italic]{intent}[/italic]\n\n"
        f"Gate path:         [bold {_gate_color}]{gate_path}[/bold {_gate_color}]\n"
        f"Effect ceiling:    [magenta]{config.effect_ceiling}[/magenta]\n"
        f"Allowed adapters:  {_adapters_str(config)}",
        title="[CabDriver-ROUTE]",
        border_style=_gate_color,
        expand=False,
    ))

    slm_note = MiniSLMTranslator.translate(
        {"component": "cab_route", "operation": gate_path, "potential": 0.9,
         "threshold": 0.55},
        "kairos",
    )
    console.print(f"[dim]miniSLM:[/dim] {slm_note}")


# ---------------------------------------------------------------------------
# cab help
# ---------------------------------------------------------------------------

HELP_TOPICS: dict[str, str] = {
    "dag": """
## DAG — Directed Acyclic Graph

A **DAG** is a deterministic execution plan.  When you type an intent like
`pack_publish + hvm_execute`, miniConcierge compiles it into numbered **nodes**,
each with an action and a dependency list.  The graph is *acyclic* — no step
can depend on itself.

**Key commands:** `dag compile`, `dag run`, `dag replay`
""",
    "worm": """
## WORM Capsule (`.tubz`)

A **WORM** (Write-Once Read-Many) capsule is a cryptographically signed archive
that packages your payload for tamper-evident execution.  Once sealed its
contents cannot be altered without invalidating the signature.

**Key commands:** `pack seal`, `minibuild compile`
""",
    "portal": """
## Portal — Capability Boundary

A **Portal** is a named capability boundary.  The naming string controls which
features the agent can access:

| Flag | Capability |
|------|-----------|
| `ChatOnly` | Text responses only — no tool execution |
| `WebAllowed` | Can fetch public URLs |
| `ToolsAllowed` | Can run local CLI tools |
| `ScrapeAllowed` | Can perform dynamic web scraping |
| `Transact` | Ledger write authority |

Effect ceiling escalates automatically: **READ → WRITE → TRANSACT**.

**Key commands:** `portal create`, `portal guide`, `cab create`
""",
    "civ": """
## ΩΣ-CIV — Coherence Intent Verification Calculus

**CIV** runs a Banach fixed-point contraction over HDC intent vectors to verify
your plan is internally coherent before execution.

Iteration: `v_{t+1} = α · v_t + (1−α) · normalize(Σ wᵢ · vᵢ)`

If the final coherence score `Coh(v*, target) < τ = 0.55`, the plan is
**rejected** before any real execution can occur.

**Key commands:** `civ chat`, `cab explain`
""",
    "hvm": """
## HVM — Holographic VM Sandbox

The **HVM** is an isolated sandbox that intercepts writes, forks, and network
calls during execution, capturing a tamper-evident forensic trace in the ledger.

**Key commands:** `run execute`, `execution run`
""",
    "ledger": """
## Ledger — Tamper-Evident Audit Trail

Every HVM execution and WORM-sealing event is written to the **ledger** — a
SQLite-backed, hash-chained audit log.  Each record is signed and can be
independently verified for integrity.

**Key commands:** `ledger list`, `ledger verify`, `audit`
""",
    "slm": """
## MiniSLM — Local Semantic Encoder

**MiniSLM** is a frozen, rule-based semantic layer that translates raw telemetry
events and DAG intents into human-readable natural language.  It is always
local — no network call required.

**Key commands:** `slm encode`, `cab translate`, `cab explain`
""",
    "hdc": """
## miniHDC — Hyperdimensional Computing Layer

**miniHDC** underpins the CIV calculus.  Intent strings are projected into
high-dimensional binary vectors via `HypervectorEncoder`, then compared with
cosine similarity to detect semantic drift or incoherence.

**Key commands:** `hdc similarity`, `hdc bundle`
""",
}


@app.command("help")
def cab_help(
    topic: str = typer.Argument(
        "", help="Topic: dag, worm, portal, civ, hvm, ledger, slm, hdc"
    ),
):
    """
    Natural-language help on any miniConcierge concept.
    Run with no argument to list all available topics.
    """
    topic_lower = topic.strip().lower()

    if not topic_lower:
        table = Table(
            title="CabDriver Help Topics",
            header_style="bold #D0A9F5",
            border_style="#D0A9F5",
        )
        table.add_column("Command", style="bold cyan")
        table.add_column("Description")
        desc = {
            "dag":    "Directed Acyclic Graph execution plans",
            "worm":   "WORM capsule sealing and integrity",
            "portal": "Capability boundary configuration",
            "civ":    "ΩΣ-CIV coherence intent verification",
            "hvm":    "Holographic VM sandboxed execution",
            "ledger": "Tamper-evident audit trail",
            "slm":    "Local MiniSLM semantic encoder",
            "hdc":    "Hyperdimensional computing layer",
        }
        for t, d in desc.items():
            table.add_row(f"cab help {t}", d)
        console.print(table)
        console.print(
            "\n[dim]Run [bold]cab help <topic>[/bold] for a full explanation.[/dim]"
        )
        return

    if topic_lower in HELP_TOPICS:
        console.print(Panel(
            Markdown(HELP_TOPICS[topic_lower].strip()),
            title=f"[CabDriver-HELP] {topic_lower.upper()}",
            border_style="#D0A9F5",
            expand=False,
        ))
    else:
        slm_note = MiniSLMTranslator.translate(
            {"component": "cab_help", "operation": topic,
             "potential": 0.3, "threshold": 0.55},
            "kairos",
        )
        console.print(Panel(
            f"[dim]Unknown topic:[/dim] [bold]{topic}[/bold]\n\n"
            f"[bold]miniSLM:[/bold] {slm_note}",
            title="[CabDriver-HELP] Fallback",
            border_style="yellow",
            expand=False,
        ))
        console.print(
            "[dim]Run [bold]cab help[/bold] to list all known topics.[/dim]"
        )


# ---------------------------------------------------------------------------
# cab explain
# ---------------------------------------------------------------------------

@app.command("explain")
def cab_explain(
    intent: str = typer.Argument(
        ..., help="Intent DSL to explain  e.g. 'pack_publish + hvm_execute'"
    ),
):
    """
    Parse an intent DSL string, show compiled DAG nodes and ΩΣ-CIV trace —
    no actual execution occurs.
    """
    from mini_concierge.cli.core.alpomega import CheckpointGate, IntentParser

    educator = CabDriverEducator()
    if educator.is_uneducated_or_incomplete(intent):
        console.print(educator.generate_guidance_panel(intent))
        return

    dag_nodes = IntentParser().parse_intent(intent)

    dag_table = Table(
        title="Compiled DAG Nodes (dry-run)",
        show_header=True,
        header_style="bold green",
        border_style="green",
    )
    dag_table.add_column("Node ID", style="cyan", no_wrap=True)
    dag_table.add_column("Action", style="bold")
    dag_table.add_column("Dependencies")
    dag_table.add_column("Status")
    for node in dag_nodes:
        dag_table.add_row(
            node.get("id", "?"),
            node.get("action", "?"),
            str(node.get("dependencies", [])),
            node.get("status", "PENDING"),
        )
    console.print(dag_table)

    report = CheckpointGate.run_gates(dag_nodes)
    history = report.get("convergence_history", [])
    if history:
        conv_table = Table(
            title="Intent-Coherence Heuristic Trace (deterministic; not a safety proof)",
            show_header=True,
            header_style="bold #D0A9F5",
        )
        conv_table.add_column("Iteration", style="dim")
        conv_table.add_column("Δ Delta")
        for t, delta in enumerate(history):
            conv_table.add_row(str(t + 1), f"{delta:.8f}")
        console.print(conv_table)

    coherence = report.get("intent_coherence_heuristic", report.get("final_coherence", 0.0))
    overall   = report.get("overall_status", "UNKNOWN")
    color = "green" if overall == "APPROVED" else "red"
    console.print(
        f"\nHeuristic coherence: [bold {color}]{coherence:.4f}[/bold {color}]  "
        f"Status: [bold {color}]{overall}[/bold {color}]"
    )

    # Plain note: the heuristic is a hash-derived similarity, not an observed
    # system transition -- do not render it through the kairos translator,
    # which would falsely claim a threshold was exceeded.
    console.print(Panel(
        "[bold]miniSLM analysis:[/bold] The coherence value above is a deterministic "
        "intent-coherence heuristic over action-name vectors. It is not an observed "
        "system transition and no safety threshold was evaluated.",
        title="[CabDriver-ED] Plain English",
        border_style="dim",
        expand=False,
    ))


# ---------------------------------------------------------------------------
# cab inspect
# ---------------------------------------------------------------------------

@app.command("inspect")
def cab_inspect(
    portal: str = typer.Option(
        _DEFAULT_PORTAL, "--portal", "-p",
        help="Portal naming string"
    ),
):
    """Show the full PortalConfig with SHA-256 hash verification."""
    config = _parse_portal(portal)

    console.print(Panel(
        f"[bold cyan]Name:[/bold cyan]            {config.name}\n"
        f"[bold cyan]Version:[/bold cyan]         {config.version}\n"
        f"[bold cyan]Effect Ceiling (granted):[/bold cyan]  [magenta]{config.effect_ceiling}[/magenta]\n"
        f"[bold cyan]Requested Ceiling:[/bold cyan]         [yellow]{config.requested_effect_ceiling}[/yellow] (not granted)\n"
        f"[bold cyan]Flags (granted):[/bold cyan]           {_flags_str(config)}\n"
        f"[bold cyan]Flags (requested):[/bold cyan]         {_requested_flags_str(config)}\n"
        f"[bold cyan]Adapters (granted):[/bold cyan]        {_adapters_str(config)}\n"
        f"[bold cyan]Adapters (requested):[/bold cyan]      {_requested_adapters_str(config)}\n"
        f"[bold cyan]Authority Basis:[/bold cyan]          {config.authority_basis}\n"
        f"[bold cyan]SHA-256:[/bold cyan]         [dim]{config.get_config_hash()}[/dim]",
        title="[CabDriver-INSPECT] PortalConfig",
        border_style="#D0A9F5",
        expand=False,
    ))

    console.print_json(json.dumps(config.to_dict(), indent=2))


# ---------------------------------------------------------------------------
# cab educate
# ---------------------------------------------------------------------------

@app.command("educate")
def cab_educate(
    intent: str = typer.Argument(
        "", help="Optional intent string to contextualize the guidance panel"
    ),
):
    """Force-display the full CabDriver onboarding and education panel."""
    educator = CabDriverEducator()
    console.print(educator.generate_guidance_panel(intent or "CLI onboarding"))

    block_count = _ledger_block_count()
    if block_count is None:
        integrity_line = "[bold yellow]unknown (ledger unreadable)[/bold yellow]"
    else:
        integrity_line = f"[bold green]{block_count} block(s)[/bold green] sealed."
    console.print(
        f"\n[dim]Ledger integrity:[/dim] "
        f"{integrity_line}\n\n"
        "[bold]Next steps:[/bold]\n"
        "  • [bold cyan]cab help[/bold cyan]          — topic-by-topic guidance\n"
        "  • [bold cyan]cab create[/bold cyan]        — configure your portal boundary\n"
        "  • [bold cyan]cab explain <intent>[/bold cyan] — dry-run an intent"
    )


# ---------------------------------------------------------------------------
# cab translate
# ---------------------------------------------------------------------------

@app.command("translate")
def cab_translate(
    intent: str = typer.Argument(
        ..., help="Intent string or concept to translate to plain English"
    ),
):
    """Translate any intent string to plain-English via MiniSLM."""
    slm_result = MiniSLMTranslator.translate(
        {"component": "cab_translate", "operation": intent[:120],
         "potential": 0.8, "threshold": 0.55},
        "kairos",
    )
    console.print(Panel(
        f"[bold]Input:[/bold] [italic]{intent}[/italic]\n\n"
        f"[bold]MiniSLM translation:[/bold]\n{slm_result}",
        title="[CabDriver-SLM] MiniSLM Translation",
        border_style="yellow",
        expand=False,
    ))


# ---------------------------------------------------------------------------
# cab create
# ---------------------------------------------------------------------------

@app.command("create")
def cab_create(
    output: Path = typer.Option(
        Path("portal_config.json"),
        "--output", "-o",
        help="Path to write the serialized portal_config.json",
    ),
):
    """Interactive wizard to define and serialize a new Portal capability boundary."""
    console.print(Panel(
        "[bold #D0A9F5]CabDriver Portal Creation Wizard[/bold #D0A9F5]\n"
        "[dim]Define a zero-trust capability boundary step by step.[/dim]",
        border_style="#D0A9F5",
        expand=False,
    ))

    ver          = typer.prompt("Portal version (e.g. 2.35)", default="2.35")
    chat_only    = typer.confirm("ChatOnly mode? (text-only, safest)", default=True)
    web_allowed  = False
    tools_allowed = False
    scrape_allowed = False
    transact = False

    if not chat_only:
        web_allowed    = typer.confirm("WebAllowed?    (fetch public URLs)", default=False)
        tools_allowed  = typer.confirm("ToolsAllowed?  (run local CLI tools)", default=False)
        scrape_allowed = typer.confirm("ScrapeAllowed? (dynamic web scraping)", default=False)
        transact       = typer.confirm("Transact?      (ledger write authority)", default=False)

    flags: list[str] = []
    if chat_only:      flags.append("ChatOnly")
    if web_allowed:    flags.append("WebAllowed")
    if tools_allowed:  flags.append("ToolsAllowed")
    if scrape_allowed: flags.append("ScrapeAllowed")
    if transact:       flags.append("Transact")

    canonical = f"miniConcierge v{ver} " + (" + ".join(flags) if flags else "ChatOnly")
    config = PortalParser.parse(canonical)

    console.print(f"\n[bold green]✔ Portal compiled:[/bold green] [cyan]{canonical}[/cyan]")
    console.print(f"  Effect ceiling:  [magenta]{config.effect_ceiling}[/magenta]")
    console.print(f"  Adapters:        {_adapters_str(config)}")
    console.print(f"  Config SHA-256:  [dim]{config.get_config_hash()[:48]}…[/dim]")

    if typer.confirm(f"\nWrite portal config to [bold]{output}[/bold]?", default=True):
        with open(output, "w", encoding="utf-8") as f:
            json.dump(config.to_dict(), f, indent=2)
        console.print(f"[bold green]✔ Written to {Path(output).resolve()}[/bold green]")
