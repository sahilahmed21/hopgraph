"""Run SelfGraph's own MCP server (read-only) over the VQS version graph and call it as an agent would.

Needs `pip install "selfgraph[mcp]"` and a graph file: python scripts/answerable_agreement.py <graph.sqlite> builds one
(loads data_vqs into SQLite, no model call). Usage: python scripts/mcp_smoke.py <graph.sqlite>
"""
import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(db: str) -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "selfgraph", "--store", "sqlite", "--uri", db,
                                                                 "mcp", "--read-only"])
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = [t.name for t in (await s.list_tools()).tools]
        print("tools:", tools)
        for q, terms in (("What changed in nodejs 0.10.x?", ["nodejs 0.10.x"]), ("What changed in nodejs 99.9.9?", ["nodejs 99.9.9"])):
            res = await s.call_tool("check_answerable", {"question": q, "terms": terms})
            txt = "".join(c.text for c in res.content if hasattr(c, "text"))
            print(q, "->", json.loads(txt).get("verdict") if txt.startswith("{") else txt[:200])


asyncio.run(main(sys.argv[1]))
