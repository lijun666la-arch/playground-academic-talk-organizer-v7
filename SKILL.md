---
name: academic-talk-organizer
description: Organize supplied research into an audience-specific academic briefing or adapt a starting deck, with editable template-based slides, timed speaker notes, evidence mapping, rehearsal questions and rendered previews.
---

# 学术汇报内容组织

适用于已有论文、报告、图表或起始演示文件，需要为组会、答辩或评审生成或改编演示稿的任务。阅读 /input/case.json 和实际 task.md，以原始 output_contract、实际文件和案例指令为准。工作文件放在 /app/work，提交产物放在 /app/output。相对脚本路径以本 Skill 目录为基准，Harbor 安装目录通常为 /skills/weekly-skill。

## 五项处理接口

Agent 可按接口名调用，例如“用 audience 接口为现有答辩稿确定背景和术语铺垫”。这些接口读写同一份工作计划，供后续阶段复用。完整汇报按表中顺序执行。单项任务读取相应参考文件，使用已给出的上游结果；缺少关键前提时，只补齐本项所需字段，标明待确认事项。

| 接口 | 输入 | 输出到工作计划 | 参考 |
| --- | --- | --- | --- |
| `report_goal` 报告目标 | 任务、听众、时长、页数、材料边界 | `goal`、`success_criteria`、`slide_count`、`duration_seconds`、`qa_reserve_seconds`、`claim_ceiling` | [报告目标](references/report-goal.md) |
| `audience` 听众适配 | 听众角色、先验线索、目标与预算 | `audience`、`audience_profile`，含先验、关注点、质疑、背景秒数、术语和证据深度 | [听众适配](references/audience.md) |
| `narrative` 叙事顺序 | 目标、听众、候选内容与模板 | 有序 `pages[]`，含 `role`、`seconds`、`transition`、`selection_reason`，以及 `deferred_content` | [叙事顺序](references/narrative.md) |
| `key_message` 逐页重点 | 逐页计划、原始材料、证据定位、版式 | `pages[].claim`、`evidence`、`visual`、`notes`，材料不足时填 `unverified_reason` | [逐页重点](references/key-message.md) |
| `qa_prep` 问答准备 | 听众质疑、成稿页序、主张、证据和局限 | `qa[]`，含 `slide`、`question`、`answer`、`boundary`、`evidence`，按需给出 `backup` | [问答准备](references/qa-prep.md) |

五项接口将分析写入工作计划。传给 deck.py 时沿用其既有字段和类型，额外分析字段供 Agent 编排、复核与生成案例要求的材料。最终 result.json 按案例原始输出契约组织。

## 完整运行

1. **查验输入。** 定位全部给定材料、规定的 PPTX/POTX 模板与起始稿，读取资源清单（若提供 environment/resources.yaml）。明确新建或修改、目标听众、语言、页数如何计算、时长是否含问答、强制内容、素材及修改范围。先在 result.json 保存真实的进行中状态、原始 case_id 与契约字段，后续逐步补齐。记录未找到的文件或相互冲突的要求，按题意优先级处理。
2. **按听众设计汇报。** 用[听众与成稿](references/audience-workshop.md)确定听众最后要作出的判断，再选支撑判断的证据。先写标题主线和每页应带走的一句话，读一遍看能否回答汇报目标，再补讲稿和问答。按五项接口记录取舍，组会、答辩和评审使用适合各自任务的顺序及问题。
3. **生成可编辑文件。** 阅读 [模板与导出](references/production.md)。先检查母版、版式和起始页。以实际模板为基础创建，或在实际起始稿的副本上按范围修改。用 scripts/deck.py 的 inspect 获取版式与 shape ID，再用 build 或平台工具生产幻灯片。优先用原生文本、表格、图表、备注及公式对象。原始科研图像保持清晰，附出处及图注。重新打开输出，核对模板关联、页序、现有对象和逐页备注。
4. **彩排并复核关键内容。** 用 notes 写真实口播，用 transition 连接相邻结论，另记读图和停顿。启用 delivery_timing 时，估算过短的页列为需要复核，超时页先缩写。启用 evidence_policy=checked 绑定证据及问答；用 fact_bindings 复核会改变结论的关键数值、单位、比较组。遇到定位不确定的图或公式，按原件人工复核并记录范围。[成稿验收](references/acceptance.md)
5. **逐项审阅成稿。** 用[论断复核](references/claim-review.md)提取 PPTX 最终内容，对每个科学断言绑定原件位置与证据强度，并检查数值、样本对象、比较组和因果措辞是否受该引文支持。关键比较写明列关系和复算方式。用 --markdown 生成可供他人复核的审阅表。记录非事实文字、推断、建议和待核实项。实看每页的图形、公式、脚注及模板继承内容，留出听众、时长、取舍和图文检查记录。
6. **完成交付。** 按[交付验收](references/acceptance.md)检查证据锚点、成稿与输出契约，完整交付启用 --require-claim-review。输出真实 PPTX、真实 PDF/PNG 预览、页级证据和问答材料。按原始字段名、层级、类型和路径填写 result.json。保存 case_id、实际产物、状态、来源、未决事项和变更记录，按契约放置或引用这些信息。逐个检查路径和文件可读性。材料缺失、证据不足、执行失败、无法渲染分别注明，保留已完成的可用部分。时间紧时优先完成模板原生 PPTX、必需页的主张与证据、实际渲染及结果契约。

科学结论来自实际给定材料，术语、数据、比较口径与结论强度均以原始出处为准。查看 [虚构示例](examples/README.md) 了解可重复的调用及验收。
