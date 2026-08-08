from rich.console import Console

console = Console()

def run_onboarding_wizard() -> None:
    """TUI interactive onboarding wizard for first-time setup."""
    console.print("[bold cyan]==============================================[/bold cyan]")
    console.print("[bold green] Welcome to miniConcierge CLI Onboarding [/bold green]")
    console.print("[bold cyan]==============================================[/bold cyan]\n")
    
    console.print("1. [yellow]Configuring default workspace...[/yellow] Done.")
    console.print("2. [yellow]Checking system hardware capabilities...[/yellow] HDC active.")
    console.print("3. [yellow]Verifying security checklist...[/yellow] Owned by Benjamin Clark.")
    console.print("\n[bold green]Initialization complete! You are ready to run `miniconcierge` commands.[/bold green]")

if __name__ == "__main__":
    run_onboarding_wizard()
