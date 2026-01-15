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


if __name__ == "__main__":
    main()
