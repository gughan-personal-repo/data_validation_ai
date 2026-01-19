"""CLI entry point for data-valid-ai."""

import re

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

console = Console()


@click.group()
@click.version_option()
def main() -> None:
    """data-valid-ai: AI-powered data validation for BigQuery."""
    pass


@main.command()
@click.argument("table")
@click.option("--layer", "-l", type=click.Choice(["bronze", "silver", "gold"]), default="silver")
@click.option("--rules", "-r", multiple=True, help="Specific rules to run")
@click.option("--project", "-p", envvar="GOOGLE_CLOUD_PROJECT", help="GCP project ID")
@click.option("--no-llm", is_flag=True, help="Disable LLM summaries")
def validate(table: str, layer: str, rules: tuple[str, ...], project: str, no_llm: bool) -> None:
    """Validate a BigQuery table.
    
    TABLE should be in format: project.dataset.table or dataset.table
    """
    from data_valid_ai.agents.orchestrator import OrchestratorAgent
    from data_valid_ai.config.loader import load_rules
    import os
    
    # Parse table name
    parts = table.split(".")
    if len(parts) == 3:
        proj, dataset, tbl = parts
    elif len(parts) == 2:
        proj = project or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        dataset, tbl = parts
    else:
        console.print("[red]Error:[/] Table must be in format project.dataset.table or dataset.table")
        raise SystemExit(1)
    
    if not proj:
        console.print("[red]Error:[/] No project specified. Use --project or set GOOGLE_CLOUD_PROJECT")
        raise SystemExit(1)
    
    console.print(f"[bold blue]Validating[/] {proj}.{dataset}.{tbl} (layer: {layer})")
    console.print()
    
    try:
        # Initialize orchestrator
        agent = OrchestratorAgent(
            project=proj,
            use_llm=not no_llm,
        )
        
        # Run validation
        with console.status("[bold green]Running validation..."):
            result = agent.validate_table(
                dataset=dataset,
                table=tbl,
                layer=layer,
            )
        
        # Display results
        _display_validation_result(result)
        
    except Exception as e:
        console.print(f"[red]Error:[/] {e}")
        raise SystemExit(1)


def _display_validation_result(result) -> None:
    """Display validation result in a formatted table."""
    import re
    from rich.text import Text
    from rich.syntax import Syntax

    # Status header
    status_colors = {
        "passed": "green",
        "warning": "yellow",
        "failed": "red",
        "error": "red",
    }
    color = status_colors.get(result.status.value, "white")

    console.print(Panel(
        f"[bold {color}]{result.status.value.upper()}[/]",
        title="Validation Result",
        subtitle=f"Run ID: {result.run_id}",
    ))

    # Display grain info if detected
    grain = result.metadata.get("grain_analysis")
    if grain and grain.get("grain_columns"):
        grain_cols = ", ".join(grain["grain_columns"])
        grain_type = grain.get("grain_type", "unknown")
        confidence = grain.get("overall_confidence", "unknown")
        conf_color = {
            "confirmed": "green",
            "high": "green",
            "medium": "yellow",
            "low": "red",
            "inferred": "dim",
        }.get(confidence.lower(), "white")
        console.print(
            f"[bold cyan]Table Grain:[/] [{grain_cols}] ({grain_type}) "
            f"- Confidence: [{conf_color}]{confidence.upper()}[/]"
        )
        console.print()

    # Summary table
    table = Table(title="Summary")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="white")

    table.add_row("Table", result.table)
    table.add_row("Layer", result.layer)
    table.add_row("Rules Executed", str(result.rules_executed))
    table.add_row("Rules Passed", f"[green]{result.rules_passed}[/]")
    table.add_row("Rules Failed", f"[red]{result.rules_failed}[/]")
    table.add_row("Pass Rate", f"{result.pass_rate:.1f}%")

    if result.duration_seconds:
        table.add_row("Duration", f"{result.duration_seconds:.2f}s")

    console.print(table)
    
    # Show passed rules
    if result.rules_passed > 0:
        console.print()
        console.print(f"[bold green]✓ Passed ({result.rules_passed}):[/]")
        
        # Get passed rule names from metadata if available
        passed_rules = result.metadata.get("passed_rules", [])
        if passed_rules:
            for rule in passed_rules[:5]:  # Show max 5
                console.print(f"  [green]✓[/] [dim]{rule}[/]")
            if len(passed_rules) > 5:
                console.print(f"  [dim]... and {len(passed_rules) - 5} more[/]")
        else:
            # Default message if rule names not tracked
            console.print(f"  [dim]{result.rules_passed} rules passed validation[/]")
    
    # Violations
    if result.violations:
        console.print()
        console.print(f"[bold red]✗ Violations ({len(result.violations)}):[/]")
        
        for v in result.violations:
            severity_icons = {
                "critical": "🔴",
                "high": "🟠",
                "medium": "🟡",
                "low": "🔵",
            }
            icon = severity_icons.get(v.severity.lower(), "⚪")
            console.print(f"  {icon} [bold]{v.rule_name}[/] ({v.rule_id})")
            console.print(f"      {v.message}")
    
    # LLM Summary with enhanced styling
    if result.metadata.get("llm_summary"):
        console.print()
        summary = result.metadata["llm_summary"]
        formatted_summary = _format_ai_summary(summary)
        console.print(Panel(
            formatted_summary,
            title="[bold bright_cyan]🤖 AI Analysis[/]",
            border_style="bright_blue",
            padding=(1, 2),
        ))


def _format_ai_summary(text: str) -> str:
    """Format AI summary with simple styling.

    Color scheme:
    - Headers: bold white
    - Text: dim white
    - Code: green on dark background
    """
    lines = text.split('\n')
    formatted_lines = []
    in_code_block = False
    code_buffer = []

    # Known headers from our prompt
    headers = {'summary', 'root causes', 'fixes', 'priority', 'root cause', 'fix'}

    for line in lines:
        # Handle code blocks
        if line.strip().startswith('```'):
            if in_code_block:
                # End of code block
                code_text = '\n'.join(code_buffer)
                formatted_lines.append(f"[on grey15][green]{code_text}[/][/]")
                code_buffer = []
                in_code_block = False
            else:
                in_code_block = True
            continue

        if in_code_block:
            code_buffer.append(line)
            continue

        stripped = line.strip()

        # Check if line is a header
        is_header = False
        clean_line = stripped.lstrip('#').strip().strip('*').strip()

        if stripped.startswith('#') or (stripped.startswith('**') and stripped.endswith('**')):
            is_header = True
        elif clean_line.lower() in headers:
            is_header = True
        elif re.match(r'^\d+\.\s+\*\*.*\*\*', stripped):
            is_header = True
            clean_line = re.sub(r'\*\*', '', stripped)

        if is_header:
            formatted_lines.append(f"[bold white]{clean_line}[/]")
        else:
            # Regular text - handle inline code with backticks
            formatted_line = re.sub(r'`([^`]+)`', r'[green]\1[/]', line)
            formatted_lines.append(f"[dim]{formatted_line}[/]")

    # Handle unclosed code block
    if code_buffer:
        code_text = '\n'.join(code_buffer)
        formatted_lines.append(f"[on grey15][green]{code_text}[/][/]")

    return '\n'.join(formatted_lines)


@main.command("check-cost")
@click.argument("query")
@click.option("--budget", "-b", type=float, default=5.0, help="Budget limit in USD")
@click.option("--project", "-p", envvar="GOOGLE_CLOUD_PROJECT", help="GCP project ID")
def check_cost(query: str, budget: float, project: str) -> None:
    """Estimate query cost using dry run.
    
    QUERY can be a SQL string or @filename to read from file.
    """
    from data_valid_ai.tools.cost_estimation import estimate_cost, check_query_efficiency
    import os
    
    proj = project or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
    if not proj:
        console.print("[red]Error:[/] No project specified. Use --project or set GOOGLE_CLOUD_PROJECT")
        raise SystemExit(1)
    
    # Handle file input
    if query.startswith("@"):
        filepath = query[1:]
        with open(filepath) as f:
            query = f.read()
    
    console.print(f"[bold blue]Estimating cost[/] (budget: ${budget:.2f})")
    console.print()
    
    try:
        # Check efficiency first (no API call needed)
        efficiency = check_query_efficiency(query)
        
        if not efficiency["is_efficient"]:
            console.print("[yellow]⚠ Query Efficiency Issues:[/]")
            for issue in efficiency["issues"]:
                console.print(f"  • {issue}")
            for suggestion in efficiency["suggestions"]:
                console.print(f"    → {suggestion}")
            console.print()
        
        # Estimate cost (requires API call)
        with console.status("[bold green]Running dry run..."):
            result = estimate_cost(query, proj, budget)
        
        # Display results
        table = Table(title="Cost Estimate")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="white")
        
        table.add_row("Bytes Processed", f"{result.bytes_processed_gb:.4f} GB")
        table.add_row("Estimated Cost", f"${result.estimated_cost_usd:.6f}")
        table.add_row("Budget", f"${result.budget_usd:.2f}")
        table.add_row("Within Budget", "[green]Yes[/]" if result.within_budget else "[red]No[/]")
        
        console.print(table)
        
        # Recommendation
        rec_colors = {"APPROVE": "green", "WARN": "yellow", "REJECT": "red"}
        color = rec_colors.get(result.recommendation, "white")
        console.print(f"\nRecommendation: [bold {color}]{result.recommendation}[/]")
        
        if result.referenced_tables:
            console.print(f"\nReferenced tables: {', '.join(result.referenced_tables)}")
        
    except Exception as e:
        console.print(f"[red]Error:[/] {e}")
        raise SystemExit(1)


@main.command()
@click.argument("table")
@click.option("--project", "-p", envvar="GOOGLE_CLOUD_PROJECT", help="GCP project ID")
def partitions(table: str, project: str) -> None:
    """Show partition statistics for a table."""
    from data_valid_ai.tools.partition_validation import get_partition_stats
    import os
    
    # Parse table name
    parts = table.split(".")
    if len(parts) == 3:
        proj, dataset, tbl = parts
    elif len(parts) == 2:
        proj = project or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        dataset, tbl = parts
    else:
        console.print("[red]Error:[/] Table must be in format project.dataset.table or dataset.table")
        raise SystemExit(1)
    
    if not proj:
        console.print("[red]Error:[/] No project specified")
        raise SystemExit(1)
    
    console.print(f"[bold blue]Partition Statistics[/] for {proj}.{dataset}.{tbl}")
    console.print()
    
    try:
        with console.status("[bold green]Fetching partition info..."):
            stats = get_partition_stats(proj, dataset, tbl)
        
        if not stats.is_partitioned:
            console.print("[yellow]⚠ Table is not partitioned[/]")
            return
        
        table_view = Table(title="Partition Info")
        table_view.add_column("Metric", style="cyan")
        table_view.add_column("Value", style="white")
        
        table_view.add_row("Partition Column", stats.partition_column or "N/A")
        table_view.add_row("Partition Type", stats.partition_type or "N/A")
        table_view.add_row("Partition Count", str(stats.partition_count))
        table_view.add_row("Total Rows", f"{stats.total_rows:,}")
        table_view.add_row("Total Size", f"{stats.total_bytes_gb:.2f} GB")
        table_view.add_row("Avg Partition Size", f"{stats.average_partition_bytes_gb:.4f} GB")
        
        console.print(table_view)
        
        if stats.hot_partitions:
            console.print(f"\n[yellow]⚠ Hot Partitions ({len(stats.hot_partitions)}):[/]")
            for hp in stats.hot_partitions[:5]:
                console.print(f"  • {hp['partition_id']}: {hp['bytes_gb']:.2f} GB ({hp['multiplier']:.1f}x avg)")
        
        if stats.empty_partitions:
            console.print(f"\n[dim]Empty partitions: {len(stats.empty_partitions)}[/]")
        
        if stats.issues:
            console.print("\n[red]Issues:[/]")
            for issue in stats.issues:
                console.print(f"  • {issue}")
                
    except Exception as e:
        console.print(f"[red]Error:[/] {e}")
        raise SystemExit(1)


@main.command()
@click.option("--project", "-p", envvar="GOOGLE_CLOUD_PROJECT", required=True, help="GCP project ID")
@click.option("--dataset", "-d", required=True, help="BigQuery dataset containing validation results")
@click.option("--table", "-t", default="validation_results", help="Validation results table name")
@click.option("--host", "-h", default="127.0.0.1", help="Host to bind to")
@click.option("--port", default=8080, type=int, help="Port to listen on")
def dashboard(project: str, dataset: str, table: str, host: str, port: int) -> None:
    """Start the validation results web dashboard.

    Launches a web UI to view validation results stored in BigQuery.

    Example:
        data-valid-ai dashboard --project my-project --dataset my_dataset
    """
    try:
        import uvicorn
    except ImportError:
        console.print("[red]Error:[/] Web dependencies not installed.")
        console.print("Run: [bold]pip install 'data-valid-ai[web]'[/]")
        raise SystemExit(1)

    from data_valid_ai.web import create_app

    console.print(f"[bold blue]Starting Validation Dashboard[/]")
    console.print(f"  Project: {project}")
    console.print(f"  Dataset: {dataset}.{table}")
    console.print(f"  URL: [link=http://{host}:{port}]http://{host}:{port}[/link]")
    console.print()

    app = create_app(project=project, dataset=dataset, table=table)
    uvicorn.run(app, host=host, port=port, log_level="info")


@main.command()
@click.option("--port", "-p", type=int, default=8080)
@click.option("--mode", "-m", type=click.Choice(["stdio", "http"]), default="stdio")
def serve(port: int, mode: str) -> None:
    """Start MCP server (Phase 2 - Not yet implemented)."""
    console.print(f"[bold blue]Starting MCP server[/] (mode: {mode})")
    console.print("[yellow]MCP server will be implemented in Phase 2[/]")


@main.command()
def configure() -> None:
    """Interactive configuration wizard."""
    from data_valid_ai.vertex.config import VertexConfig
    from pathlib import Path
    import os

    console.print("[bold blue]Configuration Wizard[/]")
    console.print()

    # Get current config or defaults
    try:
        config = VertexConfig.load()
        console.print("[dim]Loaded existing configuration[/]")
    except Exception:
        config = VertexConfig(project="")

    # Prompt for values
    project = click.prompt(
        "GCP Project ID",
        default=config.project or os.environ.get("GOOGLE_CLOUD_PROJECT", ""),
    )

    location = click.prompt(
        "GCP Location",
        default=config.location,
    )

    budget = click.prompt(
        "Default budget (USD)",
        default=config.default_budget_usd,
        type=float,
    )

    # Create new config
    new_config = VertexConfig(
        project=project,
        location=location,
        default_budget_usd=budget,
    )

    # Save
    config_path = Path.home() / ".data-valid-ai" / "config.yaml"
    new_config.save(config_path)

    console.print(f"\n[green]✓[/] Configuration saved to {config_path}")


@main.command()
@click.argument("table")
@click.option("--project", "-p", envvar="GOOGLE_CLOUD_PROJECT", help="GCP project ID")
@click.option("--no-llm", is_flag=True, help="Disable LLM inference for grain detection")
@click.option("--no-cache", is_flag=True, help="Ignore cached grain analysis")
def grain(table: str, project: str, no_llm: bool, no_cache: bool) -> None:
    """Detect and display the grain (what each row represents) of a table.

    TABLE should be in format: project.dataset.table or dataset.table
    """
    from data_valid_ai.tools.grain_identification import (
        identify_grain,
        format_grain_for_display,
    )
    import os

    # Parse table name
    parts = table.split(".")
    if len(parts) == 3:
        proj, dataset, tbl = parts
    elif len(parts) == 2:
        proj = project or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        dataset, tbl = parts
    else:
        console.print("[red]Error:[/] Table must be in format project.dataset.table or dataset.table")
        raise SystemExit(1)

    if not proj:
        console.print("[red]Error:[/] No project specified. Use --project or set GOOGLE_CLOUD_PROJECT")
        raise SystemExit(1)

    console.print(f"[bold blue]Detecting grain[/] for {proj}.{dataset}.{tbl}")
    console.print()

    try:
        with console.status("[bold green]Analyzing table grain..."):
            analysis = identify_grain(
                proj, dataset, tbl,
                use_cache=not no_cache,
                use_llm=not no_llm,
            )

        # Display results
        if analysis.grain_columns:
            # Main result
            grain_cols = ", ".join(analysis.grain_columns)
            conf_color = {
                "confirmed": "green",
                "high": "green",
                "medium": "yellow",
                "low": "red",
                "inferred": "dim",
            }.get(analysis.overall_confidence.value, "white")

            console.print(Panel(
                f"[bold]{grain_cols}[/]\n"
                f"Type: {analysis.grain_type.value}\n"
                f"Confidence: [{conf_color}]{analysis.overall_confidence.value.upper()}[/] ({analysis.confidence_score:.0%})",
                title="[bold cyan]Table Grain[/]",
            ))

            # Statistics
            if analysis.total_rows > 0:
                stats_table = Table(title="Grain Statistics")
                stats_table.add_column("Metric", style="cyan")
                stats_table.add_column("Value", style="white")

                stats_table.add_row("Total Rows", f"{analysis.total_rows:,}")
                stats_table.add_row("Distinct Grain Values", f"{analysis.distinct_grain_values:,}")
                stats_table.add_row("Duplicates", f"[{'red' if analysis.duplicate_count > 0 else 'green'}]{analysis.duplicate_count:,}[/]")
                stats_table.add_row("Null Grain Rows", f"[{'red' if analysis.null_grain_rows > 0 else 'green'}]{analysis.null_grain_rows:,}[/]")

                console.print(stats_table)

            # Signals
            if analysis.signals:
                console.print()
                console.print("[bold]Detection Signals:[/]")
                for signal in analysis.signals:
                    cols = ", ".join(signal.columns)
                    console.print(
                        f"  • {signal.source.value}: [{cols}] "
                        f"({signal.confidence:.0%}) - [dim]{signal.evidence[:60]}...[/]"
                        if len(signal.evidence) > 60
                        else f"  • {signal.source.value}: [{cols}] "
                        f"({signal.confidence:.0%}) - [dim]{signal.evidence}[/]"
                    )

            # LLM reasoning
            if analysis.llm_reasoning:
                console.print()
                console.print(Panel(
                    f"[dim]{analysis.llm_reasoning}[/]",
                    title="[bold]LLM Reasoning[/]",
                ))

            # Human confirmed status
            if analysis.human_confirmed:
                console.print()
                console.print("[green]✓ Human confirmed[/]")
        else:
            console.print("[yellow]⚠ Could not determine table grain[/]")
            console.print()
            console.print("Try setting the grain manually:")
            console.print(f"  data-valid-ai set-grain {table} col1,col2")

    except Exception as e:
        console.print(f"[red]Error:[/] {e}")
        raise SystemExit(1)


@main.command("set-grain")
@click.argument("table")
@click.argument("columns")
@click.option("--project", "-p", envvar="GOOGLE_CLOUD_PROJECT", help="GCP project ID")
@click.option("--type", "-t", "grain_type",
              type=click.Choice(["single", "composite", "surrogate", "natural"]),
              default="composite", help="Type of grain")
def set_grain(table: str, columns: str, project: str, grain_type: str) -> None:
    """Set a manual grain override for a table.

    TABLE should be in format: project.dataset.table or dataset.table
    COLUMNS should be comma-separated column names (e.g., customer_id,order_date)

    Example:
        data-valid-ai set-grain myproject.dataset.orders order_id,line_item_id
    """
    from data_valid_ai.tools.grain_identification import set_grain_override
    import os

    # Parse table name
    parts = table.split(".")
    if len(parts) == 3:
        proj, dataset, tbl = parts
    elif len(parts) == 2:
        proj = project or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        dataset, tbl = parts
    else:
        console.print("[red]Error:[/] Table must be in format project.dataset.table or dataset.table")
        raise SystemExit(1)

    if not proj:
        console.print("[red]Error:[/] No project specified. Use --project or set GOOGLE_CLOUD_PROJECT")
        raise SystemExit(1)

    # Parse columns
    grain_columns = [c.strip() for c in columns.split(",") if c.strip()]
    if not grain_columns:
        console.print("[red]Error:[/] At least one column must be specified")
        raise SystemExit(1)

    console.print(f"[bold blue]Setting grain override[/] for {proj}.{dataset}.{tbl}")
    console.print(f"Columns: {', '.join(grain_columns)}")
    console.print(f"Type: {grain_type}")
    console.print()

    try:
        with console.status("[bold green]Validating and saving grain..."):
            analysis = set_grain_override(
                proj, dataset, tbl,
                grain_columns=grain_columns,
                grain_type=grain_type,
            )

        console.print("[green]✓[/] Grain override saved successfully")
        console.print()

        # Show stats
        if analysis.duplicate_count > 0:
            console.print(f"[yellow]⚠ Warning:[/] {analysis.duplicate_count:,} duplicate grain values detected")
        if analysis.null_grain_rows > 0:
            console.print(f"[yellow]⚠ Warning:[/] {analysis.null_grain_rows:,} rows have NULL grain values")

        if analysis.duplicate_count == 0 and analysis.null_grain_rows == 0:
            console.print("[green]✓[/] Grain is unique with no NULLs")

    except ValueError as e:
        console.print(f"[red]Error:[/] {e}")
        raise SystemExit(1)
    except Exception as e:
        console.print(f"[red]Error:[/] {e}")
        raise SystemExit(1)


@main.command("clear-grain")
@click.argument("table")
@click.option("--project", "-p", envvar="GOOGLE_CLOUD_PROJECT", help="GCP project ID")
def clear_grain(table: str, project: str) -> None:
    """Clear cached grain analysis for a table.

    TABLE should be in format: project.dataset.table or dataset.table
    """
    from data_valid_ai.tools.grain_identification import clear_grain_cache
    import os

    # Parse table name
    parts = table.split(".")
    if len(parts) == 3:
        proj, dataset, tbl = parts
    elif len(parts) == 2:
        proj = project or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        dataset, tbl = parts
    else:
        console.print("[red]Error:[/] Table must be in format project.dataset.table or dataset.table")
        raise SystemExit(1)

    if not proj:
        console.print("[red]Error:[/] No project specified. Use --project or set GOOGLE_CLOUD_PROJECT")
        raise SystemExit(1)

    cleared = clear_grain_cache(proj, dataset, tbl)

    if cleared:
        console.print(f"[green]✓[/] Cleared grain cache for {proj}.{dataset}.{tbl}")
    else:
        console.print(f"[dim]No cached grain found for {proj}.{dataset}.{tbl}[/]")


if __name__ == "__main__":
    main()
