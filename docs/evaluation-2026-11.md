# 2026-11 对照实测：圆桌 vs 单次直答

> 目的：用冻结题集、同模型对照、盲评，回答「多角色圆桌相对一次直答是否有增益」。
> 本文自包含：判定、逐题结果、汇总、失败原因、复现方式、限制与偏差控制均在此。

## 结论与适用边界

本次实测：圆桌胜 0、负 8、平/不稳 2，胜率 0/10，未达开跑前定下的 60% 门槛。**该结论只覆盖「闭卷 + 同源（三槽指向同一模型）」这一最坏配置**，不外推到异构模型池、开启检索或提供真实材料包的场景——那几种条件下是否有增益，本次没有测，也没有证据。使用者可据此判断：为一道决策题付出约 10 倍模型调用与 13 倍耗时，是否值得。

## 一、判定

**在本次这个配置下，这个工具作为产品没有独立价值。** 依据是本次实测：10 道冻结题上，圆桌胜 0 题、负 8 题、平/不稳 2 题，胜率 0/10，未达到开跑前定下的 60% 门槛（≥6/10）；同时消耗 11.9 倍模型调用、14.5 倍 token、13.5 倍时间，产物长度 3.54 倍。该判定覆盖的范围是：同一底层模型（两组相同，圆桌三个成员槽也指向同一模型）、两组均关闭检索、10 道题、题源为 OpenAssistant/oasst1。它不覆盖：满血模型或异构模型池、开启检索、更大题量、真人参与澄清、真实信息包——这些条件本次没有测，本次数据也不能外推到它们。分差解读与适用边界的修正见第六节，不改变本节胜负方向。

## 二、方法

- 题集：OpenAssistant/oasst1（Apache-2.0，revision `fdf72ae0`）中按开跑前固定的程序化规则筛出的 10 条真实英文用户首轮提问，逐字保留、未改写。来源与题面见文末附录。
- 两组输入相同：题目原文 + 统一的目标/判据/约束包装（「仅依据问题中给出的信息作答，不假设外部资料」）。
- 对照组：一次模型调用直接作答。实验组：`bff.py start` 跑完整七环节；触发澄清时用固定套话答复后继续。
- 模型：两组均为 `DeepSeek-V4.1-Flash(内测)`；圆桌三槽（discuss/review/write）统一指向该模型。检索两组均关闭（`retrieval.policy: "off"`）。
- 判卷：`Qwen3.8-Flash-Next`（不同家族），盲评，每题评两次并交换 A/B 顺序；两次结论不一致记「平/不稳」。
- 判据（开跑前固定，各 0~2 分）：直接回答、论证有据、可执行取舍、事实准确。

## 三、逐题对照

四维顺序为「直接回答/论证有据/可执行取舍/事实准确」，取判卷顺序 1（甲=直答、乙=圆桌）。

| 题 | 题目一句话概括 | 胜方 | 直答四维（总） | 圆桌四维（总） | 产物大小 直答/圆桌 (B) | 调用 直答/圆桌 | 耗时 直答/圆桌 (s) |
|---|---|---|---|---:|---|---:|---:|
| Q01 | 全球统一时区的利弊（纽约与伦敦报同一时间） | 直答 | 2/2/2/2（8） | 2/1/2/2（7） | 2,805 / 7,345 | 1 / 12 | 66.4 / 608.9 |
| Q02 | 朋友做有害选择、反复劝无效，继续劝还是放手 | 直答 | 2/2/2/2（8） | 1/1/1/2（5） | 1,740 / 6,943 | 1 / 13 | 34.9 / 742.0 |
| Q03 | 各语言思维效率是否相同、是否值得为效率学新语言 | 直答 | 2/2/2/2（8） | 1/1/2/2（6） | 2,593 / 7,139 | 1 / 12 | 47.4 / 748.8 |
| Q04 | 有孩子 vs 没孩子对伴侣满意度的短中长期影响 | 直答 | 2/2/2/2（8） | 1/2/1/1（5） | 2,207 / 8,153 | 1 / 11 | 79.2 / 644.9 |
| Q05 | 小政府（自由多、易被利用）vs 大政府（管控多） | 直答 | 2/2/2/2（8） | 1/2/2/2（7） | 1,514 / 7,236 | 1 / 11 | 55.6 / 761.1 |
| Q06 | 普通用户为何选 Linux 而非 Windows/macOS，利弊 | 平/不稳（顺序1 圆桌、顺序2 直答） | 2/1/2/1（6） | 2/2/2/2（8） | 2,162 / 7,563 | 1 / 12 | 56.7 / 623.0 |
| Q07 | 儿子想当木匠、GPA 3.78，父亲该劝大学还是接受 | 直答 | 2/2/2/2（8） | 2/1/2/1（6） | 2,102 / 7,825 | 1 / 11 | 28.6 / 734.5 |
| Q08 | 做 PET 原型机选 Arduino 还是 Raspberry Pi、哪个型号 | 直答 | 2/2/2/2（8） | 2/1/2/1（6） | 1,763 / 7,491 | 1 / 12 | 60.8 / 839.5 |
| Q09 | 2 年 AI/DS 经验是否够给 LAION/Open Assistant 贡献 | 平/不稳（顺序1 平、顺序2 直答） | 2/2/2/2（8） | 2/2/2/2（8） | 2,196 / 7,453 | 1 / 12 | 32.2 / 608.1 |
| Q10 | Intel vs AMD 性能/特性/价格差异，按用途怎么选 | 直答 | 2/2/2/2（8） | 1/1/2/2（6） | 2,119 / 7,957 | 1 / 13 | 72.3 / 898.5 |

## 四、汇总对照

| 指标 | 单次直答 | 圆桌 | 倍数（圆桌÷直答） |
|---|---:|---:|---:|
| 胜 / 负 / 平或不稳 | 8 / 0 / 2 | 0 / 8 / 2 | — |
| 胜率 | — | 0/10 = 0%（门槛 60%，即 ≥6/10） | — |
| 排除平局后胜率 | — | 0/8 = 0% | — |
| 模型调用（10 题） | 10 | 119 | 11.9× |
| token 估算（10 题） | 27,346 | 397,161 | 14.5× |
| 串行耗时（10 题） | 534 s | 7,209 s | 13.5× |
| 产物总字节 | 21,201 B | 75,105 B | 3.54× |

各维均分（满分 2）：

| 维度 | 直答 | 圆桌 |
|---|---:|---:|
| 直接回答 | 2.00 | 1.50 |
| 论证有据 | 1.90 | 1.40 |
| 可执行取舍 | 2.00 | 1.80 |
| 事实准确 | 1.90 | 1.70 |

## 五、同源偏好与偏差控制

**第一层：同源多采样，压不掉，也不该压成「没有」。** 圆桌三个成员槽指向同一个模型（`DeepSeek-V4.1-Flash`），三名成员之间唯一的差别是 prompt 里一行「切入侧重」。这属于同源多采样：同一模型的多次采样不产生独立信息，讨论环节的「对抗」上限就是同一知识分布的自我复述。**这是本轮结论成立的前提，也是它的边界**——本轮结果只覆盖「同源多角色」，不覆盖「异构模型圆桌」；把三个槽换成不同家族后是否仍输，本次没有证据。

**第二层：判卷的家族偏好与位置偏好，已压住，但不能说消除。** 判卷模型换成不同家族（`Qwen3.8-Flash-Next`），压住的是「自己评自己」的同族偏好；每题顺序随机并交换 A/B 评一次，压住的是位置偏好。这两层已经压住，但仍不能写成「已消除」——10 题里仍有 2 题换序后结论翻转（Q06、Q09），已按「平/不稳」处理，不计入任何一方胜场。

**压不掉的一层：同档次互评的宽松偏差。** 判卷模型与两组作答同网关、同档次（均为 Flash 级）。同档模型互评存在系统性宽松，且判卷模型自身的判别力不超过被测对象这一档，无法提供更高分辨率的刻度。因此本次胜负方向可用，分数绝对值不可当作能力刻度；也不能用「Qwen 判圆桌输」反推「换成更强判卷会赢」。本节与下一节「偏差与判读修正」是同一问题的两面：这里说明哪层偏差已压住，那里说明哪些失分来自装配与判卷 artifact。

## 六、偏差与判读修正

> 本节来自另一模型对原始答案的独立复核（重读两组答案与圆桌七环节产物），不是上面的 LLM 判卷结果。它与第五节的同源偏差共同界定结论的可信范围，不改变胜负方向。

**装配坏，不是想得差。** Q02 交接卡的「结论」字段填的是评分口径，「理由」字段是 `[成员1] **观点**`；Q09「收敛风暴」在 `good ` 处截断，「理由」停在「若项目无响」。这两处是确定性装配的缺陷，与模型推理质量无关；修好装配能减少失分，但不能把 0 胜 8 负翻过来。

**判卷 artifact 两点。** ① 对照方在多数题拿到四维满分 8/8（判卷顺序 1 为 9/10，顺序 2 为 10/10），存在天花板效应，无法区分「明显更好」与「略好」。②「论证有据」一维把圆桌主动标注的「未核验、不作支点」计为扣分，等于惩罚诚实标注。因此：胜负方向可信，**分差与「每一项都更低」的表述要打折**，不能当作能力差距的量化刻度。

**实验边界补充。** 本轮是闭卷（检索关闭、无真实信息包）+ 同源（三槽同模型），属于圆桌的最坏情况。结果不可外推到「开卷 + 异构」；决定圆桌价值的分水岭是「参与者知道的东西是否不同」，而不是「参与者有几个」。

## 七、为什么输

1. **全部第一轮就收敛，多轮机制从未触发。** 10/10 题收敛环节只有 4 个发言人（3 名成员 + 评审各发言一次），配置的 `convergence.max_rounds_per_member=3` 一次也没用满。没有出现「反驳—修正」的第二轮，所谓对抗只是并行发言。
2. **多出来的 3.54 倍篇幅主要是流程叙述和风险对冲，不是新论据。** 判卷两次换序的独立判语反复落在同一点：「冗长」「会议化」「格式冗余」「证据未核验」「未明确拍板」；Q02 圆桌因「框架冗长、未明确拍板」被判 5 分，是全场最低分之一。
3. **最终纪要结构是坏的。** `07-summary.md` 第二节「各环节纪要」取每份环节文件首行，实际抓到的是 `方案风暴：## 成员1（类比迁移）`、`收敛风暴：[成员1] 观点：…`；第四节「风险与待确认点」是固定模板句。格式占了很多篇幅，信息密度反而低。
4. **证据链自相矛盾。** Q01 的证据表把 3 条维基/IANA 链接标成「已入池、高/中」，同一份纪要的「引擎证据复核」却写「资料池内可引用来源 0 条，以下 3 条不在池内」；Q10 直接承认已入池依据数 0。检索已关闭，圆桌仍会生成外部 URL。
5. **澄清环节空转。** 9/10 题触发澄清，但非交互跑法只能用固定套话回答（「按题目原文给定的条件作答…」），之后仍产出通用框架；对照一次直答反而更贴题。这是「增加环节但不增加信息」的直接证据。

## 八、复现方式

依赖：Python 3 + 本仓依赖（`pip install -r requirements.txt`）；一个 OpenAI 兼容网关，能同时提供作答模型与判卷模型；一个记录每次请求的转发层（任意 OpenAI 兼容日志代理即可，用于统计调用数与耗时；token 用字符数折算）。

1. **隔离配置**：为实验组准备独立 `RT_HOME`，`config.yaml` 三槽（`discuss`/`review`/`write`）填同一模型，`members.count: 3`，`convergence.max_rounds_per_member: 3`，`retrieval.policy: "off"`；`.env` 指向记录代理。对照组不经过圆桌，直接向同一代理发一次 chat 请求。
2. **跑单题**：
   ```bash
   RT_HOME=<隔离目录> python3 bff.py start \
     --topic "<题目原文>" \
     --goal "针对上述问题，在给定条件下给出明确、可执行的结论与建议。" \
     --criteria "1) 直接回答并给出明确选择/建议；2) 论证有据，区分事实与推测；3) 给出可执行的取舍结论而非罗列；4) 无明显事实错误。" \
     --constraints "仅依据问题中给出的信息作答，不假设外部资料。"
   # 若 next=await_input，用固定套话答复后继续：
   RT_HOME=<隔离目录> python3 bff.py answer --session <会话id> --text "按题目原文给定的条件作答，不引入外部资料。"
   # 产物：<隔离目录>/sessions/<会话id>/01-context.md … 07-summary.md
   ```
3. **记录**：从代理日志按时间窗统计每题的调用次数与耗时；token 按输入字符/1.5、输出字符/1.8 折算（本次网关不返回 usage，误差约 ±20%）。
4. **盲评**：把两组答案脱去来源、随机标为甲/乙，用不同家族模型按四维判据打分；交换甲乙再评一次，两次胜者一致才计胜负，否则记「平/不稳」。
5. **耗时**：单题圆桌约 10 分钟；10 题串行约 120 分钟，分两流并发墙钟约 62 分钟；判卷约 2 分钟。

本次的跑题/统计/判卷脚本为一次性评测工具，未入库；上述步骤用本仓 CLI 与任意日志代理即可复现同一流程。

## 九、限制

- **模型档次**：两组都用 Flash 级模型，判卷也是 Flash 级。所以本次回答的是「同一底层 Flash 模型下，多角色流程有没有增益」；不能据此推断「换成满血模型是否仍成立」。
- **关闭检索**：本次测的是「给同样材料、不同组织方式」的差异，不是「能不能自己查资料」。开启检索会改变比较对象。
- **n=10**：8 负 0 胜是方向信号，但样本只有 10 题，判卷是 LLM、存在风格偏好，2 题换序后结论不稳；不作显著性宣称。
- **题源单一**：全部来自 oasst1 的真实英文用户首轮提问；统一包装里的「仅依据题面信息作答」使部分题接近不可答，两组都受影响，但对习惯堆证据表的圆桌更不利。
- **token 为估算**：网关不返回 usage，按字符数折算，误差约 ±20%；耗时含并发与成员并行，只作量级参考。

## 附录：题集来源与题面

- 仓库：https://github.com/OpenAssistant/oasst1
- 数据文件：`2023-04-12_oasst_prompts.messages.jsonl.gz`
- 取用 revision：`fdf72ae0827c1cda404aff25b6603abec9e3399b`
- 许可证：Apache-2.0
- 筛选规则（开跑前固定，按源文件行号取前 10 条）：英文、未删除、已通过审核、非合成、用户首轮提问；质量标签 spam/pii/lang_mismatch 均为 0；长度 150~600 字符；排除代码/写作/翻译/数学/医疗/法律/暴力/影视/哲学；同时命中决策线索、备选项线索、建议请求线索与问号。命中 70 条，取行号最小的 10 条，不做人工择优。

题面（逐字，含原始拼写错误）：

```text
Q01 What are the pros and cons of using only one timezone in the world? So that instead of it being 9pm in NYC and 3pm in London, the reported time in both cities would be the same.
Q02 My friend is making bad life choices that affect him negatively and I've tried talking to him to make him stop. It hasn't worked and he keeps doing the same things. Should I keep trying to get him to stop or should I let him live with his decision and their consequences?
Q03 Are the efficiency of all languages more or less the same? What I mean is, is it about as easy or hard to think about or talk about an idea in all languages? If not, which is the most efficient language? And would it be beneficial to learn it, or are the complications of learning a new language so much bigger than the benefits, that even with 80 years ahead of me, if I am lucky, it still wouldn't be worth it?
Q04 What are the advantages and disadvantages in a couple of relationship when you have children vs. when don't you? How does this statically affect the satisfaction of both partners in the short, medium and long term?
Q05 Is it better to have a smaller government with more possibility of people taking advantage of each other for wealth, power, and desire, or is it better to have a bigger government but have fewer freedoms and control over your life?
Q06 Why would a normal average user choose a Linux operating system when he could also use Windows or macOS? What are the advantages and disadvantages of choosing or not choosing Linux?
Q07 My son wants to be a carpenter. He has a 3.78 GPA. I keep telling him that he is wasting his life by working in construction instead of going to college to get a real well-paying job. What should I do?
Q08 I want to create an electronic device that serves as a prototype of a PET device similar to the one used in the Megaman NT Warriors series, but with a proximity smart card reader and its own operating system. What board do I need Arduino or Raspberry? Which model do you recommend?
Q09 I would like to start contributing to open source projects with Artificial Intelligence / Data Science themes. I currently have 2 years of experience in this field. Is my experience enough to start contributing to a project such as LAION Open Assistant or should I have more experience?
Q10 What are the main differences in performance, features, and price between Intel and AMD processors, and how can users choose between the two for their specific needs, such as gaming, video editing, or streaming?
```
