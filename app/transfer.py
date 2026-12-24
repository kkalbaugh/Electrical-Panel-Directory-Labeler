"""CSV and Excel import/export. JSON needs no conversion: it is the panel file."""

import csv
import io

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import PARTS, Breaker, Circuit, Feeder, Panel, Room
from .rules import kind_name

CIRCUIT_COLUMNS = [
    "Space", "Half", "Breaker", "Load", "Amps", "Protection", "Locations", "Wire",
    "Material", "Feeder", "Spare", "Notes",
]  # fmt: skip
FEEDER_COLUMNS = [
    "Line", "Name", "Cable", "Wire", "Material", "From", "To", "Length (ft)", "Notes",
]  # fmt: skip
ROOM_COLUMNS = ["Location", "Floor"]
OLD_NAMES = {"zone": "Locations"}  # columns in files exported by earlier versions
PROTECTION = {"standard": "Standard", "afci": "AFCI", "gfci": "GFCI", "dual": "AFCI+GFCI"}
FORMULA_START = ("=", "+", "-", "@")


class ImportProblem(ValueError):
    pass


def room_text(rooms: list[Room]) -> str:
    return "; ".join(f"{r.floor}: {r.name}" if r.floor else r.name for r in rooms)


def _room_list(value: str) -> list[Room]:
    found = []
    for part in value.split(";"):
        floor, _, name = part.rpartition(":")
        if name.strip():
            found.append(Room(name=name, floor=floor))
    return found


def circuit_rows(panel: Panel) -> list[list]:
    rows = []
    for b in panel.breakers:
        for i, c in enumerate(b.circuits):
            rows.append([
                b.space, PARTS[b.kind][i], kind_name(b), c.load, c.amps,
                PROTECTION[c.protection], room_text(c.rooms), f"{c.wire} AWG" if c.wire else "",
                c.material, c.feeder, "Yes" if c.spare else "", c.notes,
            ])  # fmt: skip
    return rows


def feeder_rows(panel: Panel) -> list[list]:
    return [
        [f.number, f.name, f.cable, f"{f.wire} AWG" if f.wire else "", f.material,
         f.origin, f.destination, f.length_ft, f.notes]
        for f in panel.feeders
    ]  # fmt: skip


def to_csv(panel: Panel) -> bytes:
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(CIRCUIT_COLUMNS)
    for row in circuit_rows(panel):
        # A leading ' stops spreadsheets from running typed text as a formula.
        writer.writerow(
            [f"'{v}" if isinstance(v, str) and v.startswith(FORMULA_START) else v for v in row]
        )
    return out.getvalue().encode("utf-8-sig")


def to_xlsx(panel: Panel) -> bytes:
    book = Workbook()
    sheets = [
        ("Panel Directory", CIRCUIT_COLUMNS, circuit_rows(panel)),
        ("Feeder Lines", FEEDER_COLUMNS, feeder_rows(panel)),
        ("Locations", ROOM_COLUMNS, [[r.name, r.floor] for r in panel.rooms]),
    ]
    book.remove(book.active)
    for title, columns, rows in sheets:
        sheet = book.create_sheet(title)
        sheet.append(columns)
        for row in rows:
            sheet.append(row)
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1E2423")
        for i, name in enumerate(columns, 1):
            wide = name in ("Load", "Notes", "Name", "From", "To", "Locations", "Location", "Floor")
            sheet.column_dimensions[get_column_letter(i)].width = 30 if wide else 13
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    value = str(value).strip()
    if value.startswith("'") and value[1:].startswith(FORMULA_START):
        value = value[1:]
    return value


def _records(rows, columns: list[str], where: str) -> list[dict]:
    rows = iter(rows)
    known = {c.lower(): c for c in columns}
    known |= {old: new for old, new in OLD_NAMES.items() if new in columns}
    header = [_text(v) for v in next(rows, [])]
    unknown = [h for h in header if h and h.lower() not in known]
    if unknown:
        raise ImportProblem(
            f"{where} has columns this app doesn't know: {', '.join(unknown)}. "
            f"It reads: {', '.join(columns)}."
        )
    if columns[0].lower() not in [h.lower() for h in header]:
        raise ImportProblem(f'{where} needs a "{columns[0]}" column in its first row.')
    names = [known.get(h.lower()) for h in header]
    found = []
    for line, row in enumerate(rows, 2):
        record = {n: _text(v) for n, v in zip(names, row) if n}
        if any(record.values()):
            found.append({"line": line, "where": where, **record})
    return found


def _number(record: dict, column: str, kind=int):
    raw = record.get(column, "")
    if not raw:
        return None
    try:
        return kind(raw)
    except ValueError:
        raise ImportProblem(
            f'{record["where"]} row {record["line"]}: {column} is "{raw}", not a number.'
        ) from None


def _choice(record: dict, column: str, options: dict[str, str], default: str) -> str:
    raw = record.get(column, "")
    if not raw:
        return default
    key = raw.lower().replace(" ", "")
    if key not in options:
        raise ImportProblem(
            f'{record["where"]} row {record["line"]}: {column} "{raw}" isn\'t one of '
            f"{', '.join(dict.fromkeys(options.values()))}."
        )
    return options[key]


KINDS = {
    "1-pole": "1-pole", "1pole": "1-pole", "single": "1-pole", "2-pole": "2-pole",
    "2pole": "2-pole", "double": "2-pole", "tandem": "tandem",
    "2-poletandem": "quad", "2poletandem": "quad", "quad": "quad", "triplex": "triplex",
}  # fmt: skip
PROTECTIONS = {
    "standard": "standard", "none": "standard", "afci": "afci", "gfci": "gfci",
    "dual": "dual", "afci+gfci": "dual", "afci/gfci": "dual",
}  # fmt: skip
MATERIALS = {
    "copper": "copper", "cu": "copper", "aluminum": "aluminum", "al": "aluminum",
}  # fmt: skip
YES_NO = {"yes": "yes", "y": "yes", "true": "yes", "no": "no", "n": "no", "false": "no"}


def _wire(record: dict) -> str:
    return record.get("Wire", "").upper().replace("AWG", "").replace("#", "").strip()


def _breakers(records: list[dict]) -> list[Breaker]:
    grouped: dict[int, list[dict]] = {}
    for r in records:
        space = _number(r, "Space")
        if space is None:
            raise ImportProblem(f"{r['where']} row {r['line']}: Space is empty.")
        grouped.setdefault(space, []).append(r)

    breakers = []
    for space, group in grouped.items():
        kinds = {_choice(r, "Breaker", KINDS, "1-pole") for r in group}
        if len(kinds) > 1:
            raise ImportProblem(f"Space {space} is listed with more than one breaker type.")
        kind = kinds.pop()
        parts = PARTS[kind]
        slots: list[Circuit | None] = [None] * len(parts)
        for r in group:
            part = r.get("Half", "").capitalize() if len(parts) > 1 else ""
            if part not in parts:
                raise ImportProblem(
                    f"{r['where']} row {r['line']}: a {r['Breaker'].lower()} breaker needs "
                    f"{' or '.join(parts)} in Half."
                )
            index = parts.index(part)
            if slots[index]:
                raise ImportProblem(f"Space {space} {part}".rstrip() + " is listed twice.")
            slots[index] = Circuit(
                load=r.get("Load", ""),
                amps=_number(r, "Amps"),
                protection=_choice(r, "Protection", PROTECTIONS, "standard"),
                rooms=_room_list(r.get("Locations", "")),
                wire=_wire(r),
                material=_choice(r, "Material", MATERIALS, "copper"),
                feeder=_number(r, "Feeder"),
                spare=_choice(r, "Spare", YES_NO, "no") == "yes",
                notes=r.get("Notes", ""),
            )
        # A tandem listed without all its parts: the missing ones are spares.
        circuits = [c or Circuit(spare=True) for c in slots]
        breakers.append(Breaker(space=space, kind=kind, circuits=circuits))
    return breakers


def _feeders(records: list[dict]) -> list[Feeder]:
    found = []
    for r in records:
        number = _number(r, "Line")
        if number is None:
            raise ImportProblem(f"{r['where']} row {r['line']}: Line is empty.")
        found.append(
            Feeder(
                number=number,
                name=r.get("Name", ""),
                cable=r.get("Cable", ""),
                wire=_wire(r),
                material=_choice(r, "Material", MATERIALS, "copper"),
                origin=r.get("From", ""),
                destination=r.get("To", ""),
                length_ft=_number(r, "Length (ft)", float),
                notes=r.get("Notes", ""),
            )
        )
    return found


def _rooms(records: list[dict]) -> list[Room]:
    for r in records:
        if not r.get("Location"):
            raise ImportProblem(f"{r['where']} row {r['line']}: Location is empty.")
    return [Room(name=r["Location"], floor=r.get("Floor", "")) for r in records]


def _updated(panel: Panel, **parts) -> Panel:
    # Validating again adds any new location to the panel's list.
    changed = {name: [item.model_dump() for item in items] for name, items in parts.items()}
    return Panel.model_validate({**panel.model_dump(), **changed})


def read_file(filename: str, content: bytes, panel: Panel) -> Panel:
    """Returns `panel` with its contents replaced by the file's."""
    suffix = filename.lower().rsplit(".", 1)[-1]
    if suffix == "json":
        loaded = Panel.model_validate_json(content)
        return loaded.model_copy(
            update={"id": panel.id, "revision": panel.revision, "updated_at": panel.updated_at}
        )
    if suffix == "csv":
        try:
            decoded = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            decoded = content.decode("cp1252", errors="replace")
        rows = csv.reader(io.StringIO(decoded, newline=""))
        breakers = _breakers(_records(rows, CIRCUIT_COLUMNS, "The CSV"))
        return _updated(panel, breakers=breakers)
    if suffix == "xlsx":
        try:
            book = load_workbook(io.BytesIO(content), data_only=True)
        except Exception:
            raise ImportProblem("That file isn't a readable Excel workbook.") from None
        if "Panel Directory" not in book.sheetnames:
            raise ImportProblem('The workbook needs a sheet named "Panel Directory".')
        rows = book["Panel Directory"].iter_rows(values_only=True)
        update = {"breakers": _breakers(_records(rows, CIRCUIT_COLUMNS, "Panel Directory"))}
        if "Feeder Lines" in book.sheetnames:
            rows = book["Feeder Lines"].iter_rows(values_only=True)
            update["feeders"] = _feeders(_records(rows, FEEDER_COLUMNS, "Feeder Lines"))
        if "Locations" in book.sheetnames:
            rows = book["Locations"].iter_rows(values_only=True)
            update["rooms"] = _rooms(_records(rows, ROOM_COLUMNS, "Locations"))
        return _updated(panel, **update)
    raise ImportProblem("Choose a .json, .csv or .xlsx file.")
