import json
import os
import re
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def _expand_env(value: str) -> str:
    return re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), ""), value)


class MCPHub:
    def __init__(self, config_path: Path):
        self.config_path = config_path
        self.stack = AsyncExitStack()
        self.sessions: dict[str, ClientSession] = {}
        self.tool_routes: dict[str, tuple[str, str]] = {}  # exposed_name -> (server, real_name)
        self.tool_schemas: list[dict[str, Any]] = []

    async def __aenter__(self) -> "MCPHub":
        if not self.config_path.exists():
            return self

        data = json.loads(self.config_path.read_text(encoding="utf-8"))
        for server_name, spec in data.get("servers", {}).items():
            if not spec.get("enabled", False):
                continue

            env = {**os.environ, **{k: _expand_env(v) for k, v in spec.get("env", {}).items()}}
            args = [_expand_env(a) for a in spec.get("args", [])]
            params = StdioServerParameters(command=spec["command"], args=args, env=env)

            read, write = await self.stack.enter_async_context(stdio_client(params))
            session = await self.stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self.sessions[server_name] = session

            tools_resp = await session.list_tools()
            for t in tools_resp.tools:
                exposed = f"mcp__{server_name}__{t.name}"
                self.tool_routes[exposed] = (server_name, t.name)
                self.tool_schemas.append({
                    "type": "function",
                    "function": {
                        "name": exposed,
                        "description": f"[MCP:{server_name}] {t.description or t.name}",
                        "parameters": t.inputSchema or {"type": "object", "properties": {}},
                    },
                })
        return self

    async def __aexit__(self, *exc):
        await self.stack.aclose()

    def handles(self, tool_name: str) -> bool:
        return tool_name in self.tool_routes

    async def call(self, tool_name: str, arguments: dict[str, Any]) -> str:
        server_name, real_name = self.tool_routes[tool_name]
        result = await self.sessions[server_name].call_tool(real_name, arguments)
        parts = [getattr(c, "text", str(c)) for c in result.content]
        return "\n".join(parts)[:8000]
