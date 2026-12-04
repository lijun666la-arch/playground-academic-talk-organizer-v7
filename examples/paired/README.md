# 同源双稿示例

本例使用同一份[虚构论文](source.md)、同一个模板、四页正片和同一时间约束。两个 plan.json 是显式编排示例，由实际来源支撑。它们演示听众切换引起的内容、读图与问答变化。

| 看什么 | 组会 | 答辩 |
| --- | --- | --- |
| 主线 | 先给下一轮要解决的问题，再定位高含水工况，最后确定验证计划。 | 先说方法贡献及待验证主张，再说明配对设计与结果，最后给出证据边界。 |
| 关键证据 | 关注高含水条件两组能耗、风机限速线索和下一轮必测数据。 | 给出两组工况的完整对比表，说明比较设计与数据边界。 |
| 问答 | 追问限速线索与下一轮如何验证。 | 追问基线公平性、机制归因及推广边界。 |

复制两个计划和源文件到可写工作区，并用案例提供的模板替换模板路径。用同一模板演示时，可按[单稿示例](../README.md)生成 template.pptx。

    python3 scripts/deck.py build "$work/group.json" "$out/group.pptx"
    python3 scripts/deck.py build "$work/defense.json" "$out/defense.pptx"
    python3 scripts/deck.py render "$out/group.pptx" "$out"
    python3 scripts/deck.py render "$out/defense.pptx" "$out"

分别检查正片时长、逐页标题、原生表及问答引用。公平比较不同版本时固定材料、模板、听众、时长和运行条件，记录真实产物与修订次数。此处样例用于核查接口和策划差异。
