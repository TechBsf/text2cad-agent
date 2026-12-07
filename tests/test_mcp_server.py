import json

import pytest
from mcp import Client

from text2cad.mcp_server import server

pytestmark = pytest.mark.anyio


async def test_tools_are_listed():
    async with Client(server) as c:
        names = {t.name for t in (await c.list_tools()).tools}
    assert {"create_box", "create_cylinder", "add_holes", "fillet_edges", "chamfer_edges", "measure",
            "export_part", "reset"} <= names


async def test_build_and_measure_over_mcp():
    async with Client(server) as c:
        await c.call_tool("reset", {})
        await c.call_tool("create_box", {"length": 50, "width": 40, "height": 10})
        await c.call_tool("add_holes", {"diameter": 6, "positions": [[0, 0]]})
        res = await c.call_tool("measure", {})
    m = json.loads(res.content[0].text)
    assert m["bbox"] == [50, 40, 10] and m["circle_edges_by_radius"]["3.0"] == 2


async def test_tool_error_is_reported_not_raised():
    async with Client(server) as c:
        await c.call_tool("reset", {})
        res = await c.call_tool("add_holes", {"diameter": 6, "positions": [[0, 0]]})
    assert res.is_error
