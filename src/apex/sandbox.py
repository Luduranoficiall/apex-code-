import asyncio
import shlex
from pathlib import Path
from apex.config import SandboxConfig


class WorkspaceTools:
    def __init__(self, root: Path, sandbox_cfg: SandboxConfig):
        self.root = root.resolve()
        self.sandbox = sandbox_cfg

    def _safe_path(self, rel_path: str) -> Path:
        target = (self.root / rel_path).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError("Acesso negado: caminho fora do repositório.")
        return target

    async def read_file_lines(self, path: str, start_line: int = 1, end_line: int = 150) -> str:
        p = self._safe_path(path)
        if not p.exists():
            return f"Erro: '{path}' não encontrado."
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        chunk = lines[max(0, start_line - 1):end_line]
        return "\n".join(f"{i + start_line}: {line}" for i, line in enumerate(chunk))

    async def patch_file(self, path: str, search_block: str, replace_block: str) -> str:
        p = self._safe_path(path)
        if not p.exists():
            return f"Erro: '{path}' não encontrado."
        content = p.read_text(encoding="utf-8")
        if search_block not in content:
            return "Erro: 'search_block' não encontrado exatamente."
        if content.count(search_block) > 1:
            return "Erro: 'search_block' ambíguo (múltiplas ocorrências). Envie mais linhas ao redor."
        p.write_text(content.replace(search_block, replace_block, 1), encoding="utf-8")
        return f"OK: '{path}' atualizado."

    async def write_file(self, path: str, content: str) -> str:
        p = self._safe_path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"OK: arquivo '{path}' criado/gravado."

    async def run_command(self, command: str, timeout: int = 60) -> str:
        if self.sandbox.enabled:
            cmd = [
                "docker", "run", "--rm",
                "--network", self.sandbox.network,
                "--cpus", self.sandbox.cpus,
                "--memory", self.sandbox.memory,
                "--pids-limit", "256",
                "--cap-drop=ALL",
                "-v", f"{self.root}:/workspace",
                "-w", "/workspace",
                self.sandbox.image,
                "sh", "-c", command,
            ]
        else:
            cmd = ["sh", "-c", command]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=None if self.sandbox.enabled else str(self.root),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            out = (stdout.decode(errors="ignore") + "\n" + stderr.decode(errors="ignore")).strip()
            return f"Exit code: {proc.returncode}\n{out[:6000]}"
        except asyncio.TimeoutError:
            proc.kill()
            return f"Erro: timeout de {timeout}s excedido em `{shlex.quote(command)}`."
        except FileNotFoundError:
            return "Erro: Docker não encontrado. Instale o Docker ou defina sandbox.enabled: false."

    def schemas(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "read_file_lines",
                    "description": "Lê intervalo exato de linhas de um arquivo.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "start_line": {"type": "integer", "default": 1},
                            "end_line": {"type": "integer", "default": 150},
                        },
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "patch_file",
                    "description": "Aplica substituição cirúrgica de um bloco exato de código.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "search_block": {"type": "string"},
                            "replace_block": {"type": "string"},
                        },
                        "required": ["path", "search_block", "replace_block"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "write_file",
                    "description": "Cria um novo arquivo ou grava conteúdo completo quando necessário.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "content": {"type": "string"},
                        },
                        "required": ["path", "content"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "run_command",
                    "description": "Executa comando no sandbox Docker isolado (testes, linters, rg, git diff).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string"},
                            "timeout": {"type": "integer", "default": 60},
                        },
                        "required": ["command"],
                    },
                },
            },
        ]
