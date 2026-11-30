from copy import deepcopy

import pytest

from pastry_lift.festival_maturity.contracts import StageInputError
from pastry_lift.festival_maturity.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "snapshots": [
        {
            "key": "O1",
            "store": "elm",
            "day": 10,
            "shown": 100,
            "clicked": 25,
            "paid": 5,
            "pred_click": 0.25,
            "pred_pay": 0.2,
        },
        {
            "key": "O2",
            "store": "elm",
            "day": 14,
            "shown": 50,
            "clicked": 10,
            "paid": 2,
            "pred_click": 0.2,
            "pred_pay": 0.2,
        },
        {
            "key": "O3",
            "store": "dock",
            "day": 10,
            "shown": 100,
            "clicked": 20,
            "paid": 12,
            "pred_click": 0.2,
            "pred_pay": 0.6,
        },
        {
            "key": "O4",
            "store": "dock",
            "day": 24,
            "shown": 20,
            "clicked": 6,
            "paid": 1,
            "pred_click": 0.3,
            "pred_pay": 0.3,
        },
    ],
    "today": 25,
    "grace": 3,
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_festival_maturity_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "ready_days.1.key") == "O3"
    assert value_at(data, "still_open.0.key") == "O4"
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_recent_exposure_is_not_eligible_calibration_data(inputs):
    change = {"today": 12}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "ready_days") == []
    assert value_at(data, "still_open.0.settle_day") == 13
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_exact_observation_date_includes_the_checkout(inputs):
    change = {"today": 27}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "ready_days.3.key") == "O4"
    assert value_at(data, "still_open") == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_grace_extension_keeps_earlier_export_pending(inputs):
    change = {"grace": 30}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "ready_days") == []
    assert value_at(data, "still_open.0.settle_day") == 40
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_snapshots_is_a_contract_failure(inputs):
    inputs.pop("snapshots")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "festival_maturity"
    assert invalid.value.fields == [{"field": "snapshots", "kind": "missing"}]
    assert "snapshots" in schema()["required"]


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
