import json

from conftest import ID, breaker, panel

from app import rules
from app.models import Panel

KITCHEN = {"name": "Kitchen", "floor": "First floor"}


def names(rooms):
    return [(r.floor, r.name) for r in rooms]


def test_one_breaker_can_feed_several_rooms_on_several_floors():
    p = panel(
        breaker(1, "2-pole", rooms=[{"name": "Shed", "floor": "Outside"}, KITCHEN]),
        breaker(2, rooms=[KITCHEN]),
        breaker(4),
        breaker(6, spare=True),
    )
    s = rules.summary(p)
    fed = {(r["floor"], r["name"]): [c["label"] for c in r["circuits"]] for r in s["locations"]}
    assert fed == {("First floor", "Kitchen"): ["1/3", "2"], ("Outside", "Shed"): ["1/3"]}
    assert [c["label"] for c in s["untagged"]] == ["4"]


def test_tandem_halves_have_their_own_locations():
    p = panel(breaker(1, "tandem", {"rooms": [KITCHEN]}, {"rooms": [{"name": "Hall"}]}))
    labels = [[c["label"] for c in r["circuits"]] for r in rules.summary(p)["locations"]]
    assert labels == [["1A"], ["1B"]]


def test_same_room_name_on_two_floors_stays_separate():
    rooms = [{"name": "Bath", "floor": "Second floor"}, {"name": "Bath", "floor": "Basement"}]
    p = panel(breaker(1, rooms=rooms))
    assert names(p.rooms) == [("Basement", "Bath"), ("Second floor", "Bath")]
    # With two to choose from, a bare name can't be matched to either.
    assert len(panel(breaker(1, rooms=[{"name": "Bath"}]), rooms=rooms).rooms) == 3


def test_spelling_and_repeats_are_tidied():
    p = panel(breaker(1, rooms=[{"name": " kitchen ", "floor": "first FLOOR"}, KITCHEN]),
              rooms=[KITCHEN, KITCHEN])  # fmt: skip
    assert names(p.rooms) == [("First floor", "Kitchen")]
    assert names(p.breakers[0].circuits[0].rooms) == [("First floor", "Kitchen")]


def test_floors_sort_from_the_bottom_up_with_unset_last():
    floors = ["", "Loft", "Outside", "Attic", "First floor", "Basement"]
    p = panel(rooms=[{"name": "x", "floor": f} for f in floors])
    assert [r.floor for r in p.rooms] == [
        "Basement", "First floor", "Attic", "Outside", "Loft", "",
    ]  # fmt: skip


def version_1(zone):
    old = panel(breaker(1, "2-pole", load="Garage Heater")).model_dump()
    old["schema_version"] = 1
    del old["rooms"]
    for circuit in old["breakers"][0]["circuits"]:
        del circuit["rooms"]
        circuit["zone"] = zone
    return old


def test_old_files_keep_their_zone_as_a_location():
    for zone, expected in [("Garage", ["Garage"]), ("", []), ("A: b; c", ["A  b", "c"])]:
        p = Panel.model_validate_json(json.dumps(version_1(zone)))
        assert [r.name for r in p.rooms] == expected
        assert [r.name for r in p.breakers[0].circuits[0].rooms] == expected
        assert p.breakers[0].circuits[0].load == "Garage Heater"


def test_old_file_on_the_server_opens_and_saves(client):
    path = client.data / "panels" / f"{ID}.json"
    path.write_text(json.dumps(version_1("Garage")), "utf-8")
    body = client.get(f"/api/panels/{ID}").json()
    assert body["summary"]["locations"][0]["circuits"][0]["load"] == "Garage Heater"
    saved = client.put(f"/api/panels/{ID}", json=body["panel"])
    assert saved.status_code == 200
    assert json.loads(path.read_text("utf-8"))["schema_version"] == 2


def test_separators_are_refused_in_names(client):
    p = client.get(f"/api/panels/{ID}").json()["panel"]
    p["rooms"] = [{"name": "a;b"}]
    assert client.put(f"/api/panels/{ID}", json=p).status_code == 422
