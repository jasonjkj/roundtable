# DSH solo vs Teams 试验台

继续实验用的**可复现脚手架**（从 2026-11-30 `/tmp` 试验回收入库）。  
**不是**圆桌产品路径；结论见仓库根 README「实验结论」与 `docs/实测-2026-11-30-dsh-solo-vs-teams.md`。

## 布局

| 路径 | 作用 |
|---|---|
| `adapter.py` | DSH 适配器：寿命 / cwd / solo·teams patch / `{ok,send,next,meta}` |
| `scripts/run_case.py` | 跑单题 |
| `cases/T0N/` | 冻结题面、workspace 模板、`verify.sh` |
| `runtime/` | `package.json` + `dsh.patch.yml` + `team-mode.patch.yml`（无密钥） |
| `RESULTS.md` | 已跑对照表快照 |
| `runs/` | 本地开跑产物（gitignore，不入库） |

## 一次性准备

```bash
cd eval/dsh-solo-vs-teams/runtime
npm install --registry=https://registry.npmmirror.com   # 官方源可能缺传递依赖
# API key：export QF_GENERATOR_KEY=...  （或 ARK_AGENTPLAN_API_KEY）
# 需要 Node ≥26；adapter 默认用 npx node@26.0.0
```

## 再跑一题

```bash
# 仓库根
python3 eval/dsh-solo-vs-teams/scripts/run_case.py T01 solo
python3 eval/dsh-solo-vs-teams/scripts/run_case.py T01 teams
```

程序化：

```python
from pathlib import Path
import sys
sys.path.insert(0, "eval/dsh-solo-vs-teams")
from adapter import prepare_case_workspace, run_prompt, verify_case

ws = prepare_case_workspace("T01", Path("/tmp/my_t01"))
r = run_prompt(prompt=(ws / "PROMPT.md").read_text() + "\n直接改文件。", cwd=ws, mode="solo")
print(r["ok"], r["meta"])
print(verify_case("T01", ws))
```

## 注意

- 系统 Node 23 直接跑 `bin.js` 会 **exit 0 但无输出**；必须走 Node 26。
- Teams：`--patch team-mode.patch.yml`（`defaultEnabled: true`）。
- 密钥只进环境，勿写入 yaml。
