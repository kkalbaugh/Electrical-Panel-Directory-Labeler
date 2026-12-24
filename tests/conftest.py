import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Breaker, Circuit, Panel
from app.storage import blank_feeders

ID = "woodcliff-main-panel"


def breaker(space, kind="1-pole", *circuits, **fields):
    """breaker(5, load="Den") or breaker(5, "tandem", {...}, {...})"""
    if not circuits:
        circuits = [fields] * (2 if kind == "tandem" else 1)
    filled = [Circuit(**{"load": "Load", "amps": 20, **c}) for c in circuits]
    return Breaker(space=space, kind=kind, circuits=filled)


def panel(*breakers, **fields):
    base = {"id": ID, "name": "Test", "feeders": blank_feeders(14)}
    return Panel(**{**base, **fields}, breakers=list(breakers))


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        c.data = tmp_path
        yield c
