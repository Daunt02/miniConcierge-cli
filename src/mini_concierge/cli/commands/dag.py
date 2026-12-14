import json
import shutil
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from mini_concierge.cli.core.cab_driver import PortalParser
from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_ir import DagValidator, ExecutionDag
from mini_concierge.cli.core.dag_sealer import seal_dag_to_capsule, verify_capsule_signature
from mini_concierge.cli.core.exceptions import IntegrityError

app = typer.Typer(help="Manage planning DAG graphs and compliance sealing")
console = Console()


def _load_and_verify_capsule(capsule_file: str, key: str | None) -> dict:
    """Load a sealed capsule JSON and verify its Ed25519 signature.

    Raises:
        FileNotFoundError: if the file does not exist.
        IntegrityError: if signature verification fails.
    """
    path = Path(capsule_file)
    if not path.exists():
        raise FileNotFoundError(capsule_file)
    with open(path, encoding="utf-8") as f:
        capsule = json.load(f)
    if not verify_capsule_signature(capsule, public_key_path=key):
        raise IntegrityError(
            f"Capsule {path.name}: signature verification failed. Refusing to replay."
        )
    return capsule

@app.command("lint")
def lint(
    portal: str = typer.Argument(..., help="Portal config/name to validate")
):
    """
    Validates structural ceilings and portal configurations.
    """
    console.print(f"[bold yellow]Linting structure limit settings for portal:[/bold yellow] {portal}")
    try:
        config = PortalParser.parse(portal)
        config_dict = config.to_dict()
        config_hash = config.get_config_hash()

        # Write to portal_config.json
        out_path = Path("portal_config.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(config_dict, f, indent=2)

        console.print("[bold green][OK] Portal parameters are valid. Written to portal_config.json[/bold green]")
        console.print(f"[bold cyan]Config Hash:[/bold cyan] {config_hash}")
    except Exception as e:
        console.print(f"[bold red]✖ Lint failed:[/bold red] {e}")
        raise typer.Exit(code=1)


@app.command("compile")
def compile_cmd(
    intent: str = typer.Argument(..., help="Natural language objective/intent"),
    portal: str = typer.Option(None, "--portal", help="Target portal destination context"),
    provider: str = typer.Option("node", "--provider", help="Orchestrator plan compiler LLM provider"),
    out_file: str = typer.Option("plan.json", "--out", "-o", help="File to save the compiled DAG JSON")
):
    """
    Plans task dependency paths and builds plan DAG graphs from objectives.
    """
    console.print(f"[bold cyan]Compiling intent:[/bold cyan] '{intent}'")
    try:
        if provider == "node":
            import subprocess
            node_cli = str(Path(__file__).parent.parent.parent / "node_implementation" / "dist" / "cli.js")
            res = subprocess.run(
                ["node", node_cli, "compile", "--intent", intent, "--out", out_file],
                capture_output=True, text=True
            )
            if res.returncode != 0:
                raise Exception(res.stderr or res.stdout)
            console.print(f"[bold green][OK] DAG compiled successfully and written to {out_file}[/bold green]")
        else:
            dag = compile_intent(intent, portal=portal, provider=provider)
            DagValidator.validate_dag(dag)
            with open(out_file, "w", encoding="utf-8") as f:
                f.write(dag.model_dump_json(indent=2))
            console.print(f"[bold green][OK] DAG compiled successfully and written to {out_file}[/bold green]")
    except Exception as e:
        console.print(f"[bold red][ERROR] DAG compilation failed: {e}[/bold red]")
        raise typer.Exit(code=1)

@app.command("seal")
def seal_cmd(
    plan_file: str = typer.Argument(..., help="Path to the compiled DAG JSON plan"),
    key: str = typer.Option(None, "--key", help="Path to Ed25519 private key file"),
    signer: str = typer.Option("default_signer", "--signer", help="Signer identifier"),
    out_file: str = typer.Option("SealedCapsule.json", "--out", "-o", help="Sealed capsule output location")
):
    """
    Seals intent, plan, and trace logs into a cryptographically signed capsule.
    """
    path = Path(plan_file)
    if not path.exists():
        console.print(f"[bold red][ERROR] Plan file {plan_file} not found.[/bold red]")
        raise typer.Exit(code=1)

    try:
        # Prefer local Python sealer when Node CLI is not present.
        node_cli = Path(__file__).parent.parent.parent / "node_implementation" / "dist" / "cli.js"
        use_node = node_cli.exists() and shutil.which("node") is not None

        if use_node:
            import subprocess
            args = ["node", str(node_cli), "seal", "--plan", plan_file, "--out", out_file]
            resolved_key = key
            if not resolved_key:
                from mini_concierge.cli.core.crypto import get_key_paths
                priv, _pub = get_key_paths()
                if priv and priv.exists():
                    resolved_key = str(priv)
            if not resolved_key:
                # Fail closed (C6 hardening): never invoke the Node
                # sealer keyless or with a non-ACTIVE key.
                raise Exception(
                    "No ACTIVE signing key available for sealing. "
                    "Register a new keypair before sealing."
                )
            args.extend(["--key", resolved_key])
            res = subprocess.run(args, capture_output=True, text=True)
            if res.returncode != 0:
                raise Exception(res.stderr or res.stdout)
            console.print(f"[bold green][OK] Signed capsule successfully created at {out_file}[/bold green]")
        else:
            # Local Python sealing path
            with open(plan_file, encoding="utf-8") as f:
                plan_json = json.load(f)

            # Validate and construct ExecutionDag
            dag = ExecutionDag.model_validate(plan_json)
            DagValidator.validate_dag(dag)

            capsule = seal_dag_to_capsule(dag, key_path=key, signer_id=signer)
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(capsule, f, indent=2)
            console.print(f"[bold green][OK] Signed capsule successfully created at {out_file}[/bold green]")
    except Exception as e:
        console.print(f"[bold red][ERROR] Sealing failed: {e}[/bold red]")
        raise typer.Exit(code=1)

@app.command("replay")
def replay_cmd(
    capsule_file: str = typer.Argument(..., help="Path to the sealed capsule JSON"),
    key: str = typer.Option(None, "--key", help="Path to Ed25519 public key file to verify signature")
):
    """
    Re-executes plan parameters to verify drift limits via Forensic Replay Engine.
    """
    try:
        node_cli = Path(__file__).parent.parent.parent / "node_implementation" / "dist" / "cli.js"
        use_node = node_cli.exists() and shutil.which("node") is not None

        if use_node:
            # Verify signature before handing off to Node CLI
            _load_and_verify_capsule(capsule_file, key)
            import subprocess
            args = ["node", str(node_cli), "replay", "--capsule", capsule_file]
            resolved_key = key
            if not resolved_key:
                from mini_concierge.cli.core.crypto import get_key_paths
                _priv, pub = get_key_paths()
                if pub and pub.exists():
                    resolved_key = str(pub)
            if resolved_key:
                args.extend(["--key", resolved_key])
            res = subprocess.run(args, capture_output=True, text=True)
            if res.returncode != 0:
                console.print("[bold red][WARNING] INTEGRITY DRIFT: Capsule replay failed![/bold red]")
                raise typer.Exit(code=1)
            console.print("[bold green][OK] Signature is VALID. Zero drift detected in payload structure.[/bold green]")
        else:
            # Verify signature — raises IntegrityError on failure
            capsule = _load_and_verify_capsule(capsule_file, key)
            console.print("[bold green][OK] Signature VALID. Replaying capsule in sandbox...[/bold green]")

            try:
                from mini_concierge.cli.core.dag_replay import execute_dag_replay

                results = execute_dag_replay(capsule)
                console.print(f"[bold green][OK] Replay executed {len(results)} nodes.[/bold green]")
                for r in results:
                    console.print(f"- Node {r['nodeId']}: run_id={r['run_id']}")
            except Exception as e:
                console.print(f"[bold red][ERROR] Replay execution failed: {e}[/bold red]")
                raise typer.Exit(code=1)
    except IntegrityError as e:
        console.print(f"[bold red][ERROR] {e}[/bold red]")
        raise typer.Exit(code=7)
    except FileNotFoundError:
        console.print(f"[bold red][ERROR] Capsule file {capsule_file} not found.[/bold red]")
        raise typer.Exit(code=1)
    except Exception as e:
        console.print(f"[bold red][ERROR] Replay check failed: {e}[/bold red]")
        raise typer.Exit(code=1)

@app.command("auto-exec")
def auto_exec_cmd(
    capsule_file: str = typer.Argument(..., help="Path to DIGESTCAPSULE JSON file"),
    target_dir: str = typer.Option(".", "--target", "-t", help="Target directory for pack operations"),
    output_tubz: str = typer.Option("auto_output.tubz", "--output", "-o", help="Output path for sealed TUBz"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Simulate execution without side effects"),
    force: bool = typer.Option(False, "--force", help="Allow real disk mutations (overrides default dry-run)")
):
    """
    Auto-executes a DIGESTCAPSULE DAG plan produced by ALPOmega.
    Verifies C0-C4 governance, dispatches nodes sequentially, and records
    execution traces to the miniHDC ledger.
    """
    from mini_concierge.cli.core.orchestrator import DAGExecutor

    path = Path(capsule_file)
    if not path.exists():
        console.print(f"[bold red][ERROR] Capsule file {capsule_file} not found.[/bold red]")
        raise typer.Exit(code=1)

    try:
        with open(capsule_file, encoding="utf-8") as f:
            capsule = json.load(f)

        executor = DAGExecutor(dry_run=(dry_run or not force))

        # 1. Load and verify governance
        with console.status("[bold yellow]Verifying DIGESTCAPSULE governance approval...[/bold yellow]"):
            executor.load_capsule(capsule)
        console.print("[bold green][OK] Governance: APPROVED. Capsule integrity verified.[/bold green]")

        # 2. Set shared context for node handlers
        context = {
            "target_dir": target_dir,
            "output_tubz": output_tubz,
        }

        # 3. Execute the DAG plan
        mode_label = "DRY RUN" if executor.dry_run else "LIVE"
        console.print(f"[bold cyan]Executing DAG plan in [{mode_label}] mode...[/bold cyan]")

        log = executor.execute_plan(capsule, context)

        # 4. Display results
        result_table = Table(
            "Node", "Action", "Status", "Details",
            title="DAG Execution Results",
            show_header=True,
            header_style="bold magenta"
        )
        for entry in log:
            status_style = "green" if entry["status"] == "COMPLETED" else "red" if entry["status"] == "FAILED" else "yellow"
            details = ""
            if entry["status"] == "COMPLETED":
                result = entry.get("result", {})
                if isinstance(result, dict):
                    details = ", ".join(f"{k}={v}" for k, v in list(result.items())[:3])
            elif entry["status"] == "FAILED":
                details = entry.get("error", "")[:60]
            elif entry["status"] == "SKIPPED":
                details = entry.get("reason", "")[:60]

            result_table.add_row(
                entry["node_id"],
                entry["action"],
                f"[{status_style}]{entry['status']}[/{status_style}]",
                details
            )

        console.print(result_table)
        console.print(f"[bold green][OK] Auto-execution complete. {len(log)} node(s) processed.[/bold green]")

    except PermissionError as pe:
        console.print(f"[bold red][ERROR] Governance Rejection: {pe}[/bold red]")
        raise typer.Exit(code=1)
    except Exception as e:
        console.print(f"[bold red][ERROR] Auto-execution failed: {e}[/bold red]")
        raise typer.Exit(code=1)
