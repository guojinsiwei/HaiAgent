import layout as l
from layout import Document, here, Pt, font, qn, V

d = l.d = Document(here.parent / "Delta自进化研究进展-20261217.docx")
body = d._element.body
for child in list(body):
    if child.tag != qn('w:sectPr'):
        body.remove(child)
fp = d.sections[0].footer.paragraphs[0]
fp.clear()
for border in fp._p.xpath('./w:pPr/w:pBdr'):
    border.getparent().remove(border)
d.core_properties.title = 'Delta 上下文感知语义探索的自进化尝试'
d.core_properties.subject = '研究动机、尝试与挑战'
d.styles['表格文本'].paragraph_format.line_spacing = Pt(16.5)
d.styles['Normal'].paragraph_format.line_spacing = Pt(19)
d.styles['Title'].paragraph_format.space_after = Pt(13)
d.styles['Heading 1'].paragraph_format.space_before = Pt(15)
d.styles['Heading 1'].paragraph_format.space_after = Pt(7)
l.title('Delta 上下文感知语义探索的自进化尝试')
data = [
    ['为什么尝试', '做了什么', '暴露的问题'],
    ['固定间隔复核容易打断正常探索，也可能错过停滞信号。',
     '学习复核时机｜R5–R5.1｜根据近期工具操作和任务进展，动态决定何时复核。', 
     '轨迹回放中，动态策略与固定阈值首次改变决策的时点相同。'],
    ['发现停滞后，智能体仍可能反复尝试同一种解法。',
     '引导路线选择｜R8.1｜结合当前假设和执行反馈，建议智能体深挖或比较其他路线。',
     '多数建议没有落实到工具操作，能追踪到的后续行动仍沿用原路线。'],
    ['不同尝试的起点不同，很难判断选路对成败的影响。',
     '同一起点分叉｜R9｜还原同一工作区和上下文，分别继续原路线、深挖当前假设或比较替代路线。',
     '三种策略在每道题上的最终得分都相同，无法据此判断哪种动作更好。'],
    ['单次建议难以约束后续行动，也无法规定何时重新评估。',
     '自动生成工作流｜R10–R11｜从历史成败中生成探索规则，规定何时拆解目标、比较路线、换路和复核。',
     '换路后仍可能围绕错误假设反复排查，原版未通过的题目依然没有解决。'],
    ['不同任务可能遇到相似困境，但具体工具和操作差异很大。',
     '跨基准迁移｜R12｜按目标、假设、预期和实际进展匹配情境，用历史成败调整匹配权重。',
     '跨环境回放中，可核对的建议与原策略全部打平，反向迁移未触发建议。'],
]
t=l.table(data,[1.80,2.69,2.01],pad=105,sz=11.5)
for i,row in enumerate(t.rows[1:],1):
    for c in row.cells:
        c.vertical_alignment = V.TOP
    p=row.cells[1].paragraphs[0]
    a,b,c=data[i][1].split('｜')
    p.clear()
    font(p.add_run(a+'  '+b),11.5,True,'黑体')
    font(p.add_run('\n'+c),11.5)
l.sub('两项核心挑战')
l.para('比较不同路线需要从同一状态多次求解，直到任务结束才有评分。157 个可比较的起点中，只有 5 个出现了不同结局，能用于学习选路的反馈很少。','训练见效慢')
l.para('这 5 个起点全部集中在 SWE-Gym 的开局。训练数据缺少任务中途和其他环境的对照，难以判断相似的停滞现象是否适合采用相同的换路策略。','泛化困难')
d.save(here.parent / 'Delta自进化尝试与挑战-一页版.docx')
