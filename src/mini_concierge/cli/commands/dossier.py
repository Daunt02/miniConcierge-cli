import typer
import json
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.json import JSON
from rich.table import Table
from mini_concierge.cli.core.dossier import Dossier

app = typer.Typer(help="Manage high-resolution Dossiers and perform interactive/non-interactive updates")
console = Console()

@app.command("create")
def dossier_create(
    out_file: str = typer.Option("dossier.json", "--out", "-o", help="Output file path"),
    intelligence_id: str = typer.Option(None, "--intel-id", help="Custom URN/UUID for the intelligence object")
):
    """
    Initializes a new Dossier shell with standard structure.
    """
    data = {}
    if intelligence_id:
        data["IntelligenceID"] = intelligence_id
    
    dossier = Dossier(data)
    
    # Let's save the initial file
    out_path = Path(out_file)
    try:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(dossier.to_dict(), f, indent=2)
        console.print(f"[bold green]✔ Created new empty Dossier at:[/bold green] {out_file}")
    except Exception as e:
        console.print(f"[bold red]✖ Failed to create dossier:[/bold red] {e}")
        raise typer.Exit(code=1)

@app.command("view")
def dossier_view(
    file_path: str = typer.Argument(..., help="Path to the Dossier JSON file")
):
    """
    Renders a formatted, color-coded view of the Dossier layers.
    """
    path = Path(file_path)
    if not path.exists():
        console.print(f"[bold red]✖ File not found:[/bold red] {file_path}")
        raise typer.Exit(code=1)
        
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        dossier = Dossier(data)
    except Exception as e:
        console.print(f"[bold red]✖ Failed to load dossier:[/bold red] {e}")
        raise typer.Exit(code=1)
        
    # Build beautiful rendering
    console.print(Panel(
        f"[bold cyan]Dossier ID:[/bold cyan] {dossier.dossier_id}\n"
        f"[bold cyan]Intelligence ID:[/bold cyan] {dossier.intelligence_id}\n"
        f"[bold cyan]Created At:[/bold cyan] {dossier.created_at}\n"
        f"[bold cyan]Status:[/bold cyan] {dossier.status} | [bold cyan]Signed:[/bold cyan] {dossier.signed} ({dossier.signer})\n"
        f"[bold cyan]Manifest Hash:[/bold cyan] {dossier.manifest_hash or 'Not calculated'}",
        title="[bold yellow]Dossier[/bold yellow]",
        border_style="yellow"
    ))
    
    console.print(Panel(
        JSON(json.dumps(dossier.analysis_engine_output, indent=2)),
        title="[bold green]Analysis Engine Output (Layer 3)[/bold green]",
        border_style="green"
    ))
    
    console.print(Panel(
        JSON(json.dumps(dossier.future_projection, indent=2)),
        title="[bold magenta]Future Projections (Layer 4)[/bold magenta]",
        border_style="magenta"
    ))

    console.print(Panel(
        JSON(json.dumps(dossier.action_intelligence, indent=2)),
        title="[bold blue]Action Intelligence Directives (Layer 5)[/bold blue]",
        border_style="blue"
    ))

@app.command("update")
def dossier_update(
    file_path: str = typer.Argument(..., help="Path to the Dossier JSON file"),
    field: str = typer.Option(..., "--field", "-f", help="Field path (dot notation, e.g. AnalysisEngineOutput.CurrentState)"),
    value: str = typer.Option(..., "--value", "-v", help="New value for the field (strings or JSON-parsed values)")
):
    """
    Updates a specific field in the Dossier non-interactively.
    """
    path = Path(file_path)
    if not path.exists():
        console.print(f"[bold red]✖ File not found:[/bold red] {file_path}")
        raise typer.Exit(code=1)
        
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        dossier = Dossier(data)
    except Exception as e:
        console.print(f"[bold red]✖ Failed to load dossier:[/bold red] {e}")
        raise typer.Exit(code=1)

    # Try parsing value as JSON if possible (for lists, dicts)
    try:
        parsed_val = json.loads(value)
    except Exception:
        parsed_val = value

    try:
        dossier.update_field(field, parsed_val)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dossier.to_dict(), f, indent=2)
        console.print(f"[bold green]✔ Successfully updated field '{field}' to '{parsed_val}'[/bold green]")
        console.print("[dim]Signature invalidated. Please re-sign before verification.[/dim]")
    except Exception as e:
        console.print(f"[bold red]✖ Update failed:[/bold red] {e}")
        raise typer.Exit(code=1)

@app.command("edit")
def dossier_edit(
    file_path: str = typer.Argument(..., help="Path to the Dossier JSON file")
):
    """
    Starts an interactive menu to edit Dossier sections in the terminal.
    """
    path = Path(file_path)
    if not path.exists():
        console.print(f"[bold red]✖ File not found:[/bold red] {file_path}")
        raise typer.Exit(code=1)
        
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        dossier = Dossier(data)
    except Exception as e:
        console.print(f"[bold red]✖ Failed to load dossier:[/bold red] {e}")
        raise typer.Exit(code=1)

    while True:
        console.print("\n[bold yellow]--- Interactive Dossier Editor ---[/bold yellow]")
        console.print(f"File: [cyan]{file_path}[/cyan]")
        console.print(f"Current State: [green]{dossier.analysis_engine_output.get('CurrentState', '')}[/green]")
        console.print("1. Edit CurrentState")
        console.print("2. Add Driver")
        console.print("3. Add Risk")
        console.print("4. Add Opportunity")
        console.print("5. Edit 6M Forecast")
        console.print("6. Edit 12M Forecast")
        console.print("7. Edit 18M Forecast")
        console.print("8. Add Recommended Action")
        console.print("9. Add Context Node")
        console.print("10. Add Causal Edge")
        console.print("11. Add Evidence Claim")
        console.print("12. Add Evidence Contradiction")
        console.print("13. Add Decision Point")
        console.print("14. Add Monitoring Signal")
        console.print("15. Save and Exit")
        console.print("16. Discard and Exit")
        
        choice = typer.prompt("Select an option (1-16)", type=int)
        
        if choice == 1:
            val = typer.prompt("New CurrentState")
            dossier.update_field("AnalysisEngineOutput.CurrentState", val)
        elif choice == 2:
            val = typer.prompt("New Driver to add")
            drivers = dossier.analysis_engine_output.get("Drivers", [])
            drivers.append(val)
            dossier.update_field("AnalysisEngineOutput.Drivers", drivers)
        elif choice == 3:
            val = typer.prompt("New Risk to add")
            risks = dossier.analysis_engine_output.get("Risks", [])
            risks.append(val)
            dossier.update_field("AnalysisEngineOutput.Risks", risks)
        elif choice == 4:
            val = typer.prompt("New Opportunity to add")
            opps = dossier.analysis_engine_output.get("Opportunities", [])
            opps.append(val)
            dossier.update_field("AnalysisEngineOutput.Opportunities", opps)
        elif choice == 5:
            val = typer.prompt("New 6M Forecast")
            dossier.update_field("FutureProjection.6M", val)
        elif choice == 6:
            val = typer.prompt("New 12M Forecast")
            dossier.update_field("FutureProjection.12M", val)
        elif choice == 7:
            val = typer.prompt("New 18M Forecast")
            dossier.update_field("FutureProjection.18M", val)
        elif choice == 8:
            val = typer.prompt("New Recommended Action to add")
            actions = dossier.action_intelligence.get("RecommendedActions", [])
            actions.append(val)
            dossier.update_field("ActionIntelligence.RecommendedActions", actions)
        elif choice == 9:
            node_id = typer.prompt("Node ID")
            ent_type = typer.prompt("Entity Type")
            label = typer.prompt("Label")
            nodes = dossier.context_graph.get("nodes", [])
            nodes.append({"node_id": node_id, "entity_type": ent_type, "label": label})
            dossier.update_field("ContextGraph.nodes", nodes)
        elif choice == 10:
            src = typer.prompt("Source Node ID")
            tgt = typer.prompt("Target Node ID")
            rel = typer.prompt("Relation Type (e.g. CAUSES, DEPENDS_ON)")
            edges = dossier.context_graph.get("edges", [])
            edges.append({"source_node_id": src, "target_node_id": tgt, "relation_type": rel})
            dossier.update_field("ContextGraph.edges", edges)
        elif choice == 11:
            claim_id = typer.prompt("Claim ID")
            text = typer.prompt("Claim Statement/Text")
            conf = typer.prompt("Confidence Score (0.0 to 1.0)", type=float)
            claims = dossier.evidence_matrix.get("claims", [])
            claims.append({"claim_id": claim_id, "text": text, "confidence": conf})
            dossier.update_field("EvidenceMatrix.claims", claims)
        elif choice == 12:
            contra_id = typer.prompt("Contradiction ID")
            text = typer.prompt("Contradiction Statement/Text")
            contras = dossier.evidence_matrix.get("contradictions", [])
            contras.append({"contradiction_id": contra_id, "text": text})
            dossier.update_field("EvidenceMatrix.contradictions", contras)
        elif choice == 13:
            pt = typer.prompt("Decision Point Scope/Description")
            dl = typer.prompt("Deadline (YYYY-MM-DD)")
            pts = dossier.action_intelligence.get("DecisionPoints", [])
            pts.append({"point": pt, "deadline": dl})
            dossier.update_field("ActionIntelligence.DecisionPoints", pts)
        elif choice == 14:
            sig = typer.prompt("Monitoring Signal Source/RSS")
            freq = typer.prompt("Frequency (e.g. hourly, daily)")
            sigs = dossier.action_intelligence.get("MonitoringSignals", [])
            sigs.append({"signal": sig, "frequency": freq})
            dossier.update_field("ActionIntelligence.MonitoringSignals", sigs)
        elif choice == 15:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(dossier.to_dict(), f, indent=2)
                console.print("[bold green]✔ Dossier saved successfully.[/bold green]")
                break
            except Exception as e:
                console.print(f"[bold red]✖ Save failed:[/bold red] {e}")
        elif choice == 16:
            console.print("[yellow]Changes discarded.[/yellow]")
            break
        else:
            console.print("[bold red]Invalid option. Try again.[/bold red]")

@app.command("add-node")
def dossier_add_node(
    file_path: str = typer.Argument(..., help="Path to the Dossier JSON file"),
    node_id: str = typer.Option(..., "--id", "-i", help="ID of the context node"),
    entity_type: str = typer.Option(..., "--type", "-t", help="Entity type of the context node"),
    label: str = typer.Option(..., "--label", "-l", help="Label description of the context node")
):
    """
    Appends a new Context Node to the Context Graph.
    """
    path = Path(file_path)
    if not path.exists():
        console.print(f"[bold red]✖ File not found:[/bold red] {file_path}")
        raise typer.Exit(code=1)
    with open(path, "r", encoding="utf-8") as f:
        dossier = Dossier(json.load(f))
    nodes = dossier.context_graph.get("nodes", [])
    nodes.append({"node_id": node_id, "entity_type": entity_type, "label": label})
    dossier.update_field("ContextGraph.nodes", nodes)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dossier.to_dict(), f, indent=2)
    console.print(f"[bold green]✔ Added context node '{node_id}'[/bold green]")

@app.command("add-edge")
def dossier_add_edge(
    file_path: str = typer.Argument(..., help="Path to the Dossier JSON file"),
    source: str = typer.Option(..., "--source", "-s", help="Source node ID"),
    target: str = typer.Option(..., "--target", "-t", help="Target node ID"),
    relation: str = typer.Option("CAUSES", "--relation", "-r", help="Relation type description")
):
    """
    Appends a new Causal Relationship Edge to the Context Graph.
    """
    path = Path(file_path)
    if not path.exists():
        console.print(f"[bold red]✖ File not found:[/bold red] {file_path}")
        raise typer.Exit(code=1)
    with open(path, "r", encoding="utf-8") as f:
        dossier = Dossier(json.load(f))
    edges = dossier.context_graph.get("edges", [])
    edges.append({"source_node_id": source, "target_node_id": target, "relation_type": relation})
    dossier.update_field("ContextGraph.edges", edges)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dossier.to_dict(), f, indent=2)
    console.print(f"[bold green]✔ Added causal edge '{source} -> {target}'[/bold green]")

@app.command("add-claim")
def dossier_add_claim(
    file_path: str = typer.Argument(..., help="Path to the Dossier JSON file"),
    claim_id: str = typer.Option(..., "--id", "-i", help="ID of the claim"),
    text: str = typer.Option(..., "--text", "-t", help="Text/Description of the claim"),
    confidence: float = typer.Option(1.0, "--confidence", "-c", help="Confidence score of the claim (0.0 to 1.0)")
):
    """
    Appends a new evidence claim to the Evidence Matrix.
    """
    path = Path(file_path)
    if not path.exists():
        console.print(f"[bold red]✖ File not found:[/bold red] {file_path}")
        raise typer.Exit(code=1)
    with open(path, "r", encoding="utf-8") as f:
        dossier = Dossier(json.load(f))
    claims = dossier.evidence_matrix.get("claims", [])
    claims.append({"claim_id": claim_id, "text": text, "confidence": confidence})
    dossier.update_field("EvidenceMatrix.claims", claims)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dossier.to_dict(), f, indent=2)
    console.print(f"[bold green]✔ Added evidence claim '{claim_id}'[/bold green]")

@app.command("sign")
def dossier_sign(
    file_path: str = typer.Argument(..., help="Path to the Dossier JSON file"),
    key: str = typer.Option(None, "--key", "-k", help="Path to Ed25519 private key. Defaults to repository private key.")
):
    """
    Computes hashes and signs the Dossier with an Ed25519 private key.
    """
    path = Path(file_path)
    if not path.exists():
        console.print(f"[bold red]✖ File not found:[/bold red] {file_path}")
        raise typer.Exit(code=1)
        
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        dossier = Dossier(data)
        
        dossier.sign(key_path=key)
        
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dossier.to_dict(), f, indent=2)
            
        console.print(f"[bold green]✔ Successfully signed Dossier.[/bold green]")
        console.print(f"[bold cyan]Manifest Hash:[/bold cyan] {dossier.manifest_hash}")
        console.print(f"[bold cyan]Signature:[/bold cyan] {dossier.signature[:30]}...")
    except Exception as e:
        console.print(f"[bold red]✖ Signing failed:[/bold red] {e}")
        raise typer.Exit(code=1)

@app.command("verify")
def dossier_verify(
    file_path: str = typer.Argument(..., help="Path to the Dossier JSON file"),
    key: str = typer.Option(None, "--key", "-k", help="Path to Ed25519 public key. Defaults to repository public key.")
):
    """
    Validates C0-C4 gate compliance for the Dossier.
    """
    path = Path(file_path)
    if not path.exists():
        console.print(f"[bold red]✖ File not found:[/bold red] {file_path}")
        raise typer.Exit(code=1)
        
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        dossier = Dossier(data)
        
        results = dossier.verify(public_key_path=key)
        
        table = Table(title=f"Dossier Verification Summary: {file_path}")
        table.add_column("Gate", style="cyan")
        table.add_column("Description", style="white")
        table.add_column("Status", style="green")
        
        table.add_row("C0", "Schema Conformance", "[green]PASS[/green]" if results["C0_schema_conformance"] else "[red]FAIL[/red]")
        table.add_row("C1", "Namespace Correctness (urn:uuid:)", "[green]PASS[/green]" if results["C1_namespace_correctness"] else "[red]FAIL[/red]")
        table.add_row("C2", "Confidence Bounds Range", "[green]PASS[/green]" if results["C2_confidence_bounds"] else "[red]FAIL[/red]")
        table.add_row("C3", "Temporal Coherence", "[green]PASS[/green]" if results["C3_temporal_coherence"] else "[red]FAIL[/red]")
        table.add_row("C4", "Cryptographic Seal & Manifest", "[green]PASS[/green]" if results["C4_deterministic_projection"] else "[red]FAIL[/red]")
        
        console.print(table)
        
        if results["errors"]:
            console.print("\n[bold red]Verification Errors Found:[/bold red]")
            for err in results["errors"]:
                console.print(f"  • {err}")
            raise typer.Exit(code=1)
        else:
            console.print("\n[bold green]✔ DOSSIER VERIFIED AND C4-SEALED SUCCESSFULLY.[/bold green]")
            
    except Exception as e:
        console.print(f"[bold red]✖ Verification failed:[/bold red] {e}")
        raise typer.Exit(code=1)
