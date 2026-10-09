"""AI Studio clone simulation commands.

The command exposes IntakeV2 only; it never invokes a model or tool.
"""

from __future__ import annotations

import json
from typing import Optional

import typer
from rich.console import Console

from mini_concierge.intakev2 import AIStudioIntakeV2

app = typer.Typer(help="Fully simulated AI Studio front door via IntakeV2.")
console = Console()


@app.command("simulate")
def simulate(
    prompt: str = typer.Argument(..., help="Prompt to normalize and validate."),
    model: str = typer.Option("gemini-sim", "--model"),
    system_instruction: str = typer.Option("", "--system"),
    temperature: float = typer.Option(0.7, min=0.0, max=2.0),
    top_p: float = typer.Option(0.95, "--top-p", min=0.0, max=1.0),
    max_output_tokens: int = typer.Option(1024, "--max-output-tokens", min=1),
    web_search: bool = typer.Option(False, "--web-search"),
    code_execution: bool = typer.Option(False, "--code-execution"),
    json_output: bool = typer.Option(False, "--json-output"),
    strict: bool = typer.Option(False, "--strict"),
) -> None:
    """Run a fully simulated AI Studio request through IntakeV2."""
    raw = {
        "model": model,
        "prompt": prompt,
        "system_instruction": system_instruction,
        "generation": {
            "temperature": temperature,
            "top_p": top_p,
            "max_output_tokens": max_output_tokens,
        },
        "tools": {
            "web_search": web_search,
            "code_execution": code_execution,
        },
        "response_mime_type": "application/json" if json_output else "text/plain",
        "response_schema": {} if json_output else None,
        "safety_mode": "strict" if strict else "standard",
    }
    receipt = AIStudioIntakeV2().intake(raw)
    console.print_json(receipt.model_dump_json(indent=2))
    if receipt.decision.value == "REJECTED":
        raise typer.Exit(code=2)
