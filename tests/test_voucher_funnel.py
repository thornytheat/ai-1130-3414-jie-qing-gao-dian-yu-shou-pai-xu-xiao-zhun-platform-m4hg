from copy import deepcopy

import pytest

from pastry_lift.voucher_funnel.contracts import StageInputError
from pastry_lift.voucher_funnel.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "ready_days": [
        {
            "clicked": 25,
            "day": 10,
            "key": "O1",
            "paid": 5,
            "pred_click": 0.25,
            "pred_pay": 0.2,
            "shown": 100,
            "store": "elm",
        },
        {
            "clicked": 20,
            "day": 10,
            "key": "O3",
            "paid": 12,
            "pred_click": 0.2,
            "pred_pay": 0.6,
            "shown": 100,
            "store": "dock",
        },
        {
            "clicked": 10,
            "day": 14,
            "key": "O2",
            "paid": 2,
            "pred_click": 0.2,
            "pred_pay": 0.2,
            "shown": 50,
            "store": "elm",
        },
    ]
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_voucher_funnel_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "funnel_bins.0.store") == "dock"
    assert value_at(data, "funnel_bins.0.size") == 100
    assert value_at(data, "funnel_bins.1.size") == 20
    assert value_at(data, "funnel_bins.1.band") == 3
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_predicted_one_fits_last_band(inputs):
    change = {
        "ready_days": [
            {
                "key": "X",
                "store": "elm",
                "day": 1,
                "shown": 2,
                "clicked": 2,
                "paid": 1,
                "pred_click": 1.0,
                "pred_pay": 1.0,
            }
        ]
    }
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "funnel_bins.0.band") == 4
    assert value_at(data, "funnel_bins.1.band") == 4
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_seen_and_clicked_are_different_denominators(inputs):
    change = {
        "ready_days": [
            {
                "key": "X",
                "store": "elm",
                "day": 1,
                "shown": 5,
                "clicked": 1,
                "paid": 1,
                "pred_click": 0.2,
                "pred_pay": 0.2,
            }
        ]
    }
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "funnel_bins.0.size") == 5
    assert value_at(data, "funnel_bins.1.size") == 1
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_no_rows_has_no_artificial_bucket(inputs):
    change = {"ready_days": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "funnel_bins") == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_ready_days_is_a_contract_failure(inputs):
    inputs.pop("ready_days")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "voucher_funnel"
    assert invalid.value.fields == [{"field": "ready_days", "kind": "missing"}]
    assert "ready_days" in schema()["required"]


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
