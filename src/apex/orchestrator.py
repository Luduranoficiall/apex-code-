import asyncio
import json
from typing import Any, Literal
import litellm
from rich.console import Console
from apex.config import ApexConfig
from apex.context import PromptCacheContext
from apex.mcp_hub import MCPHub
from apex.sandbox import WorkspaceTools

console = Console()
litellm.suppress_debug_info = True


class AgentRunner:
    def __init__(
        self,
        name: str,
        tier: Literal["fast", "deep"],
        role_prompt: str,
        config: ApexConfig,
        ctx: PromptCacheContext,
        tools: WorkspaceTools,
        mcp: MCPHub,
        allow_write: bool = True,
    ):
        self.name = name
        self.tier = tier
        self.role_prompt = role_prompt
        self.config = config
        self.ctx = ctx
        self.tools = tools
        self.mcp = mcp
        self.allow_write = allow_write

    def _available_schemas(self) -> list[dict]:
        local = self.tools.schemas()
        if not self.allow_write:
            local = [s for s in local if s["function"]["name"] not in ("patch_file", "write_file")]
        return local + self.mcp.tool_schemas

    async def _exec_tool(self, fn_name: str, args: dict[str, Any]) -> str:
        if self.mcp.handles(fn_name):
            return await self.mcp.call(fn_name, args)
        method = getattr(self.tools, fn_name, None)
        if not method:
            return f"Erro: ferramenta '{fn_name}' desconhecida."
        return await method(**args)

    async def run(self, user_prompt: str, max_steps: int = 12) -> str:
        model = self.config.model_for(self.tier)
        messages: list[dict[str, Any]] = [
            self.ctx.build_system_message(self.role_prompt),
            {"role": "user", "content": user_prompt},
        ]
        schemas = self._available_schemas()

        for step in range(1, max_steps + 1):
            kwargs: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "tools": schemas,
                "tool_choice": "auto",
            }
            if self.config.active.api_base:
                kwargs["api_base"] = self.config.active.api_base

            resp = await litellm.acompletion(**kwargs)
            msg = resp.choices[0].message
            messages.append(msg.model_dump(exclude_none=True))

            if not msg.tool_calls:
                return msg.content or ""

            # Executa múltiplas tool calls da mesma rodada em paralelo
            async def handle_call(call):
                fn_name = call.function.name
                args = json.loads(call.function.arguments or "{}")
                console.print(f"[dim]  [{self.name} #{step}] {fn_name}({list(args.keys())})[/dim]")
                result = await self._exec_tool(fn_name, args)
                return {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": result,
                }

            tool_results = await asyncio.gather(*(handle_call(c) for c in msg.tool_calls))
            messages.extend(tool_results)

        return f"[{self.name}] Limite de {max_steps} passos atingido."


class MultiAgentOrchestrator:
    def __init__(self, config: ApexConfig, ctx: PromptCacheContext, tools: WorkspaceTools, mcp: MCPHub):
        self.config = config
        self.ctx = ctx
        self.tools = tools
        self.mcp = mcp

    async def execute(self, task: str, test_cmd: str | None = None, max_review_loops: int = 2) -> str:
        # 1. ARQUITETO (Deep, somente leitura + MCP)
        console.print("[bold cyan]1/3 [ARQUITETO][/bold cyan] Analisando AST, MCP e planejando execução...")
        architect = AgentRunner(
            name="ARQUITETO",
            tier="deep",
            allow_write=False,
            config=self.config, ctx=self.ctx, tools=self.tools, mcp=self.mcp,
            role_prompt=(
                "Você é o Arquiteto de Software. Inspecione o mapa AST, leia trechos relevantes "
                "e consulte servidores MCP (issues, DB, docs) se necessário. "
                "Retorne APENAS um JSON válido no formato:\n"
                '{"summary": "...", "test_command": "comando de teste sugerido", '
                '"subtasks": [{"id": 1, "files": ["..."], "instruction": "..."}]}'
            ),
        )
        raw_plan = await architect.run(task)
        plan = self._parse_plan(raw_plan, task)
        effective_test_cmd = test_cmd or plan.get("test_command") or "git status --short"

        # 2. CODIFICADORES (Fast, em paralelo para subtarefas independentes)
        subtasks = plan["subtasks"]
        console.print(f"[bold green]2/3 [CODIFICADOR][/bold green] Executando {len(subtasks)} subtarefa(s) em paralelo...")

        async def run_coder(sub: dict) -> str:
            coder = AgentRunner(
                name=f"CODER-{sub['id']}",
                tier="fast",
                allow_write=True,
                config=self.config, ctx=self.ctx, tools=self.tools, mcp=self.mcp,
                role_prompt=(
                    "Você é um Engenheiro Codificador de alta velocidade. "
                    "Aplique mudanças cirúrgicas com `patch_file` apenas nos arquivos designados. "
                    "Não reescreva arquivos inteiros."
                ),
            )
            prompt = (
                f"Objetivo global: {task}\n"
                f"Arquivos sob sua responsabilidade: {sub.get('files', [])}\n"
                f"Instrução: {sub['instruction']}"
            )
            return await coder.run(prompt)

        await asyncio.gather(*(run_coder(s) for s in subtasks))

        # 3. REVISOR (Deep) + VERIFICAÇÃO NO SANDBOX EM PARALELO
        review = ""
        for attempt in range(1, max_review_loops + 1):
            console.print(f"[bold magenta]3/3 [REVISOR + SANDBOX][/bold magenta] Rodada de validação {attempt}/{max_review_loops}...")
            diff_task = self.tools.run_command("git diff")
            test_task = self.tools.run_command(effective_test_cmd)
            git_diff, test_output = await asyncio.gather(diff_task, test_task)

            reviewer = AgentRunner(
                name="REVISOR",
                tier="deep",
                allow_write=False,
                config=self.config, ctx=self.ctx, tools=self.tools, mcp=self.mcp,
                role_prompt=(
                    "Você é o Revisor Sênior (Segurança, Performance e Corretude). "
                    "Analise o git diff e o resultado dos testes. "
                    "Se tudo estiver correto e os testes passaram, comece sua resposta com `APROVADO:`. "
                    "Caso contrário, comece com `REVISAR:` e liste exatamente o que corrigir."
                ),
            )
            review = await reviewer.run(
                f"Tarefa original: {task}\n\n## GIT DIFF\n```diff\n{git_diff[:10000]}\n```\n\n"
                f"## SAÍDA DOS TESTES (`{effective_test_cmd}`)\n```\n{test_output}\n```"
            )

            if review.strip().startswith("APROVADO"):
                return f"{review}\n\n### Saída da Verificação\n{test_output[:1500]}"

            if attempt < max_review_loops:
                console.print("[yellow]  -> Correções solicitadas pelo Revisor. Acionando Codificador...[/yellow]")
                fixer = AgentRunner(
                    name="CODER-FIX",
                    tier="fast",
                    allow_write=True,
                    config=self.config, ctx=self.ctx, tools=self.tools, mcp=self.mcp,
                    role_prompt="Aplique cirurgicamente as correções pedidas pelo Revisor.",
                )
                await fixer.run(f"Corrija os problemas apontados:\n{review}")

        return f"Finalizado após {max_review_loops} rodadas de revisão.\n\n{review}"

    def _parse_plan(self, raw: str, fallback_task: str) -> dict[str, Any]:
        try:
            start, end = raw.find("{"), raw.rfind("}") + 1
            parsed = json.loads(raw[start:end])
            if parsed.get("subtasks"):
                return parsed
        except Exception:
            pass
        return {"summary": fallback_task, "subtasks": [{"id": 1, "files": [], "instruction": fallback_task}]}
