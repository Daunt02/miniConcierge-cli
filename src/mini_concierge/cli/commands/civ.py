import typer
import json
from rich.console import Console
from rich.panel import Panel
from rich.json import JSON
from rich.table import Table

from mini_concierge.cli.core.alpomega import (
    IntentParser,
    CheckpointGate,
    DigestCapsule,
    ALPOmegaLexer,
    ALPOmegaParser,
    ALPOmegaInterpreter
)

from mini_concierge.cli.core.cab_driver import CabDriverEducator
from mini_concierge.sentinel.chat_stream import SentinelChatStream

app = typer.Typer(help="ALPOmega Language Interpreter & Intent-to-DAG Router")
console = Console()

@app.command("chat")
def civ_chat(
    intent: str = typer.Argument(..., help="Natural language command intent or ALPOmega script"),
    validate_slm: bool = typer.Option(False, "--validate-slm", help="Validate intents using miniSLM before running C0-C4 gates")
):
    """
    Translates human intent or ALPOmega script into a deterministic, schema-valid DAG plan,
    routes it through C0-C4 checkpoint gates, and seals it into a DIGESTCAPSULE.
    """
    if CabDriverEducator.is_uneducated_or_incomplete(intent):
        console.print(CabDriverEducator.generate_guidance_panel(intent))
        return

    try:
        # SENTINEL lightweight telemetry stream: Observe → Explain → Govern → Verify → Trust
        stream = SentinelChatStream()
        stream.transition("OBSERVE", detail=f"intent received ({len(intent)} chars)")

        console.print(f"[bold dim]User Intent / Script:[/bold dim] {intent}")
        if validate_slm:
            from mini_concierge.cli.core.slm_adapter import get_slm_adapter, SLMUnavailableError
            try:
                adapter = get_slm_adapter()
            except SLMUnavailableError as e:
                console.print(f"[bold yellow]miniSLM Intent Classification: SKIPPED[/bold yellow] -- {e}")
            else:
                slm_res = adapter.query(prompt=f"classify intent: {intent}", k=1)
                # The local miniSLM provider exposes no token usage → recorded as "unknown".
                stream.record_usage(slm_res)
                console.print(
                    "[bold cyan]miniSLM Intent Classification:[/bold cyan] "
                    f"query returned: {slm_res} (informational only; not an approval)"
                )
        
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

        stream.transition("EXPLAIN", detail=f"intent explained as {len(dag_nodes)} DAG node(s)")

        # 2. Run C0-C4 Checkpoints
        with console.status("[bold yellow]ALPOmega: Routing through C0-C4 Governance Gates...[/bold yellow]"):
            report = CheckpointGate.run_gates(dag_nodes, policies=eval_res.get("policies"))

        stream.transition("GOVERN", detail=f"C0-C4 gates: {report.get('overall_status', 'unknown')}")
            
        # 2.1 Print the deterministic intent-coherence heuristic trace.
        # This is a hash-derived vector similarity shown for transparency;
        # it is NOT a safety proof and drives no gate verdict.
        if "convergence_history" in report:
            history = report["convergence_history"]
            coherence = report.get("intent_coherence_heuristic", report.get("final_coherence"))

            trace_table = Table(
                title="[bold #A5D6A7]Intent-Coherence Heuristic Trace (deterministic; not a safety proof)[/bold #A5D6A7]",
                show_header=True,
                header_style="bold green"
            )
            trace_table.add_column("Iteration (t)", style="cyan")
            trace_table.add_column("Contraction Operator (α)", style="green")
            trace_table.add_column("Convergence Delta (||v_{t+1} - v_t||)", style="magenta")

            for t_idx, delta in enumerate(history):
                trace_table.add_row(f"{t_idx + 1}", "0.60", f"{delta:.8f}")

            console.print()
            console.print(Panel(
                trace_table,
                title="[bold #A5D6A7]∫ Heuristic Vector Iteration Trace[/bold #A5D6A7]",
                border_style="green",
                expand=False
            ))

            # Heuristic value only -- no bounds pass/fail: no safety gate is evaluated here.
            console.print(f"\n[bold green]Intent-coherence heuristic: [/bold green] "
                          f"Coh(v*, v_target) = [dim]{coherence:.4f}[/dim] (heuristic; not a gate)\n")

        if report["overall_status"] != "APPROVED":
            console.print(f"[bold red]✖ PLAN NOT APPROVED BY GOVERNANCE GATES:[/bold red] {report['overall_status']}")
            raise typer.Exit(code=1)
            
        # 3. Seal into DIGESTCAPSULE
        with console.status("[bold yellow]ALPOmega: Sealing DIGESTCAPSULE with E/I/H Provenance...[/bold yellow]"):
            capsule_short = DigestCapsule.create_short(intent, dag_nodes)
            capsule = DigestCapsule.create_long(intent, dag_nodes, report)

        stream.transition("VERIFY", detail=f"DIGESTCAPSULE sealed ({capsule_short.get('capsule_id', '?')})")
            
        # 4. Output Immutable Capsule
        console.print("[bold green]✔ Schema-Valid DAG Plan Generated & Sealed.[/bold green]")
        
        console.print(Panel(JSON(json.dumps(capsule_short, indent=2)), title="[bold cyan]DIGESTCAPSULE (Short Version)[/bold cyan]", border_style="cyan"))
        console.print(Panel(JSON(json.dumps(capsule, indent=2)), title="[bold cyan]DossierCapsule (Long Version)[/bold cyan]", border_style="cyan"))

        # TRUST is only reached when governance approved and the capsule sealed:
        # the capsule_hash is the existing receipt — no parallel receipt system.
        stream.transition(
            "TRUST",
            detail="sealed plan trusted for execution",
            receipt=capsule_short.get("capsule_hash"),
        )
        console.print(f"[dim]{stream.usage_line()}[/dim]")
        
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

@app.command("limit-slm")
def limit_slm_cmd(
    max_tokens: int = typer.Option(50000, "--max-tokens", help="Maximum cumulative token usage limit"),
    throttle: bool = typer.Option(True, "--throttle/--no-throttle", help="Exit 1 (block) on limit breach; otherwise warn and exit 0"),
):
    """
    Measures cumulative miniSLM token usage (from the usage ledger fed by
    SentinelChatStream.record_usage) against --max-tokens.

    Only provider-exposed token counts are summed; "unknown" events are
    reported separately, never estimated. On breach: exit 1 when --throttle,
    exit 0 with a warning when --no-throttle.
    """
    from mini_concierge.sentinel.chat_stream import read_cumulative_usage

    usage = read_cumulative_usage()
    consumed = usage["total_tokens"]
    pct = (consumed / max_tokens * 100.0) if max_tokens > 0 else 0.0
    breached = consumed > max_tokens

    verdict = "[bold red]BREACH (over budget)[/bold red]" if breached else "[bold green]COMPLIANT (within budget)[/bold green]"
    console.print(Panel(
        f"Token Ceiling: [yellow]{max_tokens}[/yellow] tokens\n"
        f"Throttling: [yellow]{'ENABLED (exit 1 on breach)' if throttle else 'DISABLED (warn only)'}[/yellow]\n"
        f"Measured Consumed Tokens: [cyan]{consumed}[/cyan] ({pct:.1f}% of limit)\n"
        f"Ledger Events: [cyan]{usage['events']}[/cyan] "
        f"([cyan]{usage['unknown_events']}[/cyan] with unknown usage, counted as 0)\n"
        f"Verdict: {verdict}",
        title="Sigma (Σ) Budget limit-slm",
        border_style="red" if breached else "green",
    ))
    if breached and throttle:
        raise typer.Exit(code=1)
