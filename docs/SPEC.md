# 节庆糕点预售排序校准台 · 业务规格

清理未成熟预售样本，以点击与付款条件概率计算，按门店桶校准后决定排序额度。

连锁门店预售负责人使用 `result.decision` 处理节庆礼盒预售推荐日志。最终交付为受分桶校准误差限制的门店预售排序额度。

有效请求的业务拒绝在结果体保留原因与交接动作。格式错误返回 422。输入时间使用样例所列业务日序或相对分钟，窗口结束点采用各阶段声明的比较方式。运行凭证按规范化 UTF-8 JSON 计算摘要，可用 `verify` 核对。

## 决策阶段

### festival_maturity

剔除未走完付款窗口的门店聚合曝光，成熟分组须满足漏斗守恒。

输入字段 `snapshots`、`today`、`grace`。
  
对账字段 `ready_days.1.key`、`still_open.0.key`。

### voucher_funnel

将点击与已点后付款分别按预测概率五等分，保存每个桶的分母与分子。

输入字段 `ready_days`。
  
对账字段 `funnel_bins.0.store`、`funnel_bins.0.size`、`funnel_bins.1.size`、`funnel_bins.1.band`。

### paid_calibration

按桶计算预测均值、实际频率及绝对偏差，零分母桶单独标记。

输入字段 `funnel_bins`。
  
对账字段 `bucket_report.0.gap`、`bucket_report.1.gap`。

### store_reliability

分别比较每家门店两个概率段的支持量与加权校准误差，只有两段都过线才有额度。

输入字段 `bucket_report`、`max_gap`、`min_observations`、`stores`。
  
对账字段 `store_health.0.store`、`store_health.0.ready`、`store_health.1.payments`。

### presale_quota

按可靠门店实际成交数分配整数额度，多出的额度按余数和门店名稳定分配。

输入字段 `store_health`、`total_quota`、`still_open`。
  
对账字段 `decision`、`handoff.allocations`、`handoff.unassigned`。

## 改单排序额度单

改单沿用既有 `compare`（CLI `compare <原单> <修单>`，HTTP `/api/compare`）入口，只输出一张唯一生效的额度单 `sheet`，而非并列两份。原单可携带 `prior_allocations`（原单门店额度）与 `redeemed`（已兑名额）；修单未重复登记时从原单继承。

- `effective` 恒为 `amendment`、`supersedes` 为 `original`：修单签发即取代原单，不得同时生效。
- 已兑名额 `preserved_redemptions` 必须全部保留，即使该门店最新校准失准。
- 未兑旧额按最新校准裁决：仍合格且在新份额内的记为继续有效 `continued_old_quota`，其余记为冻结 `frozen_old_quota`。
- 新增额度只发给点击与付款两段样本量都够、且误差未过线的门店；失准门店在 `uncalibrated_branches` 中列出且 `new` 为 0。
- 剩余整数额度 `remaining_integer_quota` 与 `allocations` 之和须核对回 `total_quota`（`reconciled`）。
- 未走完付款观察窗口的晚到付款批次留在 `still_open`/`pending_batches` 待办，不参与成熟校准。

`presale_quota` 输入增加可选的 `prior_allocations`、`redeemed`（`[{"store", "slots"}]`，也接受 `{门店: 名额}` 映射）；同时给出两者即按改单裁决，否则保持原分配语义。对账字段另含 `revision.stores[*].continued`、`revision.stores[*].frozen`、`revision.unassigned`。
