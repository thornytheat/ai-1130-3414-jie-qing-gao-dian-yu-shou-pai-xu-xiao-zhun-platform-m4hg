from copy import deepcopy

import pytest

from pastry_lift.paid_calibration.contracts import StageInputError
from pastry_lift.paid_calibration.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "funnel_bins": [
        {
            "store": "dock",
            "metric": "click",
            "band": 1,
            "size": 100,
            "positive": 20,
            "predicted_sum": 20.0,
        },
        {
            "store": "dock",
            "metric": "payment",
            "band": 3,
            "size": 20,
            "positive": 12,
            "predicted_sum": 12.0,
        },
        {
            "store": "elm",
            "metric": "click",
            "band": 1,
            "size": 150,
            "positive": 35,
            "predicted_sum": 35.0,
        },
        {
            "store": "elm",
            "metric": "payment",
            "band": 1,
            "size": 35,
            "positive": 7,
            "predicted_sum": 7.0,
        },
    ]
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_paid_calibration_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "bucket_report.0.gap") == 0.0
    assert value_at(data, "bucket_report.1.gap") == 0.0
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_empty_bucket_is_not_perfectly_calibrated(inputs):
    change = {
        "funnel_bins": [
            {
                "store": "elm",
                "metric": "payment",
                "band": 1,
                "size": 0,
                "positive": 0,
                "predicted_sum": 0.0,
            }
        ]
    }
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "bucket_report.0.gap") == None
    assert value_at(data, "bucket_report.0.observed") == None
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_absolute_gap_keeps_underestimate_visible(inputs):
    change = {
        "funnel_bins": [
            {
                "store": "elm",
                "metric": "payment",
                "band": 1,
                "size": 10,
                "positive": 9,
                "predicted_sum": 2.0,
            }
        ]
    }
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "bucket_report.0.gap") == 0.7
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_no_input_has_no_observed_distribution(inputs):
    change = {"funnel_bins": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "bucket_report") == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_funnel_bins_is_a_contract_failure(inputs):
    inputs.pop("funnel_bins")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "paid_calibration"
    assert invalid.value.fields == [{"field": "funnel_bins", "kind": "missing"}]
    assert "funnel_bins" in schema()["required"]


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
