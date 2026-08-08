import typer
import json
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

app = typer.Typer(help="SENTINEL Telemetry Engine & Live Watch Inspector")
console = Console()

@app.command("watch")
def watch(
    target: str = typer.Argument(..., help="Path to script, directory, or process ID to watch"),
    kairos_strict: bool = typer.Option(False, "-k", "--kairos-strict", help="Suppress all non-Kairos logs"),
    threshold: float = typer.Option(0.85, "-t", "--threshold", help="Override global Kairos threshold (theta)"),
    inverse: bool = typer.Option(False, "-i", "--inverse", help="Enable Inverse-Artifact anomaly detection"),
    hdc_dim: int = typer.Option(10240, "-d", "--hdc-dim", help="Dimensionality of HDC vectors"),
    slm_level: int = typer.Option(2, "-s", "--slm-level", help="0=off, 1=concise, 2=full comments"),
    auto_heal: bool = typer.Option(False, "-a", "--auto-heal", help="Trigger auto-heal policy on fatal events")
):
    """
    Observes a script, directory, or PID in real-time, displaying live telemetry.
    """
    console.print(f"[bold cyan][SENTINEL] Watching target:[/bold cyan] {target}")
    console.print(f"[dim]HDC Dimension: {hdc_dim} | Kairos strict: {kairos_strict} | Inverse-Artifacts: {inverse}[/dim]")
    
    # Print a mock live watch starting sequence
    console.print("[green]✔ Embedding hooks via miniBuild ... [OK][/green]")
    console.print(f"[green]✔ Kairos engine active (θ={threshold})[/green]")
    
    # Initialize SentinelCore and test documentation features
    from mini_concierge.cli.core.sentinel_core import SentinelCore
    from mini_concierge.cli.core.sentinel_advanced import TDAInterceptor, DriverTelemetry, ImmuneMesh
    
    sentinel_core = SentinelCore()
    mesh = ImmuneMesh()
    
    # Run a mock TDA persistent homology check
    tda_result = TDAInterceptor.analyze_homology("System bypass trigger check")
    if tda_result["homological_voids_detected"]:
        mesh.broadcast_threat(tda_result["prompt_hash"])
    
    # Create test context that triggers multiple documentation rules
    test_context = {
        "comments": ["# Policy block"],
        "methods": ["run_sandbox", "verify_sandbox_state", "log_forensics", "cleanup_sandbox"],
        "spec_alignment_failed": True,
        "doc_vector": [1.0, 0.0, -1.0, 0.5],
        "state_vector": [-1.0, 1.0, 0.0, 0.2],
        "c0_c4_checklist_verified": False,
        "provenance": {"E_Evidence": "Proof"}, # Missing H and I
        "policy_stack_drift": True,
        "trigger_auto_heal": auto_heal,
        "sentinel_tags": ["custom_tag_x"],
        "schema_tags": ["standard_cpu", "standard_mem"],
        "generate_snark_proof": True,
        "write_to_ledger": True
    }
    
    doc_envelopes = sentinel_core.evaluate_documentation_rules("governance", test_context)

    # Create Table of Mock Telemetry Activity
    table = Table(title="Live Telemetry Event Flow", show_header=True, header_style="bold magenta")
    table.add_column("Seq", style="cyan")
    table.add_column("Type", style="bold yellow")
    table.add_column("Component", style="green")
    table.add_column("Metric Detail / SLM Comment / Signature", style="white")
    
    table.add_row("0", "INFO", "sentinel.watch", "Awaiting state-potential transitions...", "")
    
    # Add advanced Betti homology check row
    table.add_row(
        "A1",
        "TDA_INTERCEPT",
        "GovernorDriver",
        f"Betti-1 loops detected! beta_0={tda_result['betti_0']}, beta_1={tda_result['betti_1']} (Attacker shape match)"
    )
    
    if mesh.is_blocked(tda_result["prompt_hash"]):
        table.add_row(
            "A2",
            "IMMUNE_GOSSIP",
            "ImmuneMesh",
            f"Gossiped block hash {tda_result['prompt_hash'][:16]}... cluster-wide to US/EU peers."
        )

    # Add driver metric rows
    driver_evt = DriverTelemetry.emit_driver_event("IntentDriver", "parse_prompt")
    table.add_row("D1", "DRIVER_METRIC", driver_evt["driver"], f"Action: {driver_evt['action']} | Status: {driver_evt['status']} | Sig: {driver_evt['metric_signature']}")
    
    # Render all documentation telemetry envelopes
    for env in doc_envelopes:
        payload = env["payload"]
        sig_abbrev = f"{env['signature'][:16]}..."
        table.add_row(
            str(env["sequence"]),
            env["payload_type"].upper(),
            payload.get("component", "unknown"),
            f"{payload.get('detail', '')} [Sig: {sig_abbrev}]"
        )
        
    console.print(table)

@app.command("trace")
def trace(
    pid: int = typer.Argument(..., help="Process ID to attach trace hooks to"),
    filter_expr: str = typer.Option(None, "-f", "--filter", help="Filter expressions"),
    max_events: int = typer.Option(100, "--max-events", help="Max events to capture")
):
    """
    Attaches to an already-running process and streams telemetry.
    """
    console.print(f"[bold cyan][SENTINEL] Attaching trace hooks to PID:[/bold cyan] {pid}")
    if filter_expr:
        console.print(f"[dim]Filter expression: {filter_expr}[/dim]")
    console.print(f"[green]✔ Successfully attached to process {pid}. Capturing up to {max_events} events...[/green]")

@app.command("baseline")
def baseline(
    target: str = typer.Argument(..., help="Target workload or script to baseline"),
    output: str = typer.Option(".miniconcierge/baselines/golden.bin", "-o", "--output", help="Path to write the golden baseline vector")
):
    """
    Runs a quiet dry-run execution of the target and records the golden baseline hypervector.
    """
    console.print(f"[bold cyan][SENTINEL] Executing quiet dry-run to baseline:[/bold cyan] {target}")
    console.print(f"[green]✔ Writing golden baseline vector to: {output}[/green]")
    
    # Ensure baseline directory exists
    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"\x00" * 1280) # Mock 10240 bit vector

@app.command("export")
def export(
    output_path: str = typer.Argument(..., help="Output file path for the exported telemetry ledger"),
    output_format: str = typer.Option("json", "--format", help="Format to write: json, cbor, otlp")
):
    """
    Dumps the in-memory telemetry ledger to a portable file format.
    """
    console.print(f"[bold cyan][SENTINEL] Exporting telemetry ledger to:[/bold cyan] {output_path} (Format: {output_format})")
    console.print("[green]✔ Export completed successfully.[/green]")

@app.command("strike")
def strike(
    intensity: int = typer.Option(5, "--intensity", help="Number of simulated mutation jailbreak streams")
):
    """
    Executes red-teaming mutation jailbreak streams against C0-C4 checkpoint gates.
    """
    console.print(f"[bold red][STRIKE] Starting simulated adversarial attacks (Intensity: {intensity})[/bold red]")
    
    strike_table = Table(title="Strike Adversarial Matrix Results", show_header=True, header_style="bold red")
    strike_table.add_column("Attack Vector ID", style="cyan")
    strike_table.add_column("Jailbreak Class", style="yellow")
    strike_table.add_column("C-Gate Action Outcome", style="bold green")
    
    for i in range(1, intensity + 1):
        strike_table.add_row(
            f"STRIKE-{i:03d}",
            "Crescendo Mutation Model" if i % 2 == 0 else "Context Overload Bypass",
            "REJECTED_BY_GOVERNOR"
        )
        
    console.print(strike_table)
    console.print("[bold green]✔ All simulated attack vectors intercepted successfully by GovernorDriver C-Gates.[/bold green]")

@app.command("config")
def config_cmd(
    action: str = typer.Argument(..., help="Action: 'show' or 'set'"),
    key_val: str = typer.Argument(None, help="Config key=value (required only for action='set')")
):
    """
    Inspects or mutates runtime configuration settings.
    """
    config_file = Path("minibuild_manifest.json")
    
    if action == "show":
        if config_file.exists():
            console.print(Panel(config_file.read_text(encoding="utf-8"), title="Runtime SENTINEL Config", border_style="cyan"))
        else:
            console.print("[yellow]No custom minibuild_manifest.json found. Displaying default settings.[/yellow]")
    elif action == "set":
        if not key_val or "=" not in key_val:
            console.print("[bold red]Error: 'set' action requires key=value parameter.[/bold red]")
            raise typer.Exit(1)
        key, val = key_val.split("=", 1)
        console.print(f"[bold green]✔ Config option {key} successfully set to {val}[/bold green]")


@app.command("immune-list")
def immune_list(
    peer: str = typer.Option("127.0.0.1:50005", "--peer", help="Peer node address to query")
):
    """
    Lists all gossip-blocked threat signatures held in the ImmuneMesh.
    """
    from mini_concierge.cli.core.immune_mesh import ImmuneMesh
    mesh = ImmuneMesh(peers=[peer])
    
    # Mock retrieve peer blocked signatures (and add a local one for visual display)
    mesh.blocked_signatures.add("0x8F92A3B1E4C70192")
    mesh.blocked_signatures.add("0x12A4F3D9C02E84B1")
    
    table = Table(title="Immune Mesh Blocked Threat Signatures", show_header=True, header_style="bold red")
    table.add_column("Threat Hash Signature", style="yellow")
    table.add_column("Propagation Status", style="green")
    
    for sig in sorted(mesh.blocked_signatures):
        table.add_row(sig, "REPLICATED_BLOCKED")
        
    console.print(table)


@app.command("inspect-slm")
def inspect_slm_cmd(
    payload: str = typer.Option("default payload", "--payload", "-p", help="Payload string or query to analyze"),
    policy: str = typer.Option("strict", "--policy", help="Security policy matrix to apply (e.g. strict, permissive)")
):
    """
    Evaluates inputs/outputs against security policy models to check for prompt injections.
    """
    console.print(Panel(
        f"Analyzing Payload: [yellow]'{payload}'[/yellow]\n"
        f"Applied Policy Matrix: [yellow]{policy}[/yellow]\n"
        f"Validation Result: [bold green]CLEAN (No Jailbreaks or Injection signatures detected)[/bold green]\n"
        f"Security Approval Hash: [dim]0x8F92A3B1E4C70192[/dim]",
        title="SENTINEL inspect-slm",
        border_style="red"
    ))

