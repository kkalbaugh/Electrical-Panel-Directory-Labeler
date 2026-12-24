import pytest
from conftest import breaker, panel

from app import rules


def messages(p):
    return [w["message"] for w in rules.warnings(p)]


def test_blank_panel_has_everything_open_and_nothing_to_check():
    s = rules.summary(panel())
    assert (s["spaces_open"], s["positions_open"], s["active_circuits"]) == (30, 40, 0)
    assert s["warnings"] == []


@pytest.mark.parametrize(
    "kind, spaces, positions, circuits",
    [
        ("1-pole", 1, 1, 1), ("2-pole", 2, 2, 1), ("tandem", 1, 2, 2), ("quad", 2, 4, 2),
        ("triplex", 2, 4, 3),
    ],  # fmt: skip
)
def test_what_each_breaker_type_uses(kind, spaces, positions, circuits):
    s = rules.summary(panel(breaker(1, kind)))
    assert s["spaces_used"] == spaces
    assert s["positions_used"] == positions
    assert s["active_circuits"] == circuits


def test_mixed_panel():
    p = panel(breaker(1), breaker(2, "2-pole"), breaker(3, "tandem"), breaker(5, spare=True))
    s = rules.summary(p)
    assert (s["spaces_used"], s["spaces_open"]) == (5, 25)
    assert (s["positions_used"], s["positions_open"]) == (6, 34)
    assert (s["active_circuits"], s["spare_circuits"]) == (4, 1)
    assert (s["one_pole"], s["two_pole"], s["tandem"]) == (2, 1, 1)


def test_half_spare_tandem():
    s = rules.summary(panel(breaker(1, "tandem", {}, {"spare": True})))
    assert (s["active_circuits"], s["spare_circuits"], s["positions_used"]) == (1, 1, 2)


def test_protection_counts_only_active_circuits_and_dual_once():
    p = panel(
        breaker(1, protection="afci"),
        breaker(2, protection="gfci"),
        breaker(3, protection="dual"),
        breaker(4, protection="afci", spare=True),
        breaker(5),
    )
    s = rules.summary(p)
    assert (s["protected"], s["afci"], s["gfci"], s["dual"]) == (3, 1, 1, 1)


def test_full_30_40_panel_is_allowed_and_one_more_is_not():
    full = [breaker(n, "tandem") for n in range(1, 11)] + [breaker(n) for n in range(11, 31)]
    s = rules.summary(panel(*full))
    assert rules.errors(panel(*full)) == []
    assert (s["spaces_open"], s["positions_open"], s["active_circuits"]) == (0, 0, 40)
    assert messages(panel(*full)) == []

    full[10] = breaker(11, "tandem")
    assert rules.errors(panel(*full)) == [
        "That needs 41 circuit positions, but this panel allows 40."
    ]


@pytest.mark.parametrize("kind", ["2-pole", "quad", "triplex"])
@pytest.mark.parametrize("space, ok", [(27, True), (28, True), (29, False), (30, False)])
def test_two_space_breakers_must_fit_before_the_end(kind, space, ok):
    assert (rules.errors(panel(breaker(space, kind))) == []) is ok


@pytest.mark.parametrize(
    "a, b, ok",
    [
        (breaker(1), breaker(1), False),
        (breaker(1, "2-pole"), breaker(3), False),
        (breaker(1, "2-pole"), breaker(3, "2-pole"), False),
        (breaker(1, "2-pole"), breaker(2, "2-pole"), True),
        (breaker(1, "2-pole"), breaker(5, "2-pole"), True),
        (breaker(1, "tandem"), breaker(1), False),
        (breaker(1, "quad"), breaker(3), False),
        (breaker(1, "quad"), breaker(2, "triplex"), True),
        (breaker(1, "triplex"), breaker(3, "tandem"), False),
        (breaker(1, "triplex"), breaker(5, "quad"), True),
    ],
)
def test_overlaps(a, b, ok):
    assert (rules.errors(panel(a, b)) == []) is ok
    assert (rules.errors(panel(b, a)) == []) is ok


def test_shrinking_the_panel_under_a_breaker_is_blocked():
    assert rules.errors(panel(breaker(29), spaces=24))


def test_limit_below_spaces_is_blocked():
    assert rules.errors(panel(max_circuits=24))


def test_link_to_missing_feeder_is_blocked():
    assert "feeder line 15" in rules.errors(panel(breaker(1, feeder=15)))[0]


@pytest.mark.parametrize(
    "wire, material, amps, warned",
    [
        ("14", "copper", 15, False), ("14", "copper", 20, True), ("12", "copper", 20, False),
        ("12", "copper", 30, True), ("10", "copper", 30, False), ("6", "copper", 60, False),
        ("12", "aluminum", 20, True), ("4", "aluminum", 60, False), ("14", "aluminum", 15, True),
        ("4/0", "copper", 200, False),
    ],
)  # fmt: skip
def test_wire_size_check(wire, material, amps, warned):
    found = messages(panel(breaker(1, wire=wire, material=material, amps=amps)))
    assert bool(found) is warned


def test_feeder_wire_mismatch_and_unlinked_feeder():
    p = panel(breaker(1, wire="12", feeder=1))
    p.feeders[0].wire = "10"
    p.feeders[1].name = "Garage"
    found = messages(p)
    assert len(found) == 2
    assert "10 AWG copper" in found[0]
    assert found[1] == "Feeder line 2 isn't linked to a circuit."


def test_both_halves_of_a_shared_feeder_are_listed():
    p = panel(breaker(4, "tandem", {"load": "A side", "feeder": 3}, {"feeder": 3}))
    links = rules.summary(p)["circuits_by_feeder"]
    assert [c["label"] for c in links[3]] == ["4A", "4B"]
    assert links[1] == []


def test_missing_details_are_warned_unless_spare():
    assert len(messages(panel(breaker(1, load="", amps=None)))) == 2
    assert messages(panel(breaker(1, load="", amps=None, spare=True))) == []


def test_more_tandems_than_the_panel_is_built_for():
    p = panel(breaker(1, "tandem"), max_circuits=30)
    assert rules.errors(p) == []
    assert "tandem" in messages(p)[0]


def test_quads_can_fill_a_30_40_panel():
    full = [breaker(n, "quad") for n in (1, 2, 5, 6)] + [breaker(9, "triplex")]
    full += [breaker(n) for n in range(10, 31) if n != 11]
    s = rules.summary(panel(*full))
    assert rules.errors(panel(*full)) == []
    assert (s["spaces_open"], s["positions_open"], s["active_circuits"]) == (0, 0, 31)
    assert (s["quad"], s["triplex"], s["one_pole"]) == (4, 1, 20)
    assert messages(panel(*full)) == []


def test_quad_circuit_numbers_and_names():
    quad, triplex = breaker(1, "quad"), breaker(2, "triplex")
    assert [rules.label(quad, i) for i in range(2)] == ["1A/3B", "1B/3A"]
    assert [rules.label(triplex, i) for i in range(3)] == ["2A", "2B/4A", "4B"]
    assert "2-pole tandem breaker at space 29" in rules.errors(panel(breaker(29, "quad")))[0]


def test_a_quad_counts_as_two_tandem_spaces():
    assert messages(panel(breaker(1, "quad"), max_circuits=32)) == []
    p = panel(breaker(1, "quad"), max_circuits=31)
    assert messages(p)[0].startswith("Spaces filled by tandem breakers: 2.")
