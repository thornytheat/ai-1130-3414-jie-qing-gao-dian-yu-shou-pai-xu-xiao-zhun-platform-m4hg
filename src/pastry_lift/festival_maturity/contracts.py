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


POLICY = "剔除未走完付款窗口的门店聚合曝光，成熟分组须满足漏斗守恒。"
STAGE = "festival_maturity"


class SnapshotsValueItem(TypedDict):
    clicked: StrictInt
    day: StrictInt
    key: StrictStr
    paid: StrictInt
    pred_click: float
    pred_pay: float
    shown: StrictInt
    store: StrictStr


class FestivalMaturity(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    snapshots: list[SnapshotsValueItem]
    today: StrictInt
    grace: StrictInt

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (
            self.grace >= 0
            and len({x["key"] for x in self.snapshots}) == len(self.snapshots)
            and all(
                0 <= x["paid"] <= x["clicked"] <= x["shown"]
                and 0 <= x["pred_click"] <= 1
                and 0 <= x["pred_pay"] <= 1
                for x in self.snapshots
            )
        ):
            raise ValueError("观察批号、漏斗或概率不合法")
        if not (self.today >= 0 and all(x["day"] >= 0 for x in self.snapshots)):
            raise ValueError("预售展示记录和观察水位不得为负")
        if not (all(r["store"].strip() for r in self.snapshots)):
            raise ValueError("曝光记录要绑定门店")
        if not (all(bool(r["key"].strip()) for r in self.snapshots)):
            raise ValueError("预售展示批组需要非空去重键")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> FestivalMaturity:
    try:
        return FestivalMaturity.model_validate(values)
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
    model = FestivalMaturity.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
