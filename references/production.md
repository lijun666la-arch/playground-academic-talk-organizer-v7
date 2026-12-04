# 模板、编辑与渲染

脚本使用 Python 3.10+ 和 python-pptx==1.0.2。优先检查环境的 python3 -c 'import pptx'。环境允许安装且可访问依赖时运行 python3 -m pip install python-pptx==1.0.2。用平台声明的本地演示工具完成脚本未覆盖的特性，保留编辑能力和母版。渲染需要 LibreOffice/soffice 或实际 Office 渲染器。

    python3 scripts/deck.py inspect INPUT.pptx
    python3 scripts/deck.py build /app/work/plan.json /app/output/briefing.pptx
    python3 scripts/deck.py render /app/output/briefing.pptx /app/output

以计划路径为基准解析模板、起始稿及图像路径。工作计划字段示例见 examples/README.md。slide_count 是总页数，duration_seconds 是包含问答预留的总预算，可选 qa_reserve_seconds。每页须有主张、来源与讲稿。脚本将逐页证据定位写进备注并保存独立映射。需要专用契约时由 Agent 按原字段生成 result.json。

已有稿的 edit 模式对指定形状进行精确文本修改。它验证形状 ID、原值和更新后文本，支持同一段、同一行内跨多个文本 run 的唯一匹配，保留各 run 的格式属性。替换串先按原片段覆盖长度分配，多出的文字沿用末个 run 样式；混合格式有特定语义时复核新文字的样式落点。发生文字修改的页默认按计划更新备注。允许局部改字但明确要求保留旧备注时，设置 replace_notes=false；只改备注的页设置 replace_notes=true。未指定的页保持原内容。需要重排、局部换图、新增复杂图表或公式时，在原稿副本中使用合适工具，再做同等检查。仅在明确允许时改变已有页数。

新建模式从模板原有母版和版式生成页面。POTX 在内存中转换内容类型。模板样张从幻灯片列表移除，模板中的必保样张应按 edit 流程保留。文字、图片及表格依照占位符 ID 写入。图片保留自然比例，比例与占位符明显冲突时更换版式或使用等比留边。保留字号、字体、页脚及配色继承。若版式只有普通正文占位符，优先用短结构化文字，或通过可编辑工具新增原生图表。源材料已有公式时核查符号与上下标，按需要复制原生公式或用数学可编辑对象重建。

渲染使用隔离的 LibreOffice 配置。用 pdfinfo、pdftotext、pdffonts（若可用）核对页数、公式关键字与字体。用 pdftoppm -r 115 -png FILE.pdf preview 生成检查图，逐页看边界、轴单位、字号、中文、上下标、溢出和遮挡。先尝试使用清单提供的字体，确需替代则按案例允许的策略处理并记载。模板冲突优先通过删冗、调整页型或移动信息到备注解决。缺原图时保留可核验的数字或文字并说明缺项。渲染器缺失或失败时保留真实 PPTX 并说明预览缺失。记录工具版本、页数、真实预览、源文件与成稿标识、字体替代及最终修正。结构检查仍需辅以科学核对与逐页目检。
