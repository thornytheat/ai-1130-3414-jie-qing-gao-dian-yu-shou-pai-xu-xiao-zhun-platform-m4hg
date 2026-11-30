> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 节庆糕点预售排序校准台

连锁门店预售负责人用它处理节庆礼盒预售推荐日志，取得受分桶校准误差限制的门店预售排序额度。清理未成熟预售样本，以点击与付款条件概率计算，按门店桶校准后决定排序额度。

## 启动与演示

```bash
docker compose up -d --build --wait
docker compose exec -T app python -m pastry_lift.cli calibrate-presale --summary
docker compose exec -T app python -m pastry_lift.cli calibrate-presale --case exception --summary
docker compose exec -T app python -m pastry_lift.cli inspect festival_maturity
docker compose exec -T app pytest -q
```

- 接口文档 `http://127.0.0.1:18293/docs`
- 工作台 `http://127.0.0.1:18293/`

调用 `/api/scenarios/regular` 或 `/api/scenarios/exception` 取业务单据，将其中的 `values` 原样 POST 到 `/api/run`。单独执行阶段时，可在接口文档里查看阶段契约。

CLI 的 `--input` 支持 JSON 文件与标准输入 `-`。`--stop-at` 可以在任一阶段停算。可将完整输出保存到文件，再执行 `verify <决策单路径> --input <原单据路径>` 核对。

运行 `compare <原单据路径> <修订单据路径>` 可以得到变更阶段和业务交接动作。HTTP 可将两份单据作为 `original` 和 `amendment` 提交给 `/api/compare`。改单时输出的 `sheet` 是唯一生效的预售排序额度单：已兑名额保留，未兑旧额按最新校准裁决继续有效或冻结，剩余整数额度可核对。内置改单样例 `--case original` / `--case amendment`。

[业务规格](docs/SPEC.md)
