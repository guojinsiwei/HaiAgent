from pathlib import Path
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from zipfile import ZipFile

root = Path(__file__).resolve().parent.parent
source = Document(root/'Delta自进化尝试与挑战-一页段落版.docx')
assert len(source.paragraphs)==9 and '157' in source.paragraphs[-2].text
text = [
    '在 R5 和 R5.1 中，我们尝试让智能体根据当前进展决定何时复核。按固定间隔复核，容易打断正常的探索，也可能在智能体反复尝试同一种解法时介入过晚。我们让智能体结合近期的工具操作和任务进展调整复核时机，但回放 46 条轨迹后发现，动态策略和固定阈值首次改变决策的时点完全相同。',
    'R8.1 尝试解决智能体发现停滞后仍沿用原路线的问题。我们根据当前假设和终端反馈，建议智能体进一步检验原假设，或提出另一种解释并比较两条路线。25 条建议中，只有 3 条能从后续工具操作中确认智能体执行了复核后的决策，且这 3 次都沿用了原路线。',
    '为了判断选路对任务成败的影响，我们在 R9 中还原同一时刻的工作区、规划记录和终端输出，让智能体从同一起点分别尝试继续原路线、深入检验当前假设和比较替代路线。在 12 道 SWE-Gym 任务中，三种做法在每道题上的最终得分都相同，无法据此判断哪种情境更适合换路。',
    '单次建议很难影响后续多步操作，因此 R10 和 R11 尝试让模型根据历史任务的成败生成探索工作流，规定何时拆解目标、比较路线、切换路线，以及执行多少步后重新评估。R11 使用了 513 条历史轨迹。在最初的 24 道配对题中，原版 Delta 未能解决的 9 道题，R11 也全部未通过。',
    'R12 尝试把选路策略迁移到不同的任务环境。不同任务使用的工具差异很大，却可能遇到相似的困境，例如操作已成功执行，目标状态却没有变化。我们根据任务目标、当前假设、预期结果和实际进展匹配相似情境，用历史成败调整各项特征的权重。离线回放中，用 SWE-Gym 训练后在 AppWorld 上给出的 3 次建议都没有改变最终得分，反向迁移时没有触发建议。',
    '目前训练见效慢，主要因为比较不同路线需要从同一状态多次求解，直到任务结束才能获得评分。157 个可比较的起点中，只有 5 个起点下的不同路线出现了不同的最终得分，可用于学习选路的反馈很少。',
    '策略也很难泛化。这 5 个起点全部集中在 SWE-Gym 的开局阶段。对于任务进行到一半才出现的停滞，以及其他环境中的类似情形，现有数据不足以判断沿用同一种换路策略是否有效。',
]
d=Document()
sec=d.sections[0]
sec.page_width,sec.page_height=Pt(595.3),Pt(841.9)
sec.left_margin=sec.right_margin=Pt(90)
sec.top_margin=sec.bottom_margin=Pt(72)
st=d.styles['Normal']
st.font.name='Calibri'
st.font.size=Pt(10.5)
st.font.color.rgb=RGBColor(0,0,0)
st.font.bold=False
st._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
pf=st.paragraph_format
pf.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
pf.line_spacing=Pt(15.6)
pf.space_after=Pt(15.6)
pf.space_before=Pt(0)
pf.first_line_indent=Pt(0)
for a in ['snapToGrid','autoSpaceDE','autoSpaceDN']:
    e=OxmlElement('w:'+a)
    e.set(qn('w:val'),'0')
    st._element.get_or_add_pPr().append(e)
for t in text:
    d.add_paragraph(t,style='Normal')
d.paragraphs[-1].paragraph_format.space_after=Pt(0)
d.core_properties.author=d.core_properties.comments=d.core_properties.title=''
dst=root/'Delta自进化汇报-正文.docx'
d.save(dst)
assert not any(f.startswith(('word/header','word/footer')) for f in ZipFile(dst).namelist())
check=Document(dst)
assert [p.text for p in check.paragraphs]==text and not check.tables
print(dst,dst.stat().st_size)
