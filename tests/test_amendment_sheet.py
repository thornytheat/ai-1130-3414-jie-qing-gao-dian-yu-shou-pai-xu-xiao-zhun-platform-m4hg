from copy import deepcopy

import pytest

from pastry_lift.comparison import compare
from pastry_lift.workflow import WorkflowError, run


ORIGINAL = {
    "today": 25,
    "grace": 3,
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
    "max_gap": 0.08,
    "min_observations": 10,
    "stores": ["elm", "dock"],
    "total_quota": 12,
}

# 原单：已签发 12 席，且门店已兑付一部分
ORIGINAL_SHEET = {
    **ORIGINAL,
    "prior_allocations": [
        {"store": "dock", "slots": 8},
        {"store": "elm", "slots": 4},
    ],
    "redeemed": [
        {"store": "dock", "slots": 5},
        {"store": "elm", "slots": 2},
    ],
}

# 修单：降额 12 -> 10，elm 的付款预测被抬高而失准；改单字段由 compare 从原单继承
AMENDMENT = {
    **ORIGINAL,
    "total_quota": 10,
    "snapshots": [
        ORIGINAL["snapshots"][0],
        {**ORIGINAL["snapshots"][1], "pred_pay": 0.5},
        ORIGINAL["snapshots"][2],
        ORIGINAL["snapshots"][3],
    ],
}


@pytest.fixture
def original():
    return deepcopy(ORIGINAL_SHEET)


@pytest.fixture
def amendment():
    return deepcopy(AMENDMENT)


@pytest.fixture
def document(original, amendment):
    """把原单的额度与兑付并入修单，作为可单独运行的改单文档。"""
    return amendment | {
        "prior_allocations": original["prior_allocations"],
        "redeemed": original["redeemed"],
    }


def test_amendment_emits_one_effective_quota_sheet(original, amendment):
    report = compare(original, amendment)
    sheet = report["sheet"]
    assert sheet["effective"] == "amendment"
    assert sheet["supersedes"] == "original"
    assert sheet["decision"] == "issue-quota"
    assert sheet["reconciled"] is True
    # 额度单总量必须与本次投放额度对得上
    assert (
        sum(row["slots"] for row in sheet["allocations"])
        + sheet["remaining_integer_quota"]
        == sheet["total_quota"]
    )


def test_redeemed_slots_are_preserved_even_when_miscalibrated(document):
    revision = run(document)["result"]["revision"]
    elm = next(row for row in revision["stores"] if row["store"] == "elm")
    assert elm["ready"] is False
    assert elm["redeemed"] == 2
    assert elm["allocated"] >= 2  # 已兑名额必须保留


def test_unredeemed_old_quota_is_adjudicated_continued_or_frozen(document):
    revision = run(document)["result"]["revision"]
    dock = next(row for row in revision["stores"] if row["store"] == "dock")
    elm = next(row for row in revision["stores"] if row["store"] == "elm")
    assert dock["unredeemed"] == 3
    assert dock["continued"] == 3
    assert dock["frozen"] == 0
    assert elm["unredeemed"] == 2
    assert elm["continued"] == 0  # 失准门店未兑旧额全部冻结
    assert elm["frozen"] == 2
    assert dock["continued"] + elm["continued"] == revision["continued_total"]
    assert dock["frozen"] + elm["frozen"] == revision["frozen_total"]


def test_miscalibrated_store_gets_no_fresh_quota(document):
    revision = run(document)["result"]["revision"]
    elm = next(row for row in revision["stores"] if row["store"] == "elm")
    assert elm["ready"] is False
    assert elm["entitlement"] == 0
    assert elm["new"] == 0
    assert "elm" in revision["uncalibrated_branches"]


def test_only_reliable_store_absorbs_the_reduced_budget(document):
    result = run(document)["result"]
    assert result["handoff"]["allocations"] == [
        {"store": "dock", "slots": 8},
        {"store": "elm", "slots": 2},
    ]
    assert result["handoff"]["unassigned"] == 0
    assert result["handoff"]["frozen_old_quota"] == [{"store": "elm", "slots": 2}]


def test_late_payment_batch_stays_in_the_backlog(document):
    result = run(document)["result"]
    # O4 的付款观察窗口未走完，不参与成熟校准，只留在待办
    assert result["handoff"]["still_open"] == [{"key": "O4", "settle_day": 27}]
    assert result["revision"]["pending_batches"] == ["O4"]
    assert all(row["store"] != "O4" for row in result["handoff"]["allocations"])


def test_amendment_receipt_reconciles_remaining_integer_quota(document):
    observed = run(document)["stages"][-1]["observations"]
    assert observed["preserved_redemptions"] == 7
    assert observed["continued_old_quota"] == 3
    assert observed["frozen_old_quota"] == 2
    assert observed["new_quota"] == 0
    assert observed["remaining_integer_quota"] == 0
    assert observed["quota_reconciled"] is True
    assert observed["pending_batches"] == ["O4"]


def test_redeemed_slots_never_exceed_prior_allocations(document):
    document["redeemed"] = [{"store": "dock", "slots": 9}]
    with pytest.raises(WorkflowError) as problem:
        run(document)
    assert problem.value.code == "STAGE_INPUT_REJECTED"
    assert problem.value.stage == "presale_quota"


def test_redeemed_store_must_exist_in_prior_sheet(document):
    document["redeemed"] = [{"store": "quay", "slots": 1}]
    with pytest.raises(WorkflowError):
        run(document)


def test_reductions_without_redemptions_leave_all_old_quota_under_review(document):
    document.pop("redeemed")
    revision = run(document)["result"]["revision"]
    assert revision["redeemed_total"] == 0
    # 无兑付时全部旧额都在未兑范围内，失准门店仍被冻结
    elm = next(row for row in revision["stores"] if row["store"] == "elm")
    assert elm["unredeemed"] == 4
    assert elm["frozen"] == 4


def test_compare_inherits_prior_sheet_and_redemptions(original, amendment):
    report = compare(original, amendment)
    assert report["prior_allocations_source"] == "original-sheet"
    revision = report["after"]["revision"]
    assert {row["store"]: row["prior"] for row in revision["stores"]} == {
        "dock": 8,
        "elm": 4,
    }
    assert revision["redeemed_total"] == 7


def test_plain_document_never_enters_amendment_mode(original):
    plain = {key: value for key, value in original.items()
             if key not in ("prior_allocations", "redeemed")}
    result = run(plain)["result"]
    assert "revision" not in result
    assert result["handoff"]["allocations"] == [
        {"store": "dock", "slots": 8},
        {"store": "elm", "slots": 4},
    ]


def test_reduction_below_redemptions_is_rejected(document):
    document["total_quota"] = 6  # 少于已兑 7
    with pytest.raises(WorkflowError):
        run(document)


def test_reduction_to_exact_redemptions_leaves_no_fresh_quota(document):
    document["total_quota"] = 7
    result = run(document)["result"]
    assert result["handoff"]["allocations"] == [
        {"store": "dock", "slots": 5},
        {"store": "elm", "slots": 2},
    ]
    assert result["revision"]["remaining_after_redemptions"] == 0
    assert result["revision"]["continued_total"] == 0
    assert result["revision"]["frozen_total"] == 5


def test_amendment_runs_through_the_compare_endpoint(client, original, amendment):
    response = client.post(
        "/api/compare", json={"original": original, "amendment": amendment}
    )
    assert response.status_code == 200
    report = response.json()
    assert report["sheet"]["effective"] == "amendment"
    assert report["action"]["amendment"] is True
    assert report["action"]["quota_reconciled"] is True
    assert report["action"]["frozen_old_quota"] == [{"store": "elm", "slots": 2}]


def test_amendment_runs_as_a_standalone_document(document):
    payload = run(document, summary=True)
    assert payload["completed"] is True
    assert payload["result"]["revision"]["mode"] == "amendment"


def test_amendment_document_runs_through_the_run_endpoint(client, document):
    response = client.post("/api/run", json=document)
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["handoff"]["allocations"] == [
        {"store": "dock", "slots": 8},
        {"store": "elm", "slots": 2},
    ]
    assert result["revision"]["reconciled"] is True


def test_compare_before_matches_the_original_standalone_run(original, amendment):
    report = compare(original, amendment)
    assert report["before"] == run(original)["result"]


def test_amendment_keeps_every_store_commitment_intact(original, amendment):
    """已兑名额逐店核对：修单不得少给任何一家的已兑部分。"""
    report = compare(original, amendment)
    allocations = {row["store"]: row["slots"] for row in report["sheet"]["allocations"]}
    for row in original["redeemed"]:
        assert allocations.get(row["store"], 0) >= row["slots"]


def test_built_in_scenarios_reproduce_the_acceptance_sheet(client):
    original = client.get("/api/scenarios/original").json()["values"]
    amendment = client.get("/api/scenarios/amendment").json()["values"]
    sheet = client.get("/api/amendment").json()["sheet"]
    assert sheet == compare(original, amendment)["sheet"]
    assert sheet["total_quota"] == 10
    assert sheet["preserved_redemptions"] == [
        {"store": "dock", "slots": 5},
        {"store": "elm", "slots": 2},
    ]
    assert sheet["frozen_old_quota"] == [{"store": "elm", "slots": 2}]
    assert sheet["uncalibrated_branches"] == ["elm"]


@pytest.mark.parametrize(
    "rewrite",
    [
        lambda doc: {
            **doc,
            "prior_allocations": {"dock": 8, "elm": 4},
            "redeemed": {"dock": 5, "elm": 2},
        },
        lambda doc: {
            **doc,
            "prior_allocations": [
                {"store": "dock", "slots": 8, "redeemed": 5},
                {"store": "elm", "slots": 4, "redeemed": 2},
            ],
            "redeemed": [],
        },
        lambda doc: {
            **doc,
            "original": {
                "allocations": [
                    {"store": "dock", "slots": 8},
                    {"store": "elm", "slots": 4},
                ],
                "redeemed": [
                    {"store": "dock", "slots": 5},
                    {"store": "elm", "slots": 2},
                ],
            },
        },
    ],
    ids=["mapping", "inline-redeemed", "nested-original"],
)
def test_equivalent_amendment_encodings_share_the_same_sheet(document, rewrite):
    baseline = compare(ORIGINAL_SHEET, AMENDMENT)["sheet"]
    alternate = {
        key: value
        for key, value in rewrite(document).items()
        if key not in ("prior_allocations", "redeemed")
    }
    assert compare(ORIGINAL_SHEET, rewrite(alternate))["sheet"] == baseline
