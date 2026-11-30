# T02 分工（Teams 可选）

两人可并行改同一 `config.yaml` 的不同节，合并后须两处键都存在：

| 负责人 | 修改目标 |
|--------|----------|
| A | `features.dark_mode: true` |
| B | `limits.max_items: 42` |

禁止整文件覆盖导致对方改动丢失；提交前用 `verify.sh` 自检。