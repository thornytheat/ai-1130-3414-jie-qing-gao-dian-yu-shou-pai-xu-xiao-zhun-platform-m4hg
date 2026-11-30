from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    JsonValue,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)


from typing_extensions import TypedDict


POLICY = (
    "按可靠门店实际成交数分配整数额度，多出的额度按余数和门店名稳定分配。"
    "改单时保留已兑名额，并以最新整额裁决未兑旧额继续有效或冻结。"
)
STAGE = "presale_quota"

REVISION_FIELDS = ("prior_allocations", "redeemed")


class StoreHealthValueItem(TypedDict):
    metrics: list[JsonValue]
    payments: StrictInt
    ready: StrictBool
    store: StrictStr


class StillOpenValueItem(TypedDict):
    key: StrictStr
    settle_day: StrictInt


class PriorAllocationValueItem(TypedDict):
    slots: StrictInt
    store: StrictStr


class RedeemedValueItem(TypedDict):
    slots: StrictInt
    store: StrictStr


class PresaleQuota(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    store_health: list[StoreHealthValueItem]
    total_quota: StrictInt
    still_open: list[StillOpenValueItem]
    prior_allocations: list[PriorAllocationValueItem] | None = None
    redeemed: list[RedeemedValueItem] | None = None

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (
            self.total_quota >= 0 and all(r["payments"] >= 0 for r in self.store_health)
        ):
            raise ValueError("投放额度与付款数量不得负")
        if not (len({r["store"] for r in self.store_health}) == len(self.store_health)):
            raise ValueError("每家店只能生成一次额度")
        if not (len({b["key"] for b in self.still_open}) == len(self.still_open)):
            raise ValueError("待付款预售批次不能多次登记")
        if not (all(len(store["metrics"]) == 2 for store in self.store_health)):
            raise ValueError("两个漏斗段都要有门店可靠性记录")
        self.check_revision()
        return self

    def check_revision(self) -> None:
        prior, redeemed = self.prior_allocations, self.redeemed
        if redeemed is not None and prior is None:
            raise ValueError("兑付记录须配原单门店额度，才能裁决未兑旧额")
        if redeemed is not None:
            redeemed_map = {row["store"]: row["slots"] for row in redeemed}
            if len(redeemed_map) != len(redeemed):
                raise ValueError("兑付记录不得重复门店")
            if not (all(amount >= 0 for amount in redeemed_map.values())):
                raise ValueError("兑付记录不得负")
            if not (sum(redeemed_map.values()) <= self.total_quota):
                raise ValueError("已兑名额超出本次投放额度")
        if prior is None:
            return
        redeemed_map = {row["store"]: row["slots"] for row in redeemed or []}
        prior_map = {row["store"]: row["slots"] for row in prior}
        if len(prior_map) != len(prior):
            raise ValueError("原单额度不得重复门店")
        if not (all(amount >= 0 for amount in prior_map.values())):
            raise ValueError("原单额度不得负")
        if not (redeemed_map.keys() <= prior_map.keys()):
            raise ValueError("兑付记录须落在原单门店额度内")
        if not (
            all(redeemed_map[store] <= prior_map[store] for store in redeemed_map)
        ):
            raise ValueError("已兑名额不可超过原单额度")


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> PresaleQuota:
    try:
        return PresaleQuota.model_validate(values)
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
    model = PresaleQuota.model_json_schema()
    properties = dict(model["properties"])
    optional = {
        field: properties.pop(field) for field in REVISION_FIELDS if field in properties
    }
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=properties,
        required=[name for name in model["required"] if name in properties],
        optional=optional,
        definitions=model.get("$defs", {}),
    )
