# T01 · 独立双模块

在本目录实现两个互不 import 的模块：

1. `parse.py`：函数 `parse_ints(text: str) -> list[int]`
   - 从字符串中提取所有整数（含负数），按出现顺序返回
2. `format.py`：函数 `format_sum(nums: list[int]) -> str`
   - 返回 `"sum=<总数>"`（无空格）

要求：两文件可并行实现；不要互相 import。
完成后由实验员运行：`bash eval/dsh-solo-vs-teams/cases/T01/verify.sh <本工作区绝对路径>`（或用 `scripts/run_case.py`）。