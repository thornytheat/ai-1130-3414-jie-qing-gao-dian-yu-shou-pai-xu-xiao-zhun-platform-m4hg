from .contracts import StoreReliability
from collections import defaultdict


def calculate(request: StoreReliability) -> dict:
    bucket_report = request.bucket_report
    max_gap = request.max_gap
    min_observations = request.min_observations
    stores = request.stores
    lookup = defaultdict(list)
    for row in bucket_report:
        if row["gap"] is not None:
            lookup[row["store"], row["metric"]].append(row)
    result = []
    for store in sorted(stores):
        measures = []
        for metric in ("click", "payment"):
            rows = lookup[store, metric]
            support = sum(r["size"] for r in rows)
            ece = (
                round(sum(r["size"] * r["gap"] for r in rows) / support, 8)
                if support
                else None
            )
            measures.append(
                {
                    "metric": metric,
                    "n": support,
                    "ece": ece,
                    "status": "insufficient"
                    if support < min_observations
                    else "miscalibrated"
                    if ece > max_gap
                    else "clear",
                }
            )
        payments = sum(r["positive"] for r in lookup[store, "payment"])
        result.append(
            {
                "store": store,
                "metrics": measures,
                "ready": all(m["status"] == "clear" for m in measures),
                "payments": payments,
            }
        )
    return {"store_health": result}


def make_store_reliability_receipt(request: StoreReliability, output: dict) -> dict:
    if not (len(output["store_health"]) == len(request.stores)):
        raise ValueError("store_reliability 结果无法与业务输入对账")
    return {
        "reliable": sum(x["ready"] for x in output["store_health"]),
        "presale_ece_limit": request.max_gap,
        "presale_support_limit": request.min_observations,
        "reliable_shop_names": [
            r["store"] for r in output["store_health"] if r["ready"]
        ],
        "shop_payment_failures": [
            r["store"]
            for r in output["store_health"]
            if any(
                m["metric"] == "payment" and m["status"] != "clear"
                for m in r["metrics"]
            )
        ],
        "attributed_paid_checkouts": sum(
            row["payments"] for row in output["store_health"]
        ),
        "ready_stores_outside_registry": sorted(
            {r["store"] for r in request.bucket_report} - set(request.stores)
        ),
    }
