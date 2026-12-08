import asyncio
from pathlib import Path
import typer
from rich.console import Console
from rich.markdown import Markdown
from apex.ast_map import build_repo_map
from apex.config import DEFAULT_CONFIG_YAML, DEFAULT_MCP_JSON, load_config
from apex.context import PromptCacheContext
from apex.mcp_hub import MCPHub
from apex.orchestrator import MultiAgentOrchestrator
from apex.sandbox import WorkspaceTools

app = typer.Typer(help="APEX: Inteligência Agêntica para Codificação Diária.")
console = Console()


@app.command()
def init():
    """Inicializa .apex/config.yaml e .apex/mcp.json no repositório atual."""
    apex_dir = Path.cwd() / ".apex"
    apex_dir.mkdir(exist_ok=True)
    (apex_dir / "config.yaml").write_text(DEFAULT_CONFIG_YAML, encoding="utf-8")
    (apex_dir / "mcp.json").write_text(DEFAULT_MCP_JSON, encoding="utf-8")
    console.print("[bold green]APEX inicializado em .apex/[/bold green]")
    console.print("Edite `.apex/config.yaml` (perfil local ou cloud) e `.apex/mcp.json` (servidores MCP).")


@app.command("map")
def show_map():
    """Exibe o Mapa AST (Tree-sitter) gerado para o repositório atual."""
    repo_map = build_repo_map(Path.cwd())
    console.print(Markdown(repo_map))


@app.command()
def run(
    task: str = typer.Argument(..., help="Tarefa de engenharia a executar."),
    profile: str | None = typer.Option(None, "--profile", "-p", help="Sobrescreve perfil (local_ollama, gemini, claude, openai)."),
    test_cmd: str | None = typer.Option(None, "--test", "-t", help="Comando de teste no sandbox (ex: 'pytest -q')."),
    no_sandbox: bool = typer.Option(False, "--no-sandbox", help="Desativa o container Docker e executa no host."),
):
    """Executa o fluxo completo Multi-Agentes (Arquiteto → Codificador → Revisor)."""
    root = Path.cwd()
    cfg = load_config(root)
    if profile:
        cfg.profile = profile
    if no_sandbox:
        cfg.sandbox.enabled = False

    async def _main():
        ctx = PromptCacheContext(root, cfg)
        tools = WorkspaceTools(root, cfg.sandbox)
        async with MCPHub(root / ".apex" / "mcp.json") as mcp:
            console.print(
                f"[bold]APEX[/bold] | Perfil: [cyan]{cfg.profile}[/cyan] "
                f"| Sandbox: [cyan]{'Docker' if cfg.sandbox.enabled else 'Host'}[/cyan] "
                f"| MCP Tools: [cyan]{len(mcp.tool_schemas)}[/cyan]"
            )
            orch = MultiAgentOrchestrator(cfg, ctx, tools, mcp)
            report = await orch.execute(task, test_cmd=test_cmd)
            console.print("\n" + "=" * 60)
            console.print(Markdown(report))

    asyncio.run(_main())
