import typer
import json
from rich.console import Console
from rich.panel import Panel
from rich.json import JSON

from cli.core.alpomega import IntentParser, CheckpointGate, DigestCapsule

app = typer.Typer(help="ALPOmega NLP-to-DAG Router")
console = Console()

@app.command("chat")
def civ_chat(intent: str = typer.Argument(..., help="Natural language command intent")):
    """
    Translates human intent into a deterministic, schema-valid DAG plan,
    routes it through C0-C4 checkpoint gates, and seals it into a DIGESTCAPSULE.
    """
    try:
        console.print(f"[bold dim]User Intent:[/bold dim] {intent}")
        
        # 1. Parse Intent into DAG
        with console.status("[bold yellow]ALPOmega: Parsing intent into DAG nodes...[/bold yellow]"):
            parser = IntentParser()
            dag_nodes = parser.parse_intent(intent)
            
        # 2. Run C0-C4 Checkpoints
        with console.status("[bold yellow]ALPOmega: Routing through C0-C4 Governance Gates...[/bold yellow]"):
            report = CheckpointGate.run_gates(dag_nodes)
            
        if report["overall_status"] != "APPROVED":
            console.print(f"[bold red]✖ PLAN REJECTED BY GOVERNANCE GATES:[/bold red] {report['overall_status']}")
            raise typer.Exit(code=1)
            
        # 3. Seal into DIGESTCAPSULE
        with console.status("[bold yellow]ALPOmega: Sealing DIGESTCAPSULE with E/I/H Provenance...[/bold yellow]"):
            capsule = DigestCapsule.create(intent, dag_nodes, report)
            
        # 4. Output Immutable Capsule
        console.print("[bold green]✔ Schema-Valid DAG Plan Generated & Sealed.[/bold green]")
        
        # Display the JSON nicely
        capsule_json = json.dumps(capsule, indent=2)
        console.print(Panel(JSON(capsule_json), title="[bold cyan]DIGESTCAPSULE[/bold cyan]", border_style="cyan"))
        
    except Exception as e:
        console.print(f"[bold red]✖ ALPOmega Fault:[/bold red] {e}")
        raise typer.Exit(code=1)
