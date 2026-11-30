from .contracts import PaidCalibration


def calculate(request: PaidCalibration) -> dict:
    funnel_bins = request.funnel_bins
    report = []
    for counts in funnel_bins:
        denominator = counts["size"]
        observed = counts["positive"] / denominator if denominator else None
        estimate = counts["predicted_sum"] / denominator if denominator else None
        gap = round(abs(estimate - observed), 8) if denominator else None
        report.append(counts | {"observed": observed, "estimate": estimate, "gap": gap})
    return {"bucket_report": report}


def make_paid_calibration_receipt(request: PaidCalibration, output: dict) -> dict:
    if not (len(output["bucket_report"]) == len(request.funnel_bins)):
        raise ValueError("paid_calibration 结果无法与业务输入对账")
    return {
        "empty": sum(r["gap"] is None for r in output["bucket_report"]),
        "overestimated_checkout_bands": [
            [r["store"], r["band"]]
            for r in output["bucket_report"]
            if r["metric"] == "payment"
            and r["gap"] is not None
            and r["estimate"] > r["observed"]
        ],
        "maximum_calibration_error": max(
            (r["gap"] for r in output["bucket_report"] if r["gap"] is not None),
            default=None,
        ),
        "represented_shops": sorted({r["store"] for r in request.funnel_bins}),
        "populated_reliability_bins": sum(
            r["size"] > 0 for r in output["bucket_report"]
        ),
        "observed_click_shoppers": sum(
            r["positive"] for r in output["bucket_report"] if r["metric"] == "click"
        ),
        "empty_checkout_bands": sum(
            r["metric"] == "payment" and r["gap"] is None
            for r in output["bucket_report"]
        ),
    }
