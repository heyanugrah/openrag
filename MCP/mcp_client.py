
"""Expose tools from the local MCP server as tools the LangChain agent can call."""

import sys
from pathlib import Path
from typing import Any

from langchain_core.tools import StructuredTool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

SERVER_ROOT = Path(__file__).resolve().parent.parent
# Launch the MCP server as a Python module so package imports work from any caller.
SERVER_PARAMS = StdioServerParameters(
    command=sys.executable,
    args=["-m", "MCP.mcp_server"],
    cwd=SERVER_ROOT,
)


async def load_mcp_tools():
    """Discover server tools and adapt their schemas to LangChain tool wrappers."""
    async with stdio_client(SERVER_PARAMS) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            mcp_tools = (await session.list_tools()).tools

    def create_langchain_tool(mcp_tool):
        # The discovery session is closed before the agent calls a tool, so each
        # wrapper opens a fresh MCP connection when invoked.
        async def invoke_mcp_tool(**kwargs: Any) -> Any:
            return await call_mcp_tool(mcp_tool.name, kwargs)

        return StructuredTool.from_function(
            coroutine=invoke_mcp_tool,
            name=mcp_tool.name,
            description=mcp_tool.description or "",
            args_schema=mcp_tool.input_schema,
            infer_schema=False,
        )

    return [create_langchain_tool(mcp_tool) for mcp_tool in mcp_tools]


async def call_mcp_tool(tool_name: str, arguments: dict[str, Any]) -> Any:
    """Call one server tool and return its structured result or readable text."""
    async with stdio_client(SERVER_PARAMS) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, arguments=arguments)

    # MCP results may contain multiple content blocks; keep their text together.
    text_result = "\n".join(
        item.text for item in result.content if isinstance(item, TextContent)
    )
    if result.is_error:
        raise RuntimeError(f"MCP tool {tool_name!r} failed: {text_result}")
    if result.structured_content is not None:
        return result.structured_content
    return text_result