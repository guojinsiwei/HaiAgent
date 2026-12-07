from copy import deepcopy
from pathlib import Path
from docx import Document
from docx.oxml import OxmlElement
from docx.text.paragraph import Paragraph

base = Path(__file__).resolve().parent
doc = Document(base / 'HaiAgent团队研发日志_周报修订版.docx')

def replace(p, text):
    p.runs[0].text = text
    for r in p.runs[1:]:
        r.text = ''

replace(doc.paragraphs[1], '2026 年 10 月 19 日至 11 月 1 日')
replace(doc.paragraphs[2], '工作汇总')
texts = [
    '这两周的工作从 CLI 实验逐步转向桌面 GUI 验证。CLI 阶段引入 HLD 语义规划，让智能体在工具调用反复、任务没有进展时尝试其他解题路线，并在终端、代码修复和应用任务上与 Recuris 开展对照实验。团队整理实验结果，向老师提交了 HLD 方案。根据老师提出的计算机视觉方向建议，随后开始检验这套方法在图形界面任务中的表现。',
    '桌面原型 SUZ 沿用 HLD 的路线选择机制，通过操作前后的截图判断进展。出现反复点击或窗口切换时，由向导标记失败位置，规划器考虑菜单、快捷键或应用内搜索等其他路径，Critic 依据原始截图检查完成情况。10 月 23 日完成了脚本驱动的离线演示，五个角色协作完成 1 次路线切换，并保留了 2 条任务内记忆。',
    '10 月 25 日至 26 日，在 OSWorld 实验工程中完成多步桌面预检。26 日的同一项两步任务中，OpenCUA 基线和 SUZ 均完成任务：基线执行 11 个基础动作、发起 12 次模型请求，SUZ 执行 7 个动作、发起 19 次请求。这个样例中，SUZ 减少了动作数，同时增加了模型调用次数。同期源码入库核验中，HLD 语义规划与集成测试通过 27 项，SUZ 修订版控制层测试通过 15 项。',
    '评测准备方面，整理了 OSWorld、WebArena 和 AndroidWorld 的评测入口与任务材料。10 月 31 日至 11 月 1 日补齐转向 CV 之前的 CLI 历史源码，鲁天昱随后在个人分支补交了第 6 至 8 周的 DSH、Recuris 和 TACO 对比材料，供后续方法对照和实验结果核查使用。',
]
paragraphs = doc.paragraphs
for i, value in enumerate(texts[:3]):
    replace(paragraphs[3+i], value)
p = paragraphs[5]
element = OxmlElement('w:p')
element.append(deepcopy(p._p.pPr))
p._p.addnext(element)
new_p = Paragraph(element, p._parent)
run = new_p.add_run(texts[3])
run._element.insert(0,deepcopy(p.runs[0]._element.rPr))
out = base / 'HaiAgent团队研发日志_两周合并版.docx'
doc.save(out)
print(out)
