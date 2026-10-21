import typer
from rich.console import Console
from pathlib import Path

app = typer.Typer(help="Manage repository documentation builds and scheduling")
console = Console()

@app.command("schedule")
def schedule():
    """Schedule Docs processing in System Agent Scheduler."""
    # No scheduler integration exists in the recovered contract: this
    # command must not print a fabricated "[OK] Scheduled" verdict.
    console.print(
        "[bold red]UNAVAILABLE:[/bold red] no task-scheduler integration exists "
        "in the recovered contract. Nothing was scheduled."
    )
    raise typer.Exit(code=2)

@app.command("process")
def process(
    src: str = typer.Argument(..., help="Source documentation directory"),
    dst: str = typer.Argument(..., help="Destination build directory")
):
    """Process documentation files (copies Markdown sources to the build directory)."""
    src_path = Path(src)
    dst_path = Path(dst)
    if not src_path.is_dir():
        console.print(
            f"[bold red][ERROR][/bold red] Source directory does not exist: {src}"
        )
        raise typer.Exit(code=1)
    dst_path.mkdir(parents=True, exist_ok=True)
    console.print(f"[bold yellow]Indexing documentation files from {src} to {dst}...[/bold yellow]")
    copied = 0
    for f in sorted(src_path.glob("*.md")):
        (dst_path / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
        copied += 1
    console.print(f"[bold green][OK] {copied} document(s) processed.[/bold green]")

@app.command("convert")
def convert(
    src: str = typer.Option(".", "--src", help="Directory to scan for .docx files"),
    dst: str = typer.Option(".", "--dst", help="Directory for converted .txt output"),
):
    """Batch convert documentation files (DOCX -> TXT representation)."""
    try:
        import docx  # type: ignore
    except ImportError:
        console.print(
            "[bold red]DEPENDENCY_UNAVAILABLE:[/bold red] python-docx is not installed, "
            "so DOCX conversion cannot run. No files were converted."
        )
        raise typer.Exit(code=2)
    src_path = Path(src)
    dst_path = Path(dst)
    if not src_path.is_dir():
        console.print(
            f"[bold red][ERROR][/bold red] Source directory does not exist: {src}"
        )
        raise typer.Exit(code=1)
    dst_path.mkdir(parents=True, exist_ok=True)
    converted = 0
    failed = 0
    for f in sorted(src_path.glob("*.docx")):
        try:
            text = "\n".join(p.text for p in docx.Document(str(f)).paragraphs)
            (dst_path / (f.stem + ".txt")).write_text(text, encoding="utf-8")
            converted += 1
        except Exception as e:
            failed += 1
            console.print(f"[bold red][ERROR] Failed to convert {f.name}: {e}[/bold red]")
    if failed:
        console.print(
            f"[bold red][FAIL][/bold red] {converted} file(s) converted, {failed} failed."
        )
        raise typer.Exit(code=1)
    console.print(f"[bold green][OK] {converted} file(s) converted.[/bold green]")
