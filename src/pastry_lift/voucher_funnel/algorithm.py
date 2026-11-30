from .contracts import VoucherFunnel
from collections import defaultdict


def calculate(request: VoucherFunnel) -> dict:
    ready_days = request.ready_days
    prepared = defaultdict(lambda: {"size": 0, "positive": 0, "predicted_sum": 0.0})
    for item in ready_days:
        for metric, n, yes, pred in [
            ("click", item["shown"], item["clicked"], item["pred_click"]),
            ("payment", item["clicked"], item["paid"], item["pred_pay"]),
        ]:
            band = min(int(pred * 5), 4)
            row = prepared[item["store"], metric, band]
            row["size"] += n
            row["positive"] += yes
            row["predicted_sum"] += pred * n
    return {
        "funnel_bins": [
            {"store": s, "metric": m, "band": b, **numbers}
            for (s, m, b), numbers in sorted(prepared.items())
        ]
    }


def make_voucher_funnel_receipt(request: VoucherFunnel, output: dict) -> dict:
    if not (
        sum(r["size"] for r in output["funnel_bins"] if r["metric"] == "click")
        == sum(x["shown"] for x in request.ready_days)
    ):
        raise ValueError("voucher_funnel 结果无法与业务输入对账")
    return {
        "bucket_count": len(output["funnel_bins"]),
        "used_click_bands": sorted(
            {r["band"] for r in output["funnel_bins"] if r["metric"] == "click"}
        ),
        "used_pay_bands": sorted(
            {r["band"] for r in output["funnel_bins"] if r["metric"] == "payment"}
        ),
        "matured_store_clicks": sum(
            r["size"] for r in output["funnel_bins"] if r["metric"] == "payment"
        ),
        "observed_paid_preorders": sum(
            r["positive"] for r in output["funnel_bins"] if r["metric"] == "payment"
        ),
        "empty_band_shops": sorted(
            {r["store"] for r in output["funnel_bins"] if not r["size"]}
        ),
        "used_frequency_branches": sorted({r["metric"] for r in output["funnel_bins"]}),
    }
