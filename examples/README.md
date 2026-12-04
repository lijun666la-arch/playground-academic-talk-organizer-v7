# 虚构试验示例

本例演示如何把已有小型配对试验组织为组会汇报。听众熟悉滤波方法。计划安排 150 秒讲述与 30 秒问答。科学来源是同目录 source.md，工作计划见 plan.json。

## 五项接口在工作计划中的示例

| 接口 | 可核对的中间结果 |
| --- | --- |
| report_goal | 听众能解释分母为何相同、复述两组计数及决定下一步。三页，180 秒含问答。结论限于这一次试验。 |
| audience | 同行了解滤波，先用 25 秒介绍本次“可用窗口”的定义和配对设计。 |
| narrative | 按比较口径、计数结果、复测决策顺序讲述。个体窗口变化移入问答。 |
| key_message | 第 2 页用可编辑表呈现两组分子与同一分母，绑定证据 E2。 |
| qa_prep | 引用第 2 页与 E2，解释汇总计数无法确认哪些具体窗口发生转换。 |

在 Skill 根目录下执行。脚本依赖见 [模板与导出](../references/production.md)。

    mkdir -p /tmp/talk-demo
    cp examples/plan.json examples/source.md /tmp/talk-demo/
    python3 -c 'from pptx import Presentation; Presentation().save("/tmp/talk-demo/template.pptx")'
    python3 scripts/deck.py inspect /tmp/talk-demo/template.pptx
    python3 scripts/deck.py build /tmp/talk-demo/plan.json /tmp/talk-demo/briefing.pptx
    python3 scripts/deck.py render /tmp/talk-demo/briefing.pptx /tmp/talk-demo

预期输出为三页可编辑 PPTX、证据 JSON 和实际导出的 PDF。有 pdftoppm 时另有逐页 PNG。第 2 页的原生表应分别显示 7/12 和 10/12，证据指向表 1。第 3 页说明单次试验的局限。修改某页的秒数使总时间超过 180 秒，再构建应失败。验证修改模式时可将生成的 PPTX 作为起始稿，通过 inspect 获取形状 ID，以 mode=edit 和指定页的 edits=[{"shape_id": 2, "old": "原 run 内唯一文本", "new": "新文本"}] 运行。有文字修改的页面默认更新备注；设置 replace_notes=false 可显式保留。

示例中的计划是内部工作单，由 Agent 根据实际输入生成。评测时读取实际案例，并按其 output_contract 补齐结果，不能沿用本示例的叙述或数值。

## 检查交付契约

下列 case.json 与 result.example.json 仅为虚构示例。先按上文生成 PPTX 和 PDF，再从 Skill 根目录运行：

    cp examples/result.example.json /tmp/talk-demo/result.json
    python3 scripts/audit.py examples/case.json /tmp/talk-demo/result.json --pptx briefing.pptx --artifact-field artifacts.pptx --artifact-field artifacts.pdf --artifact-field artifacts.evidence

预期结构验收通过，返回三页、输出路径及目检状态。删除 artifacts.evidence、将 uncertainty 改成字符串、或把某个 PNG 换成上次导出的图片后再次运行，审计应失败。将问答证据 ID 改为 E999 后再运行 build，构建应失败。

[同源双稿示例](paired/README.md)进一步演示如何在论文、模板、页数和时长固定时，分别面向组会和答辩编排内容。
