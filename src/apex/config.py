from pathlib import Path
from typing import Any, Literal
import yaml
from pydantic import BaseModel, Field

DEFAULT_CONFIG_YAML = """# Perfil ativo: local_ollama | local_vllm | gemini | claude | openai
profile: gemini

profiles:
  local_ollama:
    fast_model: "ollama/qwen2.5-coder:14b"
    deep_model: "ollama/deepseek-r1:32b"
    api_base: "http://localhost:11434"
    enable_cache_control: false  # Ollama faz cache automático de prefixo KV

  local_vllm:
    fast_model: "hosted_vllm/Qwen/Qwen2.5-Coder-14B-Instruct"
    deep_model: "hosted_vllm/Qwen/Qwen2.5-Coder-32B-Instruct"
    api_base: "http://localhost:8000/v1"
    enable_cache_control: false  # Ative --enable-prefix-caching no vLLM

  gemini:
    fast_model: "gemini/gemini-2.5-flash"
    deep_model: "gemini/gemini-2.5-pro"
    enable_cache_control: true

  claude:
    fast_model: "anthropic/claude-haiku-4-5"
    deep_model: "anthropic/claude-sonnet-4-5"
    enable_cache_control: true

  openai:
    fast_model: "openai/gpt-4.1-mini"
    deep_model: "openai/o3"
    enable_cache_control: false  # OpenAI aplica prefix caching automático

sandbox:
  enabled: true
  image: "python:3.12-slim"  # Troque para node:22-slim, golang:1.24, etc.
  network: "none"            # Use "bridge" se testes precisarem baixar deps
  cpus: "2.0"
  memory: "2g"

context:
  pinned_files:              # Arquivos fixos no topo do Prompt Cache
    - "README.md"
    - "pyproject.toml"
"""

DEFAULT_MCP_JSON = """{
  "servers": {
    "github": {
      "enabled": false,
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-github"],
      "env": { "GITHUB_PERSONAL_ACCESS_TOKEN": "${GITHUB_TOKEN}" }
    },
    "linear": {
      "enabled": false,
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://mcp.linear.app/sse"],
      "env": {}
    },
    "postgres_ro": {
      "enabled": false,
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-postgres", "${DATABASE_RO_URL}"],
      "env": {}
    },
    "docs_context7": {
      "enabled": false,
      "command": "npx",
      "args": ["-y", "@upstash/context7-mcp"],
      "env": {}
    }
  }
}
"""


class ProfileConfig(BaseModel):
    fast_model: str
    deep_model: str
    api_base: str | None = None
    enable_cache_control: bool = False


class SandboxConfig(BaseModel):
    enabled: bool = True
    image: str = "python:3.12-slim"
    network: str = "none"
    cpus: str = "2.0"
    memory: str = "2g"


class ContextConfig(BaseModel):
    pinned_files: list[str] = Field(default_factory=list)


class ApexConfig(BaseModel):
    profile: str = "gemini"
    profiles: dict[str, ProfileConfig]
    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)
    context: ContextConfig = Field(default_factory=ContextConfig)

    @property
    def active(self) -> ProfileConfig:
        return self.profiles[self.profile]

    def model_for(self, tier: Literal["fast", "deep"]) -> str:
        return self.active.fast_model if tier == "fast" else self.active.deep_model


def load_config(root: Path) -> ApexConfig:
    cfg_path = root / ".apex" / "config.yaml"
    text = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else DEFAULT_CONFIG_YAML
    raw = yaml.safe_load(text)
    if not isinstance(raw, dict):
        # Arquivo vazio ou inválido: volta para a configuração padrão embutida.
        raw = yaml.safe_load(DEFAULT_CONFIG_YAML)
    return ApexConfig(**raw)
