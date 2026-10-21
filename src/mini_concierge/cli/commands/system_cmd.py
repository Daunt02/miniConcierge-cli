import typer
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from rich.console import Console

app = typer.Typer(help="Control repository-wide continuous integration build pipelines")
console = Console()

@app.command("build-pipeline")
def build_pipeline(
    no_backend: bool = typer.Option(False, "--no-backend", help="Skip backend builds"),
    no_frontend: bool = typer.Option(False, "--no-frontend", help="Skip frontend builds"),
    no_minibuild: bool = typer.Option(False, "--no-minibuild", help="Skip minibuild compilation"),
    minibuild_all: bool = typer.Option(False, "--minibuild-all", help="Process all target matrices")
):
    """Run full system matrix build configuration.

    Every step performs real work and reports its actual outcome.
    Steps that cannot run report SKIPPED with the reason -- never a
    fabricated SUCCESS. Exit code is 0 only when every executed step
    passed.
    """
    console.print("[bold yellow]Initializing repository orchestration build pipeline...[/bold yellow]")
    failures: list[str] = []

    if not no_backend:
        console.print("  - Building backend modules (python -m compileall)...")
        # parents[2] of commands/system_cmd.py IS the top-level mini_concierge
        # package (commands -> cli -> mini_concierge). Do NOT append another
        # "mini_concierge": that resolves to the nested legacy
        # mini_concierge.mini_concierge package instead of the real backend.
        backend_root = Path(__file__).resolve().parents[2]
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "compileall", "-q", str(backend_root)],
                capture_output=True, text=True, timeout=300,
            )
            if proc.returncode == 0:
                console.print("    [green]backend compile: SUCCESS[/green]")
            else:
                console.print(f"    [bold red]backend compile: FAILED[/bold red]\n{proc.stderr[:2000]}")
                failures.append("backend")
        except Exception as e:
            console.print(f"    [bold red]backend compile: FAILED ({e})[/bold red]")
            failures.append("backend")

    if not no_frontend:
        console.print("  - Building frontend static assets (npm run build)...")
        repo_root = Path(__file__).resolve().parents[4]
        pkg = repo_root / "package.json"
        node_modules = repo_root / "node_modules"
        tsc = node_modules / ".bin" / "tsc"
        if not pkg.exists():
            console.print("    [yellow]frontend build: SKIPPED (no package.json)[/yellow]")
        elif not node_modules.is_dir():
            console.print("    [yellow]frontend build: SKIPPED (node_modules absent; run npm install first)[/yellow]")
        elif not tsc.exists():
            console.print("    [yellow]frontend build: SKIPPED (typescript not installed)[/yellow]")
        else:
            try:
                proc = subprocess.run(
                    ["npm", "run", "build"], cwd=str(repo_root),
                    capture_output=True, text=True, timeout=600,
                )
                if proc.returncode == 0:
                    console.print("    [green]frontend build: SUCCESS[/green]")
                else:
                    console.print(f"    [bold red]frontend build: FAILED[/bold red]\n{proc.stderr[-2000:]}")
                    failures.append("frontend")
            except Exception as e:
                console.print(f"    [bold red]frontend build: FAILED ({e})[/bold red]")
                failures.append("frontend")

    if not no_minibuild:
        console.print("  - Running miniBuild compile check (seal a probe capsule)...")
        try:
            from mini_concierge.cli.core.build_engine import compile_tubz_artifact
            import os
            with tempfile.TemporaryDirectory() as td:
                probe = Path(td) / "probe"
                probe.mkdir()
                (probe / "probe.txt").write_text("minibuild pipeline probe", encoding="utf-8")
                # compile_tubz_artifact writes {src.name}_v{version}.tubz
                # CWD-relative by contract: isolate CWD to the temp dir so
                # the probe artifact can never land in the invoking CWD.
                prev_cwd = os.getcwd()
                os.chdir(td)
                try:
                    res = compile_tubz_artifact(str(probe), "0.0.0-pipeline-probe")
                finally:
                    os.chdir(prev_cwd)
            console.print(
                f"    [green]miniBuild compile check: SUCCESS "
                f"({res['build_duration_sec']}s)[/green]"
            )
            if minibuild_all:
                console.print("    [dim]--minibuild-all: single probe matrix executed (only probe target defined)[/dim]")
        except Exception as e:
            console.print(f"    [bold red]miniBuild compile check: FAILED ({e})[/bold red]")
            failures.append("minibuild")

    if failures:
        console.print(f"[bold red][FAIL] Pipeline finished with failures: {', '.join(failures)}[/bold red]")
        raise typer.Exit(code=1)
    console.print("[bold green][OK] System pipeline build finished successfully.[/bold green]")
