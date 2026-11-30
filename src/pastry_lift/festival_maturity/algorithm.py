from .contracts import FestivalMaturity


def calculate(request: FestivalMaturity) -> dict:
    snapshots = request.snapshots
    today = request.today
    grace = request.grace
    ready, pending = [], []
    for row in sorted(snapshots, key=lambda r: (r["day"], r["key"])):
        deadline = row["day"] + grace
        if deadline <= today:
            ready.append(row)
        else:
            pending.append({"key": row["key"], "settle_day": deadline})
    return {"ready_days": ready, "still_open": pending}


def make_festival_maturity_receipt(request: FestivalMaturity, output: dict) -> dict:
    if not (
        len(output["ready_days"]) + len(output["still_open"]) == len(request.snapshots)
    ):
        raise ValueError("festival_maturity 结果无法与业务输入对账")
    return {
        "matured": len(output["ready_days"]),
        "preorder_replay_day": request.today,
        "receipt_grace_days": request.grace,
        "matured_preorder_shows": sum(r["shown"] for r in output["ready_days"]),
        "earliest_open_order": min(
            (r["settle_day"] for r in output["still_open"]), default=None
        ),
        "unpaid_batch_keys": [r["key"] for r in output["still_open"]],
        "shops_with_complete_observation": sorted(
            {r["store"] for r in output["ready_days"]}
        ),
    }
