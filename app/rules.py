"""Space and circuit arithmetic. Every count the app shows is computed here.

A panel sold as "30/40" has 30 physical spaces and allows 40 circuit positions.

| kind    | spaces     | positions | circuits                            |
|---------|------------|-----------|-------------------------------------|
| 1-pole  | n          | 1         | one 120 V                           |
| 2-pole  | n and n+2  | 2         | one 240 V                           |
| tandem  | n          | 2         | two 120 V                           |
| quad    | n and n+2  | 4         | two 240 V (a "2-pole tandem")       |
| triplex | n and n+2  | 4         | one 240 V between two 120 V         |
"""

from .models import Breaker, Circuit, Panel

# What people call each kind, where that differs from the stored value.
KIND_NAMES = {"quad": "2-pole tandem"}

# Largest breaker normally used with each wire size: the 60 C ampacity column,
# rounded up to the next standard breaker, and the 15/20/30 A small-wire limits.
MAX_BREAKER = {
    "copper": {
        "14": 15, "12": 20, "10": 30, "8": 40, "6": 60, "4": 70, "3": 90, "2": 100,
        "1": 110, "1/0": 125, "2/0": 150, "3/0": 175, "4/0": 200,
    },
    "aluminum": {
        "14": 0, "12": 15, "10": 25, "8": 35, "6": 40, "4": 60, "3": 70, "2": 80,
        "1": 90, "1/0": 100, "2/0": 125, "3/0": 150, "4/0": 150,
    },
}  # fmt: skip


def spaces_of(breaker: Breaker) -> list[int]:
    if breaker.kind in ("2-pole", "quad", "triplex"):
        return [breaker.space, breaker.space + 2]
    return [breaker.space]


def positions_of(breaker: Breaker) -> int:
    return len(spaces_of(breaker)) * (1 if breaker.kind in ("1-pole", "2-pole") else 2)


def kind_name(breaker: Breaker) -> str:
    return KIND_NAMES.get(breaker.kind, breaker.kind)


def label(breaker: Breaker, index: int = 0) -> str:
    """Circuit number. A and B are the upper and lower handle in one space."""
    n = breaker.space
    return {
        "1-pole": [f"{n}"],
        "2-pole": [f"{n}/{n + 2}"],
        "tandem": [f"{n}A", f"{n}B"],
        "quad": [f"{n}A/{n + 2}B", f"{n}B/{n + 2}A"],
        "triplex": [f"{n}A", f"{n}B/{n + 2}A", f"{n + 2}B"],
    }[breaker.kind][index]


def errors(panel: Panel) -> list[str]:
    """Problems that make the panel physically impossible. These block a save."""
    found = []
    if panel.max_circuits < panel.spaces:
        found.append(
            f"The circuit limit ({panel.max_circuits}) can't be lower than the "
            f"number of spaces ({panel.spaces})."
        )

    taken: dict[int, Breaker] = {}
    for breaker in sorted(panel.breakers, key=lambda b: b.space):
        for space in spaces_of(breaker):
            if space > panel.spaces:
                also = f" also needs space {space}" if space != breaker.space else " is installed"
                found.append(
                    f"The {kind_name(breaker)} breaker at space {breaker.space}{also}, "
                    f"but this panel ends at {panel.spaces}."
                )
            elif space in taken:
                found.append(
                    f"Space {space} is already used by the {kind_name(taken[space])} "
                    f"breaker at space {taken[space].space}."
                )
            else:
                taken[space] = breaker

    used = sum(positions_of(b) for b in panel.breakers)
    if used > panel.max_circuits:
        found.append(
            f"That needs {used} circuit positions, but this panel allows "
            f"{panel.max_circuits}."
        )

    numbers = [f.number for f in panel.feeders]
    for number in sorted({n for n in numbers if numbers.count(n) > 1}):
        found.append(f"Feeder line {number} is listed twice.")
    for breaker in panel.breakers:
        for i, circuit in enumerate(breaker.circuits):
            if circuit.feeder is not None and circuit.feeder not in numbers:
                found.append(
                    f"Circuit {label(breaker, i)} is linked to feeder line "
                    f"{circuit.feeder}, which doesn't exist."
                )
    return found


def _wire(size: str, material: str) -> str:
    return f"{size} AWG {material}"


def _circuit_warnings(panel: Panel, circuit: Circuit, name: str) -> list[str]:
    found = []
    if not circuit.spare:
        if not circuit.load:
            found.append(f"Circuit {name} has no load description.")
        if circuit.amps is None:
            found.append(f"Circuit {name} has no breaker size.")
    if circuit.wire and circuit.amps:
        limit = MAX_BREAKER[circuit.material][circuit.wire]
        if circuit.amps > limit:
            size = _wire(circuit.wire, circuit.material)
            usual = f"normally goes with {limit} A or less" if limit else "is not used"
            found.append(
                f"Circuit {name} has a {circuit.amps} A breaker on {size}, which {usual}."
            )
    feeder = next((f for f in panel.feeders if f.number == circuit.feeder), None)
    if feeder and circuit.wire and feeder.wire:
        ours, theirs = (
            _wire(circuit.wire, circuit.material),
            _wire(feeder.wire, feeder.material),
        )
        if ours != theirs:
            found.append(
                f"Circuit {name} lists {ours}, but feeder line {feeder.number} "
                f"lists {theirs}."
            )
    return found


def warnings(panel: Panel) -> list[dict]:
    """Things worth checking. These never block a save."""
    found = []
    linked = set()
    for breaker in sorted(panel.breakers, key=lambda b: b.space):
        for i, circuit in enumerate(breaker.circuits):
            linked.add(circuit.feeder)
            for message in _circuit_warnings(panel, circuit, label(breaker, i)):
                found.append({"space": breaker.space, "feeder": None, "message": message})

    # A quad or triplex is a tandem in each of its two spaces.
    tandems = sum(positions_of(b) - len(spaces_of(b)) for b in panel.breakers)
    allowed = panel.max_circuits - panel.spaces
    if tandems > max(allowed, 0):
        found.append({
            "space": None,
            "feeder": None,
            "message": f"Spaces filled by tandem breakers: {tandems}. A "
            f"{panel.spaces}/{panel.max_circuits} panel is normally built for {allowed}. "
            "Check the label inside the door.",
        })  # fmt: skip

    for f in sorted(panel.feeders, key=lambda f: f.number):
        described = any([f.name, f.cable, f.wire, f.origin, f.destination, f.length_ft])
        if described and f.number not in linked:
            found.append({
                "space": None,
                "feeder": f.number,
                "message": f"Feeder line {f.number} isn't linked to a circuit.",
            })  # fmt: skip
    return found


def summary(panel: Panel) -> dict:
    active = [c for b in panel.breakers for c in b.circuits if not c.spare]
    used = sum(len(spaces_of(b)) for b in panel.breakers)
    positions = sum(positions_of(b) for b in panel.breakers)
    kinds = [b.kind for b in panel.breakers]

    circuits_by_feeder: dict[int, list[dict]] = {f.number: [] for f in panel.feeders}
    circuits_by_room: dict[tuple, list[dict]] = {r.key: [] for r in panel.rooms}
    untagged = []
    for breaker in sorted(panel.breakers, key=lambda b: b.space):
        for i, circuit in enumerate(breaker.circuits):
            entry = {
                "space": breaker.space,
                "label": label(breaker, i),
                "load": circuit.load,
                "amps": circuit.amps,
            }
            if circuit.feeder in circuits_by_feeder:
                circuits_by_feeder[circuit.feeder].append(entry)
            for room in circuit.rooms:
                circuits_by_room[room.key].append(entry)
            if not circuit.rooms and not circuit.spare:
                untagged.append(entry)

    return {
        "active_circuits": len(active),
        "spare_circuits": sum(c.spare for b in panel.breakers for c in b.circuits),
        "one_pole": kinds.count("1-pole"),
        "two_pole": kinds.count("2-pole"),
        "tandem": kinds.count("tandem"),
        "quad": kinds.count("quad"),
        "triplex": kinds.count("triplex"),
        "spaces_total": panel.spaces,
        "spaces_used": used,
        "spaces_open": panel.spaces - used,
        "positions_max": panel.max_circuits,
        "positions_used": positions,
        "positions_open": panel.max_circuits - positions,
        "protected": sum(c.protection != "standard" for c in active),
        "afci": sum(c.protection == "afci" for c in active),
        "gfci": sum(c.protection == "gfci" for c in active),
        "dual": sum(c.protection == "dual" for c in active),
        "circuits_by_feeder": circuits_by_feeder,
        "locations": [
            {"name": r.name, "floor": r.floor, "circuits": circuits_by_room[r.key]}
            for r in panel.rooms
        ],
        "untagged": untagged,
        "warnings": warnings(panel),
    }
