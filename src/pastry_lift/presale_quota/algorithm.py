from .contracts import PresaleQuota
from fractions import Fraction


def apportion(budget, weights):
    """按权重分配整数额度，余数按余数与门店名稳定分配。"""
    total = sum(weights.values())
    ideal = {
        store: Fraction(budget * weight, total) for store, weight in weights.items()
    }
    counts = {store: int(value) for store, value in ideal.items()}
    extras = budget - sum(counts.values())
    for store in sorted(counts, key=lambda key: (counts[key] - ideal[key], key))[:extras]:
        counts[store] += 1
    return counts


def plain_calculate(request: PresaleQuota) -> dict:
    ready = {
        r["store"]: r["payments"]
        for r in request.store_health
        if r["ready"] and r["payments"] > 0
    }
    issued = []
    if ready and request.total_quota:
        counts = apportion(request.total_quota, ready)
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
            "unassigned": 0 if issued else request.total_quota,
            "still_open": request.still_open,
            "store_health": request.store_health,
        },
    }


def revision_calculate(request: PresaleQuota) -> dict:
    """改单：保留已兑名额，裁决未兑旧额继续有效还是冻结，余量按最新校准分配。"""
    prior = {
        row["store"]: row["slots"] for row in request.prior_allocations or []
    }
    redeemed = {row["store"]: row["slots"] for row in request.redeemed or []}
    reliable = {row["store"]: row for row in request.store_health}
    # 只有点击与付款样本量都够、且误差未过线的门店才计入最新可分配容量
    eligible = {
        store: row["payments"]
        for store, row in reliable.items()
        if row["ready"] and row["payments"] > 0
    }
    redeemed_total = sum(redeemed.values())
    headroom = request.total_quota - redeemed_total
    entitlement = apportion(headroom, eligible) if eligible and headroom else {}

    rows, issued = [], []
    for store in sorted(prior.keys() | redeemed.keys() | reliable.keys()):
        served = prior.get(store, 0)
        kept = redeemed.get(store, 0)
        unredeemed = served - kept
        health = reliable.get(store)
        is_ready = bool(health and health["ready"])
        share = entitlement.get(store, 0)
        # 未兑旧额只有在门店仍通过最新校准、且不超出其新份额时才继续有效
        continued = min(unredeemed, share)
        frozen = unredeemed - continued
        fresh = share - continued
        allocated = kept + share
        rows.append(
            {
                "store": store,
                "prior": served,
                "redeemed": kept,
                "unredeemed": unredeemed,
                "ready": is_ready,
                "payments": health["payments"] if health else 0,
                "entitlement": share,
                "continued": continued,
                "frozen": frozen,
                "new": fresh,
                "allocated": allocated,
            }
        )
        if allocated:
            issued.append({"store": store, "slots": allocated})

    def ledger(field):
        return [
            {"store": row["store"], "slots": row[field]} for row in rows if row[field]
        ]

    allocated_total = sum(row["allocated"] for row in rows)
    unassigned = request.total_quota - allocated_total
    # 额度单仍要向门店交接（含保留的已兑名额）就算签发；完全无额度才暂停
    forward = bool(issued)
    revision = {
        "mode": "amendment",
        "effective": True,
        "supersedes": "original",
        "total_quota": request.total_quota,
        "redeemed_total": redeemed_total,
        "remaining_after_redemptions": headroom,
        "allocated_total": allocated_total,
        "unassigned": unassigned,
        "continued_total": sum(row["continued"] for row in rows),
        "frozen_total": sum(row["frozen"] for row in rows),
        "new_total": sum(row["new"] for row in rows),
        "pending_batches": [row["key"] for row in request.still_open],
        "uncalibrated_branches": [row["store"] for row in rows if not row["ready"]],
        "reconciled": allocated_total + unassigned == request.total_quota,
        "stores": rows,
    }
    return {
        "decision": "issue-quota" if forward else "pause-presale",
        "reason": "calibrated-checkout" if forward else "no-reliable-capacity",
        "handoff": {
            "allocations": issued,
            "unassigned": unassigned,
            "still_open": request.still_open,
            "store_health": request.store_health,
            "preserved_redemptions": ledger("redeemed"),
            "continued_old_quota": ledger("continued"),
            "frozen_old_quota": ledger("frozen"),
            "new_quota": ledger("new"),
        },
        "revision": revision,
    }


def calculate(request: PresaleQuota) -> dict:
    if request.prior_allocations is None and request.redeemed is None:
        return plain_calculate(request)
    return revision_calculate(request)


def make_presale_quota_receipt(request: PresaleQuota, output: dict) -> dict:
    if not (
        sum(row["slots"] for row in output["handoff"]["allocations"])
        + output["handoff"]["unassigned"]
        == request.total_quota
    ):
        raise ValueError("presale_quota 结果无法与业务输入对账")
    observations = {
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
    if "revision" in output:
        revision = output["revision"]
        observations |= {
            "preserved_redemptions": revision["redeemed_total"],
            "continued_old_quota": revision["continued_total"],
            "frozen_old_quota": revision["frozen_total"],
            "new_quota": revision["new_total"],
            "remaining_integer_quota": revision["unassigned"],
            "pending_batches": revision["pending_batches"],
            "quota_reconciled": revision["reconciled"],
        }
    return observations
