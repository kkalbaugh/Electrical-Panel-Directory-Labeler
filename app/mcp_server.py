"""Read-only MCP tools, served at /mcp, so AI agents can look things up in the panels.

Nothing here can change a panel: every tool only calls Store.list() and Store.get().
"""

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import rules
from .models import PARTS, Breaker, Panel
from .storage import NotFound, Store
from .transfer import PROTECTION, room_text

INSTRUCTIONS = """\
Read-only access to the directories of a home's electrical panels: what each breaker feeds,
where, its size and wiring, and how much room is left. Nothing can be changed through these
tools; edits are made in the web app at the same address.

- To answer "which breaker controls X", use panel_find_circuits. If a room gives no useful
  answer, also search for broad locations such as "whole house".
- Odd spaces are on the left of the panel and even ones on the right. A 240 V breaker fills a
  space and the one two below it, so "14/16" is one breaker. "23A" and "23B" are the halves of
  a tandem. "1A/3B" is the outer pair of handles on a 2-pole tandem and "1B/3A" the inner pair.
- The directory was typed in by hand and can be wrong or incomplete. When someone is going to
  work on a circuit, tell them to turn it off and test that it is dead first.
"""

READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)


class PanelInfo(BaseModel):
    id: str = Field(description="Pass this as panel_id to the other tools")
    name: str
    location: str
    main_amps: int
    active_circuits: int
    updated_at: str


class PanelList(BaseModel):
    panels: list[PanelInfo]


class CircuitInfo(BaseModel):
    panel_id: str
    circuit: str = Field(description='Circuit number as printed on the directory, e.g. "14/16"')
    load: str = Field(description="What it feeds. Empty if nobody has described it")
    amps: int | None = Field(description="Breaker size, or null if not recorded")
    volts: int = Field(description="120 or 240, from the breaker type")
    breaker: str = Field(description="1-pole, 2-pole, tandem, 2-pole tandem or triplex")
    handle: str = Field(description="Which handle of a shared breaker, e.g. A or Outer")
    spare: bool = Field(description="True if the breaker is installed but feeds nothing")
    locations: list[str] = Field(description='e.g. "First floor: Kitchen"')
    protection: str = Field(description="Standard, AFCI, GFCI or AFCI+GFCI")
    wire: str = Field(description='e.g. "12 AWG copper", or empty if not recorded')
    feeder_line: int | None
    notes: str


class Capacity(BaseModel):
    spaces_total: int
    spaces_open: int
    open_spaces: list[int] = Field(description="Space numbers with no breaker")
    circuit_positions_max: int
    circuit_positions_open: int = Field(description="A tandem uses two positions per space")
    active_circuits: int
    spare_circuits: int
    afci_gfci_protected: int


class PanelDirectory(BaseModel):
    id: str
    name: str
    location: str
    maker: str
    notes: str
    main_amps: int
    updated_at: str
    capacity: Capacity
    circuits: list[CircuitInfo]
    things_to_check: list[str] = Field(description="Gaps and possible mistakes in the directory")


class CircuitMatches(BaseModel):
    count: int
    circuits: list[CircuitInfo]
    hint: str = Field(default="", description="What to try next when nothing matched")


class CircuitRef(BaseModel):
    circuit: str
    load: str
    amps: int | None


class LocationInfo(BaseModel):
    name: str
    floor: str = Field(description="Empty when it isn't on one floor")
    circuits: list[CircuitRef]


class LocationList(BaseModel):
    panel_id: str
    locations: list[LocationInfo]
    circuits_without_location: list[CircuitRef]


class FeederInfo(BaseModel):
    line: int
    name: str
    cable: str
    wire: str
    origin: str
    destination: str
    length_ft: float | None
    notes: str
    circuits: list[CircuitRef]


class FeederList(BaseModel):
    panel_id: str
    feeders: list[FeederInfo]
    blank_lines: list[int] = Field(description="Line numbers with nothing recorded")


PanelId = Annotated[
    str | None,
    Field(description="Panel id from panel_list. Can be left out when there is only one panel"),
]


def _wire(item) -> str:
    return f"{item.wire} AWG {item.material}" if item.wire else ""


def _circuits(panel: Panel) -> list[tuple[Breaker, CircuitInfo]]:
    found = []
    for b in panel.breakers:
        for i, c in enumerate(b.circuits):
            number = rules.label(b, i)
            found.append((b, CircuitInfo(
                panel_id=panel.id, circuit=number, load=c.load, amps=c.amps,
                volts=240 if "/" in number else 120,
                breaker=rules.kind_name(b), handle=PARTS[b.kind][i], spare=c.spare,
                locations=[room_text([r]) for r in c.rooms], protection=PROTECTION[c.protection],
                wire=_wire(c), feeder_line=c.feeder, notes=c.notes,
            )))  # fmt: skip
    return found


def _refs(entries: list[dict]) -> list[CircuitRef]:
    return [CircuitRef(circuit=e["label"], load=e["load"], amps=e["amps"]) for e in entries]


def _has_words(text: str, words: str) -> bool:
    return all(word in text.casefold() for word in words.casefold().split())


def create_mcp(store: Store) -> MCPServer:
    mcp = MCPServer("panel_directory_mcp", title="Electrical Panel Directory",
                    instructions=INSTRUCTIONS)  # fmt: skip

    def pick(panel_id: str | None) -> Panel:
        known = [p["id"] for p in store.list()]
        if not panel_id and len(known) == 1:
            panel_id = known[0]
        try:
            if panel_id:
                return store.get(panel_id)
        except NotFound:
            pass
        problem = f'There is no panel "{panel_id}".' if panel_id else "Say which panel."
        raise ToolError(f"{problem} Pass one of these as panel_id: {', '.join(known) or 'none'}.")

    @mcp.tool(title="List panels", annotations=READ_ONLY)
    def panel_list() -> PanelList:
        """List the electrical panels on record, with the id the other tools take."""
        found = []
        for entry in store.list():
            p = store.get(entry["id"])
            found.append(PanelInfo(
                id=p.id, name=p.name, location=p.location, main_amps=p.main_amps,
                active_circuits=rules.summary(p)["active_circuits"], updated_at=p.updated_at,
            ))  # fmt: skip
        return PanelList(panels=found)

    @mcp.tool(title="Read a whole panel", annotations=READ_ONLY)
    def panel_get_directory(panel_id: PanelId = None) -> PanelDirectory:
        """Read one panel in full: details, remaining capacity, every circuit and open space,
        and a list of gaps or possible mistakes. To look up a single device or room, use
        panel_find_circuits instead."""
        p = pick(panel_id)
        s = rules.summary(p)
        used = {space for b in p.breakers for space in rules.spaces_of(b)}
        return PanelDirectory(
            id=p.id, name=p.name, location=p.location, maker=p.maker, notes=p.notes,
            main_amps=p.main_amps, updated_at=p.updated_at,
            capacity=Capacity(
                spaces_total=s["spaces_total"], spaces_open=s["spaces_open"],
                open_spaces=[n for n in range(1, p.spaces + 1) if n not in used],
                circuit_positions_max=s["positions_max"],
                circuit_positions_open=s["positions_open"],
                active_circuits=s["active_circuits"], spare_circuits=s["spare_circuits"],
                afci_gfci_protected=s["protected"],
            ),
            circuits=[c for _, c in _circuits(p)],
            things_to_check=[w["message"] for w in s["warnings"]],
        )  # fmt: skip

    @mcp.tool(title="Find circuits", annotations=READ_ONLY)
    def panel_find_circuits(
        search: Annotated[str, Field(max_length=200, description=(
            'Words that must all appear in the load, notes or locations, e.g. "dishwasher" or '
            '"kitchen outlets". Parts of words match, so "light" finds "Lights"'))] = "",
        location: Annotated[str, Field(max_length=100, description=(
            'Room, floor or both, matched only against location tags, e.g. "garage", '
            '"basement" or "basement kitchen"'))] = "",
        space: Annotated[int | None, Field(ge=1, le=84, description=(
            "Space number on the panel. Finds every circuit of the breaker there"))] = None,
        feeder_line: Annotated[int | None, Field(ge=1, le=99, description="Feeder line number")] = None,
        panel_id: Annotated[str | None, Field(description=(
            "Panel id from panel_list. Leave out to search every panel"))] = None,
    ) -> CircuitMatches:
        """Find which breaker or circuit controls something, by device, room, floor, space number
        or feeder line. Filters combine, so a circuit has to match all the ones given."""
        if not (search.strip() or location.strip() or space or feeder_line):
            raise ToolError(
                "Give at least one of search, location, space or feeder_line. "
                "For every circuit, use panel_get_directory."
            )
        panels = [pick(panel_id)] if panel_id else [store.get(p["id"]) for p in store.list()]
        found = [
            c
            for p in panels
            for b, c in _circuits(p)
            if _has_words(" ".join([c.load, c.notes, *c.locations]), search)
            and (not location.strip() or any(_has_words(r, location) for r in c.locations))
            and (space is None or space in rules.spaces_of(b))
            and (feeder_line is None or feeder_line == c.feeder_line)
        ]
        hint = ""
        if not found:
            places = dict.fromkeys(room_text([r]) for p in panels for r in p.rooms)
            hint = "Nothing matched. Try fewer or different words. Locations on record: "
            hint += ("; ".join(places) or "none") + "."
        return CircuitMatches(count=len(found), circuits=found, hint=hint)

    @mcp.tool(title="List locations", annotations=READ_ONLY)
    def panel_list_locations(panel_id: PanelId = None) -> LocationList:
        """List every room and outdoor spot, by floor, with the circuits that feed it, plus the
        circuits nobody has given a location."""
        p = pick(panel_id)
        s = rules.summary(p)
        return LocationList(
            panel_id=p.id,
            locations=[
                LocationInfo(name=r["name"], floor=r["floor"], circuits=_refs(r["circuits"]))
                for r in s["locations"]
            ],
            circuits_without_location=_refs(s["untagged"]),
        )

    @mcp.tool(title="List feeder lines", annotations=READ_ONLY)
    def panel_list_feeders(panel_id: PanelId = None) -> FeederList:
        """List the numbered feeder lines (cable runs) with their cable, route, length and the
        circuits each one serves."""
        p = pick(panel_id)
        links = rules.summary(p)["circuits_by_feeder"]
        found, blank = [], []
        for f in p.feeders:
            details = [f.name, f.cable, f.wire, f.origin, f.destination, f.length_ft, f.notes]
            if not any(details) and not links[f.number]:
                blank.append(f.number)
                continue
            found.append(FeederInfo(
                line=f.number, name=f.name, cable=f.cable, wire=_wire(f), origin=f.origin,
                destination=f.destination, length_ft=f.length_ft, notes=f.notes,
                circuits=_refs(links[f.number]),
            ))  # fmt: skip
        return FeederList(panel_id=p.id, feeders=found, blank_lines=blank)

    return mcp


def mcp_routes(mcp: MCPServer) -> list:
    """The /mcp route. The app must run `mcp.session_manager.run()` while it is up."""
    # Browsers always send an Origin with these requests and agents don't, so allowing none keeps
    # other websites from reading the panel through a visitor's browser. The app is reached by
    # whatever address the network gives it, so the Host header can't be checked against a list.
    security = TransportSecuritySettings(allowed_origins=[], validate_host=False)
    return mcp.streamable_http_app(
        stateless_http=True, json_response=True, transport_security=security
    ).routes
