import json

from conftest import ID, breaker

from app.storage import KEEP_BACKUPS

URL = f"/api/panels/{ID}"


def load(client, url=URL):
    return client.get(url).json()["panel"]


def add(client, *breakers):
    p = load(client)
    p["breakers"] += [b.model_dump() for b in breakers]
    return client.put(URL, json=p)


def test_first_start_has_the_blank_woodcliff_panel(client):
    body = client.get(URL).json()
    assert [f["number"] for f in body["panel"]["feeders"]] == list(range(1, 15))
    assert body["panel"]["breakers"] == []
    assert body["summary"]["spaces_open"] == 30
    assert client.get("/healthz").json() == {"status": "ok"}


def test_edit_is_saved_and_counted(client):
    r = add(client, breaker(4, "2-pole"), breaker(1))
    assert r.status_code == 200
    assert r.json()["summary"]["spaces_used"] == 3
    assert [b["space"] for b in load(client)["breakers"]] == [1, 4]
    on_disk = json.loads((client.data / "panels" / f"{ID}.json").read_text("utf-8"))
    assert on_disk == load(client)


def test_impossible_edit_changes_nothing(client):
    before = load(client)
    r = add(client, breaker(1), breaker(1))
    assert r.status_code == 422
    assert "Space 1 is already used" in r.json()["errors"][0]
    assert load(client) == before


def test_stale_edit_is_refused(client):
    old = load(client)
    add(client, breaker(1))
    r = client.put(URL, json=old)
    assert r.status_code == 409
    assert len(load(client)["breakers"]) == 1


def test_bad_field_gives_a_readable_error(client):
    p = load(client)
    p["name"] = " "
    r = client.put(URL, json=p)
    assert r.status_code == 422
    assert r.json()["errors"][0].startswith("name:")


def test_backups_are_kept_and_trimmed(client):
    for n in range(KEEP_BACKUPS + 3):
        p = load(client)
        p["notes"] = str(n)
        assert client.put(URL, json=p).status_code == 200
    files = sorted((client.data / "backups" / ID).glob("*.json"))
    assert len(files) == KEEP_BACKUPS
    assert json.loads(files[-1].read_text())["notes"] == str(KEEP_BACKUPS + 1)


def test_create_copy_and_delete_panels(client):
    add(client, breaker(1))
    r = client.post("/api/panels", json={"name": "Garage", "spaces": 12, "max_circuits": 24,
                                         "feeder_lines": 3})  # fmt: skip
    assert r.status_code == 201
    assert r.json()["panel"]["id"] == "garage"
    assert len(r.json()["panel"]["feeders"]) == 3
    copy = client.post("/api/panels", json={"name": "Garage", "copy_from": ID}).json()["panel"]
    assert copy["id"] == "garage-2"
    assert len(copy["breakers"]) == 1
    assert [p["name"] for p in client.get("/api/panels").json()] == [
        "Garage", "Garage", "Woodcliff main panel",
    ]  # fmt: skip
    assert client.delete("/api/panels/garage").status_code == 204
    assert client.get("/api/panels/garage").status_code == 404
    assert len(list((client.data / "trash").glob("garage-*.json"))) == 1


def test_bad_new_panels(client):
    for body in ({"name": ""}, {"name": "x", "spaces": 31}, {"name": "x", "max_circuits": 10}):
        assert client.post("/api/panels", json=body).status_code == 422
    assert client.post("/api/panels", json={"name": "x", "copy_from": "none"}).status_code == 404


def test_export_then_import(client):
    add(client, breaker(1, load="Den", feeder=2))
    for kind in ("json", "csv", "xlsx"):
        r = client.get(f"{URL}/export.{kind}")
        assert r.status_code == 200
        p = load(client)
        saved, p["breakers"] = p["breakers"], []
        client.put(URL, json=p)
        r = client.post(f"{URL}/import", data={"revision": p["revision"] + 1},
                        files={"file": (f"p.{kind}", r.content)})  # fmt: skip
        assert r.status_code == 200, r.text
        assert r.json()["panel"]["breakers"] == saved
    assert client.get(f"{URL}/export.pdf").status_code == 404


def test_import_respects_rules_and_revision(client):
    file = {"file": ("p.csv", b"Space,Breaker\n29,2-pole")}
    assert client.post(f"{URL}/import", data={"revision": 1}, files=file).status_code == 422
    file = {"file": ("p.csv", b"Space\n2")}
    assert client.post(f"{URL}/import", data={"revision": 0}, files=file).status_code == 409


def test_other_websites_cannot_edit(client):
    evil = {"origin": "http://evil.example"}
    assert client.delete(URL, headers=evil).status_code == 403
    assert client.get(URL).status_code == 200
    own = {"origin": "http://testserver"}
    assert client.post("/api/panels", json={"name": "ok"}, headers=own).status_code == 201


def test_ids_cannot_leave_the_data_folder(client):
    for bad in ("..%2f..%2fetc", "UPPER", ".hidden"):
        assert client.get(f"/api/panels/{bad}").status_code == 404
