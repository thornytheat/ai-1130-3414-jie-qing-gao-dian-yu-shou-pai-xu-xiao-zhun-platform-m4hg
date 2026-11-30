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


class WorkflowError(ValueError):
    def __init__(self, code, stage=None, fields=None):
        super().__init__(code)
        self.payload = dict(code=code, stage=stage, fields=fields or [])
        self.code = code
        self.fields = self.payload["fields"]


def known_fields():
    return sorted(CASE_FIELDS)


def run(
    values: dict[str, JsonValue], *, stop_at: str | None = None, summary: bool = False
):
    if difference := sorted(CASE_FIELDS ^ values.keys()):
        raise WorkflowError(
            "INVALID_DOCUMENT",
            fields=[
                dict(field=k, kind="missing" if k in CASE_FIELDS else "unexpected")
                for k in difference
            ],
        )
    if stop_at is not None and stop_at not in STAGES:
        raise WorkflowError("UNKNOWN_STAGE", stop_at)
    records, document = [], values.copy()
    for stage in STAGES:
        record = probe(stage, document)
        records.append(record)
        document.update(record["data"])
        if stage == stop_at:
            break
    receipt = seal(values, records, record["data"], completed=stage == "presale_quota")
    return (
        {key: receipt[key] for key in ("result", "receipt_sha256", "completed")}
        if summary
        else receipt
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
