from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)


from typing_extensions import TypedDict


POLICY = "分别比较每家门店两个概率段的支持量与加权校准误差，只有两段都过线才有额度。"
STAGE = "store_reliability"


class BucketReportValueItem(TypedDict):
    band: StrictInt
    estimate: float
    gap: float
    metric: StrictStr
    observed: float
    positive: StrictInt
    predicted_sum: float
    size: StrictInt
    store: StrictStr


class StoreReliability(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    bucket_report: list[BucketReportValueItem]
    max_gap: float
    min_observations: StrictInt
    stores: list[StrictStr]

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (
            0 <= self.max_gap <= 1
            and self.min_observations >= 1
            and len(set(self.stores)) == len(self.stores)
        ):
            raise ValueError("校准阈值或门店名单非法")
        if not (
            all(r["gap"] is None or 0 <= r["gap"] <= 1 for r in self.bucket_report)
        ):
            raise ValueError("校准误差须落在概率区间")
        if not (
            len({(r["store"], r["metric"], r["band"]) for r in self.bucket_report})
            == len(self.bucket_report)
        ):
            raise ValueError("门店可靠性证据不得重复分桶")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> StoreReliability:
    try:
        return StoreReliability.model_validate(values)
    except ValidationError as error:
        issues = [
            dict(
                field=".".join(map(str, item["loc"])) or "business_data",
                kind=item["type"],
            )
            for item in error.errors(
                include_input=False, include_context=False, include_url=False
            )
        ]
        for item, issue in zip(error.errors(include_input=False), issues, strict=True):
            if not item["loc"]:
                issue["detail"] = item["msg"]
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = StoreReliability.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
