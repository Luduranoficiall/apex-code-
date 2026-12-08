from pathlib import Path
from typing import Any
from apex.ast_map import build_repo_map
from apex.config import ApexConfig


class PromptCacheContext:
    def __init__(self, root: Path, config: ApexConfig):
        self.root = root
        self.config = config
        self.repo_map = build_repo_map(root)
        self.pinned_blob = self._load_pinned()

    def _load_pinned(self) -> str:
        blocks: list[str] = []
        for rel in self.config.context.pinned_files:
            p = self.root / rel
            if p.exists() and p.is_file():
                content = p.read_text(encoding="utf-8", errors="ignore")[:8000]
                blocks.append(f"### FILE: {rel}\n```\n{content}\n```")
        return "\n\n".join(blocks)

    def build_system_message(self, role_prompt: str) -> dict[str, Any]:
        static_prefix = (
            f"# MAPA AST DO REPOSITÓRIO (Assinaturas)\n{self.repo_map}\n\n"
            f"# ARQUIVOS CENTRAIS FIXADOS\n{self.pinned_blob}"
        )

        if self.config.active.enable_cache_control:
            # Bloco 1 (enorme e imutável) vai para o Cache; Bloco 2 varia por agente
            return {
                "role": "system",
                "content": [
                    {
                        "type": "text",
                        "text": static_prefix,
                        "cache_control": {"type": "ephemeral"},
                    },
                    {"type": "text", "text": role_prompt},
                ],
            }

        # Ordem determinística: prefixo estático SEMPRE primeiro para maximizar KV-cache hit
        return {"role": "system", "content": f"{static_prefix}\n\n---\n\n{role_prompt}"}
