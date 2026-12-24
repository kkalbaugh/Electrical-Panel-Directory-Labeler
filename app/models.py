"""Shape of a panel file. Limits that span several breakers live in rules.py."""

from copy import deepcopy
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

BreakerKind = Literal["1-pole", "2-pole", "tandem", "quad", "triplex"]
Protection = Literal["standard", "afci", "gfci", "dual"]
Material = Literal["copper", "aluminum"]
Wire = Literal[
    "", "14", "12", "10", "8", "6", "4", "3", "2", "1", "1/0", "2/0", "3/0", "4/0"
]


# Which part of the breaker each circuit is, in the order `Breaker.circuits` lists them.
# A quad is two 2-pole breakers in one body and a triplex is a 2-pole between two
# 1-poles. Both fill two spaces, and the 2-pole in the middle is the "inner" pair.
PARTS: dict[str, list[str]] = {
    "1-pole": [""],
    "2-pole": [""],
    "tandem": ["A", "B"],
    "quad": ["Outer", "Inner"],
    "triplex": ["Top", "Middle", "Bottom"],
}


def text(limit: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, max_length=limit)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Spreadsheets write locations as "First floor: Kitchen; Outside: Patio".
NO_SEPARATORS = r"^[^;:]*$"
# Floors sort from the bottom up, then outdoors, then any others by name.
FLOOR_ORDER = [
    "basement", "crawlspace", "ground floor", "main floor", "first floor", "second floor",
    "upstairs", "third floor", "attic", "outside",
]  # fmt: skip


class Room(Model):
    """A location tag: a room or outdoor spot, and the floor it is on."""

    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=40, pattern=NO_SEPARATORS
        ),
    ]
    floor: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=30, pattern=NO_SEPARATORS)
    ] = ""

    @property
    def key(self) -> tuple[str, str]:
        return self.name.casefold(), self.floor.casefold()

    @property
    def order(self) -> tuple:
        floor = self.floor.casefold()
        rank = FLOOR_ORDER.index(floor) if floor in FLOOR_ORDER else len(FLOOR_ORDER)
        return not floor, rank, floor, self.name.casefold()


class Circuit(Model):
    load: text(80) = ""
    amps: Annotated[int, Field(ge=1, le=400)] | None = None
    protection: Protection = "standard"
    rooms: Annotated[list[Room], Field(max_length=60)] = []
    wire: Wire = ""
    material: Material = "copper"
    feeder: int | None = None
    spare: bool = False
    notes: text(500) = ""


class Breaker(Model):
    space: Annotated[int, Field(ge=1, le=84)]
    kind: BreakerKind = "1-pole"
    circuits: list[Circuit]

    @model_validator(mode="after")
    def circuit_count(self):
        need = len(PARTS[self.kind])
        if len(self.circuits) != need:
            raise ValueError(f"a {self.kind} breaker needs {need} circuit entries")
        return self


class Feeder(Model):
    number: Annotated[int, Field(ge=1, le=99)]
    name: text(80) = ""
    cable: text(40) = ""
    wire: Wire = ""
    material: Material = "copper"
    origin: text(60) = ""
    destination: text(60) = ""
    length_ft: Annotated[float, Field(ge=0, le=5000)] | None = None
    notes: text(500) = ""


class InsertSize(Model):
    """Door insert size in inches; the maximum still fits on a letter page."""

    width: Annotated[float, Field(ge=3.5, le=7.5)] = 5.5
    height: Annotated[float, Field(ge=5, le=10)] = 8.5


class Panel(Model):
    schema_version: Literal[2] = 2
    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,59}$")]
    revision: Annotated[int, Field(ge=0)] = 0
    updated_at: str = ""
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]
    location: text(80) = ""
    maker: text(80) = ""
    notes: text(1000) = ""
    main_amps: Annotated[int, Field(ge=30, le=1200)] = 200
    spaces: Annotated[int, Field(ge=2, le=84, multiple_of=2)] = 30
    max_circuits: Annotated[int, Field(ge=2, le=168)] = 40
    breakers: list[Breaker] = []
    feeders: list[Feeder] = []
    rooms: Annotated[list[Room], Field(max_length=300)] = []
    insert: InsertSize = InsertSize()

    @model_validator(mode="before")
    @classmethod
    def upgrade(cls, data):
        """Version 1 had one free-text zone per circuit; it becomes a location tag."""
        if not isinstance(data, dict) or data.get("schema_version", 2) != 1:
            return data
        data = deepcopy(data)
        data["schema_version"] = 2
        for breaker in data.get("breakers", []):
            for circuit in breaker.get("circuits", []):
                names = circuit.pop("zone", "").replace(":", " ").split(";")
                circuit["rooms"] = [{"name": n.strip()} for n in names if n.strip()]
        return data

    @model_validator(mode="after")
    def tidy_rooms(self):
        """Keeps one spelling per location and lists every location a circuit uses."""
        known: dict[tuple[str, str], Room] = {}
        floors: dict[str, str] = {}

        def add(room: Room) -> Room:
            floor = floors.setdefault(room.floor.casefold(), room.floor)
            return known.setdefault(room.key, Room(name=room.name, floor=floor))

        def match(room: Room) -> Room:
            # A bare "Kitchen" means the listed kitchen when there is only one.
            if not room.floor and room.key not in known:
                same = [r for r in known.values() if r.key[0] == room.key[0]]
                if len(same) == 1:
                    return same[0]
            return add(room)

        for room in self.rooms:
            add(room)
        for breaker in self.breakers:
            for circuit in breaker.circuits:
                found = {r.key: r for r in map(match, circuit.rooms)}
                circuit.rooms = sorted(found.values(), key=lambda r: r.order)
        self.rooms = sorted(known.values(), key=lambda r: r.order)
        return self
