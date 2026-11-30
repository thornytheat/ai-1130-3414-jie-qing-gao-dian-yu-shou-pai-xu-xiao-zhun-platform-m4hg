from .workflow import run


def compare(original: dict, amendment: dict) -> dict:
    baseline, revised = run(original), run(amendment)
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
        action=business_action(before, after),
    )


def business_action(before, after):
    prior = {line["store"]: line["slots"] for line in before["handoff"]["allocations"]}
    latest = {line["store"]: line["slots"] for line in after["handoff"]["allocations"]}
    quota_movements = [
        {"store": key, "delta": latest.get(key, 0) - prior.get(key, 0)}
        for key in sorted(prior.keys() | latest.keys())
        if latest.get(key) != prior.get(key)
    ]
    return {
        "ordered_quota_changes": quota_movements,
        "freeze_future_exposure": not latest,
        "uncalibrated_branches": [
            branch["store"]
            for branch in after["handoff"]["store_health"]
            if not branch["ready"]
        ],
        "quota_on_hold": after["handoff"]["unassigned"],
    }
