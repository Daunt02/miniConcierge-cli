import typer
import json
from rich.console import Console
from rich.panel import Panel
from rich.json import JSON
from rich.table import Table

from cli.core.alpomega import (
    IntentParser,
    CheckpointGate,
    DigestCapsule,
    ALPOmegaLexer,
    ALPOmegaParser,
    ALPOmegaInterpreter
)

app = typer.Typer(help="ALPOmega Language Interpreter & Intent-to-DAG Router")
console = Console()

@app.command("chat")
def civ_chat(intent: str = typer.Argument(..., help="Natural language command intent or ALPOmega script")):
    """
    Translates human intent or ALPOmega script into a deterministic, schema-valid DAG plan,
    routes it through C0-C4 checkpoint gates, and seals it into a DIGESTCAPSULE.
    """
    try:
        console.print(f"[bold dim]User Intent / Script:[/bold dim] {intent}")
        
        # 1. Parse Intent / Script into DAG & Policies
        with console.status("[bold yellow]ALPOmega: Parsing intent into DAG nodes...[/bold yellow]"):
            interpreter = ALPOmegaInterpreter()
            eval_res = interpreter.evaluate(intent)
            
            parser = IntentParser()
            dag_nodes = parser.parse_intent(intent)
            
            if eval_res["nodes"]:
                # Merge AST evaluated nodes with intent parser nodes
                for n in eval_res["nodes"]:
                    if not any(existing["action"] == n["action"] for existing in dag_nodes):
                        dag_nodes.append(n)

        # 2. Run C0-C4 Checkpoints
        with console.status("[bold yellow]ALPOmega: Routing through C0-C4 Governance Gates...[/bold yellow]"):
            report = CheckpointGate.run_gates(dag_nodes, policies=eval_res.get("policies"))
            
        if report["overall_status"] != "APPROVED":
            console.print(f"[bold red]✖ PLAN REJECTED BY GOVERNANCE GATES:[/bold red] {report['overall_status']}")
            raise typer.Exit(code=1)
            
        # 3. Seal into DIGESTCAPSULE
        with console.status("[bold yellow]ALPOmega: Sealing DIGESTCAPSULE with E/I/H Provenance...[/bold yellow]"):
            capsule_short = DigestCapsule.create_short(intent, dag_nodes)
            capsule = DigestCapsule.create_long(intent, dag_nodes, report)
            
        # 4. Output Immutable Capsule
        console.print("[bold green]✔ Schema-Valid DAG Plan Generated & Sealed.[/bold green]")
        
        console.print(Panel(JSON(json.dumps(capsule_short, indent=2)), title="[bold cyan]DIGESTCAPSULE (Short Version)[/bold cyan]", border_style="cyan"))
        console.print(Panel(JSON(json.dumps(capsule, indent=2)), title="[bold cyan]OmegaSigmaDigestCapsule (Long Version)[/bold cyan]", border_style="cyan"))
        
    except Exception as e:
        console.print(f"[bold red]✖ ALPOmega Fault:[/bold red] {e}")
        raise typer.Exit(code=1)


@app.command("parse")
def civ_parse(code: str = typer.Argument(..., help="ALPOmega DSL code string to parse")):
    """
    Tokenizes and parses ALPOmega DSL code into AST tokens and statements.
    """
    try:
        console.print(f"[bold cyan]Tokenizing & Parsing ALPOmega DSL Code:[/bold cyan]\n{code}")

        lexer = ALPOmegaLexer(code)
        tokens = lexer.tokenize()

        token_table = Table(title="Lexical Family Tokens (8 Families)", show_header=True, header_style="bold magenta")
        token_table.add_column("Family")
        token_table.add_column("Type")
        token_table.add_column("Value")
        token_table.add_column("Line:Col")

        for tok in tokens:
            token_table.add_row(
                tok.family.name,
                tok.type_name,
                str(tok.value),
                f"{tok.line}:{tok.col}"
            )

        console.print(token_table)

        parser = ALPOmegaParser(tokens)
        ast = parser.parse()
        console.print(f"[bold green]✔ AST Statements Parsed:[/bold green] {len(ast.statements)} statement(s)")

    except Exception as e:
        console.print(f"[bold red]✖ Parse Fault:[/bold red] {e}")
        raise typer.Exit(code=1)


@app.command("eval")
def civ_eval(code: str = typer.Argument(..., help="ALPOmega DSL code or file path to evaluate")):
    """
    Evaluates ALPOmega DSL code within runtime environment σ, displaying HDC binding and metric values.
    """
    try:
        import os
        if os.path.exists(code) and os.path.isfile(code):
            with open(code, 'r', encoding='utf-8') as f:
                code = f.read()

        console.print(f"[bold cyan]Evaluating ALPOmega Code...[/bold cyan]")
        interpreter = ALPOmegaInterpreter()
        res = interpreter.evaluate(code)

        console.print(Panel(JSON(json.dumps(res, indent=2, default=str)), title="[bold green]Execution Result (σ & Nodes)[/bold green]", border_style="green"))

    except Exception as e:
        console.print(f"[bold red]✖ Eval Fault:[/bold red] {e}")
        raise typer.Exit(code=1)
