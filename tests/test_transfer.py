import io

import pytest
from conftest import breaker, panel
from openpyxl import Workbook, load_workbook

from app import transfer
from app.models import Panel, Room
from app.storage import dump


def full_panel():
    p = panel(
        breaker(1, load="Kitchen, north", protection="dual",
                rooms=[{"name": "Kitchen", "floor": "First floor"}, {"name": "Patio", "floor": "Outside"}], wire="12",
                feeder=1, notes='Says "do not reset"\nsecond line'),
        breaker(2, "2-pole", load="Range", amps=50, wire="1/0", material="aluminum"),
        breaker(3, "tandem", {"load": "Den"}, {"load": "", "amps": None, "spare": True}),
        breaker(6, "quad", {"load": "Range", "amps": 50}, {"load": "Dryer", "amps": 30}),
        breaker(9, "triplex", {"load": "Hall"}, {"load": "Well", "amps": 30}, {"spare": True}),
        breaker(5, load="=1+1", rooms=[{"name": "+attic"}], notes="-dash"),
    )  # fmt: skip
    p.feeders[0].name = "Kitchen run"
    p.feeders[0].length_ft = 42.5
    p.feeders[0].origin = "Main"
    p.feeders[0].wire = "12"
    p.rooms.append(Room(name="Unused room", floor="Attic"))
    return Panel.model_validate(p.model_dump())


def export(p, kind):
    return {"json": lambda x: dump(x).encode(), "csv": transfer.to_csv, "xlsx": transfer.to_xlsx}[
        kind
    ](p)


@pytest.mark.parametrize("kind", ["json", "xlsx"])
def test_round_trip_keeps_everything(kind):
    p = full_panel()
    assert transfer.read_file(f"x.{kind}", export(p, kind), panel(name=p.name)) == p


def test_csv_round_trip_replaces_circuits_and_keeps_feeders():
    p = full_panel()
    target = panel()
    target.feeders[4].name = "Keep me"
    loaded = transfer.read_file("x.csv", transfer.to_csv(p), target)
    assert loaded.breakers == p.breakers
    assert loaded.feeders[4].name == "Keep me"


def test_typed_text_is_never_exported_as_a_formula():
    p = full_panel()
    assert b"'=1+1" in transfer.to_csv(p)
    sheet = load_workbook(io.BytesIO(transfer.to_xlsx(p)))["Panel Directory"]
    assert all(cell.data_type != "f" for row in sheet for cell in row)


def test_json_import_keeps_the_target_panels_identity():
    target = panel(id="other", revision=7)
    loaded = transfer.read_file("x.json", dump(full_panel()).encode(), target)
    assert (loaded.id, loaded.revision) == ("other", 7)


def test_locations_in_a_spreadsheet():
    target = panel(rooms=[{"name": "Kitchen", "floor": "First floor"}])
    text = "Space,Locations\n1,kitchen; Outside: Patio ;Outside:Shed\n"
    loaded = transfer.read_file("x.csv", text.encode(), target)
    expected = ["First floor: Kitchen", "Outside: Patio", "Outside: Shed"]
    assert transfer.room_text(loaded.breakers[0].circuits[0].rooms) == "; ".join(expected)
    assert transfer.room_text(loaded.rooms) == "; ".join(expected)


def test_old_exports_with_a_zone_column_still_import():
    loaded = transfer.read_file("x.csv", b"Space,Zone\n1,Garage", panel())
    assert loaded.breakers[0].circuits[0].rooms == [Room(name="Garage")]


def test_minimal_hand_made_csv():
    text = "space,load,amps\r\n1,Den,15\r\n2,Bath,20\r\n,,\r\n"
    loaded = transfer.read_file("x.csv", text.encode(), panel())
    assert [(b.space, b.circuits[0].load, b.circuits[0].amps) for b in loaded.breakers] == [
        (1, "Den", 15), (2, "Bath", 20),
    ]  # fmt: skip


def test_quad_typed_by_hand():
    text = "Space,Breaker,Half,Load\n1,2-Pole Tandem,INNER,Dryer\n2,quad,outer,Range"
    first, second = transfer.read_file("x.csv", text.encode(), panel()).breakers
    assert (first.kind, second.kind) == ("quad", "quad")
    assert [(c.load, c.spare) for c in first.circuits] == [("", True), ("Dryer", False)]
    assert [(c.load, c.spare) for c in second.circuits] == [("Range", False), ("", True)]


def test_numbers_typed_in_excel():
    book = Workbook()
    book.active.title = "Panel Directory"
    book.active.append(["Space", "Load", "Amps", "Wire"])
    book.active.append([1, 905, 20.0, 12])
    out = io.BytesIO()
    book.save(out)
    circuit = transfer.read_file("x.xlsx", out.getvalue(), panel()).breakers[0].circuits[0]
    assert (circuit.load, circuit.amps, circuit.wire) == ("905", 20, "12")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Space,Lod\n1,x", "Lod"),
        ("Load\nx", '"Space" column'),
        ("Space,Amps\n1,abc", "row 2"),
        ("Space,Breaker\n1,triple", "triple"),
        ("Space,Breaker\n1,tandem", "A or B"),
        ("Space,Breaker,Half\n1,2-pole tandem,A", "a 2-pole tandem breaker needs Outer or Inner"),
        ("Space,Breaker,Half\n1,quad,inner\n1,quad,Inner", "Space 1 Inner is listed twice"),
        ("Space,Load\n1,a\n1,b", "listed twice"),
        ("Space,Load\n,a", "Space is empty"),
        ("", '"Space" column'),
    ],
)
def test_bad_csv_says_what_is_wrong(text, expected):
    with pytest.raises(transfer.ImportProblem, match=expected):
        transfer.read_file("x.csv", text.encode(), panel())


@pytest.mark.parametrize("name, content", [("x.xlsx", b"nope"), ("x.pdf", b"")])
def test_unreadable_files(name, content):
    with pytest.raises(transfer.ImportProblem):
        transfer.read_file(name, content, panel())
