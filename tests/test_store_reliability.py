from copy import deepcopy

import pytest

from pastry_lift.store_reliability.contracts import StageInputError
from pastry_lift.store_reliability.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "bucket_report": [
        {
            "band": 1,
            "metric": "click",
            "positive": 20,
            "predicted_sum": 20.0,
            "size": 100,
            "store": "dock",
            "observed": 0.2,
            "estimate": 0.2,
            "gap": 0.0,
        },
        {
            "band": 3,
            "metric": "payment",
            "positive": 12,
            "predicted_sum": 12.0,
            "size": 20,
            "store": "dock",
            "observed": 0.6,
            "estimate": 0.6,
            "gap": 0.0,
        },
        {
            "band": 1,
            "metric": "click",
            "positive": 35,
            "predicted_sum": 35.0,
            "size": 150,
            "store": "elm",
            "observed": 0.23333333333333334,
            "estimate": 0.23333333333333334,
            "gap": 0.0,
        },
        {
            "band": 1,
            "metric": "payment",
            "positive": 7,
            "predicted_sum": 7.0,
            "size": 35,
            "store": "elm",
            "observed": 0.2,
            "estimate": 0.2,
            "gap": 0.0,
        },
    ],
    "max_gap": 0.08,
    "min_observations": 10,
    "stores": ["elm", "dock"],
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_store_reliability_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "store_health.0.store") == "dock"
    assert value_at(data, "store_health.0.ready") == True
    assert value_at(data, "store_health.1.payments") == 7
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_narrow_support_does_not_take_strength_from_exposure(inputs):
    change = {"min_observations": 25}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "store_health.0.metrics.1.status") == "insufficient"
    assert value_at(data, "store_health.0.ready") == False
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_blank_export_blocks_both_metrics(inputs):
    change = {"bucket_report": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "store_health.1.metrics.0.ece") == None
    assert value_at(data, "store_health.1.ready") == False
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_empty_store_registry_has_no_approvals(inputs):
    change = {"stores": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "store_health") == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_bucket_report_is_a_contract_failure(inputs):
    inputs.pop("bucket_report")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "store_reliability"
    assert invalid.value.fields == [{"field": "bucket_report", "kind": "missing"}]
    assert "bucket_report" in schema()["required"]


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
