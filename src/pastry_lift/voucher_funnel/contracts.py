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


POLICY = "将点击与已点后付款分别按预测概率五等分，保存每个桶的分母与分子。"
STAGE = "voucher_funnel"


class ReadyDaysValueItem(TypedDict):
    clicked: StrictInt
    day: StrictInt
    key: StrictStr
    paid: StrictInt
    pred_click: float
    pred_pay: float
    shown: StrictInt
    store: StrictStr


class VoucherFunnel(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    ready_days: list[ReadyDaysValueItem]

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (all(x["clicked"] <= x["shown"] for x in self.ready_days)):
            raise ValueError("点击不可超曝光")
        if not (
            all(
                0 <= r["pred_click"] <= 1 and 0 <= r["pred_pay"] <= 1
                for r in self.ready_days
            )
        ):
            raise ValueError("校准前的点击和付款预测值须为有效概率")
        if not (len({x["key"] for x in self.ready_days}) == len(self.ready_days)):
            raise ValueError("重复预售批次不能进入可靠性分桶")
        if not (all(r["paid"] <= r["clicked"] for r in self.ready_days)):
            raise ValueError("预约付款量不能高于商品点击量")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> VoucherFunnel:
    try:
        return VoucherFunnel.model_validate(values)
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
    model = VoucherFunnel.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
