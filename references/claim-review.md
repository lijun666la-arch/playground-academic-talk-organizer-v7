# 从成稿逐条回到源材料

## 提取最终版的内容

生成 PPTX、证据报告和预览后，从实际 PPTX 提取审阅清单。脚本提取文本句、表格单元格、图表缓存标签和数据、备注句及需要目检的图形对象。嵌套组逐层读取。源文件未改变时，仍需重新检查每次修订后的 PPTX。

    python3 scripts/claims.py /app/output/briefing.pptx /app/output/briefing.evidence.json > /app/work/inventory.json

对每项保留 id 和实际 text。用 claims 数组按内容跨度记录分类、证据 ID 和取舍理由。一个句子含多个独立断言时分别填写。分法示例：

    {"id":"p2/s3/text1","text":"16 feedstock lots","claims":[
      {"span":"16 feedstock lots","classification":"supported","evidence_ids":["METHOD"],
       "reason":"报告样本配对范围，直接对应原文方法。"}
    ]}

- supported：可回到实际来源核查，引用本页 evidence_ids。
- inference：写明来源与 limit，记录公式、假设或可替代解释。措辞应与推断强度一致。
- proposal：明确是建议或下一步。可用已有证据解释建议由来。
- non_claim：纯结构或导航文字，说明为何不构成科研断言。
- unverified：标明欠缺的证据或冲突。最终提交前删掉、收窄并标清不确定性，或按案例交付部分结果。

图像、公式、复杂图表及模板继承文本需看真实渲染图。对于视觉对象，设 visual_review 为 inspected，并在 reason 中逐条抄录非文本层的事实和图注、说明对应证据或注明纯装饰。不能自动提取对象内部的科研含义。每页目检标题、脚注、隐藏的模板占位内容及裁切。只有实际看完后才记录页号。

## 建立可复核的表

审核输入包含 case_id、pptx_sha256、reviewer、audience_fit_rationale、timing_rationale、selection_rationale、rendered_pages_reviewed 和 units。三项说明应分别回答：为什么当前叙事适合听众、怎样核对口播与预算、为什么保留这些证据及把哪些移入问答。时间区分估算、实际朗读和未计时。复核人员可从原始文件、定位、源引文、实际 PPTX 片段和页级取舍理由复查。

    python3 scripts/claims.py /app/output/briefing.pptx /app/output/briefing.evidence.json --review /app/work/claim-review.json --source-root /app/work

source-root 是生成工作计划时解析相对源路径的目录；绝对源路径按计划使用。脚本核对 PPTX 和来源哈希、实际出现但未记录的内容、每项覆盖、证据 ID、可读取的锚点和未解决条目。来源在扫描图或复杂图表中时，人工确认结论、口径与证据匹配并留下定位与依据。结构检查无法独立判断科研断言的含义或判断某项被错误分类为纯导航。对外区分实际复核与平台评分。

将实际审核输入及带回链的审核结果放入案例允许的路径。按原 output_contract 注册论断清单；如契约没有该字段且不允许扩展，保留独立文件，并在允许的字段中引用。完整交付运行 audit.py 时传 --require-claim-review。用 --claim-review-field 指定 result.json 中的审核字段，或用 --claim-review 指定输出目录内的相对文件路径。用 --claim-source-root 指定原材料路径。结构能通过而语义仍需人工核对。若发现错误涉及结论，优先修受影响的页或交付诚实的部分结果。

## 核对来源是否支持原句

引用已存在时也要逐项判断对象、数值、单位、比较组、实验条件和结论强度。对 supported 和 inference 运行数值、常见单位及样本实体核对。原文明确给出一条对照表头和数据行时，还会尝试核对成稿相邻的组名与数值。带有明确因果措辞的句子需要引用原件中的肯定因果依据；材料只报告关联或未隔离机制时，改用描述性语言。不能直接解析的单位、别名和图内信息仍需人工回看。对于扫描页或纯图片，实际目检后可用 manual_source_excerpts 补充 evidence_id、原样抄录 text 和具体图内位置 location。此类记录标为人工抄录。

关键的比较或计算增加 support_checks。ordered_values 指定 evidence_id 和两个原始列号 columns，按成稿出现的顺序核对数值。可指定 group 及 header_evidence_id 检查条件和组名顺序。difference 从同一证据的两列复算差值，可指定 claim_fragment 缩小到实际数值所在片段。quote_support 记录实际核对的短摘录。中文或英文标签无法直接解析时，写明对照术语并在目检备注保留复核过程。脚本通过只说明已支持的规则与复核覆盖符合约定。实验条件、语义蕴含和复杂因果需要人工复核。

运行 claims.py 的审核模式时可加 --markdown /app/output/claim-review.md，同时生成按页排列的审阅表。表中并列成稿原句、原文摘录、定位、证据强度、取舍理由及限制，并列出移出正片的内容。
