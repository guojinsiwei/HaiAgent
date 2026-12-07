from pathlib import Path
import json
from decimal import Decimal, ROUND_HALF_UP
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=ROOT/'outputs'/'deepseek-token-survey-20261022'
OUT.mkdir(parents=True,exist_ok=True)
D=json.loads((HERE/'platform_analysis.json').read_text(encoding='utf8'))
S=json.loads((HERE/'task_samples.json').read_text(encoding='utf8'))
doc=Document()
sec=doc.sections[0]
sec.page_width=Cm(21); sec.page_height=Cm(29.7)
sec.top_margin=Cm(1.9); sec.bottom_margin=Cm(1.8)
sec.left_margin=Cm(2.1); sec.right_margin=Cm(2.1)
sec.header_distance=Cm(.8); sec.footer_distance=Cm(.8)
def font(run,name='宋体',size=11,bold=False):
    run.font.name=name;run.font.size=Pt(size);run.font.bold=bold;run.font.color.rgb=RGBColor(0,0,0)
    rp=run._element.get_or_add_rPr();rf=rp.rFonts
    if rf is None:rf=OxmlElement('w:rFonts');rp.insert(0,rf)
    for a in ['ascii','hAnsi','eastAsia','cs']:rf.set(qn('w:'+a),name)
    for a in ['asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme']:
        rf.attrib.pop(qn('w:'+a),None)
for st in doc.styles:
    if hasattr(st,'font'):
        st.font.name='宋体';st.font.color.rgb=RGBColor(0,0,0)
        rp=st.element.get_or_add_rPr();rf=rp.rFonts
        if rf is None:rf=OxmlElement('w:rFonts');rp.insert(0,rf)
        for a in ['ascii','hAnsi','eastAsia','cs']:rf.set(qn('w:'+a),'宋体')
        for a in ['asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme']:rf.attrib.pop(qn('w:'+a),None)
normal=doc.styles['Normal'];normal.font.size=Pt(11)
normal.paragraph_format.line_spacing=Pt(17)
normal.paragraph_format.space_after=Pt(6)
for name,size in [('Title',20),('Heading 1',14),('Heading 2',11.5)]:
    st=doc.styles[name];st.font.name='黑体';st.font.size=Pt(size);st.font.bold=False
    st.paragraph_format.space_before=Pt(10);st.paragraph_format.space_after=Pt(7)
    st.paragraph_format.keep_with_next=True
    st.element.rPr.rFonts.set(qn('w:eastAsia'),'黑体')

def p(text='',size=11,style=None):
    p=doc.add_paragraph(style=style)
    font(p.add_run(text),'黑体' if style in ['Title','Heading 1','Heading 2'] else '宋体',size)
    return p
def h(text):return p(text,14,'Heading 1')
def sub(text):return p(text,11.5,'Heading 2')
def note(text):return p(text,9.5)
def page():doc.add_page_break()
def num(n):return f'{int(n):,}'
def money(n):return f'{Decimal(str(n)).quantize(Decimal(".01"),rounding=ROUND_HALF_UP):,.2f}'
def pct(a,b):return f'{a/b*100:.2f}%'

def table(headers,rows,widths,size=10):
    t=doc.add_table(rows=1,cols=len(headers));t.autofit=False;t.alignment=WD_TABLE_ALIGNMENT.CENTER
    for c,w in zip(t.columns,widths):c.width=Cm(w)
    props=t._tbl.tblPr
    borders=OxmlElement('w:tblBorders')
    for side in ['top','left','bottom','right','insideH','insideV']:
        el=OxmlElement('w:'+side);el.set(qn('w:val'),'single');el.set(qn('w:sz'),'4');el.set(qn('w:color'),'D9D9D9');borders.append(el)
    props.append(borders)
    for i,values in enumerate([headers]+rows):
        row=t.rows[0] if i==0 else t.add_row()
        trpr=row._tr.get_or_add_trPr();cant=OxmlElement('w:cantSplit');trpr.append(cant)
        if i==0:repeat=OxmlElement('w:tblHeader');trpr.append(repeat)
        for j,(cell,value,w) in enumerate(zip(row.cells,values,widths)):
            cell.width=Cm(w);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cp=cell._tc.get_or_add_tcPr();mar=OxmlElement('w:tcMar')
            for side,val in [('top','70'),('bottom','70'),('left','75'),('right','75')]:
                e=OxmlElement('w:'+side);e.set(qn('w:w'),val);e.set(qn('w:type'),'dxa');mar.append(e)
            cp.append(mar)
            if i==0:sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'F0F0F0');cp.append(sh)
            para=cell.paragraphs[0];para.paragraph_format.space_after=Pt(0);para.paragraph_format.space_before=Pt(0);para.paragraph_format.line_spacing=Pt(size+3)
            para.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 or len(str(value))>23 else WD_ALIGN_PARAGRAPH.CENTER
            font(para.add_run(str(value)),'黑体' if i==0 else '宋体',size)
    gap=doc.add_paragraph()
    gap.paragraph_format.space_after=Pt(2)
    gap.paragraph_format.line_spacing=Pt(1)
    font(gap.add_run(''),'宋体',1)
    return t

hp=sec.header.paragraphs[0];font(hp.add_run('DeepSeek API 调用与 Token 消耗调查'),'宋体',9)
fp=sec.footer.paragraphs[0];fp.alignment=WD_ALIGN_PARAGRAPH.CENTER
font(fp.add_run('第 '),'宋体',9)
field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');fp._p.append(field)
font(fp.add_run(' 页'),'宋体',9)
doc.core_properties.title='DeepSeek API 调用与 Token 消耗调查'
doc.core_properties.subject='平台用量核对及实验任务输入输出说明'
doc.core_properties.author=''

# Page 1
title=p('DeepSeek API 调用与 Token 消耗调查',20,'Title');title.alignment=WD_ALIGN_PARAGRAPH.CENTER
p('统计区间  2026年9月1日至10月22日    核对日期  2026年10月22日',10).alignment=WD_ALIGN_PARAGRAPH.CENTER
t=D['total']
p(f'本次按 DeepSeek 开放平台导出明细统计，共调用 {num(t["requests"])} 次，消耗 {num(t["tokens"])} Tokens，折合 80.25 亿 Tokens，消费 {money(t["cost"])} 元。调用记录涉及 deepseek-v4-flash 和 deepseek-flash 两个模型名称。')
p('平台明细用于统计账户总量、日期、单价和金额；项目日志用于说明任务内容及单项任务消耗。全部日期采用北京时间，金额单位为人民币元。')
h('一  调用总量')
table(['统计期间','API 请求数','Token 总量','消费金额'],[[('9月1日至30日' if k.endswith('09') else '10月1日至22日'),num(v['requests']),num(v['tokens']),money(v['cost'])] for k,v in D['monthly'].items()]+[['合计',num(t['requests']),num(t['tokens']),money(t['cost'])]],[3.8,3.0,5.5,4.5],10.5)
sub('按模型统计')
table(['平台模型名','有调用的日期','请求数','Token 总量','金额'],[[k,('9月1日至9日' if k=='deepseek-v4-flash' else '9月12日至10月9日'),num(v['requests']),num(v['tokens']),money(v['cost'])] for k,v in D['models'].items()],[4.1,3.4,2.3,4.3,2.7],10)
sub('输入与输出构成')
table(['计量项目','Tokens','占总量'],[['缓存命中输入',num(t['hit']),pct(t['hit'],t['tokens'])],['缓存未命中输入',num(t['miss']),pct(t['miss'],t['tokens'])],['输出',num(t['output']),pct(t['output'],t['tokens'])]],[6.8,6,4],10.5)
p(f'累计输入为 {num(t["hit"]+t["miss"])} Tokens，占总量 {pct(t["hit"]+t["miss"],t["tokens"])}。输入中的缓存命中率为 {pct(t["hit"],t["hit"]+t["miss"])}。多轮任务会重复携带任务说明、代码片段和历史记录，输入量随交互次数累计。')
note('10月10日至22日，所查官方账户的导出明细无新增调用。本报告统计该账户的按量调用，实验后期使用的其他服务商套餐另行记账。')

# Page 2
page();h('二  调用时段与峰谷价格')
p('官方公布的高峰时段为北京时间周一至周五 9:00—12:00、14:00—18:00，中国法定节假日除外；其他时段按谷价计费。本报告直接使用导出明细中的实际单价归类峰谷用量。')
sub('实际使用的价格')
note('单价单位为元／百万 Tokens。日期为本次账户记录中该模型名实际出现的日期。')
table(['模型与调用日期','时段','缓存命中输入','未命中输入','输出'],[
['deepseek-v4-flash\n9月1日至9日','峰价','0.10','3.00','9.00'],['deepseek-v4-flash\n9月1日至9日','谷价','0.05','1.50','4.50'],['deepseek-flash\n9月12日至10月9日','峰价','0.04','2.00','8.00'],['deepseek-flash\n9月12日至10月9日','谷价','0.02','1.00','4.00']],[5.4,1.6,3.5,3.5,2.8],10.5)
sub('峰谷用量与金额')
table(['时段','Tokens','用量占比','金额','金额占比'],[[label,num(D['periods'][k]['tokens']),pct(D['periods'][k]['tokens'],t['tokens']),money(D['periods'][k]['cost']),pct(float(D['periods'][k]['cost']),float(t['cost']))] for k,label in [('peak','峰价'),('offpeak','谷价')]] ,[2,5.3,2.7,3.5,3.3],10.5)
p('本次用量主要发生在谷价时段。10月1日至7日的导出记录全部使用谷价；10月8日、9日同时存在峰价和谷价调用。9月10日发布的 Flash 新价格与此前 V4 Flash 价格分别保留在上表中。')
p('费用计算按三类 Token 分开进行：缓存命中输入量乘对应单价，加上未命中输入量乘对应单价，再加上输出量乘对应单价。各行使用当时实际单价，最后汇总金额。')
p('导出文件的请求次数按日和 API Key 汇总，未按峰谷分别列示。因此本报告给出峰谷 Token 数及金额，请求次数保留平台日汇总口径。')
sub('用量最高的一天')
v=D['daily']['2026-10-07']
p(f'10月7日共调用 {num(v["requests"])} 次，消耗 {num(v["tokens"])} Tokens，消费 {money(v["cost"])} 元，均为谷价。这一天占本期 Token 总量的 {pct(v["tokens"],t["tokens"])}。')
note('来源：DeepSeek 平台 amount 和 cost 导出明细；DeepSeek 模型与价格页及2026年9月10日定价公告。')

# Page 3
page();h('三  实际任务及输入输出类型')
p('已归档实验主要围绕软件修复和多轮终端操作。模型接收任务说明，调用工具读取文件、修改代码并运行检查，再根据返回结果继续处理。任务环境中保存完整项目，单次请求携带当轮选取的文本、代码和历史内容。')
table(['任务类别与实例','实际输入','模型输出与最终交付'],[
['软件仓库缺陷修复\nSWE-bench 与 SWE-Pro\n9月18日至24日相关批次','缺陷描述、目标仓库及版本、检索到的源代码、测试失败信息和历史修改记录。','多轮命令、局部代码修改和测试安排；最终交付 Git 补丁。例如 scikit-learn-25747 的归档包含 sklearn/utils/_set_output.py 修改。'],
['终端与系统任务\nTerminalBench\n9月22日起相关批次','公开任务说明、容器文件和程序、命令运行结果。模型按任务需要逐步读取。','结构化命令或工具调用，执行后生成所需文件、修改程序或环境，再提交任务产物。'],
['长期科研与工程任务\nLHTB\n9月26日至10月初','论文复现或工程目标、项目代码、配置、数据文件说明、模拟结果及诊断日志。','修改脚本与配置、运行计算和回归检查、生成任务指定产物。实例包括 Foldseek 复现、MODFLOW6 地下水回归及气候数据检查。'],
['课程代码项目\nLongCLIBench\n10月1日至9日相关批次','INSTRUCTION.md、完整课程项目工作目录；当轮请求包含读出的代码、构建与测试输出。','局部函数实现、多文件修改、编译测试命令；最终保留修改后的项目。实例包括 xv6 写时复制、数据库项目、Scheme 解释器。'],
['数据库与数据加工\nSpider2-DBT\n10月3日两题试跑','自然语言需求、dbt 项目、DuckDB 源表、表结构及查询结果。','SQL、Python 或 dbt 修改和执行命令；最终交付 DuckDB 数据库。asana001 汇总团队和用户任务指标；asset001 处理股票报价与账面价值。']
],[4.2,5.8,6.8],10)
sub('按输入输出形态理解这些调用')
p('判断类子调用通常读取当前进展、证据和历史失败，输出 verdict、reason、next_check 等字段。代码类子调用输出局部代码、补丁或用于改写文件的命令。整项目任务由多轮读取和修改完成，仓库体积与累计输入 Token 量分别统计。')
note('任务类别来自项目协议、任务说明和运行产物。平台账单不含任务 ID，账户总量不按任务名称直接分摊。')

# Page 4
page();h('四  单项任务的实际消耗')
p('下列五项来自已保存的运行记录，均调用 deepseek-flash，时间均落在谷价。前四项已将逐请求响应与任务汇总交叉核对，第五项取 DSH 的任务用量汇总。输入量包含缓存输入，输出量采用 API 返回的 completion_tokens。')
table(['任务与方法','北京时间','请求数','输入 Tokens','输出 Tokens','总 Tokens'],[[s['label']+'\n'+s['method'],s['first'][5:10]+'\n'+s['first'][11:16]+'—'+s['last'][11:16],num(s['api_requests']),num(s['prompt_tokens']),num(s['completion_tokens']),num(s['total_tokens'])] for s in S],[3.2,2.5,1.6,3.3,2.9,3.3],9.5)
sub('一次请求的大小与整个任务的大小')
p('以写时复制实验 61810_cow 为例，一项任务累计调用800次，输入1,055.36万 Tokens，输出26.28万 Tokens。逐请求输入的中位数为13,294 Tokens，输出中位数为295 Tokens；最大的单次输入为16,188 Tokens。累计输入反映多轮上下文的重复传入。')
table(['样例','单次输入中位数','单次输出中位数','最大单次输出'],[[s['label'],num(s['median_input']) if float(s['median_input']).is_integer() else f'{s["median_input"]:,.1f}',num(s['median_output']) if float(s['median_output']).is_integer() else f'{s["median_output"]:,.1f}',num(s['max_output'])] for s in S[:4]],[5,4.1,4.1,3.6],10)
sub('同一任务中的不同调用角色')
p('写时复制实验的800次调用包含782次主执行调用、12次监测调用、6次顾问调用。主执行调用生成 action、argv、cwd 等字段；监测调用给出判断、理由和下一项检查；顾问调用给出备选处理方案。不同角色共用该任务的调用与 Token 总量。')
p('按导出对应的 Flash 谷价复算，写时复制实验为10.02元，数据库项目P1为9.67元，HW08为0.31元，Asana数据汇总为2.73元。上述金额依据单项日志中的缓存命中、未命中和输出量计算。DSH样例未单列缓存用量，表中保留实测Token数。')
note('样例中的多次请求包含格式修复重试。例如 HW08 的22次逻辑决策产生23次 API 请求，统计调用次数时采用23次。')

# Page 5
page();h('五  按日调用明细')
note('单位为次、Tokens、元。仅列有调用的日期；9月6—7日、10—11日、15—17日及10月10—22日无调用记录。')
dailyrows=[]
for date,v in D['daily'].items():dailyrows.append([date[5:],num(v['requests']),num(v['tokens']),num(v['peak']['tokens']),num(v['offpeak']['tokens']),money(v['cost'])])
dailyrows.append(['合计',num(t['requests']),num(t['tokens']),num(D['periods']['peak']['tokens']),num(D['periods']['offpeak']['tokens']),money(t['cost'])])
table(['日期','请求数','Token 总量','峰价 Tokens','谷价 Tokens','金额'],dailyrows,[1.5,2.0,3.5,3.5,3.5,2.8],9)
note('各日金额分别四舍五入；合计按未舍入明细累加后保留两位小数。')

# Page 6
h('六  API 使用与数据核对').paragraph_format.page_break_before=True
sub('接口与调用方式')
p('已核对的项目使用 DeepSeek 官方兼容接口 https://api.deepseek.com/chat/completions。请求通过 model 指定模型，messages 传入任务文本及上下文。返回的 usage 记录输入、输出和缓存用量。LongCLI 与 Spider2 的上述样例使用 deepseek-flash；其配置关闭思考模式，temperature 为0。TerminalBench 9月22日配对实验记录了高推理强度配置，属于另一批实验设置。')
sub('按 API Key 名称统计')
table(['Key 名称','请求数','Token 总量','金额'],[[k,num(v['requests']),num(v['tokens']),money(v['cost'])] for k,v in sorted(D['keys'].items(),key=lambda kv:-kv[1]['tokens'])],[3,3.5,6.3,4],10)
p(f'名称为“2”的 Key 承担 {pct(D["keys"]["2"]["requests"],t["requests"])} 的请求及 {pct(D["keys"]["2"]["tokens"],t["tokens"])} 的 Token 用量。表中仅保留平台显示的 Key 名称。')
sub('核对结果与计量方法')
p('两份导出文件的 Token 数乘实际单价，逐日结果与 cost 文件完全一致。9月与10月的请求数和Token总量也分别与平台页面一致。明细消费合计为5,285.05943106元，本报告记为5,285.06元；10月页面显示3,228.64元，原始明细为3,228.64876668元，本报告统一按四舍五入记为3,228.65元。')
p('本期消费全部来自 Paid 余额。平台显示的账户累计消费为5,466.05元，包含9月以前的记录。充值金额和剩余余额分别记账，均不计入本期调用消费。')
sub('资料来源')
note('平台明细：usage_data_2026-09-01_2026-09-30.zip 与 usage_data_2026-10-01_2026-10-22.zip。每份包含 amount 与 cost 两个CSV文件，2026年10月22日从开放平台导出。')
note('任务记录：experiment_records 下的 swe-v31-paired12-20260923、terminal-paired30-20260922-01、lhtb-bestfgs12-v181-20260929、longcli-dh-raw-full20-20261004、longcli-dsh20-byte-context-repair-20261006、spider2-dbt-smoke2-20261003。单项数据取 received 目录中的 generation-summary.json、summary.json 及 model-audit.jsonl。')
note('平台用量：https://platform.deepseek.com/usage\n官方价格：https://api-docs.deepseek.com/zh-cn/quick_start/pricing/\n价格调整公告：https://api-docs.deepseek.com/zh-cn/news/news260910/')

# Ensure no theme font color or accidental colored run survives.
for part in doc.part.package.parts:
    if hasattr(part,'element'):
        for c in part.element.iter(qn('w:color')):
            c.attrib.clear();c.set(qn('w:val'),'000000')
        for border in list(part.element.iter(qn('w:pBdr'))):
            border.getparent().remove(border)
path=OUT/'DeepSeek_API调用与Token消耗调查.docx'
doc.save(path)
print(path)
