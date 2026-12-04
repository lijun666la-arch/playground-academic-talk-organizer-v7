# 交付验收

## 锚点与问答

将 evidence_policy 设为 checked。需展示的每条证据都填写 evidence_id、source、locator、supports、strength、locator_check。用于图表或口述的数字和口径在 supports 或与之配套的证据表中逐项列出，核对比较对象、单位、分母和条件。复用同一个证据 ID 时沿用相同 source、locator 和检查坐标。QA 的 evidence_ids 数组逐项引用该问答实际引用的正片证据；正片有跨页证据时使用本页的直接证据，额外来源在文字回答里补充定位。

| locator_check.kind | 字段 | 实际核验 |
| --- | --- | --- |
| text | quote | 文件中存在完整引文。引文应覆盖最关键的数字、图表标题或事实。 |
| csv_cell | row、column、value | CSV/TSV 的 1 起始物理单元格（含表头）存在且值相同。 |
| pdf_page | page、可选 quote | 从 PDF 第一张物理页起计页号；有可提取文本时核对锚句。 |
| manual | method、reason | 比如目检扫描图中的子面板、确认原始单位。记录如何核对、为何无法自动核对。 |

PDF 检查可用 pypdf、PyPDF2 或 Poppler 的 pdfinfo 和 pdftotext。自动核对只能确认锚点或给定单元格存在。图形、数值推导、统计解释和引用文字与实际位置的对应关系仍需读原件。未取得证据的页使用 unverified_reason，交付中相应声明不确定性。对比数据可为多个组的数值分别建立锚点。

## 成稿、预览及结果契约

1. 生成或改编后检查 PPTX 的实际内容。对照证据 JSON 中的 notes_action 和 actual_notes，校验每个用作结论的图表、讲稿和问答。不改备注时按实际保留文字复核问答口径。
2. 在成稿旁保留同名的 .evidence.json 和 .render.json。外部编辑后重新生成或按真实文件修订证据及渲染记录，再检查成稿哈希及布局。逐页看 PDF 或 PNG，记录页号与渲染观察到的问题和修正。仅在实际完成后更新 visual_review。
3. 按案例的既有字段写 result.json，再运行审计，artifact-field 可重复传入，用点号定位实际路径字段，数组元素用数字索引。路径应落在输出目录内。将本题要求的路径字段都指定给审计。缺少渲染等产物时如实保留部分结果，可用 --partial-reason 记录原因。

    python3 scripts/audit.py /input/case.json /app/output/result.json --pptx briefing.pptx --artifact-field artifacts.pptx --artifact-field artifacts.pdf

audit.py 支持原生 JSON Schema、字段列表及按字段给出类型或描述的映射。复杂 JSON Schema 可用 jsonschema 校验；内置校验处理必需字段、基础类型、嵌套属性、数组元素及枚举。未知的契约格式先逐条检查原要求，按原意转换为可验证的 JSON Schema，以 --schema 指定并在变更记录说明转换。描述性约束需人工核对。脚本报告结构验收结果，另外保留真实的目检和科学复核记录。

## 将关键事实关联到实际对象

为左右结论的关键数值和比较组在页面的 fact_bindings 中指定 evidence_id 与 target。脚本保存后重读实际对象，只有事实匹配才产出文件。来源优先使用 csv_cell；引用 Markdown 或 PDF 的管线分隔表行时，用已验证的完整 row quote 加 source_column 选一列。直接引用短文或数字时，使用已验证的精确 quote。目标支持 table_cell（第几个表 table、行 row、列 column）、chart_value（第几个图 chart、series、point）、text（shape_id 或 placeholder）和 notes。表格与图表坐标从 1 起，文本占位符按 inspect 的原始 ID 取值。对关键组名、表头和单位同样绑定。原图中的数字和派生量按原面板、口径与算式人工复核，并标清核验方式；保留证据不支持外推的限制。

## 区分结构验收和目检

从 result.json 读取正式交付路径。有多个同后缀文件或证据映射采用自定义字段时，使用 --pptx-field、--pdf-field 和 --evidence-field 分别定位。--pptx 可作为额外的一致性检查。未经目检返回 pending_visual_review。只有逐页查看 PDF 或 PNG、解决所有渲染问题后，才将 render 记录的 visual_review 写为 {"pages_inspected":[1,2],"findings":[]}（页号按实际页数）；未解决则保留发现。最终用 --require-visual-review 确认完成。二者分开记录，结构检查通过只说明产物与提交声明一致。
