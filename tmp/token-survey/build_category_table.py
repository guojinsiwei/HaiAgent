from pathlib import Path
from decimal import Decimal,ROUND_HALF_UP
from docx.enum.section import WD_ORIENT
from docx.opc.constants import RELATIONSHIP_TYPE as RT
import json
base=Path(__file__).with_name('build_doc.py').read_text(encoding='utf8')
exec(base.split('hp=sec.header')[0])
data=json.loads((HERE/'official_category_summary.json').read_text(encoding='utf8'))
sec.orientation=WD_ORIENT.LANDSCAPE
sec.page_width=Cm(29.7);sec.page_height=Cm(21)
sec.top_margin=Cm(1.2);sec.bottom_margin=Cm(1.2);sec.left_margin=Cm(1.2);sec.right_margin=Cm(1.2)
details={
'长期科研与工程任务':('读取论文、科学数据、项目代码和回归日志，完成 Foldseek／UNISON 复现、地下水与雨洪模拟、气候及遥感数据检查、N 体加速、框架迁移等。输出计算脚本、代码修改、实验结果和核验文件。','LHTB 任务介绍','https://zli12321.github.io/LHTB/'),
'数据库系统开发':('完成 CMU 数据库课程的 C++ 基础、缓冲池和 B+ 树三个项目。输入项目说明、C++ 仓库源码和编译测试反馈；输出数据结构及存储管理代码、多文件补丁和测试命令。','LongCLI 任务库','https://github.com/finyorko/longcli-bench/tree/main/tasks_long_cli'),
'操作系统实验':('完成 xv6 的工具程序、系统调用、页表、中断、写时复制、线程、锁、文件系统、内存映射及网络十项实验。输入实验要求、内核源码和测试输出；产出 C 代码修改、构建命令和回归测试结果。','LongCLI 任务库','https://github.com/finyorko/longcli-bench/tree/main/tasks_long_cli'),
'课程编程与解释器开发':('包括 Hog、Cats、Ants、Scheme 函数作业、Scheme 解释器及两组 C++ 综合作业。读取题目、已有项目和测试反馈，补写函数、实现数据结构与解释器、修改多个文件并执行测试。','LongCLI 任务库','https://github.com/finyorko/longcli-bench/tree/main/tasks_long_cli'),
'软件仓库缺陷修复':('根据真实问题描述，在 Django、SymPy、scikit-learn、Matplotlib 等仓库中定位缺陷。输入问题文本、相关源码和失败测试；输出代码补丁、验证脚本及测试命令，最终保存 Git 补丁。','SWE-bench','https://github.com/SWE-bench/SWE-bench'),
'终端与系统综合任务':('包括软件编译、数据库恢复、Git 修复、证书生成、模型运行和音视频处理等。读取自然语言要求、容器文件与终端反馈，输出 Shell／Python 命令、代码和配置修改以及任务要求的文件。','Terminal-Bench 2','https://github.com/harbor-framework/terminal-bench-2'),
'数据加工与报表汇总':('处理 Asana 团队与用户任务指标、股票报价与账面价值两项任务。输入业务需求、DuckDB 源表、表结构及查询反馈；输出 SQL／Python／dbt 修改和执行命令，生成目标数据库及汇总结果。','Spider2-DBT','https://github.com/xlang-ai/Spider2/tree/main/spider2-dbt'),
'记忆与错误修复验证':('围绕路径、依赖和数据形状三个小任务，分别运行启用记忆与关闭记忆的版本。输入失败历史、当前状态和检查结果；输出修复命令、代码调整与后续检查，观察是否重复同类错误。','本地实验记录',str((ROOT/'releases/memory-injection-v8/evidence/live-memory-reviewed-bMpgaM/summary.json').resolve())),
}
def avg(v):return f'{Decimal(str(v)).quantize(Decimal("1"),rounding=ROUND_HALF_UP):,}'
rows=[]
for r in data['groups']:
    rows.append([r['category'],details[r['category']][0],str(r['unique_tasks']),str(r['runs']),num(r['total_tokens']),avg(r['average_per_run'])])
tot=data['total'];rows.append(['合计','官方调用中可核对任务级 Token 用量的运行记录',str(tot['unique_tasks']),str(tot['runs']),num(tot['total_tokens']),avg(tot['average_per_run'])])
t=table(['任务类型与链接','具体任务及输入输出','不同任务\n个','运行次数\n次','Token 总量','平均每次任务运行\nTokens'],rows,[3.2,12.2,1.7,1.8,4.2,4.2],10)

def hyperlink(p,label,url):
    h=OxmlElement('w:hyperlink');h.set(qn('r:id'),p.part.relate_to(url,RT.HYPERLINK,is_external=True))
    r=OxmlElement('w:r');props=OxmlElement('w:rPr')
    rf=OxmlElement('w:rFonts')
    for a in ['ascii','hAnsi','eastAsia','cs']:rf.set(qn('w:'+a),'宋体')
    props.append(rf)
    for name,attrs in [('color',{'val':'000000'}),('sz',{'val':'18'}),('u',{'val':'single'})]:
        el=OxmlElement('w:'+name)
        for k,v in attrs.items():el.set(qn('w:'+k),v)
        props.append(el)
    r.append(props);txt=OxmlElement('w:t');txt.text=label;r.append(txt);h.append(r);p._p.append(h)
for row,r in zip(t.rows[1:-1],data['groups']):
    labels={'长期科研与工程任务':'长期科研与\n工程任务','课程编程与解释器开发':'课程编程与\n解释器开发','终端与系统综合任务':'终端与系统\n综合任务','数据加工与报表汇总':'数据加工与\n报表汇总','记忆与错误修复验证':'记忆与\n错误修复验证'}
    para=row.cells[0].paragraphs[0];para.clear();font(para.add_run(labels.get(r['category'],r['category'])),'宋体',10);para.add_run('\n')
    hyperlink(para,details[r['category']][1],details[r['category']][2])
    for j,c in enumerate(row.cells):
        for para in c.paragraphs:
            para.alignment=WD_ALIGN_PARAGRAPH.LEFT if j<2 else WD_ALIGN_PARAGRAPH.CENTER
            para.paragraph_format.line_spacing=Pt(13.5)
for c in t.rows[-1].cells:
    for run in c.paragraphs[0].runs:run.bold=True
note_row=t.add_row();cell=note_row.cells[0].merge(note_row.cells[-1])
text=('统计口径：汇总本地保存的 DeepSeek 官方任务用量日志，排除第三方调用和模拟测试。任务按 ID 去重，重跑及不同方法分别计作运行；同次运行副本和阶段快照只计一次。总量＝输入（含缓存）＋输出；平均＝总量÷运行次数，四舍五入到整数。失败与中断消耗计入；缺少 Token 记录的运行不参与统计，账户账单中无法对应任务的部分未分摊。')
para=cell.paragraphs[0];para.paragraph_format.line_spacing=Pt(12);para.paragraph_format.space_after=Pt(0)
font(para.add_run(text),'宋体',9)
for part in doc.part.package.parts:
    if hasattr(part,'element'):
        for c in part.element.iter(qn('w:color')):c.attrib.clear();c.set(qn('w:val'),'000000')
        for b in list(part.element.iter(qn('w:pBdr'))):b.getparent().remove(b)
doc.core_properties.title='DeepSeek 官方调用任务分类与 Token 消耗汇总'
path=OUT/'DeepSeek官方调用任务分类汇总.docx';doc.save(path)
(HERE/'category_descriptions.json').write_text(json.dumps(details,ensure_ascii=False,indent=2),encoding='utf8')
print(path)
