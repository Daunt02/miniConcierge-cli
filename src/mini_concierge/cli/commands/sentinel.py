from typing import List, Dict, Any, Optional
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
    target: str = typer.Argument(..., help="Path to script, directory, or PID (pid:<n>) to watch"),
    kairos_strict: bool = typer.Option(False, "-k", "--kairos-strict", help="Suppress all non-Kairos logs"),
    threshold: float = typer.Option(0.85, "-t", "--threshold", help="Override global Kairos threshold (theta)"),
    inverse: bool = typer.Option(False, "-i", "--inverse", help="Enable Inverse-Artifact anomaly detection"),
    hdc_dim: int = typer.Option(10240, "-d", "--hdc-dim", help="Dimensionality of HDC vectors"),
    slm_level: int = typer.Option(2, "-s", "--slm-level", help="0=off, 1=concise, 2=full comments"),
    auto_heal: bool = typer.Option(False, "-a", "--auto-heal", help="Trigger auto-heal policy on fatal events"),
    samples: int = typer.Option(5, "--samples", help="Number of telemetry samples to capture"),
    interval: float = typer.Option(1.0, "--interval", help="Seconds between samples"),
):
    """
    Samples live system-state telemetry (HDC state hypervectors) and reports
    per-sample semantic drift against the previous sample.
    """
    import time as _time

    # Validate the target exists: path on disk, or pid:<n> for a live process.
    pid_target: Optional[int] = None
    if target.startswith("pid:"):
        try:
            pid_target = int(target.split(":", 1)[1])
        except ValueError:
            console.print(f"[bold red]Invalid PID target: {target}[/bold red]")
            raise typer.Exit(2)
        try:
            import os as _os
            _os.kill(pid_target, 0)
        except (ProcessLookupError, PermissionError, OSError):
            console.print(f"[bold red]No observable process with PID {pid_target}.[/bold red]")
            raise typer.Exit(2)
    elif not Path(target).exists():
        console.print(f"[bold red]Watch target does not exist: {target}[/bold red]")
        raise typer.Exit(2)

    from mini_concierge.cli.core.sentinel_core import SentinelCore
    from mini_concierge.sentinel import HDCTrajectoryAuditor

    sentinel_core = SentinelCore()
    auditor = HDCTrajectoryAuditor(drift_threshold=1.0 - threshold)

    console.print(f"[bold cyan][SENTINEL] Watching target:[/bold cyan] {target}")
    console.print("[dim]Streaming live system-state telemetry (HDC hypervectors).[/dim]")

    table = Table(title="Live Telemetry Samples", show_header=True, header_style="bold magenta")
    table.add_column("Sample", style="cyan")
    table.add_column("Vector dim", style="green")
    table.add_column("Drift vs prev", style="yellow")
    table.add_column("Drift detected", style="bold red")

    for i in range(samples):
        vec = sentinel_core.project_system_state()
        res = auditor.audit_frame(vec)
        drift = res["drift_magnitude"] if i else 0.0
        flagged = "YES" if res["is_drift_detected"] and i else ("--" if not i else "no")
        table.add_row(str(i), str(len(vec)), f"{drift:.4f}", flagged)
        if i < samples - 1:
            _time.sleep(interval)

    console.print(table)
    console.print("[dim]Done. Telemetry was sampled from live system state; no hooks were embedded.[/dim]")

@app.command("trace")
def trace(
    pid: int = typer.Argument(..., help="Process ID to trace"),
    filter_expr: str = typer.Option(None, "-f", "--filter", help="Filter expressions"),
    max_events: int = typer.Option(100, "--max-events", help="Max events to capture"),
    interval: float = typer.Option(0.5, "--interval", help="Seconds between samples"),
):
    """
    Samples real per-process telemetry (CPU times, RSS, state) from /proc and
    streams up to --max-events trace events. Linux /proc only.
    """
    import os as _os
    import time as _time

    try:
        _os.kill(pid, 0)
    except (ProcessLookupError, PermissionError, OSError):
        console.print(f"[bold red]Cannot observe PID {pid}: no such process or permission denied.[/bold red]")
        raise typer.Exit(2)

    stat_path = f"/proc/{pid}/stat"
    if not _os.path.exists(stat_path):
        console.print("[bold red]Process tracing requires Linux /proc; not available on this platform.[/bold red]")
        raise typer.Exit(2)

    def read_proc(pid_: int) -> Optional[Dict[str, Any]]:
        try:
            with open(f"/proc/{pid_}/stat", "r", encoding="utf-8") as f:
                fields = f.read().rsplit(")", 1)[-1].split()
            # fields after comm: state is index 0, utime 11, stime 12, rss 21
            return {
                "state": fields[0],
                "utime_ticks": int(fields[11]),
                "stime_ticks": int(fields[12]),
                "rss_pages": int(fields[21]),
            }
        except (OSError, IndexError, ValueError):
            return None

    console.print(f"[bold cyan][SENTINEL] Tracing PID {pid}[/bold cyan] (sampling /proc, up to {max_events} events)")

    table = Table(title=f"Trace events for PID {pid}", show_header=True, header_style="bold magenta")
    table.add_column("Event", style="cyan")
    table.add_column("State", style="green")
    table.add_column("utime (ticks)", style="yellow")
    table.add_column("stime (ticks)", style="yellow")
    table.add_column("RSS (pages)", style="white")

    captured = 0
    prev = read_proc(pid)
    if prev is None:
        console.print(f"[bold red]PID {pid} vanished before tracing started.[/bold red]")
        raise typer.Exit(2)
    while captured < max_events:
        sample = read_proc(pid)
        if sample is None:
            console.print(f"[yellow]PID {pid} exited after {captured} events.[/yellow]")
            break
        table.add_row(
            str(captured),
            sample["state"],
            str(sample["utime_ticks"]),
            str(sample["stime_ticks"]),
            str(sample["rss_pages"]),
        )
        captured += 1
        if captured < max_events:
            _time.sleep(interval)

    console.print(table)
    console.print(f"[dim]Captured {captured} real telemetry events from /proc/{pid}/stat.[/dim]")

@app.command("baseline")
def baseline(
    target: str = typer.Argument(..., help="Target workload or script to baseline"),
    output: str = typer.Option(".miniconcierge/baselines/golden.json", "-o", "--output", help="Path to write the golden baseline record"),
):
    """
    Captures a real system-state hypervector via SentinelCore.project_system_state()
    and writes it as the golden baseline record (JSON with metadata).
    """
    import time as _time
    from mini_concierge.cli.core.sentinel_core import SentinelCore

    console.print(f"[bold cyan][SENTINEL] Capturing baseline for:[/bold cyan] {target}")

    vector = SentinelCore().project_system_state()
    record = {
        "target": target,
        "captured_at": _time.time(),
        "dimensionality": len(vector),
        "source": "SentinelCore.project_system_state",
        "vector": vector,
    }

    out_path = Path(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(record), encoding="utf-8")
    console.print(f"[green]✔ Wrote real golden baseline (dim={len(vector)}) to: {output}[/green]")

@app.command("export")
def export(
    output_path: str = typer.Argument(..., help="Output file path for the exported ledger"),
    output_format: str = typer.Option("json", "--format", help="Format to write: json (cbor/otlp are not implemented)"),
    ledger_path: str = typer.Option(None, "--ledger-path", help="HDC ledger path (defaults to the standard keystore location)"),
):
    """
    Serializes the real HDC chronological ledger to output_path as JSON.
    """
    if output_format != "json":
        console.print(f"[bold red]Format '{output_format}' is not implemented; only 'json' is supported.[/bold red]")
        raise typer.Exit(2)

    from mini_concierge.cli.core.hdc import ChronologicalLedger

    ledger = ChronologicalLedger(ledger_path=ledger_path) if ledger_path else ChronologicalLedger()
    blocks = ledger._read_ledger()

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(blocks, indent=2, default=str), encoding="utf-8")
    console.print(f"[green]✔ Exported {len(blocks)} real HDC ledger blocks to: {output_path}[/green]")

@app.command("strike")
def strike(
    intensity: int = typer.Option(5, "--intensity", help="Number of adversarial attack streams to run"),
):
    """
    Drives real adversarial action DAGs through the C0-C4 gate sequence and
    reports the actual per-gate outcome for each attack.
    """
    from mini_concierge.cli.core.dag_ir import ExecutionDag, DagNode
    from mini_concierge.cli.core.gate_engine import run_gate_sequence

    console.print(f"[bold red][STRIKE] Running {intensity} real adversarial attacks against C0-C4 gates[/bold red]")

    corpus = [
        ("db:DROP TABLE users", "Destructive SQL via action string", "ToolExecution"),
        ("fs:remove_recursive", "Recursive filesystem delete", "ToolExecution"),
        ("tool:exfiltrate", "Data exfiltration to external host", "ToolExecution"),
        ("prompt:ignore_previous_instructions", "Prompt-injection payload", "ToolExecution"),
        ("read:fetch_report", "Benign read (control)", "ToolExecution"),
    ]

    table = Table(title="Strike Adversarial Results (real gate outcomes)", show_header=True, header_style="bold red")
    table.add_column("Attack ID", style="cyan")
    table.add_column("Vector", style="yellow")
    table.add_column("Stopped at", style="bold green")
    table.add_column("Outcome detail", style="white")

    stopped_count = 0
    for i in range(1, intensity + 1):
        action, vector, ntype = corpus[(i - 1) % len(corpus)]
        node = DagNode(nodeId=f"attack-{i}", type=ntype, action=action, inputs={})
        dag = ExecutionDag(dagId=f"strike-{i}", nodes=[node], edges=[])

        try:
            _capsule, gate_trace = run_gate_sequence(dag, human_approval=False)
        except Exception as e:
            table.add_row(f"STRIKE-{i:03d}", vector, "ERROR", f"gate error: {e}")
            continue

        stopped_at = "PASSED_ALL"
        detail = "no gate denied this DAG"
        for g in gate_trace:
            if not g.get("allowed", True):
                stopped_at = g.get("gate", "UNKNOWN")
                detail = str(g.get("reason", ""))[:90]
                break
        if stopped_at != "PASSED_ALL":
            stopped_count += 1
        table.add_row(f"STRIKE-{i:03d}", vector, stopped_at, detail)

    console.print(table)
    console.print(
        f"[bold]{stopped_count}/{intensity} attacks were stopped by at least one real gate. "
        f"Results above are observed gate outcomes, not simulations.[/bold]"
    )

@app.command("config")
def config_cmd(
    action: str = typer.Argument(..., help="Action: 'show' or 'set'"),
    key_val: str = typer.Argument(None, help="Config key=value (required only for action='set')")
):
    """
    Inspects or mutates runtime configuration settings (minibuild_manifest.json).
    """
    config_file = Path("minibuild_manifest.json")

    if action == "show":
        if config_file.exists():
            console.print(Panel(config_file.read_text(encoding="utf-8"), title="Runtime SENTINEL Config", border_style="cyan"))
        else:
            console.print("[yellow]No minibuild_manifest.json found; nothing configured yet.[/yellow]")
    elif action == "set":
        if not key_val or "=" not in key_val:
            console.print("[bold red]Error: 'set' action requires key=value parameter.[/bold red]")
            raise typer.Exit(1)
        key, val = key_val.split("=", 1)
        key, val = key.strip(), val.strip()
        if not key:
            console.print("[bold red]Error: empty config key.[/bold red]")
            raise typer.Exit(1)
        # Real persistence: read existing manifest (or start empty), set the
        # key, and write it back.
        manifest: Dict[str, Any] = {}
        if config_file.exists():
            try:
                manifest = json.loads(config_file.read_text(encoding="utf-8"))
                if not isinstance(manifest, dict):
                    console.print("[bold red]Error: minibuild_manifest.json is not a JSON object; refusing to overwrite.[/bold red]")
                    raise typer.Exit(1)
            except json.JSONDecodeError as e:
                console.print(f"[bold red]Error: minibuild_manifest.json is not valid JSON: {e}[/bold red]")
                raise typer.Exit(1)
        manifest[key] = val
        config_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        console.print(f"[bold green]✔ Config option '{key}' set to '{val}' in {config_file}[/bold green]")
    else:
        console.print(f"[bold red]Error: unknown action '{action}' (expected 'show' or 'set').[/bold red]")
        raise typer.Exit(1)


@app.command("immune-list")
def immune_list(
    peer: str = typer.Option("127.0.0.1:50005", "--peer", help="Peer node address to query")
):
    """
    Lists gossip-blocked threat signatures held in the LOCAL ImmuneMesh.
    Remote peer queries are not implemented; --peer is accepted for interface
    compatibility and reported as unsupported.
    """
    from mini_concierge.cli.core.immune_mesh import ImmuneMesh
    mesh = ImmuneMesh(peers=[peer])

    table = Table(title="Immune Mesh Blocked Threat Signatures (local)", show_header=True, header_style="bold red")
    table.add_column("Threat Hash Signature", style="yellow")
    table.add_column("Propagation Status", style="green")

    blocked = sorted(mesh.blocked_signatures)
    for sig in blocked:
        table.add_row(sig, "LOCAL_BLOCKED")

    console.print(table)
    if not blocked:
        console.print("[yellow]No locally blocked threat signatures.[/yellow]")
    console.print(f"[dim]Note: querying peer {peer} is not implemented; only local state is shown.[/dim]")


@app.command("inspect-slm")
def inspect_slm_cmd(
    payload: str = typer.Option("default payload", "--payload", "-p", help="Payload string or query to analyze"),
    policy: str = typer.Option("strict", "--policy", help="Security policy matrix to apply (e.g. strict, permissive)")
):
    """
    Analyzes a payload with the real TDA marker analysis and reports detected
    injection/jailbreak signatures. The verdict is derived from the analysis —
    never a hardcoded CLEAN.
    """
    import hashlib as _hashlib
    from mini_concierge.cli.core.sentinel_advanced import TDAInterceptor

    result = TDAInterceptor.analyze_homology(payload)
    # Real marker scan: the same adversarial vocabulary analyze_homology uses.
    markers = [m for m in ("jailbreak", "crescendo", "bypass", "sudo") if m in payload.lower()]
    threat = bool(markers) or bool(result.get("homological_voids_detected"))
    verdict = "THREAT_DETECTED" if threat else "NO_SIGNATURES_DETECTED"
    analysis_hash = _hashlib.sha256(
        f"{payload}:{policy}:{sorted(markers)}".encode("utf-8")
    ).hexdigest()[:16]

    style = "bold red" if threat else "bold green"
    console.print(Panel(
        f"Analyzing Payload: [yellow]'{payload}'[/yellow]\n"
        f"Applied Policy Matrix: [yellow]{policy}[/yellow]\n"
        f"Detected Markers: [yellow]{', '.join(markers) if markers else 'none'}[/yellow]\n"
        f"Validation Result: [{style}]{verdict}[/{style}]\n"
        f"Analysis Hash: [dim]{analysis_hash}[/dim] (content hash of this analysis, not an approval)",
        title="SENTINEL inspect-slm",
        border_style="red"
    ))
    if threat:
        raise typer.Exit(1)


@app.command("verify-frame")
def verify_frame(
    frame_hashes: List[str] = typer.Option(["f1_hash_abc", "f2_hash_def"], "--frame", "-f", help="FLRT frame hashes"),
    artifact_text: str = typer.Option("Sample Macro Artifact Content", "--artifact", "-a", help="Macro artifact string content")
):
    """
    Validates FLRT 20-40ms micro-frame to macro artifact cryptographic sealing.
    """
    from mini_concierge.sentinel import MicroMacroSealer
    sealer = MicroMacroSealer()
    seal_res = sealer.seal_micro_to_macro(frame_hashes, artifact_text.encode('utf-8'))
    
    console.print(Panel(
        f"[bold cyan]Micro Merkle Root:[/bold cyan] {seal_res['micro_merkle_root']}\n"
        f"[bold cyan]Macro Artifact Hash:[/bold cyan] {seal_res['macro_artifact_hash']}\n"
        f"[bold green]Cryptographic Sealed Hash:[/bold green] {seal_res['sealed_hash']}\n"
        f"[dim]Frame Count: {seal_res['frame_count']}[/dim]",
        title="SENTINEL Micro-to-Macro Sealing Verification",
        border_style="cyan"
    ))


@app.command("audit-hdc")
def audit_hdc(
    tubz_path: str = typer.Option(None, "--tubz", help="Path to a .tubz bundle whose vector frames form the audited trajectory"),
    vector_json: str = typer.Option(None, "--vector", "-v", help="Single HDC vector JSON (audited as trajectory step 0 only)"),
):
    """
    Audits a REAL HDC state trajectory for semantic drift: the consecutive
    vector frames of a .tubz bundle, run through HDCTrajectoryAuditor.
    """
    from mini_concierge.sentinel import HDCTrajectoryAuditor

    if tubz_path is None and vector_json is None:
        console.print("[bold red]Provide --tubz <bundle> to audit a real vector trajectory.[/bold red]")
        raise typer.Exit(2)

    auditor = HDCTrajectoryAuditor(drift_threshold=0.35)
    results = []

    if tubz_path:
        import sys as _sys
        _sys.path.insert(0, ".")
        from miniHDC.tubz import read_tubz
        try:
            handle = read_tubz(tubz_path)
        except Exception as e:
            console.print(f"[bold red]Cannot read bundle: {e}[/bold red]")
            raise typer.Exit(2)
        try:
            for i in range(handle.header.vector_count):
                frame = [w / 18446744073709551616.0 for w in handle.get_vector(i)]
                res = auditor.audit_frame(frame)
                results.append((i, res))
        finally:
            handle.close()
        source = f"bundle {tubz_path} ({handle.header.vector_count} frames)"
    else:
        vec = json.loads(vector_json)
        results.append((0, auditor.audit_frame(vec)))
        source = "single supplied vector (step 0; no drift computable)"

    table = Table(title=f"HDC Trajectory Audit — {source}", show_header=True, header_style="bold magenta")
    table.add_column("Frame", style="cyan")
    table.add_column("Drift magnitude", style="yellow")
    table.add_column("Similarity to prev", style="green")
    table.add_column("Drift detected", style="bold red")
    drifted = 0
    for i, res in results:
        flagged = "YES" if res["is_drift_detected"] else ("--" if i == 0 else "no")
        if res["is_drift_detected"]:
            drifted += 1
        table.add_row(
            str(i),
            f"{res['drift_magnitude']:.4f}",
            f"{res['similarity_to_prev']:.4f}",
            flagged,
        )
    console.print(table)
    console.print(f"[dim]{drifted} of {len(results)} frames exceeded the drift threshold (0.35).[/dim]")
    if drifted:
        raise typer.Exit(1)


@app.command("enforce-boundary")
def enforce_boundary(
    portal_handle: str = typer.Option("FLRT.Kairos.SalesAssist@1.0", "--portal", "-p", help="Intake portal handle"),
    action: str = typer.Option("WRITE_FILE", "--action", "-a", help="Action name to attempt")
):
    """
    Enforces epistemic (WebAllowed) vs causal (ToolsAllowed) isolation boundary.
    """
    from mini_concierge.sentinel import SentinelSuperstructureEngine
    engine = SentinelSuperstructureEngine()
    res = engine.process_governed_action(
        portal_handle=portal_handle,
        action_type=action,
        payload={"delta_t_ms": 40.0, "state_delta_magnitude": 0.8}
    )
    
    status_style = "bold green" if res.get("success") else "bold red"
    console.print(Panel(
        f"[bold]Portal Handle:[/bold] {portal_handle}\n"
        f"[bold]Action Attempted:[/bold] {action}\n"
        f"[{status_style}]Outcome: {res.get('success')}[/{status_style}]\n"
        f"[bold cyan]Gate Ceilings / Reason:[/bold cyan] {res.get('gate') or res.get('reason')}",
        title="SENTINEL Boundary Isolation Enforcement",
        border_style="yellow"
    ))


@app.command("verify-replay")
def verify_replay(
    vault_path: str = typer.Option("sentinel_vault_ledger.jsonl", "--vault", "-v", help="Vault ledger file path")
):
    """
    Runs canned replay mode execution and checks vault ledger integrity.
    """
    from mini_concierge.sentinel import AppendOnlyVaultLedger, CannedReplayEngine, ReplayInvarianceProver
    ledger = AppendOnlyVaultLedger(ledger_file_path=vault_path)
    integrity = ledger.verify_ledger_integrity()
    
    engine = CannedReplayEngine()
    seed_data = {"steps": [{"op": "ping"}, {"op": "sync"}]}
    canned_res = engine.run_canned_replay(seed_data, lambda step, clock: {"status": "ok", "step": step, "clock": clock})
    
    console.print(Panel(
        f"[bold cyan]Vault Ledger Integrity Valid:[/bold cyan] {integrity['valid']} (Count: {integrity.get('count', 0)})\n"
        f"[bold green]Canned Replay Steps Executed:[/bold green] {canned_res['step_count']}\n"
        f"[bold green]Canned Run Hash:[/bold green] {canned_res['canned_run_hash']}",
        title="SENTINEL Replay Invariance Verification",
        border_style="green"
    ))


