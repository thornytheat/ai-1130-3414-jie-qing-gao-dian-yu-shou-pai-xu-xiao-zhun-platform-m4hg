from .workflow import amendment_fields, run


def compare(original: dict, amendment: dict) -> dict:
    # 原单与修单各自独立复算；原单已登记的兑付在基线里同样原样保留
    baseline = run(original)
    amendment, source = prepare(amendment, baseline, original)
    revised = run(amendment)
    entries = []
    for prior, update in zip(baseline["stages"], revised["stages"], strict=True):
        if prior["output_sha256"] != update["output_sha256"]:
            entries.append(
                {
                    "stage": prior["stage"],
                    "before": prior["data"],
                    "after": update["data"],
                }
            )
    before, after = baseline["result"], revised["result"]
    return dict(
        before=before,
        after=after,
        changes=entries,
        first_changed_stage=entries[0]["stage"] if entries else None,
        decisions_differ=before["decision"] != after["decision"],
        prior_allocations_source=source,
        action=business_action(before, after),
        sheet=amendment_sheet(before, after),
    )


def prepare(amendment, baseline, original):
    """原单已登记兑付、修单未重复登记时，从原单继承额度与兑付记录。

    只有原单本身带兑付（或修单自带改单字段）才进入改单裁决；
    普通两份单据比较不因缺字段而被误判为改单。
    """
    fields = amendment_fields(amendment)
    inherited = {}
    if "prior_allocations" not in fields:
        prior = original.get("prior_allocations")
        if prior is not None:
            inherited["prior_allocations"] = prior
        elif "redeemed" in fields:
            # 修单只登记兑付：以原单跑出的门店额度作为未兑旧额依据
            inherited["prior_allocations"] = baseline["result"]["handoff"][
                "allocations"
            ]
    if "redeemed" not in fields and original.get("redeemed") is not None:
        inherited["redeemed"] = original["redeemed"]
    if not inherited:
        return amendment, "amendment"
    return amendment | inherited, "original-sheet"


def amendment_sheet(before, after):
    """唯一生效的改单排序额度单：已兑保留、未兑旧额裁决、余量按最新校准。"""
    revision = after.get("revision")
    if not revision:
        return None
    return {
        "effective": "amendment",
        "supersedes": "original",
        "decision": after["decision"],
        "reason": after["reason"],
        "total_quota": revision["total_quota"],
        "preserved_redemptions": after["handoff"]["preserved_redemptions"],
        "continued_old_quota": after["handoff"]["continued_old_quota"],
        "frozen_old_quota": after["handoff"]["frozen_old_quota"],
        "new_quota": after["handoff"]["new_quota"],
        "allocations": after["handoff"]["allocations"],
        "remaining_integer_quota": revision["unassigned"],
        "uncalibrated_branches": revision["uncalibrated_branches"],
        "pending_batches": revision["pending_batches"],
        "reconciled": revision["reconciled"],
    }


def business_action(before, after):
    prior = {line["store"]: line["slots"] for line in before["handoff"]["allocations"]}
    latest = {line["store"]: line["slots"] for line in after["handoff"]["allocations"]}
    quota_movements = [
        {"store": key, "delta": latest.get(key, 0) - prior.get(key, 0)}
        for key in sorted(prior.keys() | latest.keys())
        if latest.get(key) != prior.get(key)
    ]
    action = {
        "ordered_quota_changes": quota_movements,
        "freeze_future_exposure": not latest,
        "uncalibrated_branches": [
            branch["store"]
            for branch in after["handoff"]["store_health"]
            if not branch["ready"]
        ],
        "quota_on_hold": after["handoff"]["unassigned"],
    }
    revision = after.get("revision")
    if revision:
        action |= {
            "amendment": True,
            "preserved_redemptions": after["handoff"]["preserved_redemptions"],
            "continued_old_quota": after["handoff"]["continued_old_quota"],
            "frozen_old_quota": after["handoff"]["frozen_old_quota"],
            "new_quota": after["handoff"]["new_quota"],
            "remaining_integer_quota": revision["unassigned"],
            "pending_batches": revision["pending_batches"],
            "quota_reconciled": revision["reconciled"],
        }
    return action
