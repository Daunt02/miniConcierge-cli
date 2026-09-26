"""Forge CLI — Artifact Builder + Deliverable Compiler."""
from __future__ import annotations
import json
import asyncio
from pathlib import Path
import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from mini_concierge.forge import create_default_forge
from mini_concierge.forge.types import ArtifactSpec, ArtifactSource, ArtifactTarget
from mini_concierge.forge.hash_utils import stable_stringify

app = typer.Typer(help="Forge — canonical Artifact Builder + Deliverable Compiler")
console = Console()

def _forge():
    return create_default_forge()

@app.command("inspect")
def inspect(target: str = typer.Argument(None, help="artifact type | format | adapterId (empty=overview)")):
    f = _forge()
    if not target:
        info = {"artifactTypes": len(f["artifact_registry"].list()), "formats": len(f["format_registry"].list()), "adapters": len(f["adapters"].list()), "hash": f["hash"]()}
        console.print_json(json.dumps(info))
        return
    art = f["artifact_registry"].get(target)
    if art:
        console.print_json(json.dumps({"type": art.type, "category": art.category, "supportedFormats": art.supportedFormats, "defaultFormat": art.defaultFormat, "verificationStrategy": art.verificationStrategy}, indent=2)); return
    fmt = f["format_registry"].get(target)
    if fmt:
        console.print_json(json.dumps({"format": fmt.format, "category": fmt.category, "status": fmt.status, "adapterId": fmt.adapterId, "verificationMethod": fmt.verificationMethod}, indent=2)); return
    ad = f["adapters"].get(target)
    if ad:
        console.print_json(json.dumps(ad.capability.__dict__, indent=2)); return
    console.print(f"[red]Not found: {target}[/red]"); raise typer.Exit(1)

@app.command("formats")
def formats(
    action: str = typer.Argument("list", help="list|matrix|inspect"),
    name: str = typer.Argument(None, help="format name when action=inspect"),
):
    f = _forge()
    if action == "list":
        rows = f["format_registry"].list()
        table = Table(title="Forge Formats")
        table.add_column("Format"); table.add_column("Category"); table.add_column("Status"); table.add_column("Adapter")
        for r in rows:
            table.add_row(r.format, r.category, r.status, r.adapterId or "-")
        console.print(table)
    elif action == "matrix":
        rows = f["format_registry"].matrix()
        table = Table(title="ArtifactType × Format × Adapter × Status")
        table.add_column("ArtifactType"); table.add_column("Format"); table.add_column("Adapter"); table.add_column("Status")
        for r in rows:
            table.add_row(r["artifactType"], r["format"], r["adapterId"] or "-", r["status"])
        console.print(table)
    elif action == "inspect":
        if not name:
            console.print("[red]Usage: forge formats inspect <format>[/red]"); raise typer.Exit(1)
        e = f["format_registry"].get(name)
        if not e:
            console.print(f"[red]Format not found: {name}[/red]"); raise typer.Exit(1)
        console.print_json(json.dumps(e.__dict__, indent=2))
    else:
        console.print("[red]Use: list|matrix|inspect[/red]"); raise typer.Exit(1)

@app.command("adapters")
def adapters(action: str = typer.Argument("list", help="list|inspect"), name: str = typer.Argument(None)):
    f = _forge()
    if action == "list":
        table = Table(title="Forge Adapters")
        table.add_column("AdapterId"); table.add_column("Version"); table.add_column("Formats"); table.add_column("Determinism"); table.add_column("CapabilityState")
        for c in f["adapters"].list():
            rec = f["capability_states"].get(c.adapterId)
            state = rec.state if rec else "UNRECORDED"
            table.add_row(c.adapterId, c.version, ",".join(c.supportedFormats), c.determinism, state)
        console.print(table)
    elif action == "inspect":
        if not name:
            console.print("[red]Usage: forge adapters inspect <adapterId>[/red]"); raise typer.Exit(1)
        ad = f["adapters"].get(name)
        if not ad: console.print(f"[red]Adapter not found: {name}[/red]"); raise typer.Exit(1)
        detail = dict(ad.capability.__dict__)
        rec = f["capability_states"].get(name)
        if rec:
            detail["capabilityState"] = rec.state
            detail["stateHistory"] = [t.__dict__ for t in rec.state_history]
            if rec.demotion_reason:
                detail["demotionReason"] = rec.demotion_reason
        console.print_json(json.dumps(detail, indent=2))

@app.command("matrix")
def matrix():
    f = _forge()
    rows = f["format_registry"].matrix()
    table = Table(title="Capability Matrix — ArtifactType × Format × Adapter × Status")
    table.add_column("ArtifactType"); table.add_column("Format"); table.add_column("Adapter"); table.add_column("Status")
    for r in rows:
        table.add_row(r["artifactType"], r["format"], r["adapterId"] or "-", r["status"])
    console.print(table)

@app.command("hash")
def hash_cmd():
    f = _forge()
    console.print(f["hash"]())

@app.command("plan")
def plan():
    f = _forge()
    info = {"stages": ["intake","spec","plan","govern","prepare","build","materialize","verify","package","receipt","seal"], "deterministic": True, "hash": f["hash"]()}
    console.print_json(json.dumps(info, indent=2))

@app.command("build")
def build(
    artifact_id: str = typer.Argument(..., help="artifact id"),
    fmt: str = typer.Option("json", "--format", "-f", help="target format"),
    type_: str = typer.Option("Dataset", "--type", "-t", help="artifact type"),
    target: str = typer.Option(None, "--target", help="adapter id override"),
    output: str = typer.Option(None, "--output", "-o", help="output file"),
    allow_simulation: bool = typer.Option(False, "--allow-simulation", help="explicitly permit a SIMULATION_TOKEN adapter (non-production output)"),
):
    f = _forge()
    # Choose inlineData appropriate to type/format for deterministic demo
    if type_ in ("Dataset","Table","Spreadsheet","BOM","CutList") and fmt in ("csv","tsv","xlsx"):
        inline = [{"id": 1, "name": "alpha", "value": 42}, {"id": 2, "name": "beta", "value": 7}]
    elif fmt in ("json","jsonl","yaml","xml","sql"):
        inline = {"hello": "forge", "id": artifact_id, "rows": [{"id": 1, "name": "alpha"}]}
    elif type_ in ("VectorScene","Illustration","Diagram","Drawing") and fmt == "svg":
        inline = {"width": 800, "height": 600, "primitives": [{"type": "rect", "x": 10, "y": 10, "w": 100, "h": 50, "fill": "#3b82f6"}]}
    elif type_ in ("RasterImage","Texture") or fmt in ("png","jpeg","webp"):
        inline = None
    elif type_ in ("Scene","Mesh","Animation") or fmt in ("glb","gltf","obj","stl","usd"):
        inline = {"name": artifact_id, "objects": [{"name": "Cube", "vertices": 8, "faces": 12}]}
    elif type_ in ("Part","Assembly"):
        inline = None
    else:
        inline = {"hello": "forge", "id": artifact_id}
    spec = ArtifactSpec(id=artifact_id, type=type_, category="data", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline", inlineData=inline), target=ArtifactTarget(format=fmt, adapterId=target), dependencies=[], config={"title": artifact_id, "body": f"Forge build {artifact_id}", "width": 800, "height": 600, "duration": 5}, metadata={}, createdAt=0)

    async def _run():
        adapter = f["adapters"].resolve(spec.type, spec.format)
        if not adapter:
            console.print(f"[red]No adapter for {spec.type} -> {spec.format}[/red]"); raise typer.Exit(1)
        # P0/P2 capability freeze: SIMULATION_TOKEN adapters fail closed here.
        # The only way through is the explicitly named simulation pathway.
        cap_state = None
        cap_reason = None
        rec = f["capability_states"].get(adapter.id)
        if rec:
            cap_state = rec.state
            cap_reason = rec.demotion_reason
        if cap_state == "SIMULATION_TOKEN" and not allow_simulation:
            console.print(f"[red]BLOCKED: adapter {adapter.id} is SIMULATION_TOKEN, not a production capability.[/red]")
            if cap_reason:
                console.print(f"[yellow]{cap_reason}[/yellow]")
            console.print("[yellow]This output would be a placeholder/token, not a genuine artifact.[/yellow]")
            console.print("[dim]Re-run with --allow-simulation to explicitly accept non-production output.[/dim]")
            raise typer.Exit(2)
        result = await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode": "portable", "dryRun": False, "permissions": ["read","write"]})
        info = {"artifactId": spec.id, "type": spec.type, "format": spec.format, "adapterId": result["manifest"].adapterId, "adapterVersion": result["manifest"].adapterVersion, "capabilityState": cap_state, "outputHash": result["manifest"].outputHash, "verification": result["verification"].status, "receiptId": result["receipt"].receiptId, "bytesLength": len(result["bytes"])}
        if cap_state == "SIMULATION_TOKEN":
            info["simulationWarning"] = "SIMULATION_TOKEN output: placeholder/token, NOT a production artifact"
        console.print(Panel(json.dumps(info, indent=2), title=f"Forge Build — {artifact_id}", border_style="green"))
        if output:
            Path(output).write_bytes(result["bytes"])
            console.print(f"[green]Wrote {output} ({len(result['bytes'])} bytes)[/green]")
        else:
            # also emit deliverable structure hint
            console.print(f"[dim]Deliverable pattern: Artifact -> Adapter({info['adapterId']}) -> Materialization -> Verification({info['verification']}) -> Receipt({info['receiptId']}) -> .tubz[/dim]")

    asyncio.run(_run())

@app.command("verify")
def verify(artifact_id: str = typer.Argument(...)):
    console.print(f"[yellow]verify {artifact_id} — requires prior build; run: forge build {artifact_id} --format <fmt> --type <type>[/yellow]")

@app.command("package")
def package(deliverable_id: str = typer.Argument(..., help="deliverable id"), out: str = typer.Option(None, "--out", help="output .tubz path")):
    """Demonstrate DeliverableCompiler with a sample deliverable."""
    f = _forge()
    from mini_concierge.forge.types import DeliverableSpec
    # sample: two artifacts
    specs = [
        ArtifactSpec(id=f"{deliverable_id}-data", type="Dataset", category="data", format="json", version="1.0.0", source=ArtifactSource(kind="inline", inlineData=[{"id":1,"name":"alpha"}]), target=ArtifactTarget(format="json"), dependencies=[], config={}, metadata={}, createdAt=0),
        ArtifactSpec(id=f"{deliverable_id}-scene", type="Scene", category="three_d", format="glb", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"name": "demo"}), target=ArtifactTarget(format="glb"), dependencies=[], config={}, metadata={}, createdAt=0),
    ]
    deliverable = DeliverableSpec(deliverableId=deliverable_id, name=deliverable_id, artifacts=specs, permissions=["read","write"])
    async def _run():
        result = await f["compiler"].compile(deliverable, f["resolve_adapter"])
        console.print(Panel(json.dumps({"deliverableId": result["manifest"].deliverableId, "artifactIds": result["manifest"].artifactIds, "adapterIds": result["manifest"].adapterIds, "sealed": result["manifest"].sealed, "bundleBytes": len(result["bundle"])}, indent=2), title="Deliverable Package", border_style="cyan"))
        if out:
            Path(out).write_bytes(result["bundle"])
            console.print(f"[green]Wrote bundle {out}[/green]")
    asyncio.run(_run())
