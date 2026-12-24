"""Shape of a panel file. Limits that span several breakers live in rules.py."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

BreakerKind = Literal["1-pole", "2-pole", "tandem"]
Protection = Literal["standard", "afci", "gfci", "dual"]
Material = Literal["copper", "aluminum"]
Wire = Literal[
    "", "14", "12", "10", "8", "6", "4", "3", "2", "1", "1/0", "2/0", "3/0", "4/0"
]


def text(limit: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, max_length=limit)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Circuit(Model):
    load: text(80) = ""
    amps: Annotated[int, Field(ge=1, le=400)] | None = None
    protection: Protection = "standard"
    zone: text(40) = ""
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
        need = 2 if self.kind == "tandem" else 1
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
    schema_version: Literal[1] = 1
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
    insert: InsertSize = InsertSize()
