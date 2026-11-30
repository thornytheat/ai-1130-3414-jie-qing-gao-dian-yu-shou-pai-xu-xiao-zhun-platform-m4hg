from copy import deepcopy

import pytest

from pastry_lift.presale_quota.contracts import StageInputError
from pastry_lift.presale_quota.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "store_health": [
        {
            "store": "dock",
            "metrics": [
                {"metric": "click", "n": 100, "ece": 0.0, "status": "clear"},
                {"metric": "payment", "n": 20, "ece": 0.0, "status": "clear"},
            ],
            "ready": True,
            "payments": 12,
        },
        {
            "store": "elm",
            "metrics": [
                {"metric": "click", "n": 150, "ece": 0.0, "status": "clear"},
                {"metric": "payment", "n": 35, "ece": 0.0, "status": "clear"},
            ],
            "ready": True,
            "payments": 7,
        },
    ],
    "total_quota": 12,
    "still_open": [{"key": "O4", "settle_day": 27}],
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_presale_quota_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "decision") == "issue-quota"
    assert value_at(data, "handoff.allocations") == [
        {"store": "dock", "slots": 8},
        {"store": "elm", "slots": 4},
    ]
    assert value_at(data, "handoff.unassigned") == 0
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_no_budget_never_produces_a_quota_sheet(inputs):
    change = {"total_quota": 0}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "decision") == "pause-presale"
    assert value_at(data, "handoff.allocations") == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_zero_reliable_stores_hold_all_units(inputs):
    change = {"store_health": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "decision") == "pause-presale"
    assert value_at(data, "handoff.unassigned") == 12
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_small_budget_allocates_largest_fraction(inputs):
    change = {"total_quota": 1}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "handoff.allocations") == [{"store": "dock", "slots": 1}]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_store_health_is_a_contract_failure(inputs):
    inputs.pop("store_health")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "presale_quota"
    assert invalid.value.fields == [{"field": "store_health", "kind": "missing"}]
    assert "store_health" in schema()["required"]


def test_reinspection_preserves_the_original_document(inputs):
    original = deepcopy(inputs)
    first = inspect(inputs)
    reordered = dict(reversed(tuple(inputs.items())))
    second = inspect({**reordered, "unrelated_document_reference": "R-extern"})
    assert first == second
    assert inputs == original
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64


def test_result_edits_do_not_contaminate_a_second_review(inputs):
    prior = inspect(inputs)
    expected = deepcopy(prior)
    prior["data"].clear()
    prior["observations"].clear()
    assert inspect(inputs) == expected
    assert set(expected["inputs"]) == inputs.keys()
