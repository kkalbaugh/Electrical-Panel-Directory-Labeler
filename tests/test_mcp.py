import asyncio
import json

import pytest
from conftest import ID, breaker, panel
from mcp import Client

from app.mcp_server import create_mcp
from app.storage import Store

KITCHEN = {"name": "Kitchen", "floor": "First floor"}
LOWER = {"name": "Kitchen", "floor": "Basement"}
TOOLS = {
    "panel_list", "panel_get_directory", "panel_find_circuits", "panel_list_locations",
    "panel_list_feeders",
}  # fmt: skip


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path)
    p = panel(
        breaker(1, "quad", {"load": "Range", "amps": 50, "rooms": [KITCHEN]}, {"load": "Dryer"}),
        breaker(2, load="Counter outlets", rooms=[KITCHEN], wire="12", feeder=3, protection="gfci"),
        breaker(4, load="Bar lights", rooms=[LOWER, {"name": "Whole house"}]),
        breaker(6, "tandem", {"load": "Den"}, {"load": "", "spare": True}),
        revision=store.get(ID).revision,
    )
    p.feeders[2].name = "Counter run"
    store.replace(p)
    return store


def call(store, tool, **arguments):
    async def go():
        async with Client(create_mcp(store)) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(go())


def read(store, tool, **arguments):
    result = call(store, tool, **arguments)
    assert not result.is_error, result.content
    return result.structured_content


def numbers(store, **arguments):
    return [c["circuit"] for c in read(store, "panel_find_circuits", **arguments)["circuits"]]


def test_every_tool_is_described_and_marked_read_only(store):
    async def go():
        async with Client(create_mcp(store)) as client:
            return client.instructions, (await client.list_tools()).tools

    instructions, tools = asyncio.run(go())
    assert "test that it is dead" in instructions
    assert {t.name for t in tools} == TOOLS
    for tool in tools:
        assert tool.description and tool.output_schema
        assert tool.annotations.read_only_hint and not tool.annotations.destructive_hint


def test_tools_leave_every_file_untouched(store):
    def files():
        root = store.panels.parent
        return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

    before = files()
    for tool in TOOLS:
        read(store, tool, **({"search": "a"} if tool == "panel_find_circuits" else {}))
    assert files() == before


def test_list_and_directory(store):
    (entry,) = read(store, "panel_list")["panels"]
    assert (entry["id"], entry["active_circuits"]) == (ID, 5)
    p = read(store, "panel_get_directory")
    assert p["capacity"]["spaces_open"] == 25
    assert p["capacity"]["open_spaces"][:4] == [5, 7, 8, 9]
    assert [(c["circuit"], c["volts"], c["handle"]) for c in p["circuits"]] == [
        ("1A/3B", 240, "Outer"), ("1B/3A", 240, "Inner"), ("2", 120, ""), ("4", 120, ""),
        ("6A", 120, "A"), ("6B", 120, "B"),
    ]  # fmt: skip
    assert p["circuits"][2]["wire"] == "12 AWG copper"
    assert p["circuits"][2]["protection"] == "GFCI"


@pytest.mark.parametrize(
    "filters, expected",
    [
        ({"search": "RANGE"}, ["1A/3B"]),
        ({"search": "kitchen light"}, ["4"]),
        ({"location": "kitchen"}, ["1A/3B", "2", "4"]),
        ({"location": "first floor"}, ["1A/3B", "2"]),
        ({"location": "basement kitchen"}, ["4"]),
        ({"location": "whole house"}, ["4"]),
        ({"location": "basement whole"}, []),
        ({"space": 3}, ["1A/3B", "1B/3A"]),
        ({"space": 6}, ["6A", "6B"]),
        ({"feeder_line": 3}, ["2"]),
        ({"location": "kitchen", "search": "outlet"}, ["2"]),
    ],
)
def test_find(store, filters, expected):
    assert numbers(store, **filters) == expected


def test_no_match_says_which_locations_exist(store):
    found = read(store, "panel_find_circuits", location="attic")
    assert found["count"] == 0
    assert "Basement: Kitchen; First floor: Kitchen; Whole house" in found["hint"]


def test_locations_and_feeders(store):
    found = read(store, "panel_list_locations")
    assert [(r["floor"], r["name"], len(r["circuits"])) for r in found["locations"]] == [
        ("Basement", "Kitchen", 1), ("First floor", "Kitchen", 2), ("", "Whole house", 1),
    ]  # fmt: skip
    assert [c["circuit"] for c in found["circuits_without_location"]] == ["1B/3A", "6A"]
    lines = read(store, "panel_list_feeders")
    (line,) = lines["feeders"]
    assert (line["line"], line["name"], line["circuits"][0]["circuit"]) == (3, "Counter run", "2")
    assert len(lines["blank_lines"]) == 13


def test_errors_say_what_to_do(store):
    def error(tool, **arguments):
        result = call(store, tool, **arguments)
        assert result.is_error
        return result.content[0].text

    assert ID in error("panel_get_directory", panel_id="garage")
    assert ID in error("panel_get_directory", panel_id="../../secrets")
    assert "at least one" in error("panel_find_circuits", search="  ")
    store.create(panel(name="Garage"))
    assert "garage, woodcliff-main-panel" in error("panel_get_directory")
    assert read(store, "panel_get_directory", panel_id="garage")["name"] == "Garage"


def post(client, method, params=None, **headers):
    return client.post(
        "/mcp",
        content=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}),
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                 "MCP-Protocol-Version": "2025-06-18", **headers},
    )  # fmt: skip


def test_served_by_the_web_app(client):
    r = post(client, "tools/list")
    assert {t["name"] for t in r.json()["result"]["tools"]} == TOOLS
    assert client.get("/").status_code == 200


@pytest.mark.parametrize("origin", ["http://evil.example", "http://testserver", "null"])
def test_web_pages_cannot_use_it(client, origin):
    assert post(client, "tools/list", Origin=origin).status_code == 403
