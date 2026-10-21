"""Forge CLI — Artifact Builder + Deliverable Compiler."""
from __future__ import annotations
import hashlib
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
        table.add_column("AdapterId"); table.add_column("Version"); table.add_column("Formats"); table.add_column("Determinism")
        for c in f["adapters"].list():
            table.add_row(c.adapterId, c.version, ",".join(c.supportedFormats), c.determinism)
        console.print(table)
    elif action == "inspect":
        if not name:
            console.print("[red]Usage: forge adapters inspect <adapterId>[/red]"); raise typer.Exit(1)
        ad = f["adapters"].get(name)
        if not ad: console.print(f"[red]Adapter not found: {name}[/red]"); raise typer.Exit(1)
        console.print_json(json.dumps(ad.capability.__dict__, indent=2))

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
        result = await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode": "portable", "dryRun": False, "permissions": ["read","write"]})
        info = {"artifactId": spec.id, "type": spec.type, "format": spec.format, "adapterId": result["manifest"].adapterId, "adapterVersion": result["manifest"].adapterVersion, "outputHash": result["manifest"].outputHash, "verification": result["verification"].status, "receiptId": result["receipt"].receiptId, "bytesLength": len(result["bytes"])}
        console.print(Panel(json.dumps(info, indent=2), title=f"Forge Build — {artifact_id}", border_style="green"))
        if output:
            Path(output).write_bytes(result["bytes"])
            console.print(f"[green]Wrote {output} ({len(result['bytes'])} bytes)[/green]")
        else:
            # also emit deliverable structure hint
            console.print(f"[dim]Deliverable pattern: Artifact -> Adapter({info['adapterId']}) -> Materialization -> Verification({info['verification']}) -> Receipt({info['receiptId']}) -> .tubz[/dim]")

    asyncio.run(_run())

@app.command("verify")
def verify(
    artifact_id: str = typer.Argument(...),
    path: str = typer.Option(None, "--path", "-p", help="path to a previously built artifact file"),
    fmt: str = typer.Option(None, "--format", "-f", help="format of the artifact file"),
    type_: str = typer.Option(None, "--type", "-t", help="artifact type of the artifact file"),
    expect: str = typer.Option(None, "--expect", help="expected sha256 output hash"),
    tubz: str = typer.Option(None, "--tubz", help="path to a sealed .tubz to re-verify"),
):
    """Verify a previously built artifact or a sealed .tubz against ground truth.

    Artifact verification: runs the registered adapter's structural checks
    against the file bytes and compares the output hash against --expect.
    .tubz verification: re-verifies the WORM seal (signature + geometry)
    using the real capsule verifier. Exit code is truthful: 0 iff every
    check passes, 1 otherwise.
    """
    f = _forge()
    checks = []
    ok = True

    async def _run():
        nonlocal ok
        if tubz:
            from mini_concierge.cli.core.fractal_manager import extract_tubz
            import tempfile
            with tempfile.TemporaryDirectory() as vdir:
                try:
                    extract_tubz(tubz, vdir)
                except Exception as e:
                    checks.append({"name": "tubz-seal", "status": "failed", "message": str(e)})
                    ok = False
                else:
                    checks.append({"name": "tubz-seal", "status": "passed",
                                   "message": "WORM signature and geometry verified"})
            return
        if not path:
            console.print("[red]verify requires --path <file> (or --tubz <capsule>)[/red]")
            raise typer.Exit(2)
        if not fmt or not type_:
            console.print("[red]verify requires --format and --type for an artifact file[/red]")
            raise typer.Exit(2)
        data = Path(path).read_bytes()
        actual = hashlib.sha256(data).hexdigest()
        info = {"name": "output-hash", "actual": actual, "expected": expect}
        if expect:
            info["status"] = "passed" if actual == expect else "failed"
            if actual != expect:
                ok = False
        else:
            info["status"] = "observed"
        checks.append(info)
        adapter = f["adapters"].resolve(type_, fmt)
        if not adapter:
            checks.append({"name": "adapter", "status": "failed", "message": f"No adapter for {type_} -> {fmt}"})
            ok = False
            return
        spec = ArtifactSpec(id=artifact_id, type=type_, category="data", format=fmt, version="1.0.0",
                            source=ArtifactSource(kind="file", filePath=path), target=ArtifactTarget(format=fmt),
                            dependencies=[], config={}, metadata={}, createdAt=0)
        try:
            vchecks = await adapter.run_verification_checks(spec, data)
        except Exception as e:
            checks.append({"name": "structural", "status": "failed", "message": str(e)})
            ok = False
            return
        for c in vchecks:
            entry = {"name": c.name, "status": c.status}
            if c.actual: entry["actual"] = c.actual
            if c.expected: entry["expected"] = c.expected
            if c.message: entry["message"] = c.message
            checks.append(entry)
            if c.status == "failed":
                ok = False

    asyncio.run(_run())
    console.print(Panel(json.dumps({"artifactId": artifact_id, "checks": checks, "verified": ok}, indent=2),
                        title="Forge Verify", border_style="green" if ok else "red"))
    if not ok:
        raise typer.Exit(1)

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
        options = {"tubzPath": out} if out else {}
        result = await f["compiler"].compile(deliverable, f["resolve_adapter"], options=options)
        console.print(Panel(json.dumps({"deliverableId": result["manifest"].deliverableId, "artifactIds": result["manifest"].artifactIds, "adapterIds": result["manifest"].adapterIds, "sealed": result["manifest"].sealed, "tubzPath": result["manifest"].tubzPath, "bundleBytes": len(result["bundle"])}, indent=2), title="Deliverable Package", border_style="cyan"))
        if out:
            console.print(f"[green]Wrote sealed .tubz to {out}[/green]")
    asyncio.run(_run())
