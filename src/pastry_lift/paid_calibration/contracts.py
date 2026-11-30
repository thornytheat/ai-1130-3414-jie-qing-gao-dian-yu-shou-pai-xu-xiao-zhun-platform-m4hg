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


POLICY = "按桶计算预测均值、实际频率及绝对偏差，零分母桶单独标记。"
STAGE = "paid_calibration"


class FunnelBinsValueItem(TypedDict):
    band: StrictInt
    metric: StrictStr
    positive: StrictInt
    predicted_sum: float
    size: StrictInt
    store: StrictStr


class PaidCalibration(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    funnel_bins: list[FunnelBinsValueItem]

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (
            all(
                0 <= r["positive"] <= r["size"] and 0 <= r["predicted_sum"] <= r["size"]
                for r in self.funnel_bins
            )
        ):
            raise ValueError("分桶记录不守恒")
        if not (
            all(
                r["metric"] in ("click", "payment") and 0 <= r["band"] < 5
                for r in self.funnel_bins
            )
        ):
            raise ValueError("只处理点击和付款的五等分桶")
        if not (
            len({(r["store"], r["metric"], r["band"]) for r in self.funnel_bins})
            == len(self.funnel_bins)
        ):
            raise ValueError("相同门店指标频率桶不得重复")
        if not (all(row["store"].strip() for row in self.funnel_bins)):
            raise ValueError("校准分桶必须绑定有效门店")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> PaidCalibration:
    try:
        return PaidCalibration.model_validate(values)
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
    model = PaidCalibration.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
