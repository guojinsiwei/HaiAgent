from pathlib import Path

base=Path(__file__).with_name('build_doc.py').read_text(encoding='utf8')
exec(base.split('hp=sec.header')[0])

sec.top_margin=Cm(1.7);sec.bottom_margin=Cm(1.7)
normal.paragraph_format.line_spacing=Pt(16)
normal.paragraph_format.space_after=Pt(6)
title=p('DeepSeek 任务与 Token 消耗',18,'Title')
title.alignment=WD_ALIGN_PARAGRAPH.CENTER
p('五次实际运行中，Scheme 函数作业消耗约29万 Tokens，数据汇总与解释器项目约291万至306万，数据库缓冲池和写时复制实验约1,041万至1,082万。下表列出每次运行的任务内容及累计输入输出量。',10.5)

details={
 'cs61_fa24_hw08':('Scheme 函数作业','10月4日 03:55—03:56','输入：作业题目、Scheme 源码及测试反馈。\n输出：函数实现与测试命令，涉及有序判断、列表过滤等练习。'),
 'asana001':('Asana 数据汇总','10月3日 20:22—20:41','输入：团队与用户任务指标需求、DuckDB 源表、表结构及查询反馈。\n输出：数据处理代码和执行命令，目标是生成汇总数据库。'),
 'cs61_fa24_scheme':('Scheme 解释器项目','10月6日 03:59—04:10','输入：解释器项目要求、已有代码和测试结果。\n输出：解释器功能实现、文件修改及测试命令，涉及多文件协作。'),
 'cmu15_445_p1':('数据库缓冲池项目','10月4日 03:39—04:59','输入：CMU 数据库项目 P1 说明、C++ 仓库代码、构建及测试反馈。\n输出：缓冲池相关代码修改与编译测试命令。'),
 '61810_cow':('xv6 写时复制实验','10月4日 05:00—06:10','输入：操作系统实验要求、xv6 内核代码及运行反馈。\n输出：写时复制相关内核代码修改与测试命令。'),
}
rows=[]
ordered=sorted(S,key=lambda s:s['total_tokens'])
for s in ordered:
    name,time,desc=details[s['task']]
    time=time.replace(' ','\n',1)
    rows.append([f'{name}\n{s["api_requests"]:,} 次调用\n{time}',desc,f'合计 {s["total_tokens"]:,}\n输入 {s["prompt_tokens"]:,}\n输出 {s["completion_tokens"]:,}'])
t=table(['做什么任务','输入与输出内容','消耗 Tokens'],rows,[3.6,8.4,4.8],10)
for row in t.rows[1:]:
    for c in row.cells:
        c.paragraphs[0].alignment=WD_ALIGN_PARAGRAPH.LEFT
    # Bold the total without introducing another column or table.
    para=row.cells[2].paragraphs[0]
    lines=para.text.split('\n');para.clear()
    for i,line in enumerate(lines):
        font(para.add_run(('\n' if i else '')+line),'宋体',10,bold=i==0)

p('这些任务包含多轮读代码、修改文件和运行测试。每轮输入会重复携带任务说明和历史内容，因此累计输入明显高于最终生成的代码量。例如写时复制实验调用800次，单次输入中位数为13,294 Tokens，累计输入达到1,055.36万 Tokens。',10.5)
p('调用信息：以上运行均发生于2026年，时间为北京时间；使用 DeepSeek 官方 deepseek-flash，调用时段均为谷价。每行对应一次运行，Token 数含缓存输入及过程中的重试。写时复制、缓冲池和 Asana 三次运行在达到调用或工具预算后结束；表中记录实际消耗。',9.5)
p('数据来源：LongCLI 与 Spider2 的任务汇总及逐请求日志。账户2026年9月1日至10月22日总量为80.25亿 Tokens；上表为五次任务级记录，未将账户总量分摊至具体任务。',9)

for part in doc.part.package.parts:
    if hasattr(part,'element'):
        for c in part.element.iter(qn('w:color')):
            c.attrib.clear();c.set(qn('w:val'),'000000')
        for border in list(part.element.iter(qn('w:pBdr'))):
            border.getparent().remove(border)
doc.core_properties.title='DeepSeek 任务与 Token 消耗'
doc.core_properties.subject='实际任务的输入输出与累计 Token 消耗'
path=OUT/'DeepSeek任务与Token消耗_精简版.docx'
doc.save(path)
print(path)
