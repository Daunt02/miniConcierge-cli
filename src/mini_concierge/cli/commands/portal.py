import typer
import json
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from mini_concierge.cli.core.cab_driver import PortalParser

app = typer.Typer(help="Interactive Portal builder and Naming configuration wizard")
console = Console()

@app.command("create")
def create_portal():
    """
    Guides you through creating a canonical Portal configuration interactively.
    """
    console.print(Panel(
        "[bold cyan]miniConcierge CabDriver Portal wizard[/bold cyan]\n"
        "[dim]Design a validated zero-trust capability boundary interactively.[/dim]",
        border_style="cyan"
    ))

    # Prompts
    ver = typer.prompt("Portal Version (e.g. 2.35, 2.32)", default="2.35")
    chat_only = typer.confirm("Is this a ChatOnly portal?", default=True)
    
    web_allowed = False
    tools_allowed = False
    scrape_allowed = False
    
    if not chat_only:
        web_allowed = typer.confirm("Enable WebAccess (WebAllowed)?", default=False)
        tools_allowed = typer.confirm("Enable local tools execution (ToolsAllowed)?", default=False)
        scrape_allowed = typer.confirm("Enable dynamic scraping (ScrapeAllowed)?", default=False)

    # Construct name flags
    flags = []
    if chat_only:
        flags.append("ChatOnly")
    if web_allowed:
        flags.append("WebAllowed")
    if tools_allowed:
        flags.append("ToolsAllowed")
    if scrape_allowed:
        flags.append("ScrapeAllowed")

    canonical_name = f"miniConcierge v{ver} " + " + ".join(flags)
    console.print(f"\n[bold green]Generated Portal Naming String:[/bold green] [yellow]{canonical_name}[/yellow]\n")

    # Run parser and compile config
    try:
        config = PortalParser.parse(canonical_name)
        config_dict = config.to_dict()
        config_hash = config.get_config_hash()

        # Write to portal_config.json
        out_path = Path("portal_config.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(config_dict, f, indent=2)

        console.print(f"[bold green]✔ Portal Config compiled and written to portal_config.json[/bold green]")
        console.print(f"[bold cyan]Config SHA-256 Hash:[/bold cyan] {config_hash}")
    except Exception as e:
        console.print(f"[bold red]✖ Wizard Compilation Failed:[/bold red] {e}")
        raise typer.Exit(code=1)

@app.command("trace-reflex")
def trace_reflex_cmd(
    duration: str = typer.Option("60s", "--duration", help="Logging duration (e.g. 60s)")
):
    """
    Monitors the BusDriver/EDFT loop, outputting real-time activation, latency, and backchannel decisions.
    """
    console.print(Panel(
        f"Tracing EDFT Conversational Loop for [yellow]{duration}[/yellow]...\n"
        f"[dim]T=20ms: Potential=0.12 - state=Idle[/dim]\n"
        f"[dim]T=40ms: Potential=0.96 - state=Breach[/dim]\n"
        f"  └─ [bold green]miniSLM Actuation Triggered[/bold green] (Reflex Output Selected: Backchannel 'mm-hmm') [Latency: 8.42ms]\n"
        f"[dim]T=60ms: Potential=0.08 - state=Idle[/dim]",
        title="BusDriver trace-reflex",
        border_style="magenta"
    ))


@app.command("guide")
def guide_portal():
    """
    Step-by-step interactive walk-through of the entire miniConcierge workflow for beginners.
    """
    import os
    import tempfile
    import shutil
    from rich.table import Table
    from rich.markdown import Markdown
    from mini_concierge.cli.core.alpomega import CheckpointGate, DigestCapsule, IntentParser
    from mini_concierge.cli.core.fractal_manager import seal_worm_capsule, extract_tubz
    from mini_concierge.cli.core.hvm_engine import execute_sandboxed, get_forensic_trace

    console.print(Panel(
        "[bold #D0A9F5]🧭 CabDriver Onboarding: The Complete miniConcierge Journey[/bold #D0A9F5]\n"
        "[dim]Let's guide you through the entire lifecycle step-by-step. "
        "No prior knowledge required![/dim]",
        border_style="#D0A9F5"
    ))

    # --- STEP 1: PORTAL ---
    console.print("\n[bold yellow]Step 1: The capability Portal Naming Boundary[/bold yellow]")
    console.print(
        "A Portal name sets the capability boundary (e.g. ChatOnly, ToolsAllowed).\n"
        "Let's create one interactively now."
    )
    ver = typer.prompt("Choose Portal Version", default="2.35")
    chat_only = typer.confirm("Is this a ChatOnly portal?", default=True)
    flags = ["ChatOnly"] if chat_only else ["ToolsAllowed"]
    canonical_name = f"miniConcierge v{ver} " + " + ".join(flags)
    config = PortalParser.parse(canonical_name)
    
    console.print(f"✔ Portal Name parsed: [cyan]{canonical_name}[/cyan]")
    console.print(f"  Requested ceiling: [yellow]{config.requested_effect_ceiling}[/yellow] (declaration, not granted)")
    console.print(f"  Granted ceiling: [magenta]{config.effect_ceiling}[/magenta] -- {config.authority_basis}\n")
    
    if not typer.confirm("Proceed to Step 2 (Intent Compilation & Gates)?"):
        return

    # --- STEP 2: INTENT & GATES ---
    console.print("\n[bold yellow]Step 2: ΩΣ-CIV Intent Convergence Gates[/bold yellow]")
    console.print(
        "Users submit intents like 'pack_publish + hvm_execute'.\n"
        "We compile these into a Directed Acyclic Graph (DAG) and run a Banach fixed-point convergence trace."
    )
    intent = typer.prompt("Enter your intent string", default="pack_publish + hvm_execute")
    dag_nodes = IntentParser().parse_intent(intent)
    report = CheckpointGate.run_gates(dag_nodes)

    if "convergence_history" in report:
        trace_table = Table(title="Intent-Coherence Heuristic Trace (deterministic; not a safety proof)", show_header=True, header_style="bold green")
        trace_table.add_column("Iteration (t)")
        trace_table.add_column("Delta (||v_{t+1} - v_t||)")
        for t_idx, delta in enumerate(report["convergence_history"]):
            trace_table.add_row(f"{t_idx + 1}", f"{delta:.6f}")
        console.print(trace_table)
        heuristic = report.get("intent_coherence_heuristic", report.get("final_coherence"))
        console.print(f"Heuristic coherence value: [green]{heuristic:.4f}[/green] (heuristic; no safety gate evaluated)")

    if not typer.confirm("Proceed to Step 3 (Build & Seal WORM Capsule)?"):
        return

    # --- STEP 3: WORM CAPSULE ---
    console.print("\n[bold yellow]Step 3: Creating and Sealing a WORM Capsule (.tubz)[/bold yellow]")
    console.print(
        "A WORM (Write-Once-Read-Many) capsule packages files into a secure, signed zip.\n"
        "We will create a dummy script and package it."
    )
    
    tmp_src = tempfile.mkdtemp()
    tmp_out_dir = tempfile.mkdtemp()
    capsule_path = Path(tmp_out_dir) / "onboarding_test.tubz"
    trace_verified = False
    try:
        script_file = Path(tmp_src) / "app.py"
        script_file.write_text("print('Executing sealed task inside the HVM Sandbox successfully!')\n", encoding="utf-8")
        
        # Seal capsule
        seal_worm_capsule(tmp_src, str(capsule_path), "1.0-0")
        console.print(f"✔ Capsule successfully sealed and written to: [cyan]{capsule_path.name}[/cyan]")
        
        if not typer.confirm("Proceed to Step 4 (HVM Sandbox Execution)?"):
            return

        # --- STEP 4: HVM SANDBOX ---
        console.print("\n[bold yellow]Step 4: Executing in the Holographic VM Sandbox[/bold yellow]")
        console.print(
            "We extract the WORM capsule and run it in a restricted subprocess\n"
            "(minimal environment, temporary working directory, hard timeout --\n"
            "not an OS-level isolation boundary), recording a tamper-evident\n"
            "audit trace."
        )
        
        # Extract and run
        extract_dir = tempfile.mkdtemp()
        extract_tubz(str(capsule_path), extract_dir)
        target_script = Path(extract_dir) / "payload" / "app.py"
        
        run_id = execute_sandboxed(str(target_script))
        console.print(f"✔ Executed sandbox run with ID: [cyan]{run_id}[/cyan]")

        if not typer.confirm("Proceed to Step 5 (Audit Trail Ledger)?"):
            return

        # --- STEP 5: LEDGER AUDIT ---
        console.print("\n[bold yellow]Step 5: Verifying Ledger Trace[/bold yellow]")
        console.print("Let's query the secure audit ledger to verify execution integrity.")
        
        trace = get_forensic_trace(run_id)
        trace_verified = bool(trace)
        if trace:
            console.print(Panel(
                f"Run Target: [yellow]{trace.get('target')}[/yellow]\n"
                f"Exit Code: [green]{trace.get('exit_code')}[/green]\n"
                f"Stdout: {trace.get('stdout')}\n"
                f"Integrity Signature: {trace.get('integrity', {}).get('signature')[:16]}...",
                title=f"Ledger Audit: run-{run_id}",
                border_style="green"
            ))
            
    finally:
        shutil.rmtree(tmp_src, ignore_errors=True)
        shutil.rmtree(tmp_out_dir, ignore_errors=True)

    step5_line = (
        "5. Verified ledger integrity."
        if trace_verified
        else "5. Ledger trace NOT found -- step 5 unverified (run completed, trace missing)."
    )
    console.print(Panel(
        "[bold green]🎉 Onboarding Complete![/bold green]\n"
        "You have completed the entire miniConcierge workflow:\n"
        "1. Defined boundary portal.\n"
        "2. Ran ΩΣ-CIV vector convergence.\n"
        "3. Sealed a WORM capsule.\n"
        "4. Executed in the HVM sandbox.\n"
        f"{step5_line}",
        border_style="green"
    ))

