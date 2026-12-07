from pathlib import Path
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

base = Path(__file__).resolve().parent
source = Path(r'C:/Users/54177/Desktop/HaiAgent团队研发日志.docx')
doc = Document(source)

def replace(p, text):
    # Retain the paragraph and its first run's typography.
    if not p.runs:
        p.add_run(text)
    else:
        p.runs[0].text = text
        for r in p.runs[1:]:
            r.text = ''

updates = {
2: '这段时间，我们围绕智能体反复尝试却没有进展的问题开展实验。在命令行（CLI）任务中，团队引入 HLD 语义规划，让智能体在工具调用陷入循环时尝试其他解题路线。上周，队长李泽昊向老师提交了 HLD 方案。根据老师提出的计算机视觉（CV）方向建议，我们开始检验这套方法在图形界面（GUI）任务中的表现。目前，桌面原型 SUZ 已完成路线切换和任务完成情况审查的初步验证，后续还要逐题测试它在不同界面中的效果。',
4: 'HLD 方案与实验结果',
5: 'HLD 在任务开始时由规划器根据目标和环境提出几条可行路线，解题器沿选定路线执行。监控模块发现工具调用反复、任务没有进展时，向导分析可能的原因，规划器据此选择其他路线。任务结束前，Critic 对照要求检查交付物。上周汇报中的实验结果如下。',
6: 'LongCLI 另测了 20 题，HLD 和冻结版 Recuris 各有 8 题全项通过，平均功能得分分别为 85.02% 和 83.26%。上述结果均取自上周提交的《HLD》。',
9: '桌面任务中的重复操作',
10: '桌面任务中也会出现类似的停滞：智能体反复点击同一个控件，或在两个窗口之间来回切换。SUZ 沿用 HLD 的路线选择机制，通过操作前后的原始截图判断任务是否有进展。连续点击没有效果时，向导可以在截图副本上标出失败位置，供规划器考虑改用菜单、快捷键或应用内搜索。Critic 则依据原始截图核对任务的完成条件。',
13: '我们还整理了 OSWorld 桌面任务，以及 WebArena、AndroidWorld 的评测入口和题目。目前的桌面预检已经完成，接下来需要通过配对实验，评估跨应用、网页和移动端任务的成功率。',
16: '下一轮准备选取一组目标相同、界面不同的任务。在每道题上，使用相同模型和预算分别运行 SUZ 与 OpenCUA，记录官方评分、动作数、模型请求数和费用。遇到反复点击的情况，保留操作前后的截图，检查系统何时切换路线、切换后能否完成任务。',
}
for i, text in updates.items():
    replace(doc.paragraphs[i], text)

# Keep the date labels distinct from the two test descriptions.
doc.paragraphs[11].runs[1].text = '脚本驱动的离线样例中，五个角色协作完成了 1 次路线切换，并保留了 2 条任务内记忆。解题器收到标有失败位置的截图后继续执行，随后提交任务完成情况审查。'
doc.paragraphs[12].runs[1].text = '在同一项两步预检中，OpenCUA 基线与 SUZ 都完成了任务。基线执行了 11 个基础动作，发起 12 次模型请求；SUZ 执行了 7 个动作，发起 19 次请求。这个样例中，SUZ 减少了动作数，同时增加了模型调用次数。'

table_updates = {
(0,1,1): '开展 CLI 实验，将探索范围由单步动作调整扩展到整条解题路线的选择，并在终端、代码修复和应用任务上与 Recuris 进行对照。',
(0,2,1): '完成 SUZ 桌面视觉初版。沿用 HLD v8 的语义规划器和任务内记忆，接入 OpenCUA，通过截图和键鼠动作完成了一次离线演示。',
(0,3,1): '在 OSWorld 实验工程中完成多步桌面预检。10 月 26 日的源码入库核验记录显示，HLD 语义规划与集成测试通过 27 项，SUZ 修订版控制层测试通过 15 项。',
(0,4,1): '补齐转向 CV 之前的 CLI 历史源码。鲁天昱随后在个人分支补交了第 6 至 8 周的 DSH、Recuris 和 TACO 对比材料。',
(2,1,2): '负责 HLD 语义规划、任务停滞时的路线切换、实验设计和结果分析。整理方案并向老师汇报，跟进方法在 GUI 任务中的验证。',
(2,2,2): '负责实验环境、题单、批量运行及预算与重试脚本，汇总逐题评分，并区分解题失败、环境异常和评分故障。',
(2,3,2): '负责 DSH 共同接口、Recuris 冻结版和 TACO 题内演化版的适配，核对各版本与原方法的差异。',
}
for (t,r,c), text in table_updates.items():
    replace(doc.tables[t].cell(r,c).paragraphs[0], text)

out = base / 'HaiAgent团队研发日志_润色版.docx'
doc.save(out)
print(out)
