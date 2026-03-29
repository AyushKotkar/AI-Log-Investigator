"""
AI Log Investigator — Entry Point
=====================================
CLI mode:  python main.py --input support.zip
API mode:  python main.py --api
"""
from __future__ import annotations

import sys
import click


@click.group(invoke_without_command=True)
@click.pass_context
@click.option("--input", "-i", "zip_input", default=None, help="Path to support package ZIP")
@click.option("--session", "-s", default=None, help="Reuse session ID (skip ingestion)")
@click.option("--report", "-r", is_flag=True, default=False, help="Auto-save report after each query")
@click.option("--skip-ingestion", is_flag=True, default=False, help="Skip ingestion step")
@click.option("--api", is_flag=True, default=False, help="Start FastAPI server instead of CLI")
def main(ctx, zip_input, session, report, skip_ingestion, api):
    """AI Log Investigator — Root Cause Analysis System."""
    if api:
        _start_api()
    elif zip_input or (skip_ingestion and session):
        from app.cli.main_cli import run_cli
        # Forward to CLI
        args = []
        if zip_input:
            args += ["--input", zip_input]
        if session:
            args += ["--session", session]
        if report:
            args += ["--report"]
        if skip_ingestion:
            args += ["--skip-ingestion"]
        ctx.invoke(run_cli, zip_input=zip_input or "", session=session, report=report, skip_ingestion=skip_ingestion)
    elif ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


def _start_api():
    import uvicorn
    from app.api.routes import app
    from configs.settings import get_settings

    settings = get_settings()
    click.echo(f"Starting API server on http://{settings.api_host}:{settings.api_port}")
    click.echo(f"Swagger UI: http://localhost:{settings.api_port}/docs")
    uvicorn.run(app, host=settings.api_host, port=settings.api_port, reload=False)


if __name__ == "__main__":
    main()
