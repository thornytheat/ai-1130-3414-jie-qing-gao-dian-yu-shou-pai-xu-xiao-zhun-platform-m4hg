from .contracts import PresaleQuota
from fractions import Fraction


def calculate(request: PresaleQuota) -> dict:
    store_health = request.store_health
    total_quota = request.total_quota
    still_open = request.still_open
    ready = {
        r["store"]: r["payments"]
        for r in store_health
        if r["ready"] and r["payments"] > 0
    }
    issued = []
    if ready and total_quota:
        total = sum(ready.values())
        ideal = {
            store: Fraction(total_quota * weight, total)
            for store, weight in ready.items()
        }
        counts = {store: int(value) for store, value in ideal.items()}
        extras = total_quota - sum(counts.values())
        for store in sorted(counts, key=lambda k: (counts[k] - ideal[k], k))[:extras]:
            counts[store] += 1
        issued = [
            {"store": key, "slots": amount}
            for key, amount in sorted(counts.items())
            if amount
        ]
    return {
        "decision": "issue-quota" if issued else "pause-presale",
        "reason": "calibrated-checkout" if issued else "no-reliable-capacity",
        "handoff": {
            "allocations": issued,
            "unassigned": 0 if issued else total_quota,
            "still_open": still_open,
            "store_health": store_health,
        },
    }


def make_presale_quota_receipt(request: PresaleQuota, output: dict) -> dict:
    if not (
        sum(row["slots"] for row in output["handoff"]["allocations"])
        + output["handoff"]["unassigned"]
        == request.total_quota
    ):
        raise ValueError("presale_quota 结果无法与业务输入对账")
    return {
        "quota": output["handoff"]["allocations"],
        "preorder_exposures_to_assign": request.total_quota,
        "quota_returned": output["handoff"]["unassigned"],
        "largest_store_dose": max(
            (a["slots"] for a in output["handoff"]["allocations"]), default=0
        ),
        "unused_reliable_shops": [
            r["store"]
            for r in request.store_health
            if r["ready"]
            and r["store"]
            not in {row["store"] for row in output["handoff"]["allocations"]}
        ],
        "awaiting_checkout_days": sorted(
            {row["settle_day"] for row in request.still_open}
        ),
        "participating_store_allocations": {
            r["store"]: r["slots"] for r in output["handoff"]["allocations"]
        },
    }
