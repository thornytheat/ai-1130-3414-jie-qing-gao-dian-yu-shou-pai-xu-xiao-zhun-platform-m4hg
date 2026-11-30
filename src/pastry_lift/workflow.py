from pydantic import JsonValue

from .festival_maturity import service as festival_maturity
from .voucher_funnel import service as voucher_funnel
from .paid_calibration import service as paid_calibration
from .store_reliability import service as store_reliability
from .presale_quota import service as presale_quota
from .documents import read_scenario
from .receipt import seal

STAGES = {
    "festival_maturity": festival_maturity,
    "voucher_funnel": voucher_funnel,
    "paid_calibration": paid_calibration,
    "store_reliability": store_reliability,
    "presale_quota": presale_quota,
}
CASE_FIELDS = set(
    [
        "grace",
        "max_gap",
        "min_observations",
        "snapshots",
        "stores",
        "today",
        "total_quota",
    ]
)
# 改单可选携带原单额度与已兑付记录；正常单据不出现这些字段。
# 同义写法在进入管线前统一为规范字段名。
AMENDMENT_ALIASES = {
    "prior_allocations": "prior_allocations",
    "original_allocations": "prior_allocations",
    "previous_allocations": "prior_allocations",
    "original_sheet": "prior_allocations",
    "redeemed": "redeemed",
    "redemptions": "redeemed",
    "redeemed_slots": "redeemed",
    "redeemed_allocations": "redeemed",
}
NESTED_SHEETS = ("original", "previous", "original_sheet", "previous_sheet")
AMENDMENT_FIELDS = set(AMENDMENT_ALIASES) | set(NESTED_SHEETS)


class WorkflowError(ValueError):
    def __init__(self, code, stage=None, fields=None):
        super().__init__(code)
        self.payload = dict(code=code, stage=stage, fields=fields or [])
        self.code, self.stage, self.fields = code, stage, self.payload["fields"]


def known_fields():
    return sorted(CASE_FIELDS)


def _slots(value):
    """把门店额度整理为 [{"store", "slots"}]；支持列表与 {门店: 名额} 映射两种写法。"""
    if isinstance(value, dict):
        pairs = list(value.items())
    elif isinstance(value, list):
        pairs = [
            (row.get("store"), row.get("slots")) if isinstance(row, dict) else None
            for row in value
        ]
    else:
        pairs = [None]
    if not all(
        isinstance(pair, tuple)
        and isinstance(pair[0], str)
        and pair[0].strip()
        and isinstance(pair[1], int)
        for pair in pairs
    ):
        raise WorkflowError(
            "INVALID_DOCUMENT", fields=[dict(field="amendment", kind="invalid_value")]
        )
    return [{"store": store, "slots": slots} for store, slots in pairs]


def _strip_inline(value):
    return [{"store": row.get("store"), "slots": row.get("slots")} for row in value]


def _flatten_sheets(values):
    """把嵌套的原单对象展开为顶层改单字段，接受更多自然写法。"""
    flattened = dict(values)
    for name in NESTED_SHEETS:
        if not isinstance(flattened.get(name), dict):
            continue
        sheet = flattened.pop(name)
        for key in ("prior_allocations", "allocations"):
            if key in sheet and "prior_allocations" not in flattened:
                flattened["prior_allocations"] = sheet[key]
        for key in ("redeemed", "redemptions"):
            if key in sheet and "redeemed" not in flattened:
                flattened["redeemed"] = sheet[key]
    return flattened


def _merge_inline(values):
    """允许在原单额度行内直接登记已兑名额，等价于独立 redeemed 字段。"""
    values = _flatten_sheets(values)
    sources = [
        key
        for key, canonical in AMENDMENT_ALIASES.items()
        if canonical == "prior_allocations"
    ]
    rows = next(
        (values[key] for key in sources if isinstance(values.get(key), list)), None
    )
    if rows is None:
        return values
    stripped = {
        key: _strip_inline(value)
        if key in sources and isinstance(value, list)
        else value
        for key, value in values.items()
    }
    inline = {
        row["store"]: row["redeemed"]
        for row in rows
        if isinstance(row, dict)
        and {"store", "slots", "redeemed"} <= row.keys()
        and isinstance(row["redeemed"], int)
    }
    if not inline:
        return stripped
    separate = next(
        (
            stripped[key]
            for key in ("redeemed", "redemptions", "redeemed_slots")
            if stripped.get(key) is not None
        ),
        None,
    )
    if separate is not None:
        existing = {row["store"]: row["slots"] for row in _slots(separate)}
        clashes = [
            store
            for store, amount in inline.items()
            if existing.get(store, amount) != amount
        ]
        if clashes:
            raise WorkflowError(
                "INVALID_DOCUMENT", fields=[dict(field="redeemed", kind="duplicate")]
            )
        inline = existing | inline

    merged = {
        key: value
        for key, value in stripped.items()
        if key in CASE_FIELDS or key in sources
    }
    merged["redeemed"] = [
        {"store": store, "slots": slots} for store, slots in inline.items()
    ]
    return merged


def normalize(values):
    values = _merge_inline(values)
    document = {key: value for key, value in values.items() if key in CASE_FIELDS}
    for key, value in values.items():
        if key in AMENDMENT_ALIASES:
            canonical = AMENDMENT_ALIASES[key]
            if canonical in document and document[canonical] != value:
                raise WorkflowError(
                    "INVALID_DOCUMENT", fields=[dict(field=key, kind="duplicate")]
                )
            document[canonical] = value
    for key in set(AMENDMENT_ALIASES.values()):
        if document.get(key) is not None:
            document[key] = _slots(document[key])
    return document


def amendment_fields(values):
    return {AMENDMENT_ALIASES[key] for key in values if key in AMENDMENT_ALIASES}


def run(
    values: dict[str, JsonValue], *, stop_at: str | None = None, summary: bool = False
):
    missing = sorted(CASE_FIELDS - values.keys())
    unexpected = sorted(values.keys() - CASE_FIELDS - AMENDMENT_FIELDS)
    if missing or unexpected:
        raise WorkflowError(
            "INVALID_DOCUMENT",
            fields=[
                dict(field=k, kind="missing" if k in CASE_FIELDS else "unexpected")
                for k in sorted(missing + unexpected)
            ],
        )
    source = values
    document = normalize(values)
    if stop_at is not None and stop_at not in STAGES:
        raise WorkflowError("UNKNOWN_STAGE", stop_at)
    records = []
    for stage in STAGES:
        record = probe(stage, document)
        records.append(record)
        document = {**document, **record["data"]}
        if stage == stop_at:
            break
    receipts = seal(
        source, records, record["data"], completed=stage == "presale_quota"
    )
    return (
        {key: receipts[key] for key in ("result", "receipt_sha256", "completed")}
        if summary
        else receipts
    )


def probe(name, values=None):
    if name not in STAGES:
        raise WorkflowError("UNKNOWN_STAGE", name)
    if values is None:
        return run(read_scenario("regular"), stop_at=name)["stages"][-1]
    try:
        return STAGES[name].inspect(values)
    except ValueError as exc:
        raise WorkflowError(
            "STAGE_INPUT_REJECTED", name, getattr(exc, "fields", [])
        ) from exc
