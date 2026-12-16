"""Drive the MCP server over stdio with a real MCP client, as an agent would."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent


async def run() -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "baopilot", "mcp"], cwd=str(ROOT))
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = [t.name for t in (await s.list_tools()).tools]
        assert {"bio_guide", "rtl_search", "write_driver", "verify_driver"} <= set(tools), tools
        hits = (await s.call_tool("rtl_search", {"pattern": "snap"})).content[0].text
        assert "bio_bdma.sv" in hits
        res = (await s.call_tool("verify_driver", {"name": "dshot600"})).content[0].text
        assert '"verdict": "PASS"' in res, res[:500]
        print(f"MCP over stdio: {len(tools)} tools, verify_driver(dshot600) PASS")


def test_mcp_stdio() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    test_mcp_stdio()
