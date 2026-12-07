from copy import deepcopy
from pathlib import Path
from docx import Document
from docx.oxml import OxmlElement
from docx.text.paragraph import Paragraph

base = Path(__file__).resolve().parent
path = base / 'HaiAgent团队研发日志_周报简版.docx'
doc = Document(path)
texts = [
    '本周继续推进 HLD 方法在桌面 GUI 任务中的应用。针对智能体反复点击同一控件、在窗口之间来回切换却没有进展的问题，SUZ 沿用 HLD 的路线选择机制，通过操作前后的截图判断进展。操作持续无效时，由向导标记失败位置，规划器尝试菜单、快捷键或应用内搜索等其他路径，最后由 Critic 根据原始截图检查任务是否完成。',
    '在 OSWorld 实验工程中完成了桌面预检。10 月 26 日的同一项两步任务中，OpenCUA 基线和 SUZ 均完成任务：基线执行 11 个基础动作、发起 12 次模型请求，SUZ 执行 7 个动作、发起 19 次请求。这个样例中，SUZ 的动作数有所减少，模型调用次数有所增加。同期源码入库核验中，HLD 语义规划与集成测试通过 27 项，SUZ 修订版控制层测试通过 15 项。',
    '评测准备方面，整理了 OSWorld、WebArena 和 AndroidWorld 的评测入口与任务材料。同时补齐转向 CV 之前的 CLI 历史源码，鲁天昱在个人分支补交了第 6 至 8 周的 DSH、Recuris 和 TACO 对比材料，供后续方法对照和实验结果核查使用。',
]
p = doc.paragraphs[3]
run_format = deepcopy(p.runs[0]._element.rPr)
p.runs[0].text = texts[0]
for r in p.runs[1:]:
    r.text = ''
for text in texts[1:]:
    element = OxmlElement('w:p')
    element.append(deepcopy(p._p.pPr))
    p._p.addnext(element)
    p = Paragraph(element,p._parent)
    r = p.add_run(text)
    r._element.insert(0,deepcopy(run_format))
out = base / 'HaiAgent团队研发日志_周报修订版.docx'
doc.save(out)
print(out)
