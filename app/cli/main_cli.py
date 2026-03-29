"""
Interactive CLI for the AI Log Investigator.
Usage:
    python main.py --input support_package.zip
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
from rich import print as rprint

from app.ingestion.pipeline import IngestionPipeline
from app.agent.factory import build_agent
from app.reporting.generator import ReportGenerator
from app.embeddings.mongo_store import MongoStore
from app.correlation.engine import CorrelationEngine
from app.utils.metrics import get_metrics
from configs.settings import get_settings

console = Console()

BANNER = """
[bold cyan]
╔═══════════════════════════════════════════════════════════╗
║         🔍 AI LOG INVESTIGATOR — RCA SYSTEM              ║
║         Powered by Gemini + Qdrant + MongoDB             ║
╚═══════════════════════════════════════════════════════════╝
[/bold cyan]"""


@click.command()
@click.option("--input", "-i", "zip_input", required=True, help="Path to support package ZIP file")
@click.option("--session", "-s", default=None, help="Reuse an existing session ID (skip ingestion)")
@click.option("--report", "-r", is_flag=True, default=False, help="Generate a report after each response")
@click.option("--skip-ingestion", is_flag=True, default=False, help="Skip ingestion (use existing data)")
def run_cli(zip_input: str, session: Optional[str], report: bool, skip_ingestion: bool) -> None:
    """AI-powered Root Cause Analysis for support packages."""
    console.print(BANNER)
    settings = get_settings()

    # ── Ingestion ─────────────────────────────────────────────────────────────
    if skip_ingestion and session:
        session_id = session
        console.print(f"[yellow]Skipping ingestion. Using session:[/yellow] [bold]{session_id}[/bold]")
    else:
        zip_path = Path(zip_input)
        if not zip_path.exists():
            console.print(f"[bold red]Error:[/bold red] File not found: {zip_path}")
            sys.exit(1)

        console.print(f"\n[bold]📦 Processing:[/bold] {zip_path.name}")
        pipeline = IngestionPipeline()

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Ingesting support package...", total=None)
            result = pipeline.run(str(zip_path), session_id=session)
            progress.update(task, completed=True)

        session_id = result.session_id
        _print_ingestion_summary(result)

    # ── Build agent ───────────────────────────────────────────────────────────
    console.print("\n[bold]🤖 Building RCA Agent...[/bold]")
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), console=console) as progress:
        task = progress.add_task("Loading models and connecting to stores...", total=None)
        agent = build_agent(session_id)
        mongo = MongoStore(
            uri=settings.mongodb_uri,
            db_name=settings.mongodb_db,
            logs_collection=settings.mongodb_collection_logs,
        )
        correlator = CorrelationEngine(mongo=mongo)
        reporter = ReportGenerator(mongo=mongo, correlator=correlator, output_dir=settings.output_dir)
        progress.update(task, completed=True)

    console.print(f"\n[bold green]✅ Ready![/bold green] Session: [cyan]{session_id}[/cyan]")
    console.print("[dim]Type your question, 'report' to save a report, 'metrics' to view stats, or 'exit' to quit.[/dim]\n")

    # ── Interactive loop ──────────────────────────────────────────────────────
    while True:
        try:
            question = console.input("[bold magenta]❯ Ask question:[/bold magenta] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[yellow]Goodbye![/yellow]")
            break

        if not question:
            continue

        if question.lower() in ("exit", "quit", "q"):
            console.print("[yellow]Goodbye![/yellow]")
            break

        if question.lower() == "metrics":
            _print_metrics()
            continue

        if question.lower() == "report":
            console.print("[dim]Enter a question to generate a report for:[/dim]")
            question = console.input("[bold magenta]❯ Question:[/bold magenta] ").strip()

        if not question:
            continue

        # Run agent
        with Progress(SpinnerColumn(), TextColumn("Investigating..."), console=console) as progress:
            task = progress.add_task("", total=None)
            result = agent.query(question)
            progress.update(task, completed=True)

        # Display result
        console.print(
            Panel(
                Markdown(result.answer),
                title=f"[bold cyan]RCA Response[/bold cyan] | Confidence: {result.confidence:.0f}% | {result.response_time_ms:.0f}ms",
                border_style="cyan",
            )
        )

        if result.sources:
            console.print(f"[dim]📎 {len(result.sources)} sources retrieved[/dim]")

        # Optionally save report
        if report:
            report_path = reporter.generate(result, metrics=get_metrics().summary())
            console.print(f"[green]📄 Report saved:[/green] {report_path}")

        # Feedback
        feedback = console.input("[dim]Was this helpful? (y/n/skip):[/dim] ").strip().lower()
        if feedback == "y":
            get_metrics().record_feedback(True)
        elif feedback == "n":
            get_metrics().record_feedback(False)


def _print_ingestion_summary(result) -> None:
    table = Table(title="Ingestion Summary", show_header=True, header_style="bold")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="white")
    table.add_row("Session ID", result.session_id)
    table.add_row("ZIP File", result.zip_path)
    table.add_row("Files Extracted", str(len(result.extracted_files)))
    table.add_row("Log Entries", str(result.total_log_entries))
    table.add_row("Chunks Created", str(result.total_chunks))
    table.add_row("Duration", f"{result.duration_seconds:.2f}s")
    if result.errors:
        table.add_row("[red]Errors[/red]", str(len(result.errors)))
    console.print(table)


def _print_metrics() -> None:
    summary = get_metrics().summary()
    table = Table(title="Session Metrics", show_header=True, header_style="bold")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="white")
    for k, v in summary.items():
        table.add_row(k.replace("_", " ").title(), str(v))
    console.print(table)


if __name__ == "__main__":
    run_cli()
